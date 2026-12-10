"""Cuentas contables de agencia en Odoo de staging y su asignación a los productos.

Decidido con Javier (2026-12-10): el plan de ADHOC (genérico, de fábrica) se
mantiene para balance, impuestos y retenciones; se SUMAN las cuentas de ingreso
y costo que Advertys usa para producción, con código estilo Odoo. Medios
(411070/075/076, 510020) quedan para la Fase 5.

    Advertys                                     Odoo
    411010 FEE                                -> 4.1.1.01.030 Fee de agencia
    411030 VTA SERVICIOS PROPIOS              -> 4.1.1.01.040 Venta de servicios propios
    411040 VTA SERVICIOS DE TERCEROS (OC)     -> 4.1.1.01.050 Venta de servicios de terceros (OC)
    411035 VTA X DIFERENCIA DE SERV 3EROS     -> 4.1.1.01.060 Venta por diferencia de servicios de terceros
    510010 COSTO PRODUCCION DE TERCEROS (OC)  -> 5.1.1.01.040 Costo de producción de terceros (OC)

Asignación: categoría Tarifario y SRV-AGENCIA -> propios; SRV-FEE -> fee;
SRV-TERCEROS -> venta de terceros (ingreso) y costo de terceros (gasto). La
cuenta de diferencia queda en la compañía (la usa aleste_presupuesto para partir
costo y markup al confirmar la factura).

Idempotente (busca por código). Uso, parado en odoo/ con docker compose up:
    python tools/cargar_cuentas_agencia.py
Solo acepta Odoo en localhost.
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ODOO_DIR = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8069"

# (clave, código, nombre, tipo)
CUENTAS = [
    ("fee", "4.1.1.01.030", "Fee de agencia", "income"),
    ("propios", "4.1.1.01.040", "Venta de servicios propios", "income"),
    ("terceros", "4.1.1.01.050", "Venta de servicios de terceros (OC)", "income"),
    ("diferencia", "4.1.1.01.060", "Venta por diferencia de servicios de terceros", "income"),
    ("costo_terceros", "5.1.1.01.040", "Costo de producción de terceros (OC)", "expense_direct_cost"),
]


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


def main() -> None:
    compania = call("res.company", "search", domain=[], limit=1)[0]
    ids = {}
    for clave, codigo, nombre, tipo in CUENTAS:
        hallada = call("account.account", "search", domain=[["code", "=", codigo]], limit=1)
        if hallada:
            ids[clave] = hallada[0]
            call("account.account", "write", ids=hallada, vals={"name": nombre, "account_type": tipo})
            print(f"= {codigo} {nombre} (ya existía)")
        else:
            ids[clave] = call(
                "account.account", "create",
                vals_list=[{"code": codigo, "name": nombre, "account_type": tipo, "company_ids": [[6, 0, [compania]]]}],
            )[0]
            print(f"+ {codigo} {nombre}")

    # Categoría Tarifario -> ingreso propios
    categ = call("product.category", "search", domain=[["name", "=", "Tarifario"]], limit=1)
    if categ:
        call("product.category", "write", ids=categ, vals={"property_account_income_categ_id": ids["propios"]})
        print("Categoría Tarifario -> venta de servicios propios")

    asignacion = {
        "SRV-AGENCIA": {"property_account_income_id": ids["propios"]},
        "SRV-FEE": {"property_account_income_id": ids["fee"]},
        "SRV-TERCEROS": {
            "property_account_income_id": ids["terceros"],
            "property_account_expense_id": ids["costo_terceros"],
        },
    }
    for ref, vals in asignacion.items():
        prod = call("product.product", "search", domain=[["default_code", "=", ref]], limit=1)
        if not prod:
            print(f"! No existe {ref} (correr cargar_datos_staging.py)")
            continue
        tmpl = call("product.product", "read", ids=prod, fields=["product_tmpl_id"])[0]["product_tmpl_id"][0]
        call("product.template", "write", ids=[tmpl], vals=vals)
        print(f"{ref} -> {', '.join(vals)}")

    call("res.company", "write", ids=[compania], vals={"aleste_cuenta_dif_terceros_id": ids["diferencia"]})
    print("Compañía: cuenta de diferencia de terceros =", CUENTAS[3][1])


if __name__ == "__main__":
    main()
