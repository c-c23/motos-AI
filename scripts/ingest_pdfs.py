"""
scripts/ingest_pdfs.py
----------------------
CLI para parsear los PDFs comerciales de `pfd/` con LlamaParse,
generar embeddings con Gemini (`gemini-embedding-001`) y almacenarlos en `pgvector`.

Uso:
    python scripts/ingest_pdfs.py
    python scripts/ingest_pdfs.py --dir pfd --dry-run
    python scripts/ingest_pdfs.py --file pfd/fichas_tecnicas_motos.pdf
"""

from __future__ import annotations
import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

_ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT_DIR))
load_dotenv(dotenv_path=_ROOT_DIR / ".env", override=True)

from database import get_connection
from ai.pdf_ingest import ingestar_pdf_a_pgvector


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingesta de PDFs con LlamaParse + pgvector")
    parser.add_argument("--dir", default="pfd", help="Carpeta con archivos PDF (default: pfd)")
    parser.add_argument("--file", default=None, help="Procesar un solo archivo PDF específico")
    parser.add_argument("--api-key", default=None, help="API Key de LlamaParse (opcional si está en .env)")
    parser.add_argument("--dry-run", action="store_true", help="Parsear y chunkear sin escribir en PostgreSQL")
    args = parser.parse_args()

    if args.file:
        archivos = [Path(args.file)]
    else:
        carpeta = Path(args.dir)
        archivos = sorted(carpeta.glob("*.pdf"))

    if not archivos:
        print("No se encontraron archivos PDF para procesar.")
        return 1

    print(f"Procesando {len(archivos)} PDF(s) (dry_run={args.dry_run})...")
    conn = None if args.dry_run else get_connection()
    try:
        for pdf in archivos:
            print(f" -> Extrayendo {pdf.name} con LlamaParse...")
            res = ingestar_pdf_a_pgvector(
                pdf,
                conn=conn,
                llama_api_key=args.api_key,
                dry_run=args.dry_run,
            )
            print(
                f"    OK | categoria={res['categoria']} | "
                f"chunks={res['chunks']} | insertados={res['insertados']}"
            )
    finally:
        if conn is not None:
            conn.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
