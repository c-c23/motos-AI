"""
services/rag_service.py
-----------------------
Servicio de búsqueda semántica híbrida sobre `core.conocimiento_chunks` (pgvector)
y generación de respuestas comerciales fundamentadas con Gemini (con fallback determinista).
"""

from __future__ import annotations
import logging
import os
from typing import Any

import psycopg
from psycopg.rows import dict_row

from ai.pdf_ingest import (
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    generar_embeddings,
    vector_to_pg_literal,
)

logger = logging.getLogger("services.rag_service")


def buscar_conocimiento(
    conn: psycopg.Connection,
    query: str,
    top_k: int = 5,
    sku_motocicleta: str | None = None,
    categoria: str | None = None,
    min_similarity: float = 0.25,
    gemini_client: Any = None,
) -> list[dict[str, Any]]:
    """
    Busca los chunks más relevantes en pgvector combinando similitud coseno
    con filtros opcionales por SKU y/o categoría.
    """
    if not query or not query.strip():
        return []

    vectores = generar_embeddings(
        [query.strip()],
        client=gemini_client,
        model=EMBEDDING_MODEL,
        output_dimensionality=EMBEDDING_DIM,
        task_type="RETRIEVAL_QUERY",
    )
    vec_literal = vector_to_pg_literal(vectores[0])

    where_clauses = []
    params: list[Any] = [vec_literal]

    if sku_motocicleta:
        sku_clean = sku_motocicleta.strip().upper()
        where_clauses.append("(sku_motocicleta = %s OR (metadata->'skus') ? %s)")
        params.extend([sku_clean, sku_clean])

    if categoria:
        where_clauses.append("categoria = %s")
        params.append(categoria.strip())

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
    params.extend([vec_literal, min_similarity, vec_literal, int(top_k)])

    sql = f"""
        SELECT
            chunk_id,
            fuente_pdf,
            categoria,
            sku_motocicleta,
            punto_venta_id,
            titulo_seccion,
            contenido_md,
            metadata,
            ROUND((1 - (embedding <=> %s::vector))::numeric, 4) AS similitud
        FROM core.conocimiento_chunks
        {where_sql}
        {"AND" if where_sql else "WHERE"} (1 - (embedding <=> %s::vector)) >= %s
        ORDER BY embedding <=> %s::vector ASC
        LIMIT %s;
    """

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return [dict(r) for r in rows]


def contar_chunks_conocimiento(conn: psycopg.Connection) -> dict[str, int]:
    """Devuelve estadísticas de chunks indexados en pgvector por fuente PDF."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT fuente_pdf, COUNT(*)
            FROM core.conocimiento_chunks
            GROUP BY fuente_pdf
            ORDER BY fuente_pdf;
            """
        )
        return {r[0]: int(r[1]) for r in cur.fetchall()}


def responder_consulta_comercial(
    conn: psycopg.Connection,
    pregunta: str,
    sku_motocicleta: str | None = None,
    categoria: str | None = None,
    top_k: int = 4,
    gemini_client: Any = None,
) -> dict[str, Any]:
    """
    Flujo RAG completo:
    1. Recupera chunks relevantes desde pgvector.
    2. Intenta sintetizar respuesta precisa con Gemini.
    3. Si Gemini falla o no hay API key, devuelve resumen determinista con los fragmentos recuperados.
    """
    chunks = buscar_conocimiento(
        conn=conn,
        query=pregunta,
        top_k=top_k,
        sku_motocicleta=sku_motocicleta,
        categoria=categoria,
        gemini_client=gemini_client,
    )

    # Si el filtro estricto por SKU no arrojó resultados, ampliar búsqueda global
    if not chunks and sku_motocicleta:
        chunks = buscar_conocimiento(
            conn=conn,
            query=pregunta,
            top_k=top_k,
            sku_motocicleta=None,
            categoria=categoria,
            gemini_client=gemini_client,
        )

    if not chunks:
        return {
            "respuesta": "No encontré información indexada en los PDFs para responder esa consulta.",
            "fuentes": [],
            "modo": "sin_resultados",
        }

    contexto = "\n\n---\n\n".join(
        f"[{c['fuente_pdf']} | {c.get('titulo_seccion') or 'Sección'} | sim={c.get('similitud')}]\n{c['contenido_md']}"
        for c in chunks
    )

    try:
        client = gemini_client
        if client is None:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key or not api_key.strip():
                raise ValueError("GEMINI_API_KEY no configurada")
            from google import genai
            from google.genai import types
            client = genai.Client(
                api_key=api_key.strip(),
                http_options=types.HttpOptions(
                    timeout=15000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )

        prompt = (
            "Eres un asesor comercial experto de concesionarios de motos en Colombia.\n"
            "Responde la consulta del usuario usando ÚNICAMENTE la información verificada del contexto.\n"
            "Sé claro, preciso y breve (máximo 5 líneas o viñetas). Si mencionas una moto, incluye su SKU.\n\n"
            f"CONTEXTO DE CATÁLOGO Y POLÍTICAS:\n{contexto}\n\n"
            f"CONSULTA:\n{pregunta}"
        )
        interaction = client.interactions.create(
            model="gemini-3.8-flash",
            input=prompt,
        )
        texto = getattr(interaction, "output_text", None) or getattr(interaction, "text", None)
        if not texto:
            raise ValueError("Respuesta vacía de Gemini")
        return {
            "respuesta": str(texto).strip(),
            "fuentes": chunks,
            "modo": "rag_gemini",
        }
    except Exception as exc:
        logger.warning("RAG fallback determinista activado: %s", exc)
        resumen = "\n\n".join(
            f"• **{c.get('titulo_seccion') or c['fuente_pdf']}** ({c['fuente_pdf']}):\n{c['contenido_md'][:450]}"
            for c in chunks[:2]
        )
        return {
            "respuesta": resumen,
            "fuentes": chunks,
            "modo": "rag_extractivo",
        }
