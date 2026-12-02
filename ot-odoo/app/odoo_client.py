"""Cliente HTTP de Odoo 19 (API JSON-2). Todo lo que la app sabe de Odoo
pasa por acá, para que un cambio de versión toque un solo archivo.

POST {ODOO_URL}/json/2/<modelo>/<método> con `Authorization: bearer <key>`.
Guardarraíl: esta copia (ot-odoo) trabaja solo en local, así que se niega a
hablar con un Odoo que no sea localhost.
"""
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlparse

import httpx

from app.config import settings


class OdooError(Exception):
    """Odoo no está disponible, rechazó la operación o falta configurar algo."""


@dataclass
class PresupuestoOdoo:
    id: int
    name: str
    creado: bool  # False = ya existía (reintento), no se duplicó


def _llamar(modelo: str, metodo: str, **params):
    if urlparse(settings.odoo_url).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise OdooError(f"ODOO_URL apunta a {settings.odoo_url!r}: esta copia solo trabaja contra un Odoo local.")
    if not settings.odoo_api_key:
        raise OdooError("Falta ODOO_API_KEY en el .env.")
    try:
        r = httpx.post(
            f"{settings.odoo_url.rstrip('/')}/json/2/{modelo}/{metodo}",
            json=params,
            headers={"Authorization": f"bearer {settings.odoo_api_key}"},
            timeout=20,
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


def listar_clientes(texto: str = "") -> list[dict]:
    """Clientes (res.partner con rank de cliente) para elegir a cuál se le arma el presupuesto."""
    dominio = [["customer_rank", ">", 0]]
    if texto:
        dominio.append(["name", "ilike", texto])
    return _llamar("res.partner", "search_read", domain=dominio, fields=["name", "vat"], order="name", limit=200)


def _producto_generico() -> int:
    ids = _llamar("product.product", "search", domain=[["default_code", "=", settings.odoo_producto_ref]], limit=1)
    if not ids:
        raise OdooError(
            f"No existe en Odoo el producto con referencia {settings.odoo_producto_ref!r} "
            "(correr odoo/tools/cargar_datos_staging.py)."
        )
    return ids[0]


def crear_presupuesto(
    ref: str, partner_id: int, items: list[dict], nota: str | None = None, titulo: str | None = None
) -> PresupuestoOdoo:
    """Crea el presupuesto (sale.order en borrador). Idempotente por `ref`
    (campo aleste_ref, único en Odoo): si ya existe, lo devuelve sin duplicar.

    items: [{descripcion, cantidad, precio_unitario, links_trabajos}]"""
    existente = _llamar("sale.order", "search_read", domain=[["aleste_ref", "=", ref]], fields=["name"], limit=1)
    if existente:
        return PresupuestoOdoo(existente[0]["id"], existente[0]["name"], creado=False)
    producto = _producto_generico()
    lineas = [
        [0, 0, {
            "product_id": producto,
            "name": it["descripcion"],
            "product_uom_qty": float(Decimal(str(it["cantidad"]))),
            "price_unit": float(Decimal(str(it["precio_unitario"]))),
            "aleste_links_trabajos": it.get("links_trabajos") or False,
        }]
        for it in items
    ]
    vals = {"partner_id": partner_id, "aleste_ref": ref, "order_line": lineas}
    if nota:
        vals["note"] = "<p>" + nota.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br/>") + "</p>"
    if titulo:
        vals["client_order_ref"] = titulo[:200]
    nuevo = _llamar("sale.order", "create", vals_list=[vals])[0]
    nombre = _llamar("sale.order", "read", ids=[nuevo], fields=["name"])[0]["name"]
    return PresupuestoOdoo(nuevo, nombre, creado=True)
