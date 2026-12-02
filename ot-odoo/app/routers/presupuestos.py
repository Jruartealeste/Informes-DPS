"""Presupuestos (2026-12-02, solo en la copia ot-odoo).

Flujo: tareas en PARA FACTURAR -> se tildan las que van en el mismo
presupuesto -> se editan los items (descripción, cantidad, precio, links
opcionales a los trabajos) -> "Enviar a Odoo" crea el presupuesto (sale.order)
allá. El Google Sheet de items del Estimado ya no interviene.
"""
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app import odoo_client
from app.cliente_ctx import cliente_activo
from app.config import settings
from app.db import get_db
from app.models import (
    EstadoFacturacion,
    EstadoPresupuesto,
    EstadoTarea,
    OtInterna,
    Presupuesto,
    PresupuestoItem,
    Tarea,
)
from app.routers.ordenes_trabajo import ots_del_cliente
from app.templating import templates

router = APIRouter()

_LINK_RE = re.compile(r"^https?://\S+$", re.I)


def _ctx_base(request: Request) -> dict:
    return {
        "seccion_activa": "presupuestos",
        "tema": request.cookies.get("tema", "dark"),
        "densidad": request.cookies.get("densidad", "1") != "0",
    }


def parsear_monto(texto: str, campo: str = "monto") -> Decimal:
    """'1.234,56' (formato AR), '1234,5' o '1234.56' -> Decimal con 2 decimales."""
    t = (texto or "").strip().replace("$", "").replace(" ", "")
    if not t:
        return Decimal("0")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")  # 85.000 / 1.234.567: puntos de miles (formato AR)
    try:
        valor = Decimal(t)
    except InvalidOperation:
        raise HTTPException(422, f"El {campo} {texto!r} no es un número válido.")
    if valor < 0:
        raise HTTPException(422, f"El {campo} no puede ser negativo.")
    return valor.quantize(Decimal("0.01"))


def normalizar_links(texto: str | None) -> str | None:
    """Un link por línea; sin esquema se asume https; solo http/https (nunca
    javascript:/data:), sin repetidos. None si no queda ninguno."""
    vistos: list[str] = []
    for linea in (texto or "").splitlines():
        l = linea.strip()
        if not l:
            continue
        if not re.match(r"^[a-z][a-z0-9+.-]*:", l, re.I):
            l = "https://" + l
        if _LINK_RE.match(l) and l not in vistos:
            vistos.append(l)
    return "\n".join(vistos) or None


def _links_de(texto: str | None) -> list[str]:
    return [l for l in (texto or "").splitlines() if l.strip()]


def _tareas_para_presupuestar(db: Session, cliente_id: int) -> list[Tarea]:
    en_presupuesto = select(PresupuestoItem.tarea_id).where(PresupuestoItem.tarea_id.is_not(None))
    stmt = (
        select(Tarea)
        .join(Tarea.ot_interna)
        .where(
            OtInterna.cliente_id == cliente_id,
            Tarea.estado_facturacion == EstadoFacturacion.PARA_FACTURAR,
            or_(Tarea.estado_tarea.is_(None), Tarea.estado_tarea != EstadoTarea.ANULADA),
            Tarea.id.not_in(en_presupuesto),
        )
        .options(joinedload(Tarea.ot_interna))
        .order_by(OtInterna.numero_interno, Tarea.id)
    )
    return list(db.scalars(stmt).unique())


def _total(p: Presupuesto) -> Decimal:
    return sum((Decimal(i.cantidad) * Decimal(i.precio_unitario) for i in p.items), Decimal("0"))


def _presupuesto_o_404(db: Session, presupuesto_id: int) -> Presupuesto:
    p = db.get(Presupuesto, presupuesto_id)
    if not p:
        raise HTTPException(404, "Presupuesto inexistente.")
    return p


VISTAS = ("por-presupuestar", "presupuestos", "ots")


