"""
ai/pdf_ingest.py
----------------
Pipeline de extracción de PDFs con LlamaParse, chunking semántico con metadatos
y generación de embeddings con Gemini (google-genai) para persistencia en pgvector.
"""

from __future__ import annotations
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import requests
from dotenv import load_dotenv

_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=_ENV_PATH)

logger = logging.getLogger("ai.pdf_ingest")

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768
LLAMACLOUD_V2_PARSE_URL = "https://api.cloud.llamaindex.ai/api/v2/parse"

SKU_PATTERN = re.compile(r"\b((?:SKU|MOT)-\d{3})\b", re.IGNORECASE)
PV_PATTERN = re.compile(r"\b(PV-\d{3})\b", re.IGNORECASE)


@dataclass
class ChunkDocumento:
    fuente_pdf: str
    categoria: str
    titulo_seccion: str
    contenido_md: str
    chunk_index: int
    sku_motocicleta: str | None = None
    punto_venta_id: str | None = None
    pagina: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def inferir_categoria_pdf(nombre_archivo: str) -> str:
    """Clasifica el documento PDF según su nombre."""
    nombre = nombre_archivo.lower()
    if "ficha" in nombre or "moto" in nombre or "catalogo" in nombre:
        return "ficha_tecnica"
    if "financ" in nombre or "promo" in nombre or "requisito" in nombre:
        return "financiacion"
    if "sede" in nombre or "faq" in nombre or "objecion" in nombre:
        return "sedes_faq"
    return "general"


def parsear_pdf_con_llamaparse(
    pdf_path: str | Path,
    api_key: str | None = None,
    poll_interval: float = 2.0,
    timeout_seconds: float = 180.0,
) -> str:
    """
    Extrae el contenido de un PDF en formato Markdown usando LlamaParse.
    Intenta usar el SDK `llama_parse` si está disponible; en caso contrario usa
    directamente la API oficial REST de LlamaCloud (`api.cloud.llamaindex.ai`).
    """
    ruta = Path(pdf_path)
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró el archivo PDF: {ruta}")

    key = (
        api_key
        or os.getenv("LLAMA_CLOUD_API_KEY")
        or os.getenv("LLAMA_PARSE_API_KEY")
        or os.getenv("LLAMAPARSE_API_KEY")
    )
    if not key or not key.strip():
        raise ValueError(
            "LLAMA_CLOUD_API_KEY no configurada en .env. "
            "Agrega tu llave de LlamaParse para ejecutar la extracción."
        )
    key = key.strip()

    # Opción 1: SDK oficial llama_parse / llama_cloud_services si está instalado
    try:
        from llama_parse import LlamaParse  # type: ignore

        parser = LlamaParse(
            api_key=key,
            result_type="markdown",
            language="es",
            verbose=False,
        )
        docs = parser.load_data(str(ruta))
        if docs:
            return "\n\n---\n\n".join(getattr(d, "text", str(d)) for d in docs)
    except ImportError:
        pass

    # Opción 2: API REST oficial v2 de LlamaCloud Parse
    headers = {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
    }
    config_payload = {
        "tier": "agentic",
        "version": "latest",
        "agentic_options": {
            "custom_prompt": (
                "Extrae el documento completo en Markdown limpio en español. "
                "Conserva todos los encabezados, códigos SKU (SKU-xxx), códigos de sede (PV-xxx), "
                "precios y tablas completas sin truncar columnas."
            )
        },
    }
    with open(ruta, "rb") as f:
        resp = requests.post(
            f"{LLAMACLOUD_V2_PARSE_URL}/upload",
            headers=headers,
            files={"file": (ruta.name, f, "application/pdf")},
            data={"configuration": json.dumps(config_payload)},
            timeout=60,
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"Error subiendo PDF a LlamaParse v2 ({resp.status_code}): {resp.text}")

    job_id = resp.json().get("id")
    if not job_id:
        raise RuntimeError(f"LlamaParse v2 no devolvió job id: {resp.text}")

    inicio = time.monotonic()
    result_payload: dict[str, Any] = {}
    while True:
        if time.monotonic() - inicio > timeout_seconds:
            raise TimeoutError(f"Tiempo de espera agotado para job LlamaParse {job_id}")

        status_resp = requests.get(
            f"{LLAMACLOUD_V2_PARSE_URL}/{job_id}?expand=markdown",
            headers=headers,
            timeout=60,
        )
        if status_resp.status_code >= 400:
            raise RuntimeError(f"Error consultando estado LlamaParse v2 ({status_resp.status_code}): {status_resp.text}")

        result_payload = status_resp.json()
        job_info = result_payload.get("job") or result_payload
        estado = str(job_info.get("status", "")).upper()
        if estado in ("COMPLETED", "SUCCESS"):
            break
        if estado in ("ERROR", "FAILED", "CANCELED", "CANCELLED"):
            raise RuntimeError(f"Job LlamaParse v2 falló ({estado}): {job_info}")
        time.sleep(poll_interval)

    markdown = result_payload.get("markdown_full")
    if not markdown:
        md_obj = result_payload.get("markdown")
        if isinstance(md_obj, dict):
            pages = md_obj.get("pages") or []
            markdown = "\n\n---\n\n".join(
                str(p.get("markdown", "")).strip()
                for p in pages
                if isinstance(p, dict) and p.get("markdown")
            )
        elif isinstance(md_obj, str):
            markdown = md_obj

    if not markdown or not str(markdown).strip():
        raise ValueError(f"LlamaParse v2 devolvió Markdown vacío para {ruta.name}")
    return str(markdown)


