"""Presupuestos desde tareas listas para facturar + envío a Odoo (2026-12-02).

Odoo se simula: nunca se llama a la API real en los tests."""
import re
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


ESTADO_PEDIDOS_REAL = odoo_client.estado_pedidos
TARIFARIO = [{"id": 501, "name": "Diseño gráfico - pieza simple", "code": "TAR-001", "price": 120000.0}]
PROVEEDORES = [{"id": 77, "name": "Productora Sur SRL", "vat": "30111111113"}]


@pytest.fixture(autouse=True)
def catalogo_de_odoo(monkeypatch):
    monkeypatch.setattr(odoo_client, "listar_tarifario", lambda: TARIFARIO)
    monkeypatch.setattr(odoo_client, "listar_proveedores", lambda: PROVEEDORES)
    monkeypatch.setattr(odoo_client, "listar_clientes", lambda *a, **k: [])
    # Plan 1.6: por defecto Odoo dice "sigue en borrador, sin facturas".
    monkeypatch.setattr(
        odoo_client, "estado_pedidos",
        lambda ids, **k: {i: odoo_client.EstadoPedido("draft", [], []) for i in ids},
    )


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
        "tipo": ["PROPIA" for _ in p.items],
        "articulo_id": ["" for _ in p.items],
        "proveedor_id": ["" for _ in p.items],
        "costo": ["" for _ in p.items],
        "ot_interna": ["" for _ in p.items],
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
    # Al enviar, las tareas pasan a FALTA OK CLIENTE (el aviso con "Cancelar" es en pantalla).
    assert all(i.tarea.estado_facturacion == EstadoFacturacion.FALTA_OK_CLIENTE for i in p.items)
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
    # Si Odoo falla, las tareas siguen PARA FACTURAR.
    assert db_session.get(Tarea, tareas[0].id).estado_facturacion == EstadoFacturacion.PARA_FACTURAR


def test_boton_enviar_avisa_que_las_tareas_cambian_de_estado(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id, tareas[1].id])
    html = client.get(f"/presupuestos/{p.id}").text
    assert "las 2 tareas pasan a FALTA OK CLIENTE" in html and "confirm(this.dataset.aviso)" in html


