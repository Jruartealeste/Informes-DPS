"""OT internas: el número de trabajo interno del equipo (2026-12-02, ot-odoo).

Es solo una guía interna, sin valor hacia afuera. Ya no hay OT de sistema de
Advertys: se sacó el alta, la asignación y los pedidos de alta."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app import cache
from app.cliente_ctx import COOKIE_CLIENTE, cliente_activo
from app.db import get_db
from app.models import (
    TITULO_OT_MAX,
    Cliente,
    OtInterna,
    Tarea,
    TareaResponsable,
    TareaTipoTarea,
)
from app.templating import templates
from app.viewmodels import desglose_facturacion_vm, ot_interna_vm


router = APIRouter(prefix="/api/ordenes-trabajo")
router_paginas = APIRouter()


def siguiente_numero_interno(db: Session, cliente: Cliente) -> str:
    """Próximo número de OT interna del cliente: cada anunciante tiene su
    propia secuencia (2026-10-14; antes era una sola para todos). Es el mayor
    número ya usado por ese cliente + 1, o su `numero_ot_inicial` si todavía
    no llegó ahí (cliente nuevo, o arranque fijado a mano)."""
    maximo = db.scalar(
        select(func.max(cast(OtInterna.numero_interno, Integer))).where(OtInterna.cliente_id == cliente.id)
    )
    return str(max((maximo or 0) + 1, cliente.numero_ot_inicial or 1))


def es_primera_ot(db: Session, cliente: Cliente) -> bool:
    """El anunciante todavía no tiene ninguna OT interna: la primera puede
    llevar el número que se quiera, y ese fija el arranque de la secuencia
    (ver _resolver_ot_interna en app/routers/tareas.py)."""
    return db.scalar(select(OtInterna.id).where(OtInterna.cliente_id == cliente.id).limit(1)) is None


@router.get("/nuevo-numero")
def nuevo_numero(request: Request, db: Session = Depends(get_db)):
    cliente = cliente_activo(request, db)
    n = siguiente_numero_interno(db, cliente)
    repetido_en = sorted(
        db.scalars(
            select(Cliente.nombre)
            .join(OtInterna, OtInterna.cliente_id == Cliente.id)
            .where(OtInterna.numero_interno == n, Cliente.id != cliente.id)
        )
    )
    return templates.TemplateResponse(
        request,
        "tareas/_campo_ot.html",
        {"ot_numero": n, "ot_generada": n, "ot_primera": es_primera_ot(db, cliente), "ot_repetido_en": repetido_en},
    )


def _cargar_ot(db: Session, numero_interno: str, cliente_id: int | None) -> OtInterna:
    """OT interna por número dentro del cliente (el número se repite entre
    anunciantes desde 2026-10-14)."""
    ot = db.scalar(
        select(OtInterna)
        .where(OtInterna.numero_interno == numero_interno, OtInterna.cliente_id == cliente_id)
        .options(
            joinedload(OtInterna.cliente),
            selectinload(OtInterna.tareas).joinedload(Tarea.ot_interna),
            selectinload(OtInterna.tareas)
            .selectinload(Tarea.tipos)
            .joinedload(TareaTipoTarea.tipo_tarea),
            selectinload(OtInterna.tareas)
            .selectinload(Tarea.responsables)
            .joinedload(TareaResponsable.responsable),
            selectinload(OtInterna.tareas).selectinload(Tarea.mails),
        )
    )
    if not ot:
        raise HTTPException(404, "OT interna no encontrada")
    return ot


def _ctx_base(request: Request) -> dict:
    return {
        "seccion_activa": "ordenes_trabajo",
        "tema": request.cookies.get("tema", "dark"),
        "densidad": request.cookies.get("densidad", "1") != "0",
    }


def ots_del_cliente(db: Session, cliente: Cliente | None) -> tuple[list[dict], int]:
    """OT internas del cliente del sidebar, listas para la pestaña "Todas las OT"
    de Presupuestos, y cuántas se ven por defecto (sin las cerradas, mismo
    criterio que el kicker)."""
    stmt = (
        select(OtInterna)
        .where(OtInterna.cliente_id == (cliente.id if cliente else None))
        .options(joinedload(OtInterna.cliente), selectinload(OtInterna.tareas))
        .order_by(cast(OtInterna.numero_interno, Integer).desc())
    )
    vms = [ot_interna_vm(ot) for ot in db.scalars(stmt).unique()]
    return vms, sum(1 for o in vms if not o["cerrada"])


@router_paginas.get("/ordenes-trabajo")
def listado_ordenes_trabajo():
    # El listado vive como pestaña de Presupuestos (2026-12-02).
    return RedirectResponse("/presupuestos?vista=ots", status_code=303)


@router_paginas.get("/ordenes-trabajo/{numero_interno}")
def detalle_orden_trabajo(numero_interno: str, request: Request, db: Session = Depends(get_db)):
    cliente = cliente_activo(request, db)
    if not db.scalar(
        select(OtInterna.id).where(OtInterna.numero_interno == numero_interno, OtInterna.cliente_id == cliente.id)
    ):
        # Link a una OT de otro anunciante (p. ej. guardado): si el número es de
        # uno solo, se cambia a ese anunciante; si se repite, no se adivina.
        otros = list(
            db.scalars(
                select(Cliente).join(OtInterna, OtInterna.cliente_id == Cliente.id)
                .where(OtInterna.numero_interno == numero_interno)
            )
        )
        if len(otros) == 1:
            resp = RedirectResponse(f"/ordenes-trabajo/{numero_interno}", status_code=303)
            resp.set_cookie(COOKIE_CLIENTE, str(otros[0].id), max_age=31536000, path="/")
            return resp
        if otros:
            raise HTTPException(
                404,
                f"La OT {numero_interno} no es de {cliente.nombre}; existe en "
                f"{', '.join(c.nombre for c in otros)}. Elegí el anunciante en el sidebar.",
            )
    ot = _cargar_ot(db, numero_interno, cliente.id)
    return templates.TemplateResponse(
        request,
        "ordenes_trabajo/detalle.html",
        {
            "ot": ot_interna_vm(ot),
            "cliente": ot.cliente.nombre,
            "desglose": desglose_facturacion_vm(ot.tareas),
            **_ctx_base(request),
        },
    )


@router_paginas.post("/ordenes-trabajo/{numero_interno}/titulo")
def editar_titulo(
    numero_interno: str,
    request: Request,
    db: Session = Depends(get_db),
    titulo: str = Form(""),
):
    """Carga o corrige el título corto de una OT interna (las anteriores al
    2026-10-14 no tienen). Es obligatorio: no se puede dejar vacío."""
    ot = _cargar_ot(db, numero_interno, cliente_activo(request, db).id)
    titulo = " ".join(titulo.split())
    if not titulo:
        raise HTTPException(422, "El título no puede quedar vacío.")
    if len(titulo) > TITULO_OT_MAX:
        raise HTTPException(422, f"El título puede tener hasta {TITULO_OT_MAX} caracteres.")
    ot.titulo = titulo
    db.commit()
    cache.invalidar_ot_numeros()
    return RedirectResponse(f"/ordenes-trabajo/{numero_interno}", status_code=303)