def _extraer_metadata_bloque(texto: str, categoria: str, fuente_pdf: str) -> tuple[str | None, str | None, dict[str, Any]]:
    skus = sorted({m.upper() for m in SKU_PATTERN.findall(texto)})
    pvs = sorted({m.upper() for m in PV_PATTERN.findall(texto)})
    sku_unico = skus[0] if len(skus) == 1 else None
    pv_unico = pvs[0] if len(pvs) == 1 else None
    meta = {
        "fuente_pdf": fuente_pdf,
        "categoria": categoria,
        "skus": skus,
        "puntos_venta": pvs,
    }
    return sku_unico, pv_unico, meta


def _partir_texto_largo(titulo: str, texto: str, max_chars: int = 1200) -> list[str]:
    if len(texto) <= max_chars:
        return [texto]
    partes = []
    actual = []
    largo_actual = 0
    for parrafo in texto.split("\n"):
        if largo_actual + len(parrafo) + 1 > max_chars and actual:
            partes.append("\n".join(actual).strip())
            actual = [f"### {titulo} (cont.)"] if titulo else []
            largo_actual = len(actual[0]) if actual else 0
        actual.append(parrafo)
        largo_actual += len(parrafo) + 1
    if actual:
        partes.append("\n".join(actual).strip())
    return [p for p in partes if p]


def chunkear_markdown_comercial(
    markdown: str,
    fuente_pdf: str,
    categoria: str | None = None,
    max_chars: int = 1200,
) -> list[ChunkDocumento]:
    """
    Divide Markdown extraído por LlamaParse en chunks semánticos autocontenidos.
    - Respeta encabezados Markdown (#, ##, ###) y bloques iniciados por SKU-xxx o PV-xxx.
    - Preserva tablas pequeñas o divide filas de tablas grandes manteniendo la cabecera.
    """
    cat = categoria or inferir_categoria_pdf(fuente_pdf)
    lineas = markdown.replace("\r\n", "\n").split("\n")

    secciones: list[tuple[str, list[str]]] = []
    titulo_actual = f"Documento: {fuente_pdf}"
    buffer_actual: list[str] = []
    cabecera_tabla: list[str] | None = None

    def flush_seccion():
        nonlocal buffer_actual
        contenido = "\n".join(buffer_actual).strip()
        if contenido:
            secciones.append((titulo_actual, buffer_actual[:]))
        buffer_actual = []

    i = 0
    while i < len(lineas):
        linea = lineas[i]
        stripped = linea.strip()

        # Separador de página de LlamaParse
        if stripped == "---":
            i += 1
            continue

        # Encabezados Markdown
        if re.match(r"^#{1,3}\s+", stripped):
            flush_seccion()
            titulo_actual = re.sub(r"^#{1,3}\s+", "", stripped).strip()
            buffer_actual = [stripped]
            cabecera_tabla = None
            i += 1
            continue

        # Subtítulo fuerte de modelo/objeción cuando LlamaParse no lo marca con #
        if re.match(r"^(?:\*\*)?(?:SKU-\d{3}|Objeción:|Pregunta frecuente:)", stripped):
            flush_seccion()
            titulo_actual = stripped.replace("**", "").strip()[:140]
            buffer_actual = [stripped]
            cabecera_tabla = None
            i += 1
            continue

        # Detectar tabla Markdown para conservar encabezados si se parte
        if stripped.startswith("|") and i + 1 < len(lineas) and re.match(r"^\|[\s:\-\|]+\|$", lineas[i + 1].strip()):
            cabecera_tabla = [stripped, lineas[i + 1].strip()]
            buffer_actual.extend(cabecera_tabla)
            i += 2
            continue

        buffer_actual.append(linea)
        texto_parcial = "\n".join(buffer_actual)
        if len(texto_parcial) >= max_chars and stripped.startswith("|") and cabecera_tabla:
            flush_seccion()
            buffer_actual = [f"### {titulo_actual} (tabla cont.)"] + cabecera_tabla
        i += 1

    flush_seccion()

    chunks: list[ChunkDocumento] = []
    idx = 0
    for tit, lineas_sec in secciones:
        cuerpo_sin_titulo = "\n".join(
            l for l in lineas_sec if l.strip() and not re.match(r"^#{1,3}\s+", l.strip())
        ).strip()
        if len(cuerpo_sin_titulo) < 15:
            continue
        texto_sec = "\n".join(lineas_sec).strip()
        for sub_texto in _partir_texto_largo(tit, texto_sec, max_chars=max_chars):
            sku_unico, pv_unico, meta = _extraer_metadata_bloque(sub_texto, cat, fuente_pdf)
            chunks.append(
                ChunkDocumento(
                    fuente_pdf=fuente_pdf,
                    categoria=cat,
                    titulo_seccion=tit,
                    contenido_md=sub_texto,
                    chunk_index=idx,
                    sku_motocicleta=sku_unico,
                    punto_venta_id=pv_unico,
                    metadata=meta,
                )
            )
            idx += 1

    return chunks


