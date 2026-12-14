"""Cliente HTTP de Odoo 19 (API JSON-2). Todo lo que la app sabe de Odoo
pasa por acá, para que un cambio de versión toque un solo archivo.

POST {ODOO_URL}/json/2/<modelo>/<método> con `Authorization: bearer <key>`.
Guardarraíl: solo habla con un Odoo local o con uno remoto que esté nombrado en
ODOO_HOSTS_PERMITIDOS, y a ese únicamente por https (plan 4.4: Odoo de producción
en un VPS propio; decidido con Javier 2026-12-14). La key y el token de ingreso
no salen nunca hacia un host que no se haya nombrado a propósito.
"""
import time
from dataclasses import dataclass, field
from decimal import Decimal
from urllib.parse import urlparse

import httpx

from app.config import settings

CATEGORIA_TARIFARIO = "Tarifario"
# Productos genéricos de Odoo con los que se arman las líneas que no salen del
# tarifario (los crea odoo/tools/cargar_datos_staging.py).
REF_FEE = "SRV-FEE"
REF_TERCEROS = "SRV-TERCEROS"
# Plan analítico con una cuenta por OT interna: la rentabilidad por OT sale de ahí
# (como en Advertys, donde la OT agrupa los estimados). Lo crea la app si falta.
PLAN_OT_INTERNAS = "OT internas"
_TTL = 60  # segundos: tarifario y proveedores cambian poco, no se piden en cada pantalla
_cache: dict[str, tuple[float, object]] = {}


class OdooError(Exception):
    """Odoo no está disponible, rechazó la operación o falta configurar algo."""


@dataclass
class PresupuestoOdoo:
    id: int
    name: str
    creado: bool  # False = ya existía (reintento), no se duplicó
    # Ids de las líneas (sale.order.line, sin secciones ni notas) en el orden del
    # pedido = el orden de los ítems con que se creó. Plan 1.6.
    line_ids: list[int] = field(default_factory=list)


@dataclass
class LineaOdoo:
    id: int
    cantidad: float
    facturada: float  # neta de notas de crédito, solo facturas posteadas
    facturas: list[str] = field(default_factory=list)  # números de las posteadas de esta línea


@dataclass
class EstadoPedido:
    estado: str  # draft / sent / sale / cancel
    lineas: list[LineaOdoo]
    facturas: list[str]  # números de facturas y notas de crédito posteadas


_HOSTS_LOCALES = ("127.0.0.1", "localhost", "::1")


def verificar_odoo_url() -> None:
    """Falla si ODOO_URL no es un Odoo local ni un host permitido por https."""
    url = urlparse(settings.odoo_url)
    if url.hostname in _HOSTS_LOCALES:
        return
    permitidos = {h.strip().lower() for h in settings.odoo_hosts_permitidos.split(",") if h.strip()}
    if url.hostname not in permitidos:
        raise OdooError(
            f"ODOO_URL apunta a {settings.odoo_url!r}, que no está en ODOO_HOSTS_PERMITIDOS: "
            "solo se habla con un Odoo local o con uno nombrado ahí."
        )
    if url.scheme != "https":
        raise OdooError(f"ODOO_URL apunta a {settings.odoo_url!r}: a un Odoo remoto solo por https.")


def _llamar(modelo: str, metodo: str, *, _timeout: float = 20, **params):
    verificar_odoo_url()
    if not settings.odoo_api_key:
        raise OdooError("Falta ODOO_API_KEY en el .env.")
    try:
        r = httpx.post(
            f"{settings.odoo_url.rstrip('/')}/json/2/{modelo}/{metodo}",
            json=params,
            headers={"Authorization": f"bearer {settings.odoo_api_key}"},
            timeout=_timeout,
        )
    except httpx.HTTPError as exc:
        raise OdooError(f"No se pudo conectar con Odoo ({type(exc).__name__}).") from exc
    if r.status_code >= 400:
        try:
            mensaje = r.json().get("message") or r.text
        except ValueError:
            mensaje = r.text
        raise OdooError(f"Odoo respondió {r.status_code}: {mensaje[:300]}")
    return r.json()


def _con_cache(clave: str, pedir):
    ahora = time.monotonic()
    hit = _cache.get(clave)
    if hit and ahora - hit[0] < _TTL:
        return hit[1]
    valor = pedir()
    _cache[clave] = (ahora, valor)
    return valor


def limpiar_cache() -> None:
    _cache.clear()


def listar_clientes(texto: str = "") -> list[dict]:
    """Clientes (res.partner con rank de cliente) para elegir a cuál se le arma el presupuesto."""
    dominio = [["customer_rank", ">", 0]]
    if texto:
        dominio.append(["name", "ilike", texto])
    return _llamar("res.partner", "search_read", domain=dominio, fields=["name", "vat"], order="name", limit=200)


