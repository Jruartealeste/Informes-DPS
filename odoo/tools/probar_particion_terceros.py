"""Prueba de punta a punta (contra el Odoo de staging) de la partición costo/markup
de las ventas de terceros. Crea un presupuesto con una línea propia, una fee y dos de
terceros (una con descuento y otra con cantidad 2), lo confirma, factura, y comprueba:

  - los importes e impuestos de la factura no cambian y el asiento cuadra,
  - la cuenta de venta de terceros queda al costo y la de diferencia con el markup,
  - la factura muestra una sola línea por ítem (la partición es solo contable),
  - volver a borrador y reconfirmar no duplica; cancelar la borra,
  - la nota de crédito espeja la partición,
  - la analítica de la OT suma lo mismo que la factura sin partir,
  - la factura del proveedor del ítem de terceros cae en la cuenta de costo.

También prueba facturación parcial y "Revertir y crear nueva".

Deja facturas de prueba en la base (las confirmadas y sus notas de crédito quedan
posteadas; el resto se cancela). Postea facturas NUMERADAS (FA-A / NC-A) del diario de
ventas: correrlo solo mientras ese diario no sea electrónico (con la 1.4 cada corrida
pediría un CAE a ARCA). Solo localhost. Uso, parado en odoo/:
    ../ot/.venv/Scripts/python.exe tools/probar_particion_terceros.py
(necesita httpx, que está en el venv de ot/; importa app/odoo_client de ot-odoo)."""
import os
import sys
import time
from pathlib import Path

ODOO_DIR = Path(__file__).resolve().parent.parent
env = dict(l.strip().split("=", 1) for l in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines() if "=" in l)
os.environ.update(
    DATABASE_URL="sqlite:///:memory:", SESSION_SECRET="x", AUTH_GOOGLE_CLIENT_ID="x",
    AUTH_GOOGLE_CLIENT_SECRET="x", ODOO_API_KEY=env["ODOO_API_KEY"],
)
sys.path.insert(0, str(ODOO_DIR.parent / "ot-odoo"))
from app import odoo_client as oc  # noqa: E402

L = oc._llamar
ok = True


def chequear(cond, texto):
    global ok
    ok = ok and bool(cond)
    print(("OK   " if cond else "FALLA"), texto)


def saldos(move_id):
    ls = L("account.move.line", "search_read", domain=[["move_id", "=", move_id]], fields=["display_type", "balance"])
    return ls


_codigos: dict[int, str] = {}


def codigo(cuenta_id):
    if cuenta_id not in _codigos:
        _codigos[cuenta_id] = L("account.account", "read", ids=[cuenta_id], fields=["code"])[0]["code"]
    return _codigos[cuenta_id]


def por_cuenta(move_id):
    ids = L("account.move.line", "search", domain=[["move_id", "=", move_id]])
    filas = L("account.move.line", "read", ids=ids, fields=["account_id", "balance", "display_type"])
    out = {}
    for f in filas:
        c = codigo(f["account_id"][0])
        out[c] = round(out.get(c, 0) + f["balance"], 2)
    return out


prov = oc.listar_proveedores()[0]
cli = oc.listar_clientes()[0]
tag = str(int(time.time()))
ot = {"id": 9100 + int(tag) % 1000, "numero": "T" + tag[-4:], "titulo": "Prueba particion"}
b = {"links_trabajos": None, "ot_interna": ot}
items = [
    {**b, "descripcion": "propia", "cantidad": 1, "precio_unitario": 1000, "tipo": "PROPIA"},
    {**b, "descripcion": "fee", "cantidad": 1, "precio_unitario": 500, "tipo": "FEE"},
    {**b, "descripcion": "terc A", "cantidad": 2, "precio_unitario": 1000, "tipo": "TERCEROS",
     "proveedor_id": prov["id"], "costo_unitario": 600},
    {**b, "descripcion": "terc B", "cantidad": 1, "precio_unitario": 1000, "tipo": "TERCEROS",
     "proveedor_id": prov["id"], "costo_unitario": 300},
]
r = oc.crear_presupuesto("PRUEBA-PARTICION-" + tag, cli["id"], items)
lineas = L("sale.order.line", "search_read", domain=[["order_id", "=", r.id]], fields=["name"])
L("sale.order.line", "write", ids=[next(l["id"] for l in lineas if l["name"].endswith("terc B"))], vals={"discount": 10})
L("sale.order", "action_confirm", ids=[r.id])
ctx = {"active_model": "sale.order", "active_ids": [r.id], "active_id": r.id}
w = L("sale.advance.payment.inv", "create", vals_list=[{"advance_payment_method": "delivered"}], context=ctx)[0]
inv = L("sale.advance.payment.inv", "create_invoices", ids=[w], context=ctx)["res_id"]
L("account.move", "action_post", ids=[inv])

m = L("account.move", "read", ids=[inv], fields=["amount_untaxed", "amount_tax", "amount_total", "invoice_line_ids"])[0]
chequear((m["amount_untaxed"], m["amount_tax"], m["amount_total"]) == (4400.0, 924.0, 5324.0), "importes e IVA de la factura sin cambios")
chequear(len(m["invoice_line_ids"]) == 4, "la factura muestra una línea por ítem (4)")
chequear(abs(sum(l["balance"] for l in saldos(inv))) < 0.005, "el asiento cuadra")
cuentas = por_cuenta(inv)
chequear(cuentas.get("4.1.1.01.050") == -1500.0, "venta de terceros queda al costo (1.200 + 300)")
chequear(cuentas.get("4.1.1.01.060") == -1400.0, "diferencia = markup (800 + 600)")
chequear(cuentas.get("4.1.1.01.040") == -1000.0 and cuentas.get("4.1.1.01.030") == -500.0, "propios y fee sin partir")

