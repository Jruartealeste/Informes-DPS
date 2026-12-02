"""Presupuestos desde tareas listas para facturar + envío a Odoo (2026-12-02).

Odoo se simula: nunca se llama a la API real en los tests."""
from decimal import Decimal

import pytest

from app import odoo_client
from app.models import (
    Cliente,
    EstadoFacturacion,
    EstadoPresupuesto,
    EstadoTarea,
    OtInterna,
    Presupuesto,
    PresupuestoItem,
    Tarea,
)
from app.routers.presupuestos import normalizar_links, parsear_monto


def test_parsear_monto_formatos():
    assert parsear_monto("1.234,56") == Decimal("1234.56")
    assert parsear_monto("1234,5") == Decimal("1234.50")
    assert parsear_monto("1234.56") == Decimal("1234.56")
    assert parsear_monto("1.234.567") == Decimal("1234567.00")
    assert parsear_monto("") == Decimal("0")
    assert parsear_monto("$ 85.000") == Decimal("85000.00")


def test_parsear_monto_invalido_o_negativo():
    from fastapi import HTTPException

    for malo in ("abc", "-5"):
        with pytest.raises(HTTPException):
            parsear_monto(malo)


def test_normalizar_links_solo_http_y_sin_repetidos():
    crudo = "drive.google.com/x\njavascript:alert(1)\nhttps://a.com/b\nhttps://a.com/b\n  \ndata:text/html,x"
    assert normalizar_links(crudo) == "https://drive.google.com/x\nhttps://a.com/b"
    assert normalizar_links("javascript:alert(1)") is None
    assert normalizar_links(None) is None


@pytest.fixture
def tareas(db_session):
    aluar = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    fate = Cliente(nombre="FATE")
    db_session.add(fate)
    db_session.flush()
    ot = OtInterna(numero_interno="200", cliente_id=aluar.id, titulo="OT 200")
    ot_fate = OtInterna(numero_interno="1", cliente_id=fate.id, titulo="FATE 1")
    db_session.add_all([ot, ot_fate])
    db_session.flush()
    P, S = EstadoFacturacion.PARA_FACTURAR, EstadoFacturacion.SIN_FACTURAR
    t = [
        Tarea(ot_interna_id=ot.id, detalle="Video", estado_facturacion=P, link_drive="https://drive.google.com/v"),
        Tarea(ot_interna_id=ot.id, detalle="Diseño", estado_facturacion=P),
        Tarea(ot_interna_id=ot.id, detalle="Sin facturar", estado_facturacion=S),
        Tarea(ot_interna_id=ot.id, detalle="Anulada", estado_facturacion=P, estado_tarea=EstadoTarea.ANULADA),
        Tarea(ot_interna_id=ot_fate.id, detalle="De FATE", estado_facturacion=P),
    ]
    db_session.add_all(t)
    db_session.commit()
    return t


def test_listado_solo_para_facturar_del_anunciante_activo(client, tareas):
    html = client.get("/presupuestos").text
    assert "Video" in html and "Diseño" in html
    assert "Sin facturar" not in html and "Anulada" not in html and "De FATE" not in html


