"""
tests/test_rag_and_sentiment.py
-------------------------------
Pruebas unitarias e integradas para:
1. Pipeline LlamaParse -> Chunking -> Gemini Embeddings -> pgvector RAG
2. Análisis de sentimientos e interés del usuario y su priorización en leads
"""

from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ai.schemas import AnalisisSemantico
from ai.gemini_extractor import (
    analizar_sentimiento_reglas,
    analizar_conversacion,
    extraer_analisis_semantico_gemini,
)
from ai.pdf_ingest import (
    EMBEDDING_DIM,
    chunkear_markdown_comercial,
    generar_embeddings,
    guardar_chunks_pgvector,
    inferir_categoria_pdf,
    parsear_pdf_con_llamaparse,
    vector_to_pg_literal,
)
from services.assignment_service import Lead, ordenar_leads_por_prioridad
from services.rag_service import buscar_conocimiento, responder_consulta_comercial
from database import get_connection


SAMPLE_MD = """# Catálogo Técnico de Motocicletas

## SKU-009 | Bajaj Pulsar NS 160
Potencia 15.2 HP @ 8,500 rpm, Frenos ABS Monocanal, Precio lista $11.290.000.
Disponible en PV-006, PV-010, PV-013, PV-014.

## SKU-017 | AKT NKD 125
Moto de trabajo económica ($5.290.000), consumo 160 km/gal.
Disponible en PV-002.
"""


def test_inferir_categoria_pdf():
    assert inferir_categoria_pdf("fichas_tecnicas_motos.pdf") == "ficha_tecnica"
    assert inferir_categoria_pdf("financiacion_y_promos.pdf") == "financiacion"
    assert inferir_categoria_pdf("sedes_y_faq_comercial.pdf") == "sedes_faq"


def test_chunkear_markdown_comercial_extrae_skus_y_pvs():
    chunks = chunkear_markdown_comercial(SAMPLE_MD, fuente_pdf="fichas_tecnicas_motos.pdf")
    assert len(chunks) == 2

    c0 = chunks[0]
    assert c0.categoria == "ficha_tecnica"
    assert c0.sku_motocicleta == "SKU-009"
    assert c0.punto_venta_id is None  # múltiples PVs en el chunk
    assert c0.metadata["puntos_venta"] == ["PV-006", "PV-010", "PV-013", "PV-014"]

    c1 = chunks[1]
    assert c1.sku_motocicleta == "SKU-017"
    assert c1.punto_venta_id == "PV-002"


def test_parsear_pdf_llamaparse_sin_api_key(monkeypatch, tmp_path):
    pdf_fake = tmp_path / "demo.pdf"
    pdf_fake.write_bytes(b"%PDF-1.4\n%fake\n")
    monkeypatch.delenv("LLAMA_CLOUD_API_KEY", raising=False)
    monkeypatch.delenv("LLAMA_PARSE_API_KEY", raising=False)
    monkeypatch.delenv("LLAMAPARSE_API_KEY", raising=False)

    with pytest.raises(ValueError, match="LLAMA_CLOUD_API_KEY"):
        parsear_pdf_con_llamaparse(pdf_fake)


def test_generar_embeddings_y_rag_con_mocks():
    mock_client = MagicMock()
    mock_emb = MagicMock()
    mock_emb.values = [0.01] * EMBEDDING_DIM
    mock_resp = MagicMock()
    mock_resp.embeddings = [mock_emb, mock_emb]
    mock_client.models.embed_content.return_value = mock_resp

    vecs = generar_embeddings(["texto 1", "texto 2"], client=mock_client)
    assert len(vecs) == 2
    assert len(vecs[0]) == EMBEDDING_DIM
    assert vector_to_pg_literal([0.5, -0.25]).startswith("[0.50000000,-0.25000000]")


