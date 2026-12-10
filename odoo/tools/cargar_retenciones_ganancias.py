"""Régimen de retención de Ganancias por proveedor en Odoo de staging (2.4).

Advertys guarda por proveedor una categoría de "Retención Ganancia"; en Odoo/ADHOC
equivale a un registro `l10n_ar.partner.tax` (proveedor -> impuesto de retención, con
fechas de vigencia). La posición fiscal de retención aplica el impuesto del
proveedor; si el proveedor no tiene ninguno, ADHOC cae en el impuesto por defecto
(régimen 94) sin avisar: por eso el módulo `aleste_retenciones` bloquea el pago.

Mapeo decidido con Javier (2026-12-10):

    LOCACION DE OBRAS Y SERVICIOS -> régimen 94 (2 %)
    ENAJENACION                   -> régimen 78 (2 %)
    NO RETENER, MONOTRIBUTO       -> impuesto al 0 % (ADHOC no genera línea de retención)
    ALQUILERES, INTERESES         -> PENDIENTE: el contador confirma el código (alquileres: ¿27?, que ADHOC no trae; intereses: ¿21?)
    FACTURAS M - GANANCIAS        -> PENDIENTE: no existe en ADHOC, falta tasa y régimen

Los mínimos no sujetos a retención (p. ej. 67.170 del 94, 224.000 del 78) vienen de la
versión de ADHOC fijada en versiones.lock: el contador tiene que confirmar que siguen vigentes.

Uso, parado en odoo/ con docker compose up (idempotente):
    python tools/cargar_retenciones_ganancias.py                     # impuesto al 0 % y posición fiscal
    python tools/cargar_retenciones_ganancias.py --demo-staging      # asigna régimen a los proveedores de prueba
    python tools/cargar_retenciones_ganancias.py --asignar a.csv [--desde 2026-12-01]
        (a.csv: columnas `cuit` y `categoria`, una de las categorías de arriba)
Solo acepta Odoo en localhost.
"""
import csv
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ODOO_DIR = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8069"

CERO = "CERO"
CATEGORIAS = {
    "LOCACION DE OBRAS Y SERVICIOS": "94",
    "ENAJENACION": "78",
    "NO RETENER": CERO,
    "MONOTRIBUTO": CERO,
}
PENDIENTES = {
    "ALQUILERES": "el contador confirma el código: una fuente indica el 27, que ADHOC no trae (trae 30, 31 y 32)",
    "INTERESES": "el contador confirma el código: una fuente indica el 21 para intereses fuera de entidades financieras (ADHOC trae 19 y 21)",
    "FACTURAS M - GANANCIAS": "no existe en ADHOC: falta la tasa y el régimen",
}
NOMBRE_CERO = "Retenciones de ganancias no retiene (0%)"
NOMBRE_POSICION = "Retención de Ganancias a proveedores"
NOMBRE_POSICION_VIEJO = "Retenciones Ganancias (staging)"
RESPONSABILIDADES = ("1", "6")  # IVA Responsable Inscripto y Responsable Monotributo (códigos AFIP)


def leer_key() -> str:
    for linea in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines():
        if linea.startswith("ODOO_API_KEY="):
            return linea.split("=", 1)[1].strip()
    sys.exit("Falta ODOO_API_KEY en odoo/.env")


KEY = leer_key()