@router.get("/presupuestos")
def listado(request: Request, db: Session = Depends(get_db), vista: str = "por-presupuestar"):
    if vista not in VISTAS:
        vista = "por-presupuestar"
    cliente = cliente_activo(request, db)
    # La lista completa de OT (con sus tareas) solo se arma en su pestaña.
    ots, n_ots = ots_del_cliente(db, cliente) if vista == "ots" else ([], None)
    tareas = _tareas_para_presupuestar(db, cliente.id) if cliente else []
    grupos: dict[int, dict] = {}
    for t in tareas:
        g = grupos.setdefault(t.ot_interna_id, {"ot": t.ot_interna, "tareas": []})
        g["tareas"].append(t)
    presupuestos = (
        list(
            db.scalars(
                select(Presupuesto).where(Presupuesto.cliente_id == cliente.id).order_by(Presupuesto.id.desc())
            )
        )
        if cliente
        else []
    )
    return templates.TemplateResponse(
        request,
        "presupuestos/list.html",
        {
            "cliente": cliente,
            "vista": vista,
            "ots": ots,
            "n_ots": n_ots,
            "grupos": list(grupos.values()),
            "n_tareas": len(tareas),
            "presupuestos": [{"p": p, "total": _total(p)} for p in presupuestos],
            **_ctx_base(request),
        },
    )


@router.post("/presupuestos")
def crear(request: Request, tarea_id: list[int] = Form(default=[]), db: Session = Depends(get_db)):
    if not tarea_id:
        raise HTTPException(422, "Tildá al menos una tarea para armar el presupuesto.")
    tareas = list(
        db.scalars(
            select(Tarea).where(Tarea.id.in_(tarea_id)).options(joinedload(Tarea.ot_interna)).order_by(Tarea.id)
        ).unique()
    )
    if len(tareas) != len(set(tarea_id)):
        raise HTTPException(404, "Alguna de las tareas no existe.")
    if any(t.ot_interna is None for t in tareas) or len({t.ot_interna.cliente_id for t in tareas}) != 1:
        raise HTTPException(422, "Las tareas de un presupuesto tienen que ser del mismo anunciante.")
    cliente_id = tareas[0].ot_interna.cliente_id
    disponibles = {t.id for t in _tareas_para_presupuestar(db, cliente_id)}
    if any(t.id not in disponibles for t in tareas):
        raise HTTPException(409, "Alguna tarea ya no está lista para presupuestar (otro presupuesto o cambió su estado).")
    p = Presupuesto(cliente_id=cliente_id, creado_por_id=request.session.get("user_id"))
    for orden, t in enumerate(tareas):
        p.items.append(
            PresupuestoItem(
                tarea_id=t.id,
                orden=orden,
                descripcion=t.detalle,
                links_trabajos=normalizar_links(t.link_drive),
            )
        )
    db.add(p)
    db.commit()
    return RedirectResponse(f"/presupuestos/{p.id}", status_code=303)


def _render_detalle(request: Request, db: Session, p: Presupuesto, error: str | None = None):
    clientes_odoo: list[dict] = []
    aviso_odoo: str | None = None
    if p.estado == EstadoPresupuesto.BORRADOR and p.cliente.odoo_partner_id is None:
        try:
            clientes_odoo = odoo_client.listar_clientes()
        except odoo_client.OdooError as exc:
            aviso_odoo = str(exc)
    return templates.TemplateResponse(
        request,
        "presupuestos/detalle.html",
        {
            "p": p,
            "total": _total(p),
            "editable": p.estado == EstadoPresupuesto.BORRADOR,
            "clientes_odoo": clientes_odoo,
            "aviso_odoo": aviso_odoo,
            "error": error,
            "links_de": _links_de,
            "odoo_url": settings.odoo_url.rstrip("/"),
            **_ctx_base(request),
        },
        status_code=422 if error else 200,
    )


@router.get("/presupuestos/{presupuesto_id}")
def detalle(presupuesto_id: int, request: Request, db: Session = Depends(get_db)):
    return _render_detalle(request, db, _presupuesto_o_404(db, presupuesto_id))


