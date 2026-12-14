"""Qué vuelve de Odoo a la app después de enviar un presupuesto (plan 1.6).

La app lee el estado de Odoo; Odoo no llama a la app (sin cambios en Odoo y sin
abrirle una puerta a la app). Se lee al abrir la lista de presupuestos o el detalle de uno.

Reglas (2026-12-14):
- Cada ítem se mira por SU línea del pedido: con facturación parcial se cierran
  solo las tareas cuya línea ya está facturada completa.
- Solo cuentan facturas POSTEADAS, netas de notas de crédito (ver
  odoo_client.estado_pedidos).
- Línea facturada completa -> su tarea pasa a CERRADO (el estado "ya
  facturada" que no se toca a mano). Nunca se reabre sola: si después sale una
  nota de crédito, el ítem deja de figurar facturado pero la tarea queda CERRADO.
- Pedido confirmado sin facturar: las tareas no cambian (no hay estado de
  "aprobado por el cliente" en la app); solo se muestra en el presupuesto.
- Pedido cancelado o borrado en Odoo: se avisa en el presupuesto y se usa
  "Anular envío" para liberar las tareas; no se revierte solo.
"""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import odoo_client
from app.models import EstadoFacturacion, EstadoPresupuesto, Presupuesto, PresupuestoItem

INEXISTENTE = "inexistente"


def sincronizar(presupuestos: list[Presupuesto]) -> str | None:
    """Actualiza los presupuestos EN_ODOO (y sus tareas) con lo que hay en
    Odoo. No hace commit. Devuelve un aviso si Odoo no respondió (la pantalla
    sigue con lo último que se leyó)."""
    enviados = [p for p in presupuestos if p.estado == EstadoPresupuesto.EN_ODOO and p.odoo_order_id]
    if not enviados:
        return None
    try:
        estados = odoo_client.estado_pedidos([p.odoo_order_id for p in enviados])
    except odoo_client.OdooError as exc:
        return f"No se pudo leer el estado en Odoo ({exc}). Se muestra lo último que se leyó."
    ahora = datetime.now(timezone.utc)
    for p in enviados:
        _aplicar(p, estados.get(p.odoo_order_id), ahora)
    return None


def sincronizar_pendientes(db: Session, cliente_id: int) -> str | None:
    """Para la pantalla Tareas: solo los presupuestos EN_ODOO del anunciante que
    todavía tienen algún ítem sin facturar (los ya facturados completos no pueden
    cambiar ninguna tarea: CERRADO no se reabre). No hace commit."""
    pendientes = list(
        db.scalars(
            select(Presupuesto)
            .where(
                Presupuesto.cliente_id == cliente_id,
                Presupuesto.estado == EstadoPresupuesto.EN_ODOO,
                Presupuesto.items.any(PresupuestoItem.odoo_facturado.is_(False)),
            )
            .options(selectinload(Presupuesto.items).selectinload(PresupuestoItem.tarea))
        )
    )
    return sincronizar(pendientes)


def _aplicar(p: Presupuesto, ep: "odoo_client.EstadoPedido | None", ahora: datetime) -> None:
    p.odoo_sincronizado_en = ahora
    if ep is None:
        p.odoo_estado = INEXISTENTE
        return
    p.odoo_estado = ep.estado
    p.odoo_facturas = ", ".join(ep.facturas) or None
    lineas = {l.id: l for l in ep.lineas}
    items = list(p.items)
    # Presupuestos enviados antes de guardar las líneas: se asocian por orden
    # si la cantidad coincide (la app las crea en el orden de los ítems). Si no
    # coincide (alguien agregó o borró líneas en Odoo), no se adivina.
    if any(i.odoo_line_id is None for i in items) and len(ep.lineas) == len(items):
        for it, l in zip(items, ep.lineas):
            it.odoo_line_id = l.id
    for it in items:
        l = lineas.get(it.odoo_line_id) if it.odoo_line_id else None
        facturado = l is not None and l.cantidad > 0 and Decimal(str(l.facturada)) >= Decimal(str(l.cantidad))
        it.odoo_facturado = facturado
        it.odoo_facturas = ", ".join(l.facturas) if l is not None and l.facturas else None
        if facturado and it.tarea is not None and it.tarea.estado_facturacion != EstadoFacturacion.CERRADO:
            it.tarea.estado_facturacion = EstadoFacturacion.CERRADO


def estado_visible(p: Presupuesto) -> tuple[str, str]:
    """(texto del badge, modificador CSS) del presupuesto según lo leído de Odoo."""
    if p.estado != EstadoPresupuesto.EN_ODOO:
        return "BORRADOR", "estimado-borrador"
    n = p.odoo_name or ""
    if p.odoo_estado == INEXISTENTE:
        return f"BORRADO EN ODOO · {n}", "odoo-alerta"
    if p.odoo_estado == "cancel":
        return f"CANCELADO EN ODOO · {n}", "odoo-alerta"
    facturados = sum(1 for i in p.items if i.odoo_facturado)
    if p.items and facturados == len(p.items):
        return f"FACTURADO · {n}", "odoo-facturado"
    if facturados:
        return f"FACTURADO {facturados}/{len(p.items)} · {n}", "odoo-facturado"
    if p.odoo_estado == "sale":
        return f"CONFIRMADO · {n}", "estimado-generado"
    return f"EN ODOO · {n}", "estimado-generado"