def test_pgvector_roundtrip_en_bd():
    """Verifica escritura y búsqueda coseno en core.conocimiento_chunks usando un fuente_pdf temporal."""
    fuente_test = "__test_unit_rag__.pdf"
    chunks = chunkear_markdown_comercial(SAMPLE_MD, fuente_pdf=fuente_test)
    vec_a = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    vec_b = [0.0, 1.0] + [0.0] * (EMBEDDING_DIM - 2)

    mock_client = MagicMock()
    mock_q_emb = MagicMock()
    mock_q_emb.values = vec_a
    mock_client.models.embed_content.return_value = MagicMock(embeddings=[mock_q_emb])
    mock_client.interactions.create.return_value = MagicMock(
        output_text="La Bajaj Pulsar NS 160 (SKU-009) tiene frenos ABS monocanal."
    )

    with get_connection() as conn:
        try:
            insertados = guardar_chunks_pgvector(conn, fuente_test, chunks, [vec_a, vec_b])
            assert insertados == 2

            resultados = buscar_conocimiento(
                conn=conn,
                query="Pulsar NS 160 frenos ABS",
                top_k=2,
                sku_motocicleta="SKU-009",
                gemini_client=mock_client,
            )
            assert len(resultados) == 1
            assert resultados[0]["sku_motocicleta"] == "SKU-009"
            assert float(resultados[0]["similitud"]) > 0.99

            res_rag = responder_consulta_comercial(
                conn=conn,
                pregunta="¿Qué frenos tiene la Pulsar NS 160?",
                sku_motocicleta="SKU-009",
                gemini_client=mock_client,
            )
            assert res_rag["modo"] == "rag_gemini"
            assert "SKU-009" in res_rag["respuesta"]
        finally:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM core.conocimiento_chunks WHERE fuente_pdf = %s;", (fuente_test,))


def test_sentimiento_positivo_vs_negativo_reglas():
    msgs_pos = [
        {"role": "user", "content": "¡Excelente! Me encanta la Pulsar NS 160, tengo 3 millones de inicial y ya voy en camino hoy mismo para comprarla."}
    ]
    res_pos = analizar_sentimiento_reglas(
        msgs_pos,
        {"solicita_cita": True, "solicita_cotizacion": True, "pago_inicial": 3000000, "intencion_declarada": "Compra"},
    )
    assert res_pos["sentimiento"] == "positivo"
    assert res_pos["score_sentimiento"] > 0.4
    assert res_pos["interes_usuario"] == "muy_interesado"

    msgs_neg = [
        {"role": "user", "content": "Qué demora, nunca responden y me parece carísimo con tantos requisitos. No me interesa, gracias."}
    ]
    res_neg = analizar_sentimiento_reglas(msgs_neg, {"solicita_cita": False})
    assert res_neg["sentimiento"] in ("negativo", "frustrado")
    assert res_neg["score_sentimiento"] < -0.3
    assert res_neg["interes_usuario"] == "desinteresado"


def test_gemini_extractor_con_sentimiento():
    json_con_sent = json.dumps({
        "intencion_compra": "alta",
        "urgencia": "alta",
        "fase_embudo": "compra",
        "solicita_asesor": False,
        "solicita_cotizacion": True,
        "solicita_cita": True,
        "objecion_principal": None,
        "senales_compra": ["Tiene inicial y va hoy"],
        "confianza": 0.94,
        "sentimiento": "positivo",
        "score_sentimiento": 0.85,
        "interes_usuario": "muy_interesado",
        "motivo_sentimiento": "Muestra entusiasmo y urgencia real por ir hoy mismo.",
    })
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = MagicMock(output_text=json_con_sent)

    res = extraer_analisis_semantico_gemini("Excelente, voy hoy mismo", client=mock_client)
    assert res.sentimiento == "positivo"
    assert res.score_sentimiento == 0.85
    assert res.interes_usuario == "muy_interesado"


def test_priorizacion_por_sentimiento_en_asignacion():
    ts = datetime(2026, 12, 4, 10, 0)
    lead_frustrado = Lead(
        lead_id="L-1", empresa_id="EMP-01", punto_venta_id="PV-001",
        puntaje_prioridad=75.0, puntaje_urgencia=50.0, registrado_en=ts,
        sentimiento="negativo", score_sentimiento=-0.6, interes_usuario="desinteresado",
    )
    lead_entusiasta = Lead(
        lead_id="L-2", empresa_id="EMP-01", punto_venta_id="PV-001",
        puntaje_prioridad=72.0, puntaje_urgencia=50.0, registrado_en=ts,
        sentimiento="positivo", score_sentimiento=0.85, interes_usuario="muy_interesado",
    )

    # Sin priorizar sentimiento: manda puntaje_prioridad puro (L-1 > L-2)
    orden_base = ordenar_leads_por_prioridad([lead_frustrado, lead_entusiasta], priorizar_sentimiento=False)
    assert [l.lead_id for l in orden_base] == ["L-1", "L-2"]

    # Priorizando buenos sentimientos de compra: L-2 sube al primer lugar
    orden_sent = ordenar_leads_por_prioridad([lead_frustrado, lead_entusiasta], priorizar_sentimiento=True)
    assert [l.lead_id for l in orden_sent] == ["L-2", "L-1"]
