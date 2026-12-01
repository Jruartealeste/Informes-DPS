"""
Pasa a CERRADO, en la app `ot/`, las tareas cuyo Estimado ya se facturo de
verdad en Advertys.

No escribe en Advertys (solo lee `estimados_costos` de advertys.db, ya
ingestada) y habla con `ot/` igual que push.py (OT_SYNC_URL / OT_SYNC_TOKEN).

Criterio de "facturado de verdad" (por Estimado, columna `estado` del export
+ `total_facturado`):
  - estado "Facturado total", "Facturado manual" o "Finalizado" -> CERRADO
    (decision de Javier 2026-11-20; en Advertys un Estimado solo se
    finaliza facturado y con O.C. cruzadas)
  - cualquier otro (Provisorio, Autorizado AFacturar, Ok cliente, Anulado...)
    -> NO se toca.
Chequeo OT (agregado 2026-11-27, pedido de Javier): la OT que la app tiene
cargada en el Estimado (`numero_ot_advertys`) tiene que ser la misma que la
`numero_ot` de ese Estimado en Advertys. Si no coincide (o la app no tiene
OT), el numero de Estimado NO se marca y sale en un bloque aparte para
corregirlo a mano. Como el POST marca por numero de Estimado (todas las
filas de la app con ese numero), basta con que UNA fila no coincida para
excluir el numero entero.
Se muestra la relacion total_facturado/neto solo como dato; no decide porque
el neto incluye conceptos que no se facturan (ratio tipico ~0.9).

Antes correr el ingest de estimados_costos (refresh) para que advertys.db
este al dia; el script imprime la fecha de la ultima ingesta.

Uso (parado en informes/):
    python -m modules.sync_tareas_app.marcar_facturados            # solo muestra
    python -m modules.sync_tareas_app.marcar_facturados --aplicar  # marca en ot/
"""
import argparse
import os
import sys

import httpx
from dotenv import load_dotenv

import db

load_dotenv()

OT_SYNC_URL = os.environ.get("OT_SYNC_URL")
OT_SYNC_TOKEN = os.environ.get("OT_SYNC_TOKEN")

ESTADOS_FACTURADO = {"Facturado total", "Facturado manual", "Finalizado"}


def _headers() -> dict:
    return {"Authorization": f"Bearer {OT_SYNC_TOKEN}"}


def _es_facturado(estado: str | None, total_facturado: float | None) -> bool:
    return estado in ESTADOS_FACTURADO


def _norm_ot(valor) -> str:
    """'302', 302, 302.0, '0302 ' -> '302'; None/'' -> ''."""
    if valor is None:
        return ""
    texto = str(valor).strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto.lstrip("0")


def _ot_coincide(c: dict, a) -> bool:
    ot_app = _norm_ot(c.get("numero_ot_advertys"))
    return bool(ot_app) and ot_app == _norm_ot(a["numero_ot"])


def _linea(c: dict, a) -> str:
    ratio = f"{a['total_facturado'] / a['neto']:.0%}" if a["neto"] else "-"
    return (
        f"  Est {c['numero_estimado']:>5} (OT {c['numero_ot_advertys']}) [{a['estado']}] "
        f"facturado/neto={ratio} - {len(c['tareas_pendientes'])} tarea(s) - {c['titulo'][:50]}"
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true", help="marcar de verdad en ot/ (default: solo mostrar)")
    args = ap.parse_args()

    if not OT_SYNC_URL or not OT_SYNC_TOKEN:
        sys.exit("ERROR: completa OT_SYNC_URL y OT_SYNC_TOKEN en el .env de la raiz del repo.")
    base = OT_SYNC_URL.rstrip("/")

    resp = httpx.get(f"{base}/api/sync/estimados-a-facturar", headers=_headers(), timeout=30)
    resp.raise_for_status()
    candidatos = resp.json()

    with db.get_connection() as conn:
        ultima = conn.execute("SELECT MAX(fecha_ingesta) FROM estimados_costos").fetchone()[0]
        adv = {
            str(r["numero_estimado"]): r
            for r in conn.execute("SELECT numero_estimado, numero_ot, estado, neto, total_facturado FROM estimados_costos")
        }
    print(f"estimados_costos de advertys.db ingestado el: {ultima}")
    print(f"Estimados de la app con tareas sin facturar: {len(candidatos)}\n")

    # Numeros de Estimado con al menos una fila de la app cuya OT no coincide
    # con Advertys: se excluyen enteros (el POST marca por numero).
    nums_ot_mal = {
        str(c["numero_estimado"])
        for c in candidatos
        if (a := adv.get(str(c["numero_estimado"]))) is not None and not _ot_coincide(c, a)
    }

    a_marcar, sin_cambio, no_en_adv, ot_no_coincide = [], [], [], []
    for c in candidatos:
        a = adv.get(str(c["numero_estimado"]))
        if a is None:
            no_en_adv.append(c)
        elif str(c["numero_estimado"]) in nums_ot_mal:
            ot_no_coincide.append((c, a))
        elif _es_facturado(a["estado"], a["total_facturado"]):
            a_marcar.append((c, a))
        else:
            sin_cambio.append((c, a))

    n_tareas = sum(len(c["tareas_pendientes"]) for c, _ in a_marcar)
    print(f"== A CERRAR ({len(a_marcar)} estimados, {n_tareas} tareas) ==")
    for c, a in a_marcar:
        print(_linea(c, a))
    print(f"\n== TODAVIA NO FACTURADOS en Advertys ({len(sin_cambio)}) ==")
    for c, a in sin_cambio:
        print(_linea(c, a))
    if ot_no_coincide:
        print(f"\n== OT NO COINCIDE app vs Advertys ({len(ot_no_coincide)}) - NO se marcan, corregir a mano ==")
        for c, a in ot_no_coincide:
            ot_app = c.get("numero_ot_advertys") or "(sin OT)"
            print(
                f"  Est {c['numero_estimado']:>5} app OT {ot_app} / Advertys OT {_norm_ot(a['numero_ot'])} "
                f"[{a['estado']}] - {len(c['tareas_pendientes'])} tarea(s) - {c['titulo'][:50]}"
            )
    if no_en_adv:
        print(f"\n== NO ESTAN en advertys.db ({len(no_en_adv)}) - ingesta desactualizada? ==")
        for c in no_en_adv:
            print(f"  Est {c['numero_estimado']} - {c['titulo'][:60]}")

    if not args.aplicar:
        print("\nDry-run: no se cambio nada. Correr con --aplicar para marcar.")
        return
    if not a_marcar:
        print("\nNada para marcar.")
        return
    r = httpx.post(
        f"{base}/api/sync/estimados-facturados",
        json={"numeros_estimado": [str(c["numero_estimado"]) for c, _ in a_marcar]},
        headers=_headers(),
        timeout=60,
    )
    r.raise_for_status()
    print(f"\nOK: {r.json()}")


if __name__ == "__main__":
    main()
