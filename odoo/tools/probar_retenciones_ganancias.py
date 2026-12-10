"""Prueba de punta a punta (Odoo de staging) del régimen de Ganancias por proveedor.

Crea proveedores NUEVOS en cada corrida (CUIT ficticio válido, se archivan al final) para
que el resultado no dependa del historial, les carga facturas y los paga con la UI de
pago de ADHOC (por API: se re-escribe `partner_id` para disparar los cálculos y se fija
`amount` = a pagar - retenciones). Comprueba, con los mínimos y tasas de ADHOC:

  - régimen 94: 2 % sobre (base - mínimo 67.170) el primer pago del mes,
  - acumulado mensual: el segundo pago del mes NO vuelve a descontar el mínimo,
  - mes siguiente: arranca de nuevo,
  - régimen 78: 2 % sobre (base - mínimo 224.000),
  - monotributo / no retiene: sin línea de retención,
  - proveedor sin régimen: el pago se bloquea con un mensaje claro,
  - vigencia: un cambio de régimen con fecha aplica el impuesto según la fecha del pago.

Deja pagos posteados en staging. Solo localhost. Uso, parado en odoo/:
    python tools/probar_retenciones_ganancias.py
Los valores esperados dependen de las tasas y mínimos del ADHOC fijado: si el contador los
actualiza, ajustar las constantes de abajo."""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ODOO_DIR = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8069"
MIN94, MIN78, TASA = 67170.0, 224000.0, 0.02
KEY = next(l.split("=", 1)[1].strip() for l in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines() if l.startswith("ODOO_API_KEY="))


class OdooError(Exception):
    pass