mls = L("account.move.line", "search", domain=[["move_id", "=", inv]])
al = L("account.analytic.line", "search", domain=[["move_line_id", "in", mls]])
neto = round(sum(x["amount"] for x in L("account.analytic.line", "read", ids=al, fields=["amount"])), 2)
chequear(neto == 4400.0, "analítica de la OT = 4.400 (igual que sin partir)")

n_cogs = lambda: L("account.move.line", "search_count", domain=[["move_id", "=", inv], ["display_type", "=", "cogs"]])  # noqa: E731
L("account.move", "button_draft", ids=[inv])
chequear(n_cogs() == 0, "volver a borrador borra la partición")
L("account.move", "action_post", ids=[inv])
chequear(n_cogs() == 4, "reconfirmar no duplica")

j = L("account.move", "read", ids=[inv], fields=["journal_id"])[0]["journal_id"][0]
ctx2 = {"active_model": "account.move", "active_ids": [inv], "active_id": inv}
rw = L("account.move.reversal", "create", vals_list=[{"reason": "prueba", "journal_id": j}], context=ctx2)
nc = L("account.move.reversal", "refund_moves", ids=rw, context=ctx2)["res_id"]
L("account.move", "action_post", ids=[nc])
c2 = por_cuenta(nc)
chequear(c2.get("4.1.1.01.050") == 1500.0 and c2.get("4.1.1.01.060") == 1400.0, "la nota de crédito espeja la partición")

po = L("purchase.order", "search", domain=[["origin", "ilike", r.name]])
L("purchase.order", "button_confirm", ids=po)
bill = L("purchase.order", "action_create_invoice", ids=po)["res_id"]
filas = L("account.move.line", "read", ids=L("account.move.line", "search", domain=[["move_id", "=", bill], ["display_type", "=", "product"]]), fields=["account_id", "debit"])
chequear(filas and all(codigo(f["account_id"][0]) == "5.1.1.01.040" for f in filas), "la factura del proveedor cae en el costo de terceros")
L("account.move", "button_cancel", ids=[bill])


# --- Facturación parcial y "Revertir y crear nueva" ------------------------------------------
ot2 = {**ot, "id": ot["id"] + 1000}
r2 = oc.crear_presupuesto(
    "PRUEBA-PARTICION-P-" + tag, cli["id"],
    [{"descripcion": "terc P", "cantidad": 2, "precio_unitario": 1000, "tipo": "TERCEROS", "proveedor_id": prov["id"],
      "costo_unitario": 600, "links_trabajos": None, "ot_interna": ot2}],
)
L("sale.order", "action_confirm", ids=[r2.id])
ctx3 = {"active_model": "sale.order", "active_ids": [r2.id], "active_id": r2.id}


def facturar():
    wz = L("sale.advance.payment.inv", "create", vals_list=[{"advance_payment_method": "delivered"}], context=ctx3)[0]
    return L("sale.advance.payment.inv", "create_invoices", ids=[wz], context=ctx3)["res_id"]


inv1 = facturar()
linea = L("account.move", "read", ids=[inv1], fields=["invoice_line_ids"])[0]["invoice_line_ids"][0]
L("account.move.line", "write", ids=[linea], vals={"quantity": 1})  # se factura 1 de las 2 unidades
L("account.move", "action_post", ids=[inv1])
p1 = por_cuenta(inv1)
chequear(p1.get("4.1.1.01.050") == -600.0 and p1.get("4.1.1.01.060") == -400.0, "factura parcial (1 de 2): terceros 600 y diferencia 400")
inv2 = facturar()
L("account.move", "action_post", ids=[inv2])
p2 = por_cuenta(inv2)
chequear(p2.get("4.1.1.01.050") == -600.0 and p2.get("4.1.1.01.060") == -400.0, "factura de la unidad restante: terceros 600 y diferencia 400")

j1 = L("account.move", "read", ids=[inv1], fields=["journal_id"])[0]["journal_id"][0]
ctx4 = {"active_model": "account.move", "active_ids": [inv1], "active_id": inv1}
rw2 = L("account.move.reversal", "create", vals_list=[{"reason": "prueba", "journal_id": j1}], context=ctx4)
res = L("account.move.reversal", "modify_moves", ids=rw2, context=ctx4)
rev = L("account.move", "search", domain=[["reversed_entry_id", "=", inv1]])
cuenta_cogs = lambda mid: L("account.move.line", "search_count", domain=[["move_id", "=", mid], ["display_type", "=", "cogs"]])  # noqa: E731
n0 = cuenta_cogs(rev[0]) if rev else None
L("account.move", "button_draft", ids=rev)
L("account.move", "action_post", ids=rev)
chequear(n0 == 2 and cuenta_cogs(rev[0]) == 2, "Revertir y crear nueva: la reversión se reconfirma sin partir dos veces")
nueva = res.get("res_id") if isinstance(res, dict) else None
if nueva:
    L("account.move", "button_cancel", ids=[nueva])

print("\nRESULTADO:", "TODO OK" if ok else "HAY FALLAS", f"(presupuesto {r.name}, factura {inv}, nota de crédito {nc})")
sys.exit(0 if ok else 1)
