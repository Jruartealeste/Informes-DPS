"""Badges del sidebar (Tareas / Presupuestos) y el (N) del selector: cuentan lo
que muestra cada listado con sus filtros por defecto, del anunciante activo, y
dan lo mismo en todas las pantallas."""
import re

import pytest

from app.models import Cliente, EstadoFacturacion, EstadoTarea, OtInterna, Tarea


def _badges(html: str) -> tuple[int, int]:
    """(tareas visibles, tareas por presupuestar) del sidebar."""
    tareas = re.search(r'href="/tareas".*?sidebar__badge"[^>]*>(\d+)<', html, re.S)
    presup = re.search(r'href="/presupuestos".*?sidebar__badge"[^>]*>(\d+)<', html, re.S)
    return int(tareas.group(1)), int(presup.group(1))


def _ot(db, cliente, numero, *tareas):
    ot = OtInterna(numero_interno=numero, cliente_id=cliente.id, titulo=f"OT {numero}")
    db.add(ot)
    db.flush()
    for estado, fac in tareas:
        db.add(Tarea(ot_interna_id=ot.id, detalle="x", estado_tarea=estado, estado_facturacion=fac))
    return ot


@pytest.fixture
def datos(db_session):
    aluar = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    fate = Cliente(nombre="FATE")
    db_session.add(fate)
    db_session.flush()
    S = EstadoFacturacion.SIN_FACTURAR
    # ALUAR: 3 tareas visibles (una sin estado), 3 ocultas.
    _ot(db_session, aluar, "100", (EstadoTarea.EN_PROCESO, S), (None, S), (EstadoTarea.ANULADA, S))
    _ot(db_session, aluar, "101", (EstadoTarea.FINALIZADO, EstadoFacturacion.PARA_FACTURAR))
    # Cerrada: todas sus tareas ocultas -> no cuenta como OT.
    _ot(db_session, aluar, "102",
        (EstadoTarea.FINALIZADO, EstadoFacturacion.CERRADO),
        (EstadoTarea.FINALIZADO, EstadoFacturacion.NO_CORRESPONDE))
    # OT sin tareas: se ve en el listado, cuenta.
    _ot(db_session, aluar, "103")
    # Otro anunciante: no suma a ALUAR.
    _ot(db_session, fate, "500", (EstadoTarea.EN_PROCESO, S), (EstadoTarea.EN_PROCESO, S))
    db_session.commit()
    return aluar, fate


@pytest.mark.parametrize(
    "url", ["/tareas", "/ordenes-trabajo", "/ordenes-trabajo/100", "/presupuestos", "/vencimientos"]
)
def test_badges_iguales_en_todas_las_pantallas(client, datos, url):
    r = client.get(url)
    assert r.status_code == 200
    assert _badges(r.text) == (3, 1)


def test_selector_cuenta_tareas_visibles(client, datos):
    html = client.get("/tareas").text
    assert ">ALUAR (3)" in html
    assert ">FATE (2)" in html


def test_badges_siguen_al_anunciante_activo(client, datos):
    _, fate = datos
    client.cookies.set("cliente_id", str(fate.id))
    assert _badges(client.get("/presupuestos").text) == (2, 0)
