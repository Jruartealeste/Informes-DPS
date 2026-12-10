"""Carga datos de prueba en el Odoo de STAGING local, por la API JSON-2.

Fuente: informes/advertys.db (solo lectura). Decidido con Javier 2026-12-01:
datos reales de Advertys + CUIT FICTICIO para los proveedores (la base local
no tiene sus CUIT).

Qué carga (idempotente: busca antes de crear, se puede correr varias veces):
- Nombre de la compañía (el CUIT de Aleste se carga a mano).
- Clientes: los que facturamos en 2026, con su CUIT real (Factura A -> RI).
- Proveedores: los más usados en OC de producción, con CUIT FICTICIO con
  dígito verificador válido y prefijo 99 (ej. 30-99xxxxxx-x). Quedan
  marcados en "Referencia" y en notas. Responsabilidad SUPUESTA: sociedades
  RI, personas Monotributo.
- Productos de compra (servicio): rubros de producción de Advertys.
- Plan analítico "Órdenes de Trabajo": una cuenta por OT abierta (+ las OT de
  las OC de ejemplo), código = número de OT.
- OC de ejemplo: las últimas OC de producción de Advertys, en BORRADOR, con
  la línea imputada a la cuenta analítica de su OT.
- Posición fiscal "Retenciones Ganancias (staging)": retención de Ganancias
  régimen 94 (2%, mínimo no sujeto $ 67.170) en los pagos a proveedores
  RI y Monotributo.

Uso, parado en odoo/ (con docker compose up):
    python tools/cargar_datos_staging.py
Solo acepta Odoo en localhost.
"""
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from urllib.parse import urlparse

ODOO_DIR = Path(__file__).resolve().parent.parent
ADVERTYS_DB = ODOO_DIR.parent / "informes" / "advertys.db"
URL = os.environ.get("ODOO_URL", "http://127.0.0.1:8069")
N_PROVEEDORES = 15
N_OC_EJEMPLO = 5

if urlparse(URL).hostname not in ("127.0.0.1", "localhost"):
    sys.exit(f"ABORTO: {URL} no es local. Este script es solo para staging.")


def leer_env():
    env = {}
    for linea in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in linea and not linea.startswith("#"):
            k, v = linea.split("=", 1)
            env[k.strip()] = v.strip()
    return env


API_KEY = leer_env().get("ODOO_API_KEY") or sys.exit("Falta ODOO_API_KEY en odoo/.env")