def call(model, method, **params):
    params.setdefault("context", {"lang": "es_AR"})
    req = urllib.request.Request(
        f"{URL}/json/2/{model}/{method}", data=json.dumps(params).encode(),
        headers={"Authorization": f"bearer {KEY}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        raise OdooError(json.loads(e.read().decode()).get("message", "")[:500]) from None


def cuit_valido(prefijo: str, serie: int) -> str:
    base = f"{prefijo}{serie:06d}"
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    resto = sum(int(d) * p for d, p in zip(base, pesos)) % 11
    dv = 0 if resto == 0 else 9 if resto == 1 else 11 - resto
    if resto == 1:  # esos CUIT no existen: se salta al siguiente
        return cuit_valido(prefijo, serie + 1)
    return base + str(dv)


tag = int(time.time()) % 10_000_000
ok = True


def chequear(cond, texto):
    global ok
    ok = ok and bool(cond)
    print(("OK   " if cond else "FALLA"), texto)


def proveedor(nombre, responsabilidad_codigo, serie):
    resp = call("l10n_ar.afip.responsibility.type", "search", domain=[["code", "=", responsabilidad_codigo]], limit=1)[0]
    cuit_tipo = call("l10n_latam.identification.type", "search", domain=[["name", "=", "CUIT"]], limit=1)[0]
    return call("res.partner", "create", vals_list=[{
        "name": f"{nombre} {tag}", "supplier_rank": 1, "company_type": "company",
        "l10n_latam_identification_type_id": cuit_tipo, "vat": cuit_valido("3099", (tag % 100_000) * 10 + serie),  # 30-99...: CUIT ficticio, como en cargar_datos_staging
        "l10n_ar_afip_responsibility_type_id": resp,
        "country_id": call("res.country", "search", domain=[["code", "=", "AR"]], limit=1)[0],
    }])[0]


def regimen(partner, codigo, desde=None):
    cero = codigo == "CERO"
    dom = [["name", "=", "Retenciones de ganancias no retiene (0%)"]] if cero else [
        ["l10n_ar_code", "=", codigo], ["l10n_ar_withholding_payment_type", "=", "supplier"], ["name", "ilike", "ganancias"]]
    vals = {"partner_id": partner, "tax_id": call("account.tax", "search", domain=dom, limit=1)[0]}
    if desde:
        vals["from_date"] = desde
    call("l10n_ar.partner.tax", "create", vals_list=[vals])


_n = [tag]


def factura(partner, neto, fecha, iva=True):
    _n[0] += 1
    codigo = "1" if iva else "11"
    tipo = call("l10n_latam.document.type", "search", domain=[["code", "=", codigo], ["country_id.code", "=", "AR"]], limit=1)[0]
    # Factura A: IVA 21 %; Factura C (monotributo): "IVA No Corresponde"
    imp = call("account.tax", "search", domain=[["type_tax_use", "=", "purchase"], ["name", "=", "IVA 21%" if iva else "IVA No Corresp"]], limit=1)
    mid = call("account.move", "create", vals_list=[{
        "move_type": "in_invoice", "partner_id": partner, "invoice_date": fecha, "date": fecha,
        "l10n_latam_document_type_id": tipo, "l10n_latam_document_number": f"00009-{_n[0] % 100_000_000:08d}",
        "invoice_line_ids": [[0, 0, {"name": "servicio", "quantity": 1, "price_unit": neto, "tax_ids": [[6, 0, imp]]}]],
    }])[0]
    call("account.move", "action_post", ids=[mid])
    return mid


def pago(partner, bills, fecha, postear=True):
    lineas = call("account.move.line", "search", domain=[
        ["move_id", "in", bills], ["account_id.account_type", "=", "liability_payable"], ["reconciled", "=", False]])
    diario = call("account.journal", "search", domain=[["type", "=", "bank"]], limit=1)[0]
    metodo = call("account.payment.method.line", "search", domain=[["journal_id", "=", diario], ["payment_type", "=", "outbound"]], limit=1)[0]
    pid = call("account.payment", "create", vals_list=[{
        "partner_id": partner, "partner_type": "supplier", "payment_type": "outbound", "journal_id": diario,
        "payment_method_line_id": metodo, "date": fecha, "to_pay_move_line_ids": [[6, 0, lineas]],
    }])[0]
    call("account.payment", "write", ids=[pid], vals={"partner_id": partner})
    d = call("account.payment", "read", ids=[pid], fields=["to_pay_amount", "withholdings_amount", "l10n_ar_withholding_line_ids"])[0]
    call("account.payment", "write", ids=[pid], vals={"amount": round(d["to_pay_amount"] - d["withholdings_amount"], 2)})
    if postear:
        call("account.payment", "action_post", ids=[pid])
    lineas_ret = call("l10n_ar.payment.withholding", "read", ids=d["l10n_ar_withholding_line_ids"], fields=["tax_id", "amount"]) if d["l10n_ar_withholding_line_ids"] else []
    return pid, round(d["withholdings_amount"], 2), lineas_ret


def casi(a, b):
    return abs(a - b) < 0.015


A, A2, B = "2026-12-10", "2026-12-20", "2027-01-05"
creados = []


def escenarios():
    # 94: primer pago del mes, acumulado y mes siguiente
    p94 = proveedor("Prueba ret 94", "1", 1); creados.append(p94); regimen(p94, "94")
    _, ret, _ = pago(p94, [factura(p94, 1_000_000, "2026-12-09")], A)
    chequear(casi(ret, TASA * (1_000_000 - MIN94)), f"régimen 94, primer pago del mes: {ret:,.2f} = 2 % de (1.000.000 - 67.170)")
    _, ret, _ = pago(p94, [factura(p94, 500_000, "2026-12-15")], A2)
    chequear(casi(ret, TASA * 500_000), f"segundo pago del mes: {ret:,.2f} = 2 % de 500.000 (no vuelve a descontar el mínimo)")
    _, ret, _ = pago(p94, [factura(p94, 1_000_000, "2027-01-04")], B)
    chequear(casi(ret, TASA * (1_000_000 - MIN94)), f"mes siguiente arranca de nuevo: {ret:,.2f}")

    # 78
    p78 = proveedor("Prueba ret 78", "1", 2); creados.append(p78); regimen(p78, "78")
    pid, ret, lineas = pago(p78, [factura(p78, 1_000_000, "2026-12-09")], A)
    chequear(casi(ret, TASA * (1_000_000 - MIN78)) and "78" in lineas[0]["tax_id"][1], f"régimen 78: {ret:,.2f} = 2 % de (1.000.000 - 224.000)")

    # monotributo / no retiene
    pm = proveedor("Prueba monotributo", "6", 3); creados.append(pm); regimen(pm, "CERO")
    pid, ret, lineas = pago(pm, [factura(pm, 100_000, "2026-12-09", iva=False)], A)
    estado = call("account.payment", "read", ids=[pid], fields=["state"])[0]["state"]
    chequear(ret == 0 and not lineas and estado != "draft", "monotributo / no retiene: sin línea de retención y pago posteado")

    # sin régimen: bloqueado en la orden de pago; el asistente "Registrar pago" del core, que no calcula retenciones, también
    ps = proveedor("Prueba sin regimen", "1", 4); creados.append(ps)
    pid, _, _ = pago(ps, [factura(ps, 1_000_000, "2026-12-09")], A, postear=False)
    try:
        call("account.payment", "action_post", ids=[pid])
        chequear(False, "proveedor sin régimen: el pago se bloquea")
    except OdooError as e:
        chequear("no tiene cargado el régimen" in str(e), "proveedor sin régimen: el pago se bloquea con mensaje claro")
    chequear(call("account.payment", "read", ids=[pid], fields=["state"])[0]["state"] == "draft", "y queda en borrador")
    factura_ps = factura(ps, 200_000, "2026-12-09")
    ctx = {"lang": "es_AR", "active_model": "account.move", "active_ids": [factura_ps], "active_id": factura_ps}
    try:
        w = call("account.payment.register", "create", vals_list=[{"payment_date": A}], context=ctx)[0]
        call("account.payment.register", "action_create_payments", ids=[w], context=ctx)
        chequear(False, "asistente 'Registrar pago' sin régimen: se bloquea")
    except OdooError as e:
        chequear("no calcula las retenciones" in str(e), "asistente 'Registrar pago' del core (no calcula retenciones): se bloquea")

    # vigencia: 94 hasta 2026-12-31, 78 desde 2027-01-01
    pv = proveedor("Prueba vigencia", "1", 5); creados.append(pv)
    regimen(pv, "94")
    reg = call("l10n_ar.partner.tax", "search", domain=[["partner_id", "=", pv]])
    call("l10n_ar.partner.tax", "write", ids=reg, vals={"to_date": "2026-12-31"})
    regimen(pv, "78", desde="2027-01-01")
    _, ret1, l1 = pago(pv, [factura(pv, 1_000_000, "2026-12-09")], A)
    _, ret2, l2 = pago(pv, [factura(pv, 1_000_000, "2027-01-04")], B)
    chequear("94" in l1[0]["tax_id"][1] and "78" in l2[0]["tax_id"][1], "vigencia: el pago de 2026 usa el 94 y el de 2027 el 78")
    chequear(casi(ret2, TASA * (1_000_000 - MIN78)), f"y el monto del 78: {ret2:,.2f}")


try:
    escenarios()
finally:
    # aunque falle a mitad, no dejar proveedores de prueba activos (aparecerían en la app)
    if creados:
        call("res.partner", "write", ids=creados, vals={"active": False})
print("\nRESULTADO:", "TODO OK" if ok else "HAY FALLAS")
sys.exit(0 if ok else 1)
