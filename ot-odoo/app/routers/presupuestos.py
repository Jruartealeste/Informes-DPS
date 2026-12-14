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
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app import odoo_client, sync_odoo
from app.cliente_ctx import cliente_activo
from app.config import settings
from app.db import get_db
from app.labels import TIPO_TAREA_LABELS
from app.models import (
    EstadoFacturacion,
    EstadoOtInterna,
    EstadoPresupuesto,
    EstadoTarea,
    OtInterna,
    Presupuesto,
    PresupuestoItem,
    Tarea,
    TipoItem,
    TareaTipoTarea,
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
        .options(joinedload(Tarea.ot_interna), selectinload(Tarea.tipos).joinedload(TareaTipoTarea.tipo_tarea))
        .order_by(OtInterna.numero_interno, Tarea.id)
    )
    return list(db.scalars(stmt).unique())


def _total(p: Presupuesto) -> Decimal:
    return sum((Decimal(i.cantidad) * Decimal(i.precio_unitario) for i in p.items), Decimal("0"))


def _margen_terceros(p: Presupuesto) -> dict | None:
    """Margen conjunto de los ítems de terceros (lo único con costo conocido)."""
    terceros = [i for i in p.items if i.margen is not None]
    if not terceros:
        return None
    venta = sum((Decimal(i.importe) for i in terceros), Decimal("0"))
    margen = sum((Decimal(i.margen) for i in terceros), Decimal("0"))
    return {"venta": venta, "margen": margen, "pct": (margen / venta * 100) if venta else None}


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
    # Cuántas tareas (no anuladas) tiene cada OT en total: la ficha muestra
    # "3 de 5 listas" para que se vea qué falta terminar antes de presupuestar.
    totales = dict(
        db.execute(
            select(Tarea.ot_interna_id, func.count(Tarea.id))
            .where(
                Tarea.ot_interna_id.in_({t.ot_interna_id for t in tareas}),
                or_(Tarea.estado_tarea.is_(None), Tarea.estado_tarea != EstadoTarea.ANULADA),
            )
            .group_by(Tarea.ot_interna_id)
        ).all()
    ) if tareas else {}
    grupos: dict[int, dict] = {}
    for t in tareas:
        g = grupos.setdefault(
            t.ot_interna_id, {"ot": t.ot_interna, "tareas": [], "total_ot": totales.get(t.ot_interna_id, 0)}
        )
        g["tareas"].append(
            {
                "id": t.id,
                "detalle": t.detalle,
                "tipos": [TIPO_TAREA_LABELS.get(tt.tipo_tarea.nombre, tt.tipo_tarea.nombre) for tt in t.tipos],
                "pedido_por": t.pedido_por,
                "fecha": t.fecha_pedido.strftime("%d/%m/%y") if t.fecha_pedido else None,
                "n_links": len(_links_de(t.link_drive)),
            }
        )
    presupuestos = (
        list(
            db.scalars(
                select(Presupuesto).where(Presupuesto.cliente_id == cliente.id).order_by(Presupuesto.id.desc())
            )
        )
        if cliente
        else []
    )
    # Plan 1.6: al mirar los presupuestos se lee de Odoo si se confirmaron o facturaron.
    aviso_odoo = sync_odoo.sincronizar(presupuestos) if vista == "presupuestos" else None
    db.commit()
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
            "presupuestos": [{"p": p, "total": _total(p), "estado": sync_odoo.estado_visible(p)} for p in presupuestos],
            "aviso_odoo": aviso_odoo,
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
                ot_interna_id=t.ot_interna_id,
                orden=orden,
                descripcion=t.detalle,
                links_trabajos=normalizar_links(t.link_drive),
            )
        )
    db.add(p)
    db.commit()
    return RedirectResponse(f"/presupuestos/{p.id}", status_code=303)


def _render_detalle(request: Request, db: Session, p: Presupuesto, error: str | None = None,
                    aviso_sync: str | None = None):
    clientes_odoo: list[dict] = []
    tarifario: list[dict] = []
    proveedores: list[dict] = []
    aviso_odoo: str | None = None
    if p.estado == EstadoPresupuesto.BORRADOR:
        # Cada pedido por separado: que falle uno no deja sin los otros.
        pedidos = []
        if p.cliente.odoo_partner_id is None:
            pedidos.append(lambda: clientes_odoo.extend(odoo_client.listar_clientes()))
        pedidos.append(lambda: tarifario.extend(odoo_client.listar_tarifario()))
        pedidos.append(lambda: proveedores.extend(odoo_client.listar_proveedores()))
        for pedir in pedidos:
            try:
                pedir()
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
            "tarifario": tarifario,
            "proveedores": proveedores,
            "margen": _margen_terceros(p),
            "tipos": [(t.value, {"PROPIA": "Propia", "FEE": "Fee", "TERCEROS": "Terceros"}[t.value]) for t in TipoItem],
            "aviso_odoo": aviso_odoo,
            "error": error,
            "links_de": _links_de,
            "ots": _ots_del_cliente(db, p.cliente_id) if p.estado == EstadoPresupuesto.BORRADOR else [],
            "odoo_url": settings.odoo_url.rstrip("/"),
            "estado_odoo": sync_odoo.estado_visible(p),
            "aviso_sync": aviso_sync,
            **_ctx_base(request),
        },
        status_code=422 if error else 200,
    )