def test_eliminar_borrador_libera_las_tareas(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    assert client.post(f"/presupuestos/{p.id}/eliminar", follow_redirects=False).status_code == 303
    assert db_session.query(Presupuesto).count() == 0
    assert "Video" in client.get("/presupuestos").text


def test_odoo_client_se_niega_a_hablar_con_un_odoo_remoto(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "odoo_url", "https://erp.ejemplo.com")
    monkeypatch.setattr(settings, "odoo_api_key", "k")
    monkeypatch.setattr(settings, "odoo_hosts_permitidos", "odoo.aleste.ar")
    with pytest.raises(odoo_client.OdooError, match="no está en ODOO_HOSTS_PERMITIDOS"):
        odoo_client._llamar("res.partner", "search", domain=[])


def test_odoo_client_acepta_un_host_permitido_solo_por_https(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "odoo_hosts_permitidos", " Odoo.Aleste.ar ,otro.ejemplo.com")
    monkeypatch.setattr(settings, "odoo_url", "http://odoo.aleste.ar")
    with pytest.raises(odoo_client.OdooError, match="solo por https"):
        odoo_client.verificar_odoo_url()
    monkeypatch.setattr(settings, "odoo_url", "https://odoo.aleste.ar")
    odoo_client.verificar_odoo_url()
    monkeypatch.setattr(settings, "odoo_url", "http://localhost:8069")
    odoo_client.verificar_odoo_url()


def test_enter_en_un_campo_guarda_y_no_quita_el_primer_item(client, db_session, tareas):
    # El primer botón de submit es el que dispara Enter: tiene que ser "guardar".
    p = _armar(client, db_session, [tareas[0].id, tareas[1].id])
    html = client.get(f"/presupuestos/{p.id}").text
    import re

    primero = re.search(r'<button[^>]*name="accion"[^>]*value="([^"]+)"', html)
    assert primero.group(1) == "guardar"


def test_item_propia_toma_articulo_del_tarifario_y_precio_modificable(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    client.post(f"/presupuestos/{p.id}", data=_form(p, articulo_id=["501"], precio=["99.000,00"]))
    db_session.expire_all()
    it = db_session.get(Presupuesto, p.id).items[0]
    assert (it.articulo_odoo_id, it.articulo_nombre) == (501, "Diseño gráfico - pieza simple")
    assert it.precio_unitario == Decimal("99000.00")  # el precio del tarifario se pudo cambiar
    assert it.margen is None  # propias: sin costo cargado, no hay margen


def test_item_terceros_calcula_margen_por_item_y_total(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id, tareas[1].id])
    data = _form(p, tipo=["TERCEROS", "PROPIA"], proveedor_id=["77", ""], costo=["80.000", ""],
                 precio=["100.000", "50.000"], cantidad=["2", "1"])
    client.post(f"/presupuestos/{p.id}", data=data)
    db_session.expire_all()
    p = db_session.get(Presupuesto, p.id)
    t, propia = p.items
    assert (t.proveedor_odoo_id, t.proveedor_nombre) == (77, "Productora Sur SRL")
    assert t.margen == Decimal("40000.00")            # (100.000 - 80.000) x 2
    assert round(t.margen_pct, 2) == Decimal("20.00")  # sobre el precio de venta
    assert propia.margen is None
    html = client.get(f"/presupuestos/{p.id}").text
    assert "Margen de terceros" in html


def test_cambiar_de_tipo_limpia_los_datos_que_ya_no_corresponden(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    client.post(f"/presupuestos/{p.id}", data=_form(p, tipo=["TERCEROS"], proveedor_id=["77"], costo=["10"]))
    client.post(f"/presupuestos/{p.id}", data=_form(p, tipo=["FEE"]))
    db_session.expire_all()
    it = db_session.get(Presupuesto, p.id).items[0]
    assert it.tipo.value == "FEE"
    assert it.proveedor_odoo_id is None and it.costo_unitario is None and it.articulo_odoo_id is None


def test_enviar_item_de_terceros_sin_proveedor_o_costo_no_llama_a_odoo(client, db_session, tareas, monkeypatch):
    llamado = []
    monkeypatch.setattr(odoo_client, "crear_presupuesto", lambda **k: llamado.append(k))
    p = _armar(client, db_session, [tareas[0].id])
    db_session.get(Cliente, p.cliente_id).odoo_partner_id = 9
    db_session.commit()
    r = client.post(f"/presupuestos/{p.id}", data=_form(p, accion="enviar", tipo=["TERCEROS"], proveedor_id=["77"]))
    assert r.status_code == 422 and "es de terceros: falta elegir el proveedor y cargar el costo" in r.text
    assert not llamado


def test_enviar_manda_tipo_articulo_proveedor_y_costo_a_odoo(client, db_session, tareas, monkeypatch):
    recibido = {}

    def falso(**k):
        recibido.update(k)
        return odoo_client.PresupuestoOdoo(id=5, name="S00005", creado=True)

    monkeypatch.setattr(odoo_client, "crear_presupuesto", falso)
    p = _armar(client, db_session, [tareas[0].id, tareas[1].id])
    data = _form(p, accion="enviar", odoo_partner_id="9", tipo=["PROPIA", "TERCEROS"], articulo_id=["501", ""],
                 proveedor_id=["", "77"], costo=["", "80000"], precio=["120000", "100000"])
    assert client.post(f"/presupuestos/{p.id}", data=data, follow_redirects=False).status_code == 303
    propia, terceros = recibido["items"]
    assert (propia["tipo"], propia["articulo_id"]) == ("PROPIA", 501)
    assert (terceros["tipo"], terceros["proveedor_id"], terceros["costo_unitario"]) == ("TERCEROS", 77, Decimal("80000.00"))


def test_linea_de_odoo_usa_producto_costo_y_proveedor_segun_el_tipo(monkeypatch):
    monkeypatch.setattr(odoo_client, "_producto", lambda ref: {"SRV-TERCEROS": 11, "SRV-FEE": 12, "SRV-AGENCIA": 13}[ref])
    base = {"descripcion": "x", "cantidad": 1, "precio_unitario": 100, "links_trabajos": None}
    t = odoo_client._linea({**base, "tipo": "TERCEROS", "proveedor_id": 77, "costo_unitario": 80})
    assert (t["product_id"], t["purchase_price"], t["aleste_proveedor_id"], t["aleste_tipo"]) == (11, 80.0, 77, "terceros")
    assert odoo_client._linea({**base, "tipo": "FEE"})["product_id"] == 12
    assert odoo_client._linea({**base, "tipo": "PROPIA", "articulo_id": 501})["product_id"] == 501
    assert odoo_client._linea({**base, "tipo": "PROPIA"})["product_id"] == 13  # sin artículo: producto genérico
    assert "purchase_price" not in odoo_client._linea({**base, "tipo": "FEE"})


def test_opciones_del_tarifario_no_usan_el_atributo_del_campo_de_precio(client, db_session, tareas):
    # Regresión: las <option> llevaban data-precio, el mismo atributo con el que el JS
    # busca el input de precio, y el precio de lista se escribía sobre una opción.
    p = _armar(client, db_session, [tareas[0].id])
    html = client.get(f"/presupuestos/{p.id}").text
    assert 'data-lista="120000.0"' in html
    assert not re.search(r"<option[^>]*data-precio", html)
    assert len(re.findall(r"<input[^>]*data-precio", html)) == 1


# --- OT interna por ítem = cuenta analítica en Odoo (2.2, 2026-12-09) ---

def test_los_items_de_tarea_heredan_la_ot_interna(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id, tareas[1].id])
    assert [i.ot_interna_id for i in p.items] == [tareas[0].ot_interna_id] * 2


def test_enviar_manda_la_ot_interna_de_cada_item(client, db_session, tareas, monkeypatch):
    recibido = {}
    monkeypatch.setattr(
        odoo_client, "crear_presupuesto",
        lambda **k: recibido.update(k) or odoo_client.PresupuestoOdoo(id=5, name="S5", creado=True),
    )
    p = _armar(client, db_session, [tareas[0].id])
    r = client.post(f"/presupuestos/{p.id}", data=_form(p, accion="enviar", odoo_partner_id="9"), follow_redirects=False)
    assert r.status_code == 303
    ot = recibido["items"][0]["ot_interna"]
    assert ot == {"id": tareas[0].ot_interna_id, "numero": "200", "titulo": "OT 200"}


def test_item_suelto_sin_ot_interna_no_se_envia(client, db_session, tareas, monkeypatch):
    llamado = []
    monkeypatch.setattr(odoo_client, "crear_presupuesto", lambda **k: llamado.append(k))
    p = _armar(client, db_session, [tareas[0].id])
    client.post(f"/presupuestos/{p.id}", data=_form(p, accion="agregar"))
    db_session.expire_all()
    p = db_session.get(Presupuesto, p.id)
    r = client.post(f"/presupuestos/{p.id}", data=_form(p, accion="enviar", odoo_partner_id="9", precio=["1", "1"]))
    assert r.status_code == 422 and "no tiene OT interna" in r.text and not llamado


def test_item_suelto_acepta_ot_del_mismo_anunciante_y_rechaza_otra(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    client.post(f"/presupuestos/{p.id}", data=_form(p, accion="agregar"))
    db_session.expire_all()
    p = db_session.get(Presupuesto, p.id)
    ot_aluar = tareas[0].ot_interna_id
    ot_fate = tareas[4].ot_interna_id
    ok = client.post(f"/presupuestos/{p.id}", data=_form(p, ot_interna=["", str(ot_aluar)], precio=["1", "1"]))
    assert ok.status_code in (200, 303)
    db_session.expire_all()
    assert db_session.get(Presupuesto, p.id).items[1].ot_interna_id == ot_aluar
    mal = client.post(f"/presupuestos/{p.id}", data=_form(p, ot_interna=["", str(ot_fate)], precio=["1", "1"]))
    assert mal.status_code == 422


def test_cuenta_analitica_se_crea_una_vez_por_ot_y_va_en_la_linea(monkeypatch):
    llamadas = []
    monkeypatch.setattr(odoo_client, "limpiar_cache", odoo_client.limpiar_cache)
    odoo_client.limpiar_cache()

    def falso(modelo, metodo, **p):
        llamadas.append((modelo, metodo))
        if (modelo, metodo) == ("sale.order", "search_read"):
            return []
        if (modelo, metodo) == ("account.analytic.account", "search"):
            return []
        if (modelo, metodo) == ("account.analytic.plan", "search"):
            return [3]
        if (modelo, metodo) == ("account.analytic.account", "create"):
            falso.vals = p["vals_list"][0]
            return [41]
        if (modelo, metodo) == ("sale.order", "create"):
            falso.orden = p["vals_list"][0]
            return [9]
        if (modelo, metodo) == ("sale.order", "read"):
            return [{"name": "S00009"}]
        if (modelo, metodo) == ("sale.order.line", "search_read"):
            return [{"id": 100}, {"id": 101}]
        raise AssertionError((modelo, metodo))

    monkeypatch.setattr(odoo_client, "_llamar", falso)
    monkeypatch.setattr(odoo_client, "_producto", lambda ref: 13)
    ot = {"id": 7, "numero": "4162", "titulo": "Campaña"}
    base = {"tipo": "PROPIA", "descripcion": "x", "cantidad": 1, "precio_unitario": 1, "ot_interna": ot}
    res = odoo_client.crear_presupuesto("OT-APP-1", 5, [base, dict(base)])
    assert res.line_ids == [100, 101]
    assert [c for c in llamadas if c == ("account.analytic.account", "create")] == [("account.analytic.account", "create")]
    assert falso.vals["aleste_ref"] == "OT-INT-7" and falso.vals["plan_id"] == 3 and falso.vals["partner_id"] == 5
    assert falso.vals["name"] == "OT 4162 - Campaña"
    assert all(l[2]["analytic_distribution"] == {"41": 100} for l in falso.orden["order_line"])


def test_cuenta_analitica_existente_no_se_duplica(monkeypatch):
    def falso(modelo, metodo, **p):
        assert (modelo, metodo) == ("account.analytic.account", "search")
        assert p["context"] == {"active_test": False}  # también encuentra las archivadas
        return [88]

    monkeypatch.setattr(odoo_client, "_llamar", falso)
    assert odoo_client.cuenta_analitica_ot({"id": 7, "numero": "1", "titulo": None}) == 88


def test_enviar_usa_el_prefijo_de_referencias(client, db_session, tareas, monkeypatch):
    # Dos bases de la app contra un mismo Odoo: sin prefijo, el P-1 de una
    # reusaría el OT-APP-1 de la otra (crear_presupuesto es idempotente por ref).
    from app.config import settings

    recibido = {}

    def falso(**k):
        recibido.update(k)
        return odoo_client.PresupuestoOdoo(id=77, name="S00077", creado=True)

    monkeypatch.setattr(settings, "odoo_ref_prefijo", "NEON-")
    monkeypatch.setattr(odoo_client, "crear_presupuesto", falso)
    monkeypatch.setattr(odoo_client, "listar_clientes", lambda *a, **k: [{"id": 9, "name": "ALUAR SA", "vat": "30"}])
    p = _armar(client, db_session, [tareas[0].id])
    data = _form(p, accion="enviar", odoo_partner_id="9", precio=["100"], cantidad=["1"], links=[""])
    r = client.post(f"/presupuestos/{p.id}", data=data, follow_redirects=False)
    assert r.status_code == 303
    assert recibido["ref"] == f"NEON-OT-APP-{p.id}"


def test_cuenta_analitica_usa_el_prefijo_de_referencias(monkeypatch):
    from app.config import settings

    buscado = {}

    def falso(modelo, metodo, **p):
        if (modelo, metodo) == ("account.analytic.account", "search"):
            buscado["dominio"] = p["domain"]
            return [41]
        raise AssertionError((modelo, metodo))

    monkeypatch.setattr(settings, "odoo_ref_prefijo", "NEON-")
    monkeypatch.setattr(odoo_client, "_llamar", falso)
    assert odoo_client.cuenta_analitica_ot({"id": 9, "numero": "4173", "titulo": None}) == 41
    assert buscado["dominio"] == [["aleste_ref", "=", "NEON-OT-INT-9"]]


# --- Anular un envío por error (2026-12-14) ---

def _enviar(client, db_session, tareas, monkeypatch, order_id=77):
    def falso(**k):
        falso.llamadas += 1
        return odoo_client.PresupuestoOdoo(id=order_id + falso.llamadas - 1, name=f"S{order_id + falso.llamadas - 1:05d}", creado=True)

    falso.llamadas = 0
    monkeypatch.setattr(odoo_client, "crear_presupuesto", falso)
    monkeypatch.setattr(odoo_client, "listar_clientes", lambda *a, **k: [{"id": 9, "name": "ALUAR SA", "vat": "30"}])
    p = _armar(client, db_session, [tareas[0].id])
    data = _form(p, accion="enviar", odoo_partner_id="9", precio=["100"], cantidad=["1"], links=[""])
    assert client.post(f"/presupuestos/{p.id}", data=data, follow_redirects=False).status_code == 303
    return p.id, falso


def test_anular_envio_vuelve_a_borrador_y_libera_las_tareas(client, db_session, tareas, monkeypatch):
    pid, crear = _enviar(client, db_session, tareas, monkeypatch)
    assert f'action="/presupuestos/{pid}/anular-envio"' in client.get(f"/presupuestos/{pid}").text
    anulados = []
    monkeypatch.setattr(odoo_client, "anular_presupuesto", lambda order_id, ref: anulados.append((order_id, ref)))
    r = client.post(f"/presupuestos/{pid}/anular-envio", follow_redirects=False)
    assert r.status_code == 303
    assert anulados == [(77, f"OT-APP-{pid}")]
    db_session.expire_all()
    p = db_session.get(Presupuesto, pid)
    assert p.estado == EstadoPresupuesto.BORRADOR
    assert p.odoo_order_id is None and p.odoo_name is None and p.enviado_en is None
    assert p.items[0].tarea.estado_facturacion == EstadoFacturacion.PARA_FACTURAR

    # Se puede volver a enviar y crea otro pedido en Odoo.
    p = db_session.get(Presupuesto, pid)
    data = _form(p, accion="enviar", odoo_partner_id="9", precio=["100"], cantidad=["1"], links=[""])
    assert client.post(f"/presupuestos/{pid}", data=data, follow_redirects=False).status_code == 303
    assert crear.llamadas == 2
    db_session.expire_all()
    assert db_session.get(Presupuesto, pid).odoo_order_id == 78


def test_anular_envio_rechazado_por_odoo_no_cambia_nada(client, db_session, tareas, monkeypatch):
    pid, _ = _enviar(client, db_session, tareas, monkeypatch)

    def rechaza(order_id, ref):
        raise odoo_client.OdooError("Odoo respondió 422: S00077 ya está confirmado en Odoo: anulalo desde Odoo.")

    monkeypatch.setattr(odoo_client, "anular_presupuesto", rechaza)
    r = client.post(f"/presupuestos/{pid}/anular-envio")
    assert r.status_code == 422 and "ya está confirmado" in r.text
    db_session.expire_all()
    p = db_session.get(Presupuesto, pid)
    assert p.estado == EstadoPresupuesto.EN_ODOO and p.odoo_order_id == 77
    assert p.items[0].tarea.estado_facturacion == EstadoFacturacion.FALTA_OK_CLIENTE


def test_anular_envio_de_un_borrador_da_409(client, db_session, tareas):
    p = _armar(client, db_session, [tareas[0].id])
    assert client.post(f"/presupuestos/{p.id}/anular-envio").status_code == 409


@pytest.mark.parametrize(
    "en_odoo, espera_llamada",
    [
        ([], False),  # ya no existe en Odoo
        ([{"id": 5, "state": "cancel", "aleste_ref": False}], False),  # ya anulado (reintento)
        ([{"id": 5, "state": "draft", "aleste_ref": "OT-APP-3"}], True),
        ([{"id": 5, "state": "cancel", "aleste_ref": "OT-APP-3"}], True),  # lo canceló una persona: liberar la ref
    ],
)
def test_odoo_client_anular_es_idempotente(monkeypatch, en_odoo, espera_llamada):
    llamadas = []

    def falso(modelo, metodo, **p):
        llamadas.append(metodo)
        if metodo == "search_read":
            return en_odoo
        assert metodo == "aleste_anular_desde_app" and p == {"ids": [5], "ref": "OT-APP-3"}
        return True

    monkeypatch.setattr(odoo_client, "_llamar", falso)
    odoo_client.anular_presupuesto(5, "OT-APP-3")
    assert ("aleste_anular_desde_app" in llamadas) == espera_llamada


# --- Lo que vuelve de Odoo: confirmado, facturado, cancelado (plan 1.6, 2026-12-14) ---

L = odoo_client.LineaOdoo


def _enviar_tres(client, db_session, tareas, monkeypatch, line_ids=(901, 902)):
    """Envía un presupuesto con las 2 tareas de ALUAR; Odoo devuelve sus líneas."""
    monkeypatch.setattr(
        odoo_client, "crear_presupuesto",
        lambda **k: odoo_client.PresupuestoOdoo(id=77, name="S00077", creado=True, line_ids=list(line_ids)),
    )
    monkeypatch.setattr(odoo_client, "listar_clientes", lambda *a, **k: [{"id": 9, "name": "ALUAR SA", "vat": "30"}])
    p = _armar(client, db_session, [tareas[0].id, tareas[1].id])
    data = _form(p, accion="enviar", odoo_partner_id="9", precio=["100", "50"], cantidad=["1", "2"], links=["", ""])
    assert client.post(f"/presupuestos/{p.id}", data=data, follow_redirects=False).status_code == 303
    return p.id


def _odoo_dice(monkeypatch, estado="sale", lineas=(), facturas=()):
    monkeypatch.setattr(
        odoo_client, "estado_pedidos",
        lambda ids, **k: {i: odoo_client.EstadoPedido(estado, list(lineas), list(facturas)) for i in ids},
    )


def _estados(db_session, pid):
    db_session.expire_all()
    p = db_session.get(Presupuesto, pid)
    return p, [i.tarea.estado_facturacion for i in p.items]


def test_enviar_guarda_la_linea_de_odoo_de_cada_item(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    p, _ = _estados(db_session, pid)
    assert [i.odoo_line_id for i in p.items] == [901, 902]
    assert p.odoo_estado == "draft"


def test_confirmado_sin_facturar_no_cambia_las_tareas(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    _odoo_dice(monkeypatch, "sale", [L(901, 1, 0), L(902, 2, 0)])
    html = client.get(f"/presupuestos/{pid}").text
    assert "CONFIRMADO · S00077" in html and "Confirmado por el cliente" in html
    p, estados = _estados(db_session, pid)
    assert estados == [EstadoFacturacion.FALTA_OK_CLIENTE] * 2
    assert p.odoo_sincronizado_en is not None


def test_facturacion_parcial_cierra_solo_la_tarea_de_esa_linea(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    _odoo_dice(monkeypatch, "sale", [L(901, 1, 1), L(902, 2, 1)], ["FA-A 00001-00000020"])
    html = client.get("/presupuestos?vista=presupuestos").text
    assert "FACTURADO 1/2 · S00077" in html and "FA-A 00001-00000020" in html
    p, estados = _estados(db_session, pid)
    assert estados == [EstadoFacturacion.CERRADO, EstadoFacturacion.FALTA_OK_CLIENTE]
    assert [i.odoo_facturado for i in p.items] == [True, False]
    assert p.odoo_facturas == "FA-A 00001-00000020"

    _odoo_dice(monkeypatch, "sale", [L(901, 1, 1), L(902, 2, 2)], ["FA-A 00001-00000020", "FA-A 00001-00000021"])
    assert "FACTURADO · S00077" in client.get(f"/presupuestos/{pid}").text
    _, estados = _estados(db_session, pid)
    assert estados == [EstadoFacturacion.CERRADO] * 2
    # Confirmado y facturado: Odoo no dejaría anular, así que el botón no se ofrece.
    assert "anular-envio" not in client.get(f"/presupuestos/{pid}").text


def test_nota_de_credito_no_reabre_la_tarea(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    _odoo_dice(monkeypatch, "sale", [L(901, 1, 1), L(902, 2, 2)])
    client.get(f"/presupuestos/{pid}")
    # Nota de crédito posteada sobre la 901: el neto facturado vuelve a 0.
    _odoo_dice(monkeypatch, "sale", [L(901, 1, 0), L(902, 2, 2)], ["FA-A 1", "NC-A 1"])
    client.get(f"/presupuestos/{pid}")
    p, estados = _estados(db_session, pid)
    assert [i.odoo_facturado for i in p.items] == [False, True]
    assert estados == [EstadoFacturacion.CERRADO] * 2  # CERRADO no se deshace solo


def test_cancelado_en_odoo_avisa_y_no_libera_solo(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    _odoo_dice(monkeypatch, "cancel", [L(901, 1, 0), L(902, 2, 0)])
    html = client.get(f"/presupuestos/{pid}").text
    assert "CANCELADO EN ODOO" in html and "Anular envío" in html
    _, estados = _estados(db_session, pid)
    assert estados == [EstadoFacturacion.FALTA_OK_CLIENTE] * 2


def test_borrado_en_odoo(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    monkeypatch.setattr(odoo_client, "estado_pedidos", lambda ids, **k: {})
    assert "BORRADO EN ODOO" in client.get(f"/presupuestos/{pid}").text
    assert _estados(db_session, pid)[0].odoo_estado == "inexistente"


def test_odoo_caido_muestra_lo_ultimo_leido(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)

    def caido(ids, **k):
        raise odoo_client.OdooError("No se pudo conectar con Odoo (ConnectError).")

    monkeypatch.setattr(odoo_client, "estado_pedidos", caido)
    for url in (f"/presupuestos/{pid}", "/presupuestos?vista=presupuestos"):
        r = client.get(url)
        assert r.status_code == 200 and "No se pudo leer el estado en Odoo" in r.text


def test_presupuesto_viejo_sin_lineas_se_asocia_por_orden(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch, line_ids=())
    p, _ = _estados(db_session, pid)
    assert [i.odoo_line_id for i in p.items] == [None, None]
    _odoo_dice(monkeypatch, "sale", [L(5, 1, 1), L(6, 2, 0)])
    client.get(f"/presupuestos/{pid}")
    p, estados = _estados(db_session, pid)
    assert [i.odoo_line_id for i in p.items] == [5, 6]
    assert estados == [EstadoFacturacion.CERRADO, EstadoFacturacion.FALTA_OK_CLIENTE]


def test_lineas_que_no_coinciden_no_se_adivinan(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch, line_ids=())
    _odoo_dice(monkeypatch, "sale", [L(5, 1, 1), L(6, 2, 2), L(7, 1, 1)])  # alguien agregó una línea
    client.get(f"/presupuestos/{pid}")
    p, estados = _estados(db_session, pid)
    assert [i.odoo_line_id for i in p.items] == [None, None]
    assert estados == [EstadoFacturacion.FALTA_OK_CLIENTE] * 2


def test_anular_envio_limpia_lo_leido_de_odoo(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    _odoo_dice(monkeypatch, "cancel", [L(901, 1, 0), L(902, 2, 0)])
    client.get(f"/presupuestos/{pid}")
    monkeypatch.setattr(odoo_client, "anular_presupuesto", lambda order_id, ref: None)
    assert client.post(f"/presupuestos/{pid}/anular-envio", follow_redirects=False).status_code == 303
    p, estados = _estados(db_session, pid)
    assert p.odoo_estado is None and p.odoo_sincronizado_en is None
    assert [i.odoo_line_id for i in p.items] == [None, None]
    assert estados == [EstadoFacturacion.PARA_FACTURAR] * 2


def test_estado_pedidos_cuenta_solo_posteadas_y_resta_notas_de_credito(monkeypatch):
    pedidos = {}

    def falso(modelo, metodo, **k):
        pedidos[modelo] = k
        if modelo == "sale.order":
            return [{"id": 40, "state": "sale"}]
        if modelo == "sale.order.line":
            return [{"id": 65, "order_id": [40, "S00040"], "product_uom_qty": 6.0},
                    {"id": 66, "order_id": [40, "S00040"], "product_uom_qty": 1.0}]
        return [
            {"sale_line_ids": [65], "quantity": 6.0, "move_type": "out_invoice", "move_name": "FA-A 1"},
            {"sale_line_ids": [66], "quantity": 1.0, "move_type": "out_invoice", "move_name": "FA-A 1"},
            {"sale_line_ids": [66], "quantity": 1.0, "move_type": "out_refund", "move_name": "NC-A 1"},
        ]

    monkeypatch.setattr(odoo_client, "_llamar", falso)
    r = ESTADO_PEDIDOS_REAL([40, 41])
    assert set(r) == {40}  # el 41 no volvió: borrado en Odoo
    assert [(l.id, l.cantidad, l.facturada) for l in r[40].lineas] == [(65, 6.0, 6.0), (66, 1.0, 0.0)]
    assert r[40].facturas == ["FA-A 1", "NC-A 1"]
    assert [l.facturas for l in r[40].lineas] == [["FA-A 1"], ["FA-A 1", "NC-A 1"]]
    assert ["parent_state", "=", "posted"] in pedidos["account.move.line"]["domain"]


# --- La tarea muestra su presupuesto y su factura (2026-12-14) ---

def test_tareas_muestra_el_presupuesto_y_lee_odoo_al_abrir(client, db_session, tareas, monkeypatch):
    pid = _enviar_tres(client, db_session, tareas, monkeypatch)
    pedidos = []

    def odoo(ids, **k):
        pedidos.append(list(ids))
        return {i: odoo_client.EstadoPedido("sale", [L(901, 1, 1, ["FA-A 00001-00000020"]), L(902, 2, 0)],
                                            ["FA-A 00001-00000020"]) for i in ids}

    monkeypatch.setattr(odoo_client, "estado_pedidos", odoo)
    html = client.get("/tareas").text
    assert pedidos == [[77]]  # abrir Tareas leyó Odoo
    assert f'href="/presupuestos/{pid}"' in html and f">P-{pid}</a>" in html
    _, estados = _estados(db_session, pid)
    assert estados == [EstadoFacturacion.CERRADO, EstadoFacturacion.FALTA_OK_CLIENTE]

    detalle = client.get(f"/tareas/{tareas[0].id}").text
    assert f"P-{pid}" in detalle and "FACTURADO 1/2 · S00077" in detalle
    assert "FA-A 00001-00000020" in detalle
    assert "Todavía sin facturar en Odoo." in client.get(f"/tareas/{tareas[1].id}").text

    # Ya facturado completo: Tareas no vuelve a preguntarle a Odoo por ese presupuesto.
    _odoo_dice(monkeypatch, "sale", [L(901, 1, 1), L(902, 2, 2)])
    client.get("/tareas")
    pedidos.clear()
    monkeypatch.setattr(odoo_client, "estado_pedidos", odoo)
    client.get("/tareas")
    assert pedidos == []


def test_tareas_anda_aunque_odoo_no_responda(client, db_session, tareas, monkeypatch):
    _enviar_tres(client, db_session, tareas, monkeypatch)

    def caido(ids, **k):
        raise odoo_client.OdooError("No se pudo conectar con Odoo (ConnectError).")

    monkeypatch.setattr(odoo_client, "estado_pedidos", caido)
    assert client.get("/tareas").status_code == 200