def _obtener_cliente_gemini(client: Any = None) -> Any:
    if client is not None:
        return client
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or not api_key.strip():
        raise ValueError("GEMINI_API_KEY no configurada en .env para generar embeddings.")
    from google import genai
    from google.genai import types
    return genai.Client(
        api_key=api_key.strip(),
        http_options=types.HttpOptions(timeout=20000),
    )


def generar_embeddings(
    textos: list[str],
    client: Any = None,
    model: str = EMBEDDING_MODEL,
    output_dimensionality: int = EMBEDDING_DIM,
    task_type: str = "RETRIEVAL_DOCUMENT",
    batch_size: int = 25,
) -> list[list[float]]:
    """
    Genera embeddings usando `google-genai` (`client.models.embed_content`).
    """
    if not textos:
        return []

    gemini_client = _obtener_cliente_gemini(client)
    from google.genai import types

    vectores: list[list[float]] = []
    for start in range(0, len(textos), batch_size):
        lote = textos[start:start + batch_size]
        resp = gemini_client.models.embed_content(
            model=model,
            contents=lote,
            config=types.EmbedContentConfig(
                output_dimensionality=output_dimensionality,
                task_type=task_type,
            ),
        )
        embeddings_resp = getattr(resp, "embeddings", None) or []
        if len(embeddings_resp) != len(lote):
            raise RuntimeError(
                f"Cantidad de embeddings devuelta ({len(embeddings_resp)}) "
                f"no coincide con el lote ({len(lote)})."
            )
        for item in embeddings_resp:
            vals = list(getattr(item, "values", item))
            vectores.append([float(v) for v in vals])

    return vectores


def vector_to_pg_literal(vec: list[float]) -> str:
    """Convierte un vector numérico al literal string esperado por PostgreSQL pgvector."""
    return "[" + ",".join(f"{float(v):.8f}" for v in vec) + "]"


def guardar_chunks_pgvector(
    conn: psycopg.Connection,
    fuente_pdf: str,
    chunks: list[ChunkDocumento],
    embeddings: list[list[float]],
    modelo_embedding: str = EMBEDDING_MODEL,
) -> int:
    """
    Reemplaza de forma atómica e idempotente los chunks de `fuente_pdf` en `core.conocimiento_chunks`.
    """
    if len(chunks) != len(embeddings):
        raise ValueError("La cantidad de chunks y embeddings debe coincidir.")

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM core.conocimiento_chunks WHERE fuente_pdf = %s;",
                (fuente_pdf,),
            )
            for ch, vec in zip(chunks, embeddings):
                cur.execute(
                    """
                    INSERT INTO core.conocimiento_chunks (
                        fuente_pdf,
                        categoria,
                        sku_motocicleta,
                        punto_venta_id,
                        pagina,
                        chunk_index,
                        titulo_seccion,
                        contenido_md,
                        metadata,
                        embedding,
                        modelo_embedding
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector, %s
                    );
                    """,
                    (
                        ch.fuente_pdf,
                        ch.categoria,
                        ch.sku_motocicleta,
                        ch.punto_venta_id,
                        ch.pagina,
                        ch.chunk_index,
                        ch.titulo_seccion,
                        ch.contenido_md,
                        json.dumps(ch.metadata, ensure_ascii=False),
                        vector_to_pg_literal(vec),
                        modelo_embedding,
                    ),
                )
    return len(chunks)


def ingestar_pdf_a_pgvector(
    pdf_path: str | Path,
    conn: psycopg.Connection,
    llama_api_key: str | None = None,
    gemini_client: Any = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Ejecuta el flujo completo para un PDF:
    LlamaParse (PDF -> Markdown) -> Chunking semántico -> Embeddings Gemini -> Upsert pgvector.
    """
    ruta = Path(pdf_path)
    markdown = parsear_pdf_con_llamaparse(ruta, api_key=llama_api_key)
    categoria = inferir_categoria_pdf(ruta.name)
    chunks = chunkear_markdown_comercial(markdown, fuente_pdf=ruta.name, categoria=categoria)

    if dry_run:
        return {
            "fuente_pdf": ruta.name,
            "categoria": categoria,
            "chunks": len(chunks),
            "insertados": 0,
            "dry_run": True,
        }

    embeddings = generar_embeddings(
        [c.contenido_md for c in chunks],
        client=gemini_client,
        task_type="RETRIEVAL_DOCUMENT",
    )
    insertados = guardar_chunks_pgvector(conn, ruta.name, chunks, embeddings)
    return {
        "fuente_pdf": ruta.name,
        "categoria": categoria,
        "chunks": len(chunks),
        "insertados": insertados,
        "dry_run": False,
    }
