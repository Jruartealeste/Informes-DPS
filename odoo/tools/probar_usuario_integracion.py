"""Prueba contra el Odoo real de staging que el usuario técnico de la app OT (3.1)
puede lo que la app necesita y NADA más. Limpia lo que crea (con la key del admin).

Positivo: leer clientes/proveedores/tarifario, crear plan y cuenta analítica y un
presupuesto con línea analítica, releerlo y reintentar por aleste_ref.
Negativo: crear factura, escribir usuarios o compañía, confirmar/cancelar/borrar presupuestos
(y modificar uno confirmado), borrar planes y cuentas analíticas, crear partners y productos,
leer pagos. Solo toca registros que la propia prueba creó.
Anular desde la app (1.6.0, `aleste_anular_desde_app`): anula un borrador suyo y libera la
ref; rechaza ref equivocada, presupuesto enviado al cliente o confirmado y sin ref (de una persona).

    python tools/probar_usuario_integracion.py
Solo localhost. Sale con código 1 si algo no cumple.
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ODOO_DIR = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8069"
ENV = dict(l.split("=", 1) for l in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines() if "=" in l)
ADMIN, TEC = ENV["ODOO_API_KEY"].strip(), ENV["ODOO_INTEGRACION_API_KEY"].strip()
fallos = []


def call(key, model, method, **params):
    """Devuelve (status, cuerpo)."""
    req = urllib.request.Request(
        f"{URL}/json/2/{model}/{method}", data=json.dumps(params).encode(),
        headers={"Authorization": f"bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:200]


def debe_andar(titulo, res):
    ok = res[0] == 200
    print(("OK   " if ok else "FALLA"), titulo, "" if ok else res)
    if not ok:
        fallos.append(titulo)
    return res[1]


def debe_rechazar(titulo, res):
    """Rechazo de negocio (UserError) o de permisos: cualquier 4xx menos 404."""
    ok = 400 <= res[0] < 500 and res[0] != 404
    print(("OK   " if ok else "FALLA"), "(rechazado)", titulo, "" if ok else res)
    if not ok:
        fallos.append(titulo)


def debe_negar(titulo, res):
    ok = res[0] in (401, 403)
    print(("OK   " if ok else "FALLA"), "(negado)", titulo, "" if ok else res)
    if not ok:
        fallos.append(titulo)


def main():
    # Datos de apoyo con el admin.
    partner = call(ADMIN, "res.partner", "search", domain=[["customer_rank", ">", 0]], limit=1)[1][0]
    producto = call(ADMIN, "product.product", "search", domain=[["default_code", "=", "SRV-FEE"]], limit=1)[1][0]
    plan_prueba, ref = "Plan prueba 3.1", "PRUEBA-3.1"
    creados = {"sale.order": [], "account.analytic.account": [], "account.analytic.plan": []}
    try:
        # --- lo que hace la app (odoo_client.py) ---
        debe_andar("listar clientes", call(TEC, "res.partner", "search_read", domain=[["customer_rank", ">", 0]], fields=["name", "vat"], limit=5))
        debe_andar("listar proveedores", call(TEC, "res.partner", "search_read", domain=[["supplier_rank", ">", 0]], fields=["name", "vat"], limit=5))
        debe_andar("listar tarifario", call(TEC, "product.product", "search_read", domain=[["categ_id.name", "=", "Tarifario"], ["sale_ok", "=", True]], fields=["name", "default_code", "list_price"], limit=5))
        debe_andar("buscar producto por ref", call(TEC, "product.product", "search", domain=[["default_code", "=", "SRV-FEE"]], limit=1))
        plan = debe_andar("crear plan analítico", call(TEC, "account.analytic.plan", "create", vals_list=[{"name": plan_prueba}]))
        creados["account.analytic.plan"] = plan or []
        cuenta = debe_andar("crear cuenta analítica", call(TEC, "account.analytic.account", "create", vals_list=[{"name": "Cuenta prueba 3.1", "plan_id": plan[0], "aleste_ref": "OT-INT-PRUEBA-3.1", "partner_id": partner}])) if plan else None
        creados["account.analytic.account"] = cuenta or []
        debe_andar("buscar cuenta archivada por ref", call(TEC, "account.analytic.account", "search", domain=[["aleste_ref", "=", "OT-INT-PRUEBA-3.1"]], limit=1, context={"active_test": False}))
        linea = {"product_id": producto, "name": "Línea de prueba", "product_uom_qty": 1.0, "price_unit": 100.0,
                 "aleste_tipo": "fee"}
        if cuenta:
            linea["analytic_distribution"] = {str(cuenta[0]): 100}
        so = debe_andar("crear presupuesto", call(TEC, "sale.order", "create", vals_list=[{"partner_id": partner, "aleste_ref": ref, "order_line": [[0, 0, linea]]}]))
        creados["sale.order"] = so or []
        if so:
            debe_andar("releer presupuesto", call(TEC, "sale.order", "read", ids=so, fields=["name"]))
            # Idempotencia: la búsqueda por aleste_ref ve lo creado (no depende de ser el vendedor).
            hallado = debe_andar("buscar por aleste_ref", call(TEC, "sale.order", "search_read", domain=[["aleste_ref", "=", ref]], fields=["name"], limit=1))
            if not hallado:
                fallos.append("idempotencia: no encuentra el presupuesto por aleste_ref")
                print("FALLA idempotencia")
            # --- lo que NO debe poder ---
            debe_negar("confirmar presupuesto", call(TEC, "sale.order", "action_confirm", ids=so))
            debe_negar("borrar presupuesto", call(TEC, "sale.order", "unlink", ids=so))
            debe_negar("cancelar presupuesto", call(TEC, "sale.order", "action_cancel", ids=so))
            # Un presupuesto confirmado (lo confirma el admin) ya no se puede tocar.
            call(ADMIN, "sale.order", "action_confirm", ids=so)
            debe_negar("modificar presupuesto confirmado", call(TEC, "sale.order", "write", ids=so, vals={"note": "<p>x</p>"}))
            debe_negar("cancelar presupuesto confirmado", call(TEC, "sale.order", "action_cancel", ids=so))
            debe_rechazar("anular desde la app un presupuesto confirmado", call(TEC, "sale.order", "aleste_anular_desde_app", ids=so, ref=ref))
        # --- anular desde la app (envío por error) ---
        so2 = debe_andar("crear presupuesto a anular", call(TEC, "sale.order", "create", vals_list=[{"partner_id": partner, "aleste_ref": ref + "-ANULAR", "order_line": [[0, 0, dict(linea)]]}]))
        creados["sale.order"] += so2 or []
        if so2:
            debe_rechazar("anular con otra ref", call(TEC, "sale.order", "aleste_anular_desde_app", ids=so2, ref="OT-APP-OTRO"))
            debe_andar("anular desde la app", call(TEC, "sale.order", "aleste_anular_desde_app", ids=so2, ref=ref + "-ANULAR"))
            leido = call(TEC, "sale.order", "read", ids=so2, fields=["state", "aleste_ref"])[1]
            ok = leido and leido[0]["state"] == "cancel" and not leido[0]["aleste_ref"]
            print(("OK   " if ok else "FALLA"), "anulado: cancelado y ref liberada", "" if ok else leido)
            if not ok:
                fallos.append("anulado: cancelado y ref liberada")
            debe_andar("la ref liberada se puede reusar", call(TEC, "sale.order", "search_count", domain=[["aleste_ref", "=", ref + "-ANULAR"]]))
            if call(TEC, "sale.order", "search_count", domain=[["aleste_ref", "=", ref + "-ANULAR"]])[1] != 0:
                fallos.append("ref no liberada")
        so4 = call(TEC, "sale.order", "create", vals_list=[{"partner_id": partner, "aleste_ref": ref + "-ENVIADO", "order_line": [[0, 0, dict(linea)]]}])[1]
        creados["sale.order"] += so4 or []
        if so4:
            call(ADMIN, "sale.order", "action_quotation_sent", ids=so4)
            estado = call(ADMIN, "sale.order", "read", ids=so4, fields=["state"])[1][0]["state"]
            if estado != "sent":
                fallos.append(f"no se pudo marcar como enviado (quedó {estado})")
            debe_rechazar("anular un presupuesto ya enviado al cliente", call(TEC, "sale.order", "aleste_anular_desde_app", ids=so4, ref=ref + "-ENVIADO"))
        so3 = call(ADMIN, "sale.order", "create", vals_list=[{"partner_id": partner, "order_line": [[0, 0, dict(linea)]]}])[1]
        creados["sale.order"] += so3 or []
        if so3:
            debe_rechazar("anular un presupuesto sin ref (de una persona)", call(TEC, "sale.order", "aleste_anular_desde_app", ids=so3, ref=""))
        if cuenta:
            debe_negar("borrar cuenta analítica", call(TEC, "account.analytic.account", "unlink", ids=cuenta))
        if plan:
            debe_negar("borrar plan analítico", call(TEC, "account.analytic.plan", "unlink", ids=plan))
        # Cuenta bancaria/contable y usuarios.
        debe_negar("crear factura", call(TEC, "account.move", "create", vals_list=[{"move_type": "out_invoice", "partner_id": partner}]))
        debe_negar("escribir usuarios", call(TEC, "res.users", "write", ids=[2], vals={"name": "x"}))
        debe_negar("escribir compañía", call(TEC, "res.company", "write", ids=[1], vals={"name": "x"}))
        debe_negar("crear producto", call(TEC, "product.product", "create", vals_list=[{"name": "no"}]))
        debe_negar("crear cliente", call(TEC, "res.partner", "create", vals_list=[{"name": "no"}]))
        debe_negar("leer pagos", call(TEC, "account.payment", "search", domain=[], limit=1))
    finally:
        # Limpieza con el admin; el orden importa (presupuesto -> cuenta -> plan).
        for modelo in ("sale.order", "account.analytic.account", "account.analytic.plan"):
            if creados[modelo]:
                if modelo == "sale.order":
                    call(ADMIN, modelo, "action_cancel", ids=creados[modelo])
                call(ADMIN, modelo, "unlink", ids=creados[modelo])
    print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLA(S): {fallos}")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
