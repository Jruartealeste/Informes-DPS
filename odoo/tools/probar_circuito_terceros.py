"""Prueba de punta a punta (Odoo de staging) del circuito de compras de un presupuesto de
terceros (plan 3.2): app -> presupuesto -> solicitud de compra -> factura de compra ->
orden de pago con retención de Ganancias.

  1. La app (usuario técnico, 3.1) arma el presupuesto con un ítem de terceros y su OT.
  2. Una persona (admin) lo confirma: nace sola la solicitud de compra al proveedor, en
     borrador, con el costo del ítem y la cuenta analítica de la OT.
  3. Compras confirma la solicitud y crea la factura de compra: cae en la cuenta de costo
     de terceros, con la analítica, y se postea con su número.
  4. Se paga con orden de pago: retención de Ganancias del régimen 94 del proveedor
     (2 % sobre base - mínimo no sujeto), factura pagada.
  5. Se factura la venta y la analítica de la OT da la ganancia (venta - costo).

Se corre dos veces: proveedor RI (IVA 21 %, retención 94) y monotributista (Factura C, sin
retención). El proveedor es NUEVO en cada corrida (CUIT ficticio válido, se archiva al final). Deja
postedas una factura de venta y una de compra con su pago en staging, y la OT de prueba
OT-INT-9xxx: correrlo solo mientras el diario de ventas no sea electrónico (con la 1.4
pediría un CAE). Los valores esperados dependen de la tasa y el mínimo del ADHOC fijado
(ver probar_retenciones_ganancias.py). Solo localhost. Uso, parado en odoo/:
    ../ot/.venv/Scripts/python.exe tools/probar_circuito_terceros.py
(importa app/odoo_client de ot-odoo; necesita httpx, que está en el venv de ot/)."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ODOO_DIR = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8069"
env = dict(l.strip().split("=", 1) for l in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines() if "=" in l)
ADMIN = env["ODOO_API_KEY"]
# La app trabaja con el usuario técnico (3.1): el presupuesto se arma con esa key.
os.environ.update(
    DATABASE_URL="sqlite:///:memory:", SESSION_SECRET="x", AUTH_GOOGLE_CLIENT_ID="x",
    AUTH_GOOGLE_CLIENT_SECRET="x", ODOO_API_KEY=env["ODOO_INTEGRACION_API_KEY"],
)
sys.path.insert(0, str(ODOO_DIR.parent / "ot-odoo"))
from app import odoo_client as oc  # noqa: E402

MIN94, TASA = 67170.0, 0.02
COSTO_U, PRECIO_U, CANT = 500_000.0, 800_000.0, 2
HOY = "2026-12-10"
ok = True


class OdooError(Exception):
    pass


def L(model, method, key=ADMIN, **params):
    """Llamada con la key del admin (las personas); el usuario técnico va por `oc`."""
    params.setdefault("context", {"lang": "es_AR"})
    req = urllib.request.Request(
        f"{URL}/json/2/{model}/{method}", data=json.dumps(params).encode(),
        headers={"Authorization": f"bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        raise OdooError(json.loads(e.read().decode()).get("message", "")[:500]) from None


def chequear(cond, texto):
    global ok
    ok = ok and bool(cond)
    print(("OK   " if cond else "FALLA"), texto)


def casi(a, b):
    return abs(a - b) < 0.015


def cuit_valido(prefijo: str, serie: int) -> str:
    base = f"{prefijo}{serie:06d}"
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    resto = sum(int(d) * p for d, p in zip(base, pesos)) % 11
    if resto == 1:  # esos CUIT no existen: se salta al siguiente
        return cuit_valido(prefijo, serie + 1)
    return base + str(0 if resto == 0 else 11 - resto)


tag = int(time.time()) % 10_000_000


def proveedor_nuevo(mono: bool = False) -> int:
    """RI con régimen 94, o monotributista con "no retiene" (0 %)."""
    resp = L("l10n_ar.afip.responsibility.type", "search", domain=[["code", "=", "6" if mono else "1"]], limit=1)[0]
    cuit_tipo = L("l10n_latam.identification.type", "search", domain=[["name", "=", "CUIT"]], limit=1)[0]
    pid = L("res.partner", "create", vals_list=[{
        "name": f"Prueba circuito 3.2 {'mono' if mono else 'RI'} {tag}", "supplier_rank": 1, "company_type": "company",
        "l10n_latam_identification_type_id": cuit_tipo, "vat": cuit_valido("3099", (tag % 100_000) * 10 + (8 if mono else 7)),
        "l10n_ar_afip_responsibility_type_id": resp,
        "country_id": L("res.country", "search", domain=[["code", "=", "AR"]], limit=1)[0],
    }])[0]
    dom = [["name", "=", "Retenciones de ganancias no retiene (0%)"]] if mono else [
        ["l10n_ar_code", "=", "94"], ["l10n_ar_withholding_payment_type", "=", "supplier"], ["name", "ilike", "ganancias"]]
    imp = L("account.tax", "search", domain=dom, limit=1)[0]
    L("l10n_ar.partner.tax", "create", vals_list=[{"partner_id": pid, "tax_id": imp}])
    return pid


def pagar(partner, bill, fecha):
    lineas = L("account.move.line", "search", domain=[
        ["move_id", "=", bill], ["account_id.account_type", "=", "liability_payable"], ["reconciled", "=", False]])
    diario = L("account.journal", "search", domain=[["type", "=", "bank"]], limit=1)[0]
    metodo = L("account.payment.method.line", "search", domain=[["journal_id", "=", diario], ["payment_type", "=", "outbound"]], limit=1)[0]
    pid = L("account.payment", "create", vals_list=[{
        "partner_id": partner, "partner_type": "supplier", "payment_type": "outbound", "journal_id": diario,
        "payment_method_line_id": metodo, "date": fecha, "to_pay_move_line_ids": [[6, 0, lineas]],
    }])[0]
    L("account.payment", "write", ids=[pid], vals={"partner_id": partner})  # dispara el cálculo de retenciones
    d = L("account.payment", "read", ids=[pid], fields=["to_pay_amount", "withholdings_amount", "l10n_ar_withholding_line_ids"])[0]
    L("account.payment", "write", ids=[pid], vals={"amount": round(d["to_pay_amount"] - d["withholdings_amount"], 2)})
    L("account.payment", "action_post", ids=[pid])
    lineas_ret = L("l10n_ar.payment.withholding", "read", ids=d["l10n_ar_withholding_line_ids"], fields=["tax_id", "amount"])
    return pid, d, lineas_ret


def main(prov, mono=False):
    etiqueta = "[monotributo] " if mono else ""
    cli = oc.listar_clientes()[0]
    ot = {"id": 90_000_000 + tag + (1 if mono else 0), "numero": "9-32", "titulo": f"prueba circuito {tag}"}
    neto_compra = COSTO_U * CANT
    neto_venta = PRECIO_U * CANT

    # 1. La app arma el presupuesto (usuario técnico).
    r = oc.crear_presupuesto(f"PRUEBA-CIRCUITO-{'M' if mono else 'R'}-{tag}", cli["id"], [
        {"descripcion": "producción de terceros", "cantidad": CANT, "precio_unitario": PRECIO_U, "tipo": "TERCEROS",
         "proveedor_id": prov, "costo_unitario": COSTO_U, "links_trabajos": None, "ot_interna": ot}])
    chequear(r.creado, f"1. la app crea el presupuesto {r.name} (usuario técnico)")
    cuenta = oc.cuenta_analitica_ot(ot)
    chequear(L("account.analytic.line", "search_count", domain=[["account_id", "=", cuenta]]) == 0, "   la OT de prueba arranca sin movimientos")
    try:
        oc._llamar("sale.order", "action_confirm", ids=[r.id])
        chequear(False, "   el usuario técnico NO debería poder confirmar")
    except oc.OdooError:
        chequear(True, "   el usuario técnico no puede confirmar (lo hace una persona)")
    chequear(L("purchase.order", "search_count", domain=[["origin", "ilike", r.name]]) == 0, "   en borrador no hay solicitud de compra")

    # 2. Una persona confirma: nace la solicitud de compra.
    L("sale.order", "action_confirm", ids=[r.id])
    po = L("purchase.order", "search", domain=[["origin", "ilike", r.name]])
    chequear(len(po) == 1, "2. al confirmar nace UNA solicitud de compra")
    p = L("purchase.order", "read", ids=po, fields=["partner_id", "state", "amount_untaxed", "order_line"])[0]
    chequear(p["partner_id"][0] == prov and p["state"] == "draft", "   al proveedor del ítem y en borrador")
    lp = L("purchase.order.line", "read", ids=p["order_line"], fields=["price_unit", "product_qty", "analytic_distribution"])[0]
    chequear(casi(lp["price_unit"], COSTO_U) and lp["product_qty"] == CANT and casi(p["amount_untaxed"], neto_compra),
             f"   con el costo del ítem ({COSTO_U:,.0f} x {CANT} = {neto_compra:,.0f}), no el precio de venta")
    chequear(lp["analytic_distribution"] == {str(cuenta): 100}, "   y la cuenta analítica de la OT")

    # 3. Compras confirma y factura.
    L("purchase.order", "button_confirm", ids=po)
    bill = L("purchase.order", "action_create_invoice", ids=po)["res_id"]
    b = L("account.move", "read", ids=[bill], fields=["partner_id", "state", "l10n_latam_document_type_id"])[0]
    chequear(b["partner_id"][0] == prov and b["state"] == "draft" and b["l10n_latam_document_type_id"],
             f"3. {etiqueta}la factura de compra nace en borrador al proveedor, con tipo de comprobante elegido solo")
    tipo = b["l10n_latam_document_type_id"][1]
    impuestos = L("account.move.line", "search_read", domain=[["move_id", "=", bill], ["display_type", "=", "product"]],
                  fields=["tax_ids"])[0]["tax_ids"]
    nombres = [t["name"] for t in L("account.tax", "read", ids=impuestos, fields=["name"])] if impuestos else []
    if mono:
        chequear(tipo.endswith("FACTURAS C"), f"   comprobante de monotributista: {tipo!r}")
        chequear(not any("21" in n for n in nombres), f"   sin IVA 21 % (impuestos de la línea: {nombres})")
    else:
        chequear(any("21" in n for n in nombres), f"   comprobante {tipo!r} con IVA 21 %")
    L("account.move", "write", ids=[bill], vals={"invoice_date": HOY, "date": HOY,
                                                  "l10n_latam_document_number": f"00009-{tag:08d}"})
    L("account.move", "action_post", ids=[bill])
    m = L("account.move", "read", ids=[bill], fields=["state", "amount_untaxed", "amount_total", "payment_state"])[0]
    total = m["amount_total"]
    chequear(m["state"] == "posted" and casi(m["amount_untaxed"], neto_compra) and casi(total, neto_compra if mono else neto_compra * 1.21),
             f"   posteada: neto {m['amount_untaxed']:,.2f}, total con IVA {total:,.2f}")
    ls = L("account.move.line", "search_read", domain=[["move_id", "=", bill], ["display_type", "=", "product"]],
           fields=["account_id", "analytic_distribution"])
    cod = L("account.account", "read", ids=[ls[0]["account_id"][0]], fields=["code"])[0]["code"]
    chequear(cod == "5.1.1.01.040", f"   cae en el costo de terceros ({cod})")
    chequear(ls[0]["analytic_distribution"] == {str(cuenta): 100}, "   con la analítica de la OT")

    # 4. Orden de pago con retención.
    pid, d, ret = pagar(prov, bill, HOY)
    esperado = 0.0 if mono else round(TASA * (neto_compra - MIN94), 2)
    if mono:
        chequear(casi(d["withholdings_amount"], 0) and not ret, "4. monotributista, no retiene: sin línea de retención")
    else:
        chequear(casi(d["withholdings_amount"], esperado) and ret and "94" in ret[0]["tax_id"][1],
                 f"4. retención de Ganancias régimen 94: {d['withholdings_amount']:,.2f} = 2 % de ({neto_compra:,.0f} - 67.170)")
    pg = L("account.payment", "read", ids=[pid], fields=["state", "amount"])[0]
    chequear(pg["state"] in ("paid", "in_process", "posted") and casi(pg["amount"], total - esperado),
             f"   orden de pago posteada por {pg['amount']:,.2f} (total - retención)")
    ps = L("account.move", "read", ids=[bill], fields=["payment_state"])[0]["payment_state"]
    chequear(ps in ("paid", "in_payment"), f"   la factura de compra queda pagada ({ps})")

    # 5. Venta y rentabilidad de la OT.
    ctx = {"active_model": "sale.order", "active_ids": [r.id], "active_id": r.id}
    wz = L("sale.advance.payment.inv", "create", vals_list=[{"advance_payment_method": "delivered"}], context=ctx)[0]
    inv = L("sale.advance.payment.inv", "create_invoices", ids=[wz], context=ctx)["res_id"]
    L("account.move", "action_post", ids=[inv])
    mv = L("account.move", "read", ids=[inv], fields=["amount_untaxed"])[0]
    chequear(casi(mv["amount_untaxed"], neto_venta), f"5. factura de venta posteada por {mv['amount_untaxed']:,.2f} sin IVA")
    saldo = L("account.analytic.account", "read", ids=[cuenta], fields=["balance"])[0]["balance"]
    chequear(casi(saldo, neto_venta - neto_compra),
             f"   la analítica de la OT da la ganancia: {saldo:,.2f} = venta {neto_venta:,.0f} - costo {neto_compra:,.0f}")


for mono in (False, True):
    prov = proveedor_nuevo(mono)
    try:
        main(prov, mono)
    finally:
        L("res.partner", "write", ids=[prov], vals={"active": False})  # no dejarlo activo en la app
print("\nRESULTADO:", "TODO OK" if ok else "HAY FALLAS")
sys.exit(0 if ok else 1)