def call(model, method, **params):
    req = urllib.request.Request(
        f"{URL}/json/2/{model}/{method}",
        data=json.dumps(params).encode(),
        headers={"Authorization": f"bearer {API_KEY}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        detalle = e.read().decode(errors="replace")
        sys.exit(f"Error {e.code} en {model}.{method}: {detalle[:800]}")


def buscar_uno(model, domain):
    ids = call(model, "search", domain=domain, limit=1)
    return ids[0] if ids else None


def obtener_o_crear(model, domain, vals, contador, etiqueta):
    existente = buscar_uno(model, domain)
    if existente:
        contador["existentes"] += 1
        return existente
    nuevo = call(model, "create", vals_list=[vals])[0]
    contador["creados"] += 1
    print(f"  + {etiqueta}")
    return nuevo


def limpiar(txt):
    # advertys.db trae algunos acentos rotos como U+FFFD
    return re.sub(r"\s+", " ", (txt or "").replace("�", "?")).strip()


def cuit_ficticio(semilla, persona):
    """CUIT con dígito verificador válido, prefijo 99 para reconocerlo."""
    base = ("20" if persona else "30") + "99" + f"{zlib.crc32(semilla.encode()) % 1000000:06d}"
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    resto = 11 - sum(int(d) * p for d, p in zip(base, pesos)) % 11
    dv = {11: 0, 10: 9}.get(resto, resto)
    return base + str(dv)


def monto(x):
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


SOCIEDAD = re.compile(r"\b(S\.?A\.?|S\.?R\.?L\.?|SAS|SAIC|S\.?A\.?I\.?C|LTD|LIMITED|INC|SOCIEDAD|COOP)\b", re.I)


def main():
    db = sqlite3.connect(f"file:{ADVERTYS_DB}?mode=ro", uri=True)
    q = lambda sql, *a: db.execute(sql, a).fetchall()

    def ref_id(model, xmlid_dominio):
        return call(model, "search", domain=xmlid_dominio, limit=1)[0]

    resp = {r["code"]: r["id"] for r in call(
        "l10n_ar.afip.responsibility.type", "search_read", domain=[], fields=["code"])}
    tipo_cuit = ref_id("l10n_latam.identification.type", [["name", "=", "CUIT"], ["country_id.code", "=", "AR"]])
    pais_ar = ref_id("res.country", [["code", "=", "AR"]])

    print("Compañía")
    call("res.company", "write", ids=[1], vals={"name": "ALESTE ADS S.A."})

    print("Clientes (CUIT real)")
    c_cli = {"creados": 0, "existentes": 0}
    clientes = {}
    for cliente, cuit in q("""select cliente, cuit from facturas
                              where cuit is not null and fecha >= '2026'
                              group by cuit order by count(*) desc"""):
        nombre = limpiar(cliente)
        clientes[nombre] = obtener_o_crear(
            "res.partner", [["vat", "=", cuit]],
            {"name": nombre, "is_company": True, "vat": cuit, "country_id": pais_ar,
             "l10n_latam_identification_type_id": tipo_cuit,
             "l10n_ar_afip_responsibility_type_id": resp["1"], "customer_rank": 1,
             "ref": f"ADV-CLI {cuit}"},
            c_cli, nombre)

    print(f"Proveedores (top {N_PROVEEDORES} de OC de producción, CUIT FICTICIO)")
    c_prov = {"creados": 0, "existentes": 0}
    proveedores = {}
    filas = q(f"""select proveedor from ordenes_compra_produccion
                  where proveedor is not null group by proveedor
                  order by count(*) desc limit {N_PROVEEDORES}""")
    filas += q(f"""select proveedor from ordenes_compra_produccion
                   order by fecha desc, numero_oc desc limit {N_OC_EJEMPLO}""")
    for (prov,) in filas:
        nombre = limpiar(prov)
        if nombre in proveedores:
            continue
        persona = not SOCIEDAD.search(nombre)
        cuit = cuit_ficticio(nombre, persona)
        proveedores[nombre] = obtener_o_crear(
            "res.partner", [["ref", "=", f"ADV-PROV {nombre}"]],
            {"name": nombre, "is_company": not persona, "vat": cuit, "country_id": pais_ar,
             "l10n_latam_identification_type_id": tipo_cuit,
             "l10n_ar_afip_responsibility_type_id": resp["6" if persona else "1"],
             "supplier_rank": 1, "ref": f"ADV-PROV {nombre}",
             "comment": "<p>STAGING: CUIT FICTICIO y responsabilidad supuesta. "
                        "Reemplazar con la constancia real.</p>"},
            c_prov, f"{nombre} (CUIT ficticio {cuit})")

    print("Productos de compra (rubros de producción)")
    c_prod = {"creados": 0, "existentes": 0}
    productos = {}
    for (rubro,) in q("""select rubro from ordenes_compra_produccion
                         where rubro is not null and rubro not like '-%'
                         group by rubro order by count(*) desc"""):
        nombre = limpiar(rubro)
        productos[nombre] = obtener_o_crear(
            "product.product", [["default_code", "=", f"RUB {nombre[:40]}"]],
            {"name": nombre.capitalize(), "type": "service", "purchase_ok": True,
             "sale_ok": True, "default_code": f"RUB {nombre[:40]}"},
            c_prod, nombre)

    # Producto genérico con el que la app OT arma las líneas de los
    # presupuestos (ot-odoo: ODOO_PRODUCTO_REF). Lleva el IVA de venta.
    obtener_o_crear(
        "product.product", [["default_code", "=", "SRV-AGENCIA"]],
        {"name": "Servicios de agencia", "type": "service", "sale_ok": True,
         "purchase_ok": False, "default_code": "SRV-AGENCIA"},
        c_prod, "Servicios de agencia (SRV-AGENCIA)")

    # Productos genéricos para los otros tipos de ítem del presupuesto (el
    # tarifario propio son productos de la categoría "Tarifario",
    # tools/cargar_tarifario.py).
    obtener_o_crear(
        "product.product", [["default_code", "=", "SRV-FEE"]],
        {"name": "Fee de agencia", "type": "service", "sale_ok": True,
         "purchase_ok": False, "default_code": "SRV-FEE"},
        c_prod, "Fee de agencia (SRV-FEE)")
    obtener_o_crear(
        "product.product", [["default_code", "=", "SRV-TERCEROS"]],
        {"name": "Servicios de terceros", "type": "service", "sale_ok": True,
         "purchase_ok": False, "default_code": "SRV-TERCEROS"},
        c_prod, "Servicios de terceros (SRV-TERCEROS)")

    print("Plan analítico de OT")
    # Ajustes > Contabilidad > Contabilidad analítica (necesario para el plan)
    ajustes = call("res.config.settings", "create", vals_list=[{"group_analytic_accounting": True}])
    call("res.config.settings", "execute", ids=ajustes)
    c_an = {"creados": 0, "existentes": 0}
    plan = obtener_o_crear("account.analytic.plan", [["name", "=", "Órdenes de Trabajo"]],
                           {"name": "Órdenes de Trabajo"}, c_an, "plan Órdenes de Trabajo")
    ocs = q(f"""select o.numero_oc, o.detalle, o.rubro, o.proveedor, o.fecha,
                       o.importe_sin_iva, e.numero_ot
                from ordenes_compra_produccion o
                left join estimados_costos e on e.numero_estimado = o.numero_estimado
                order by o.fecha desc, o.numero_oc desc limit {N_OC_EJEMPLO}""")
    ots_oc = {str(oc[6]) for oc in ocs if oc[6]}
    cuentas = {}
    for numero, anunciante, resumen, estado in q(
            "select numero_ot, anunciante, resumen, estado from ordenes_trabajo"):
        if estado != "Abierta" and str(numero) not in ots_oc:
            continue
        vals = {"name": f"OT {numero} - {limpiar(resumen)}"[:120], "code": str(numero),
                "plan_id": plan}
        cliente = clientes.get(limpiar(anunciante))
        if cliente:
            vals["partner_id"] = cliente
        cuentas[str(numero)] = obtener_o_crear(
            "account.analytic.account", [["plan_id", "=", plan], ["code", "=", str(numero)]],
            vals, c_an, vals["name"])

    print(f"OC de ejemplo (últimas {N_OC_EJEMPLO}, en borrador)")
    c_oc = {"creados": 0, "existentes": 0}
    for numero_oc, detalle, rubro, prov, fecha, importe, numero_ot in ocs:
        linea = {"product_id": productos.get(limpiar(rubro)) or next(iter(productos.values())),
                 "name": limpiar(detalle) or limpiar(rubro), "product_qty": 1,
                 "price_unit": importe}
        if numero_ot and str(numero_ot) in cuentas:
            linea["analytic_distribution"] = {str(cuentas[str(numero_ot)]): 100}
        obtener_o_crear(
            "purchase.order", [["partner_ref", "=", f"OC Advertys {numero_oc}"]],
            {"partner_id": proveedores[limpiar(prov)], "partner_ref": f"OC Advertys {numero_oc}",
             "date_order": f"{fecha} 12:00:00", "order_line": [[0, 0, linea]]},
            c_oc, f"OC {numero_oc} {limpiar(prov)} $ {monto(importe)} (OT {numero_ot})")

    print("Posición fiscal de retenciones (Ganancias régimen 94)")
    # ADHOC calcula las retenciones del pago desde una posición fiscal con
    # l10n_ar_tax_ids de tipo withholding. Sin responsabilidades AFIP cargadas
    # la posición no se autoaplica (l10n_ar matchea por responsabilidad).
    c_fp = {"creados": 0, "existentes": 0}
    ret_94 = buscar_uno("account.tax", [["l10n_ar_code", "=", "94"],
                                        ["l10n_ar_withholding_payment_type", "=", "supplier"]])
    obtener_o_crear(
        # tools/cargar_retenciones_ganancias.py la renombra a "Retención de Ganancias a proveedores"
        "account.fiscal.position", [["name", "in", ["Retenciones Ganancias (staging)", "Retención de Ganancias a proveedores"]]],
        {"name": "Retenciones Ganancias (staging)", "auto_apply": True, "country_id": pais_ar,
         "l10n_ar_afip_responsibility_type_ids": [[6, 0, [resp["1"], resp["6"]]]],
         "l10n_ar_tax_ids": [[0, 0, {"tax_type": "withholding", "default_tax_id": ret_94}]]},
        c_fp, "Retenciones Ganancias (staging)")

    print("\nResumen (creados / ya existían):")
    for nombre, c in [("clientes", c_cli), ("proveedores", c_prov), ("productos", c_prod),
                      ("analítico", c_an), ("OC", c_oc), ("pos. fiscal", c_fp)]:
        print(f"  {nombre:12} {c['creados']:3} / {c['existentes']}")


if __name__ == "__main__":
    main()