@router.post("/presupuestos/{presupuesto_id}")
def guardar(
    presupuesto_id: int,
    request: Request,
    db: Session = Depends(get_db),
    accion: str = Form("guardar"),
    titulo: str = Form(""),
    notas: str = Form(""),
    odoo_partner_id: str = Form(""),
    item_id: list[int] = Form(default=[]),
    descripcion: list[str] = Form(default=[]),
    cantidad: list[str] = Form(default=[]),
    precio: list[str] = Form(default=[]),
    links: list[str] = Form(default=[]),
):
    p = _presupuesto_o_404(db, presupuesto_id)
    if p.estado != EstadoPresupuesto.BORRADOR:
        raise HTTPException(409, "El presupuesto ya está en Odoo: no se puede editar desde acá.")
    if not (len(item_id) == len(descripcion) == len(cantidad) == len(precio) == len(links)):
        raise HTTPException(422, "Formulario inconsistente.")

    p.titulo = titulo.strip() or None
    p.notas = notas.strip() or None
    if odoo_partner_id.strip().isdigit():
        p.cliente.odoo_partner_id = int(odoo_partner_id)
    por_id = {i.id: i for i in p.items}
    for i, iid in enumerate(item_id):
        it = por_id.get(iid)
        if it is None:
            raise HTTPException(404, "Ítem inexistente.")
        it.descripcion = descripcion[i].strip()
        it.cantidad = parsear_monto(cantidad[i], "cantidad")
        it.precio_unitario = parsear_monto(precio[i], "precio")
        it.links_trabajos = normalizar_links(links[i])

    if accion == "agregar":
        p.items.append(PresupuestoItem(orden=len(p.items), descripcion="Nuevo ítem", cantidad=1, precio_unitario=0))
    elif accion.startswith("quitar:") and accion[7:].isdigit():
        it = por_id.get(int(accion[7:]))
        if it:
            p.items.remove(it)  # delete-orphan: la tarea vuelve a quedar disponible
    elif accion == "enviar":
        error = _enviar_a_odoo(p)
        if error:
            db.commit()
            return _render_detalle(request, db, p, error)
    db.commit()
    return RedirectResponse(f"/presupuestos/{p.id}", status_code=303)


def _enviar_a_odoo(p: Presupuesto) -> str | None:
    """Crea el presupuesto en Odoo. Devuelve un mensaje de error o None si salió bien."""
    if not p.items:
        return "El presupuesto no tiene ítems."
    if any(not i.descripcion for i in p.items):
        return "Hay ítems sin descripción."
    if p.cliente.odoo_partner_id is None:
        return f"Elegí a qué cliente de Odoo corresponde {p.cliente.nombre}."
    try:
        res = odoo_client.crear_presupuesto(
            ref=f"OT-APP-{p.id}",
            partner_id=p.cliente.odoo_partner_id,
            items=[
                {
                    "descripcion": i.descripcion,
                    "cantidad": i.cantidad,
                    "precio_unitario": i.precio_unitario,
                    "links_trabajos": i.links_trabajos,
                }
                for i in p.items
            ],
            nota=p.notas,
            titulo=p.titulo,
        )
    except odoo_client.OdooError as exc:
        return f"No se pudo crear en Odoo: {exc}"
    p.estado = EstadoPresupuesto.EN_ODOO
    p.odoo_order_id = res.id
    p.odoo_name = res.name
    p.enviado_en = datetime.now(timezone.utc)
    for i in p.items:
        if i.tarea is not None:
            i.tarea.presupuestado = True
    return None


@router.post("/presupuestos/{presupuesto_id}/eliminar")
def eliminar(presupuesto_id: int, db: Session = Depends(get_db)):
    p = _presupuesto_o_404(db, presupuesto_id)
    if p.estado != EstadoPresupuesto.BORRADOR:
        raise HTTPException(409, "Solo se eliminan presupuestos en borrador.")
    db.delete(p)
    db.commit()
    return RedirectResponse("/presupuestos", status_code=303)