def test_pestanas_y_listado_de_ot_dentro_de_presupuestos(client, db_session, tareas):
    for vista in ("presupuestos", "ots"):
        assert 'aria-current="page"' in client.get(f"/presupuestos?vista={vista}").text
    ots = client.get("/presupuestos?vista=ots").text
    assert "OT 200" in ots and 'id="filtro-q"' in ots
    # el listado de OT ya no es una sección aparte: redirige a la pestaña
    r = client.get("/ordenes-trabajo", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/presupuestos?vista=ots"
    # el menú no tiene "OT internas" y el badge cuenta lo por presupuestar
    menu = client.get("/presupuestos").text
    assert 'href="/ordenes-trabajo"' not in menu
    assert 'title="Tareas listas para presupuestar' in menu


def test_crear_arma_items_con_detalle_y_links(client, db_session, tareas):
    r = client.post("/presupuestos", data={"tarea_id": [tareas[0].id, tareas[1].id]}, follow_redirects=False)
    assert r.status_code == 303
    p = db_session.query(Presupuesto).one()
    assert r.headers["location"] == f"/presupuestos/{p.id}"
    assert p.estado == EstadoPresupuesto.BORRADOR
    assert [i.descripcion for i in p.items] == ["Video", "Diseño"]
    assert p.items[0].links_trabajos == "https://drive.google.com/v"
    # ya no aparecen como disponibles
    assert "Video" not in client.get("/presupuestos").text


def test_crear_rechaza_mezcla_de_anunciantes_y_reuso(client, tareas):
    assert client.post("/presupuestos", data={"tarea_id": [tareas[0].id, tareas[4].id]}).status_code == 422
    assert client.post("/presupuestos", data={"tarea_id": [tareas[0].id]}).status_code == 200
    assert client.post("/presupuestos", data={"tarea_id": [tareas[0].id]}).status_code == 409
    assert client.post("/presupuestos", data={"tarea_id": [tareas[2].id]}).status_code == 409  # SIN_FACTURAR
    assert client.post("/presupuestos", data={}).status_code == 422


def _armar(client, db_session, tareas_ids):
    client.post("/presupuestos", data={"tarea_id": tareas_ids})
    return db_session.query(Presupuesto).order_by(Presupuesto.id.desc()).first()


def _form(p, **extra):
    data = {
        "accion": "guardar", "titulo": "", "notas": "", "odoo_partner_id": "",
        "item_id": [i.id for i in p.items],
        "descripcion": [i.descripcion for i in p.items],
        "cantidad": ["1" for _ in p.items],
        "precio": ["0" for _ in p.items],
        "links": ["" for _ in p.items],
    }
    data.update(extra)
    return data


def test_guardar_actualiza_items_y_normaliza_links(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    data = _form(p, titulo="Dic", notas="Gracias", cantidad=["2"], precio=["1.500,50"],
                 links=["javascript:x\ndrive.google.com/a"])
    client.post(f"/presupuestos/{p.id}", data=data, follow_redirects=False)
    db_session.expire_all()
    it = db_session.get(Presupuesto, p.id).items[0]
    assert (it.cantidad, it.precio_unitario) == (Decimal("2.00"), Decimal("1500.50"))
    assert it.links_trabajos == "https://drive.google.com/a"


def test_agregar_y_quitar_item_devuelve_la_tarea_a_la_cola(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    client.post(f"/presupuestos/{p.id}", data=_form(p, accion="agregar"))
    db_session.expire_all()
    assert len(db_session.get(Presupuesto, p.id).items) == 2
    p = db_session.get(Presupuesto, p.id)
    client.post(f"/presupuestos/{p.id}", data=_form(p, accion=f"quitar:{p.items[0].id}"))
    db_session.expire_all()
    assert db_session.query(PresupuestoItem).filter_by(tarea_id=tareas[0].id).count() == 0
    assert "Video" in client.get("/presupuestos").text


def test_enviar_sin_cliente_odoo_no_llama_a_odoo(client, db_session, tareas, monkeypatch):
    llamado = []
    monkeypatch.setattr(odoo_client, "crear_presupuesto", lambda **k: llamado.append(k))
    monkeypatch.setattr(odoo_client, "listar_clientes", lambda *a, **k: [])
    p = _armar(client, db_session, [tareas[0].id])
    r = client.post(f"/presupuestos/{p.id}", data=_form(p, accion="enviar"))
    assert r.status_code == 422 and "Elegí a qué cliente de Odoo" in r.text
    assert not llamado


def test_enviar_crea_en_odoo_y_marca_tareas(client, db_session, tareas, monkeypatch):
    recibido = {}

    def falso(**k):
        recibido.update(k)
        return odoo_client.PresupuestoOdoo(id=77, name="S00077", creado=True)

    monkeypatch.setattr(odoo_client, "crear_presupuesto", falso)
    monkeypatch.setattr(odoo_client, "listar_clientes", lambda *a, **k: [{"id": 9, "name": "ALUAR SA", "vat": "30"}])
    p = _armar(client, db_session, [tareas[0].id, tareas[1].id])
    data = _form(p, accion="enviar", odoo_partner_id="9", precio=["100", "50,5"], cantidad=["1", "2"],
                 links=["https://x.com/a", ""])
    r = client.post(f"/presupuestos/{p.id}", data=data, follow_redirects=False)
    assert r.status_code == 303
    assert recibido["partner_id"] == 9 and recibido["ref"] == f"OT-APP-{p.id}"
    assert [i["precio_unitario"] for i in recibido["items"]] == [Decimal("100.00"), Decimal("50.50")]
    assert recibido["items"][0]["links_trabajos"] == "https://x.com/a"
    db_session.expire_all()
    p = db_session.get(Presupuesto, p.id)
    assert (p.estado, p.odoo_order_id, p.odoo_name) == (EstadoPresupuesto.EN_ODOO, 77, "S00077")
    assert all(i.tarea.presupuestado for i in p.items)
    assert p.cliente.odoo_partner_id == 9
    # ya en Odoo: no se edita ni se elimina
    assert client.post(f"/presupuestos/{p.id}", data=_form(p)).status_code == 409
    assert client.post(f"/presupuestos/{p.id}/eliminar").status_code == 409


def test_error_de_odoo_deja_el_borrador_y_muestra_el_motivo(client, db_session, tareas, monkeypatch):
    def caido(**k):
        raise odoo_client.OdooError("No se pudo conectar con Odoo (ConnectError).")

    monkeypatch.setattr(odoo_client, "crear_presupuesto", caido)
    p = _armar(client, db_session, [tareas[0].id])
    db_session.get(Cliente, p.cliente_id).odoo_partner_id = 9
    db_session.commit()
    r = client.post(f"/presupuestos/{p.id}", data=_form(p, accion="enviar"))
    assert r.status_code == 422 and "No se pudo conectar con Odoo" in r.text
    db_session.expire_all()
    assert db_session.get(Presupuesto, p.id).estado == EstadoPresupuesto.BORRADOR


def test_eliminar_borrador_libera_las_tareas(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    assert client.post(f"/presupuestos/{p.id}/eliminar", follow_redirects=False).status_code == 303
    assert db_session.query(Presupuesto).count() == 0
    assert "Video" in client.get("/presupuestos").text


def test_odoo_client_se_niega_a_hablar_con_un_odoo_remoto(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "odoo_url", "https://erp.ejemplo.com")
    monkeypatch.setattr(settings, "odoo_api_key", "k")
    with pytest.raises(odoo_client.OdooError, match="solo trabaja contra un Odoo local"):
        odoo_client.listar_clientes()
