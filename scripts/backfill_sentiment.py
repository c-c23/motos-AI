"""
scripts/backfill_sentiment.py
-----------------------------
Calcula y persiste el análisis de sentimientos e interés (`sentimiento`, `score_sentimiento`,
`interes_usuario`, `motivo_sentimiento`) para extracciones existentes en `core.extracciones_ia`
usando `analizar_sentimiento_reglas` en lote (rápido, sin consumo de cuota Gemini).

Uso:
    python scripts/backfill_sentiment.py
    python scripts/backfill_sentiment.py --limit 100 --dry-run
"""

from __future__ import annotations
import argparse
import sys
from collections import defaultdict
from pathlib import Path

from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import get_connection
from ai.gemini_extractor import analizar_sentimiento_reglas


def backfill_sentimiento(limit: int | None = None, dry_run: bool = False) -> dict[str, int]:
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            sql = """
                SELECT
                    ei.extraccion_id,
                    ei.lead_id,
                    ei.sku_motocicleta,
                    ei.pago_inicial,
                    ei.metodo_pago,
                    ei.intencion_declarada,
                    ei.solicita_cotizacion,
                    ei.solicita_cita
                FROM core.extracciones_ia ei
                WHERE ei.sentimiento IS NULL
                ORDER BY ei.extraccion_id ASC
            """
            if limit:
                sql += f" LIMIT {int(limit)}"
            cur.execute(sql)
            pendientes = cur.fetchall()

        if not pendientes:
            return {"pendientes": 0, "actualizados": 0, "sin_mensajes": 0}

        lead_ids = list({r["lead_id"] for r in pendientes if r["lead_id"]})
        msgs_por_lead: dict[str, list[dict]] = defaultdict(list)

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT c.lead_id, m.remitente, m.texto
                FROM core.mensajes m
                JOIN core.conversaciones c ON m.conversacion_id = c.conversacion_id
                WHERE c.lead_id = ANY(%s)
                ORDER BY c.lead_id, m.enviado_en ASC NULLS LAST, m.orden_mensaje ASC;
                """,
                (lead_ids,),
            )
            for m in cur.fetchall():
                msgs_por_lead[m["lead_id"]].append(
                    {"remitente": m["remitente"], "texto": m["texto"]}
                )

        updates = []
        sin_mensajes = 0
        for row in pendientes:
            msgs = msgs_por_lead.get(row["lead_id"], [])
            if not msgs:
                sin_mensajes += 1
                continue
            sent = analizar_sentimiento_reglas(msgs, row)
            updates.append((
                sent["sentimiento"],
                sent["score_sentimiento"],
                sent["interes_usuario"],
                sent["motivo_sentimiento"],
                row["extraccion_id"],
            ))

        if updates and not dry_run:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        UPDATE core.extracciones_ia
                        SET
                            sentimiento = %s,
                            score_sentimiento = %s,
                            interes_usuario = %s,
                            motivo_sentimiento = %s
                        WHERE extraccion_id = %s;
                        """,
                        updates,
                    )

    return {
        "pendientes": len(pendientes),
        "actualizados": len(updates),
        "sin_mensajes": sin_mensajes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill de análisis de sentimientos en core.extracciones_ia")
    parser.add_argument("--limit", type=int, default=None, help="Máximo de registros a procesar")
    parser.add_argument("--dry-run", action="store_true", help="Simular sin actualizar PostgreSQL")
    args = parser.parse_args()

    res = backfill_sentimiento(limit=args.limit, dry_run=args.dry_run)
    print(f"OK | pendientes={res['pendientes']} | actualizados={res['actualizados']} | sin_mensajes={res['sin_mensajes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