def listar_proveedores() -> list[dict]:
    """Proveedores de Odoo (para los ítems de terceros): [{id, name, vat}]."""
    return _con_cache(
        "proveedores",
        lambda: _llamar(
            "res.partner", "search_read", domain=[["supplier_rank", ">", 0]], fields=["name", "vat"],
            order="name", limit=500,
        ),
    )


def listar_tarifario() -> list[dict]:
    """Artículos propios con su precio de lista (sin IVA): [{id, name, code, price}]."""
    def pedir():
        filas = _llamar(
            "product.product", "search_read",
            domain=[["categ_id.name", "=", CATEGORIA_TARIFARIO], ["sale_ok", "=", True]],
            fields=["name", "default_code", "list_price"], order="name", limit=1000,
        )
        return [{"id": f["id"], "name": f["name"], "code": f["default_code"] or "", "price": f["list_price"]} for f in filas]

    return _con_cache("tarifario", pedir)


def _producto(ref: str) -> int:
    def pedir():
        ids = _llamar("product.product", "search", domain=[["default_code", "=", ref]], limit=1)
        if not ids:
            raise OdooError(f"No existe en Odoo el producto con referencia {ref!r} (correr odoo/tools/cargar_datos_staging.py).")
        return ids[0]

    return _con_cache("producto:" + ref, pedir)


def _linea(it: dict, cuenta_analitica: int | None = None) -> dict:
    tipo = it.get("tipo", "PROPIA")
    if tipo == "TERCEROS":
        producto = _producto(REF_TERCEROS)
    elif tipo == "FEE":
        producto = _producto(REF_FEE)
    else:
        producto = it.get("articulo_id") or _producto(settings.odoo_producto_ref)
    vals = {
        "product_id": producto,
        "name": it["descripcion"],
        "product_uom_qty": float(Decimal(str(it["cantidad"]))),
        "price_unit": float(Decimal(str(it["precio_unitario"]))),
        "aleste_tipo": tipo.lower(),
        "aleste_links_trabajos": it.get("links_trabajos") or False,
    }
    if cuenta_analitica:
        # Va en la línea de venta y viaja a la compra (sale_purchase) y a la factura.
        vals["analytic_distribution"] = {str(cuenta_analitica): 100}
    if tipo == "TERCEROS":
        # `purchase_price` (módulo sale_margin) es el costo: Odoo calcula el margen con él.
        vals["purchase_price"] = float(Decimal(str(it["costo_unitario"])))
        vals["aleste_proveedor_id"] = it["proveedor_id"]
    return vals


def _plan_ot_internas() -> int:
    def pedir():
        ids = _llamar("account.analytic.plan", "search", domain=[["name", "=", PLAN_OT_INTERNAS]], limit=1)
        if ids:
            return ids[0]
        return _llamar("account.analytic.plan", "create", vals_list=[{"name": PLAN_OT_INTERNAS}])[0]

    return _con_cache("plan_ot", pedir)


def ref_presupuesto(presupuesto_id: int) -> str:
    """aleste_ref del presupuesto en Odoo (ver settings.odoo_ref_prefijo)."""
    return f"{settings.odoo_ref_prefijo}OT-APP-{presupuesto_id}"


def ref_ot_interna(ot_id: int) -> str:
    """aleste_ref de la cuenta analítica de una OT interna (ver settings.odoo_ref_prefijo)."""
    return f"{settings.odoo_ref_prefijo}OT-INT-{ot_id}"


def cuenta_analitica_ot(ot: dict, partner_id: int | None = None) -> int:
    """Cuenta analítica de una OT interna (get-or-create por `aleste_ref`, único
    en Odoo: un reintento no duplica). ot: {id, numero, titulo}."""
    ref = ref_ot_interna(ot["id"])
    # active_test=False: una cuenta archivada (OT cerrada) se reusa, no se duplica (el ref es único).
    existente = _llamar(
        "account.analytic.account", "search", domain=[["aleste_ref", "=", ref]], limit=1,
        context={"active_test": False},
    )
    if existente:
        return existente[0]
    nombre = f"OT {ot['numero']}" + (f" - {ot['titulo']}" if ot.get("titulo") else "")
    vals = {"name": nombre[:200], "plan_id": _plan_ot_internas(), "aleste_ref": ref}
    if partner_id:
        vals["partner_id"] = partner_id
    return _llamar("account.analytic.account", "create", vals_list=[vals])[0]