def call(model, method, **params):
    params.setdefault("context", {"lang": "es_AR"})
    req = urllib.request.Request(
        f"{URL}/json/2/{model}/{method}",
        data=json.dumps(params).encode(),
        headers={"Authorization": f"bearer {KEY}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        sys.exit(f"Error {e.code} en {model}.{method}: {e.read().decode(errors='replace')[:600]}")


def impuesto_regimen(codigo: str) -> int:
    ids = call("account.tax", "search", domain=[
        ["l10n_ar_code", "=", codigo], ["l10n_ar_withholding_payment_type", "=", "supplier"],
        ["name", "ilike", "ganancias"],
    ], limit=1)
    if not ids:
        sys.exit(f"No encuentro el impuesto del régimen {codigo} de Ganancias (¿está instalado l10n_ar_tax?).")
    return ids[0]


def asegurar_impuesto_cero() -> int:
    hallado = call("account.tax", "search", domain=[["name", "=", NOMBRE_CERO]], limit=1)
    if hallado:
        print(f"= {NOMBRE_CERO} (ya existía)")
        return hallado[0]
    base = impuesto_regimen("94")
    nuevo = call("account.tax", "copy", ids=[base], default={
        "name": NOMBRE_CERO, "amount": 0.0, "l10n_ar_non_taxable_amount": 0.0, "l10n_ar_code": False,
    })
    nuevo_id = nuevo[0] if isinstance(nuevo, list) else nuevo
    print(f"+ {NOMBRE_CERO}")
    return nuevo_id


def asegurar_posicion() -> int:
    for nombre in (NOMBRE_POSICION, NOMBRE_POSICION_VIEJO):
        hallada = call("account.fiscal.position", "search", domain=[["name", "=", nombre]], limit=1)
        if hallada:
            if nombre != NOMBRE_POSICION:
                call("account.fiscal.position", "write", ids=hallada, vals={"name": NOMBRE_POSICION})
                print(f"~ posición fiscal renombrada a {NOMBRE_POSICION!r}")
            else:
                print(f"= posición fiscal {NOMBRE_POSICION!r} (ya existía)")
            return hallada[0]
    resp = call("l10n_ar.afip.responsibility.type", "search", domain=[["code", "in", list(RESPONSABILIDADES)]])
    pos = call("account.fiscal.position", "create", vals_list=[{
        "name": NOMBRE_POSICION, "auto_apply": True, "l10n_ar_afip_responsibility_type_ids": [[6, 0, resp]],
        "country_id": call("res.country", "search", domain=[["code", "=", "AR"]], limit=1)[0],
    }])[0]
    call("account.fiscal.position.l10n_ar_tax", "create", vals_list=[{
        "fiscal_position_id": pos, "tax_type": "withholding", "default_tax_id": impuesto_regimen("94"),
    }])
    print(f"+ posición fiscal {NOMBRE_POSICION!r} (retiene Ganancias, por defecto régimen 94)")
    return pos


def grupo_ganancias() -> int:
    return call("account.tax", "read", ids=[impuesto_regimen("94")], fields=["tax_group_id"])[0]["tax_group_id"][0]


def buscar_proveedor(cuit: str):
    digitos = re.sub(r"\D", "", cuit)
    ids = call("res.partner", "search", domain=[["vat", "=", digitos]], limit=2, context={"lang": "es_AR", "active_test": False})
    return ids[0] if len(ids) == 1 else None


def asignar(partner_id: int, categoria: str, desde: date, grupo: int, cero_id: int) -> str:
    categoria = categoria.strip().upper()
    if categoria in PENDIENTES:
        return f"! {categoria}: pendiente ({PENDIENTES[categoria]})"
    if categoria not in CATEGORIAS:
        return f"! categoría desconocida {categoria!r}"
    destino = CATEGORIAS[categoria]
    tax_id = cero_id if destino == CERO else impuesto_regimen(destino)
    vigentes = call("l10n_ar.partner.tax", "search_read", domain=[
        ["partner_id", "=", partner_id], ["tax_id.tax_group_id", "=", grupo],
        "|", ["to_date", "=", False], ["to_date", ">=", desde.isoformat()],
    ], fields=["tax_id", "from_date", "to_date"])
    if any(v["tax_id"][0] == tax_id and (not v["from_date"] or v["from_date"] <= desde.isoformat()) for v in vigentes):
        return "= ya tenía ese régimen"
    for v in vigentes:  # se cierra el anterior el día previo (queda el historial)
        call("l10n_ar.partner.tax", "write", ids=[v["id"]], vals={"to_date": (desde - timedelta(days=1)).isoformat()})
    call("l10n_ar.partner.tax", "create", vals_list=[{"partner_id": partner_id, "tax_id": tax_id, "from_date": desde.isoformat()}])
    return f"+ {categoria}" + ("" if destino == CERO else f" (régimen {destino})")


def main(argv) -> None:
    desde = date.today()
    if "--desde" in argv:
        desde = date.fromisoformat(argv[argv.index("--desde") + 1])
    cero_id = asegurar_impuesto_cero()
    asegurar_posicion()
    grupo = grupo_ganancias()
    if "--demo-staging" in argv:
        provs = call("res.partner", "search_read", domain=[["supplier_rank", ">", 0]],
                     fields=["name", "l10n_ar_afip_responsibility_type_id"], order="name")
        for p in provs:
            resp = (p["l10n_ar_afip_responsibility_type_id"] or [0, ""])[1]
            if "Monotributo" in resp:
                cat = "MONOTRIBUTO"
            elif p["name"].startswith("Biside"):
                cat = "ENAJENACION"
            else:
                cat = "LOCACION DE OBRAS Y SERVICIOS"
            print(f"{p['name'][:40]:40} {asignar(p['id'], cat, desde, grupo, cero_id)}")
    if "--asignar" in argv:
        archivo = Path(argv[argv.index("--asignar") + 1])
        with archivo.open(encoding="utf-8-sig", newline="") as f:
            for fila in csv.DictReader(f):
                pid = buscar_proveedor(fila["cuit"])
                print(f"{fila['cuit']:14}", f"! no encuentro (o hay más de uno) el proveedor" if not pid
                      else asignar(pid, fila["categoria"], desde, grupo, cero_id))


if __name__ == "__main__":
    main(sys.argv[1:])