@router.get("/presupuestos/{presupuesto_id}")
def detalle(presupuesto_id: int, request: Request, db: Session = Depends(get_db)):
    p = _presupuesto_o_404(db, presupuesto_id)
    aviso = sync_odoo.sincronizar([p])  # plan 1.6: confirmado, facturado o cancelado en Odoo
    db.commit()
    return _render_detalle(request, db, p, aviso_sync=aviso)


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
    tipo: list[str] = Form(default=[]),
    articulo_id: list[str] = Form(default=[]),
    proveedor_id: list[str] = Form(default=[]),
    costo: list[str] = Form(default=[]),
    ot_interna: list[str] = Form(default=[]),
):
    p = _presupuesto_o_404(db, presupuesto_id)
    if p.estado != EstadoPresupuesto.BORRADOR:
        raise HTTPException(409, "El presupuesto ya está en Odoo: no se puede editar desde acá.")
    if not (len(item_id) == len(descripcion) == len(cantidad) == len(precio) == len(links)
            == len(tipo) == len(articulo_id) == len(proveedor_id) == len(costo) == len(ot_interna)):
        raise HTTPException(422, "Formulario inconsistente.")

    p.titulo = titulo.strip() or None
    p.notas = notas.strip() or None
    if odoo_partner_id.strip().isdigit():
        p.cliente.odoo_partner_id = int(odoo_partner_id)
    por_id = {i.id: i for i in p.items}
    catalogo = _catalogo_para_nombres()
    for i, iid in enumerate(item_id):
        it = por_id.get(iid)
        if it is None:
            raise HTTPException(404, "Ítem inexistente.")
        it.descripcion = descripcion[i].strip()
        it.cantidad = parsear_monto(cantidad[i], "cantidad")
        it.precio_unitario = parsear_monto(precio[i], "precio")
        it.links_trabajos = normalizar_links(links[i])
        _aplicar_tipo(it, tipo[i], articulo_id[i], proveedor_id[i], costo[i], catalogo)
        _aplicar_ot(db, p, it, ot_interna[i])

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


def _catalogo_para_nombres() -> dict:
    """{'articulos': {id: nombre}, 'proveedores': {id: nombre}} para guardar el
    nombre junto al id. Si Odoo no responde queda vacío y se conservan los nombres ya guardados."""
    try:
        return {
            "articulos": {a["id"]: a["name"] for a in odoo_client.listar_tarifario()},
            "proveedores": {x["id"]: x["name"] for x in odoo_client.listar_proveedores()},
        }
    except odoo_client.OdooError:
        return {"articulos": {}, "proveedores": {}}


def _a_id(valor: str) -> int | None:
    return int(valor) if valor.strip().isdigit() else None


def _aplicar_tipo(it: PresupuestoItem, tipo: str, articulo_id: str, proveedor_id: str, costo: str, catalogo: dict) -> None:
    """Deja en el ítem solo los datos que corresponden a su tipo."""
    try:
        it.tipo = TipoItem(tipo)
    except ValueError:
        raise HTTPException(422, f"Tipo de ítem inválido: {tipo!r}.")
    if it.tipo == TipoItem.PROPIA:
        nuevo = _a_id(articulo_id)
        if nuevo != it.articulo_odoo_id:
            it.articulo_nombre = None
        it.articulo_odoo_id = nuevo
        if nuevo is not None:
            it.articulo_nombre = catalogo["articulos"].get(nuevo) or it.articulo_nombre
    else:
        it.articulo_odoo_id = it.articulo_nombre = None
    if it.tipo == TipoItem.TERCEROS:
        nuevo = _a_id(proveedor_id)
        if nuevo != it.proveedor_odoo_id:
            it.proveedor_nombre = None
        it.proveedor_odoo_id = nuevo
        if nuevo is not None:
            it.proveedor_nombre = catalogo["proveedores"].get(nuevo) or it.proveedor_nombre
        it.costo_unitario = parsear_monto(costo, "costo") if costo.strip() else None
    else:
        it.proveedor_odoo_id = it.proveedor_nombre = it.costo_unitario = None


def _ots_del_cliente(db: Session, cliente_id: int) -> list[OtInterna]:
    return list(
        db.scalars(
            select(OtInterna)
            .where(OtInterna.cliente_id == cliente_id, OtInterna.estado == EstadoOtInterna.ABIERTA)
            .order_by(OtInterna.id.desc())
        )
    )