def crear_presupuesto(
    ref: str, partner_id: int, items: list[dict], nota: str | None = None, titulo: str | None = None
) -> PresupuestoOdoo:
    """Crea el presupuesto (sale.order en borrador). Idempotente por `ref`
    (campo aleste_ref, único en Odoo): si ya existe, lo devuelve sin duplicar.

    items: [{tipo, descripcion, cantidad, precio_unitario, links_trabajos,
             articulo_id (PROPIA), proveedor_id y costo_unitario (TERCEROS),
             ot_interna {id, numero, titulo}: cuenta analítica de la línea}]"""
    existente = _llamar("sale.order", "search_read", domain=[["aleste_ref", "=", ref]], fields=["name"], limit=1)
    if existente:
        return PresupuestoOdoo(existente[0]["id"], existente[0]["name"], creado=False,
                               line_ids=_lineas_del_pedido(existente[0]["id"]))
    cuentas: dict[int, int] = {}
    lineas = []
    for it in items:
        ot = it.get("ot_interna")
        if ot and ot["id"] not in cuentas:
            cuentas[ot["id"]] = cuenta_analitica_ot(ot, partner_id)
        lineas.append([0, 0, _linea(it, cuentas.get(ot["id"]) if ot else None)])
    vals = {"partner_id": partner_id, "aleste_ref": ref, "order_line": lineas}
    if nota:
        vals["note"] = "<p>" + nota.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br/>") + "</p>"
    if titulo:
        vals["client_order_ref"] = titulo[:200]
    nuevo = _llamar("sale.order", "create", vals_list=[vals])[0]
    nombre = _llamar("sale.order", "read", ids=[nuevo], fields=["name"])[0]["name"]
    return PresupuestoOdoo(nuevo, nombre, creado=True, line_ids=_lineas_del_pedido(nuevo))


def _lineas_del_pedido(order_id: int) -> list[int]:
    """Ids de las líneas de producto del pedido, en el orden en que se ven
    (sequence, id): el mismo en que la app las mandó."""
    filas = _llamar(
        "sale.order.line", "search_read", domain=[["order_id", "=", order_id], ["display_type", "=", False]],
        fields=["id"], order="sequence, id",
    )
    return [f["id"] for f in filas]


def estado_pedidos(order_ids: list[int], timeout: float = 8) -> dict[int, EstadoPedido]:
    """Qué pasó en Odoo con presupuestos ya enviados (plan 1.6), en 3 pedidos
    HTTP para todos juntos. Un id que no vuelve es un pedido borrado en Odoo.

    Solo cuentan las facturas POSTEADAS: Odoo marca una línea como facturada
    (qty_invoiced / invoice_status) apenas existe una factura en borrador, y la
    app cierra tareas con esto, que no se deshace a mano. Las notas de crédito
    posteadas restan."""
    if not order_ids:
        return {}
    pedidos = _llamar(
        "sale.order", "search_read", domain=[["id", "in", list(order_ids)]], fields=["state"], _timeout=timeout
    )
    lineas = _llamar(
        "sale.order.line", "search_read",
        domain=[["order_id", "in", list(order_ids)], ["display_type", "=", False]],
        fields=["order_id", "product_uom_qty"], order="order_id, sequence, id", _timeout=timeout,
    )
    facturado = _llamar(
        "account.move.line", "search_read",
        domain=[["sale_line_ids.order_id", "in", list(order_ids)], ["parent_state", "=", "posted"],
                ["display_type", "=", "product"], ["move_type", "in", ["out_invoice", "out_refund"]]],
        fields=["sale_line_ids", "quantity", "move_type", "move_name"], order="id", _timeout=timeout,
    )
    neto: dict[int, float] = {}
    facturas: dict[int, list[str]] = {}
    por_linea: dict[int, list[str]] = {}
    orden_de_linea = {l["id"]: l["order_id"][0] for l in lineas}
    for f in facturado:
        signo = -1 if f["move_type"] == "out_refund" else 1
        for lid in f["sale_line_ids"]:
            neto[lid] = neto.get(lid, 0.0) + signo * f["quantity"]
            if f["move_name"] not in por_linea.setdefault(lid, []):
                por_linea[lid].append(f["move_name"])
            oid = orden_de_linea.get(lid)
            if oid is not None and f["move_name"] not in facturas.setdefault(oid, []):
                facturas[oid].append(f["move_name"])
    resultado = {p["id"]: EstadoPedido(p["state"], [], facturas.get(p["id"], [])) for p in pedidos}
    for l in lineas:
        ep = resultado.get(l["order_id"][0])
        if ep is not None:
            ep.lineas.append(LineaOdoo(l["id"], l["product_uom_qty"], neto.get(l["id"], 0.0), por_linea.get(l["id"], [])))
    return resultado


def anular_presupuesto(order_id: int, ref: str) -> None:
    """Anula en Odoo un presupuesto enviado por error (aleste_presupuesto
    1.6.0, `aleste_anular_desde_app`): solo si sigue en borrador y es el de
    esta ref; lo cancela y libera la ref para poder reenviarlo. Si Odoo lo
    rechaza (enviado al cliente, confirmado, con facturas o compras) levanta OdooError y no
    cambia nada.

    Idempotente: si el pedido ya no existe en Odoo, o ya está cancelado y con
    la ref liberada (un reintento después de un error de la app), no hace nada."""
    leido = _llamar(
        "sale.order", "search_read", domain=[["id", "=", order_id]], fields=["state", "aleste_ref"], limit=1
    )
    if not leido:
        return
    if leido[0]["state"] == "cancel" and leido[0]["aleste_ref"] != ref:
        return
    _llamar("sale.order", "aleste_anular_desde_app", ids=[order_id], ref=ref)