def _aplicar_ot(db: Session, p: Presupuesto, it: PresupuestoItem, valor: str) -> None:
    """OT interna del ítem: tiene que ser del mismo anunciante que el presupuesto.
    Un ítem de tarea no cambia de OT (hereda la de su tarea)."""
    if it.tarea is not None:
        it.ot_interna_id = it.tarea.ot_interna_id
        return
    nueva = _a_id(valor)
    if nueva is None:
        it.ot_interna_id = None
        return
    ot = db.get(OtInterna, nueva)
    if ot is None or ot.cliente_id != p.cliente_id:
        raise HTTPException(422, "La OT interna elegida no es del anunciante del presupuesto.")
    it.ot_interna_id = ot.id


def _enviar_a_odoo(p: Presupuesto) -> str | None:
    """Crea el presupuesto en Odoo. Devuelve un mensaje de error o None si salió bien."""
    if not p.items:
        return "El presupuesto no tiene ítems."
    if any(not i.descripcion for i in p.items):
        return "Hay ítems sin descripción."
    for n, i in enumerate(p.items, 1):
        if i.ot_interna is None:
            return f"El ítem {n} no tiene OT interna: elegí a qué OT se imputa (así Odoo calcula la rentabilidad por OT)."
        if i.tipo == TipoItem.TERCEROS and (i.proveedor_odoo_id is None or i.costo_unitario is None):
            return f"El ítem {n} es de terceros: falta elegir el proveedor y cargar el costo."
    if p.cliente.odoo_partner_id is None:
        return f"Elegí a qué cliente de Odoo corresponde {p.cliente.nombre}."
    try:
        res = odoo_client.crear_presupuesto(
            ref=odoo_client.ref_presupuesto(p.id),
            partner_id=p.cliente.odoo_partner_id,
            items=[
                {
                    "tipo": i.tipo.value,
                    "descripcion": i.descripcion,
                    "cantidad": i.cantidad,
                    "precio_unitario": i.precio_unitario,
                    "links_trabajos": i.links_trabajos,
                    "articulo_id": i.articulo_odoo_id,
                    "proveedor_id": i.proveedor_odoo_id,
                    "costo_unitario": i.costo_unitario,
                    "ot_interna": {
                        "id": i.ot_interna.id,
                        "numero": i.ot_interna.numero_interno,
                        "titulo": i.ot_interna.titulo,
                    },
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
    p.odoo_estado = "draft"
    # Una línea por ítem, en el mismo orden: así cada tarea sigue a SU línea (1.6).
    if len(res.line_ids) == len(p.items):
        for it, lid in zip(p.items, res.line_ids):
            it.odoo_line_id = lid
    for i in p.items:
        if i.tarea is not None:
            i.tarea.presupuestado = True
            # El usuario ya lo confirmó en pantalla (aviso con "Cancelar").
            if i.tarea.estado_facturacion == EstadoFacturacion.PARA_FACTURAR:
                i.tarea.estado_facturacion = EstadoFacturacion.FALTA_OK_CLIENTE
    return None


@router.post("/presupuestos/{presupuesto_id}/anular-envio")
def anular_envio(presupuesto_id: int, request: Request, db: Session = Depends(get_db)):
    """Deshace un envío por error (decidido con Javier 2026-12-14): primero
    Odoo (cancela la cotización si sigue sin confirmar); recién si anduvo, el
    presupuesto vuelve a BORRADOR y sus tareas a PARA FACTURAR."""
    p = _presupuesto_o_404(db, presupuesto_id)
    if p.estado != EstadoPresupuesto.EN_ODOO:
        raise HTTPException(409, "Solo se anula el envío de un presupuesto que está en Odoo.")
    if p.odoo_order_id is not None:
        try:
            odoo_client.anular_presupuesto(p.odoo_order_id, odoo_client.ref_presupuesto(p.id))
        except odoo_client.OdooError as exc:
            return _render_detalle(request, db, p, error=f"No se pudo anular en Odoo: {exc}")
    p.estado = EstadoPresupuesto.BORRADOR
    p.odoo_order_id = None
    p.odoo_name = None
    p.enviado_en = None
    p.odoo_estado = p.odoo_facturas = p.odoo_sincronizado_en = None
    for i in p.items:
        i.odoo_line_id = None
        i.odoo_facturado = False
        i.odoo_facturas = None
    for i in p.items:
        # Solo las que el envío movió; `presupuestado` viene del Sheet y no se toca.
        if i.tarea is not None and i.tarea.estado_facturacion == EstadoFacturacion.FALTA_OK_CLIENTE:
            i.tarea.estado_facturacion = EstadoFacturacion.PARA_FACTURAR
    db.commit()
    return RedirectResponse(f"/presupuestos/{p.id}", status_code=303)


@router.post("/presupuestos/{presupuesto_id}/eliminar")
def eliminar(presupuesto_id: int, db: Session = Depends(get_db)):
    p = _presupuesto_o_404(db, presupuesto_id)
    if p.estado != EstadoPresupuesto.BORRADOR:
        raise HTTPException(409, "Solo se eliminan presupuestos en borrador.")
    db.delete(p)
    db.commit()
    return RedirectResponse("/presupuestos", status_code=303)
