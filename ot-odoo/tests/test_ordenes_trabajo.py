from app.models import Cliente, EstadoFacturacion, OtInterna, Responsable, Tarea


def test_nuevo_numero_sin_ot_previas(client):
    r = client.get("/api/ordenes-trabajo/nuevo-numero")
    assert r.status_code == 200
    assert 'value="1"' in r.text


def test_nuevo_numero_toma_el_maximo_existente(client, db_session):
    cliente = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    db_session.add(OtInterna(numero_interno="4230", cliente_id=cliente.id))
    db_session.add(OtInterna(numero_interno="120", cliente_id=cliente.id))
    db_session.commit()

    r = client.get("/api/ordenes-trabajo/nuevo-numero")
    assert r.status_code == 200
    assert 'value="4231"' in r.text


def test_crear_tarea_con_numero_autogenerado(client, db_session):
    fer = db_session.query(Responsable).filter_by(nombre="fer").one()
    cliente = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    db_session.add(OtInterna(numero_interno="500", cliente_id=cliente.id))
    db_session.commit()

    numero = client.get("/api/ordenes-trabajo/nuevo-numero")
    assert 'value="501"' in numero.text

    r = client.post(
        "/tareas",
        data={
            "ot_numero": "501", "ot_titulo": "Título de prueba",
            "detalle": "Tarea con OT autogenerada",
            "fecha_pedido": "2026-08-01",
            "tipos": "diseño",
            "presupuestado": "no", "responsable_ids": str(fer.id),
        },
    )
    assert r.status_code == 200

    ot = db_session.query(OtInterna).filter_by(numero_interno="501").one()
    assert ot.cliente.nombre == "ALUAR"


def test_listado_ordenes_trabajo(client, db_session):
    cliente = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    ot = OtInterna(numero_interno="700", cliente_id=cliente.id)
    db_session.add(ot)
    db_session.flush()
    db_session.add(Tarea(ot_interna_id=ot.id, detalle="Tarea de prueba"))
    db_session.commit()

    r = client.get("/ordenes-trabajo")
    assert r.status_code == 200
    assert "OT 700" in r.text


def test_detalle_orden_trabajo(client, db_session):
    cliente = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    ot = OtInterna(numero_interno="701", cliente_id=cliente.id)
    db_session.add(ot)
    db_session.flush()
    db_session.add(
        Tarea(
            ot_interna_id=ot.id,
            detalle="Diseño de pieza",
            estado_facturacion=EstadoFacturacion.FACTURADO,
        )
    )
    db_session.commit()

    r = client.get("/ordenes-trabajo/701")
    assert r.status_code == 200
    assert "Diseño de pieza" in r.text
    assert "OT de sistema" not in r.text  # ya no hay OT de Advertys
    assert "1/1" in r.text


def test_detalle_orden_trabajo_inexistente(client):
    r = client.get("/ordenes-trabajo/99999")
    assert r.status_code == 404


def _dos_ots(db_session, a="810", b="811"):
    cliente = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    ots = [OtInterna(numero_interno=n, cliente_id=cliente.id) for n in (a, b)]
    db_session.add_all(ots)
    db_session.commit()
    return ots


def test_listado_muestra_solo_las_ot_del_cliente_del_sidebar(client, db_session):
    _dos_ots(db_session)
    otro = Cliente(nombre="FAA")
    db_session.add(otro)
    db_session.flush()
    db_session.add(OtInterna(numero_interno="920", cliente_id=otro.id))
    db_session.commit()

    html = client.get("/ordenes-trabajo").text  # sin cookie: ALUAR
    assert "OT 810" in html and "OT 920" not in html

    client.cookies.set("cliente_id", str(otro.id))
    try:
        html = client.get("/ordenes-trabajo").text
    finally:
        client.cookies.delete("cliente_id")
    assert "OT 920" in html and "OT 810" not in html
    assert 'Todas las OT <span class="presup-tab__n">1</span>' in html


def test_listado_semaforo_de_facturacion_de_las_tareas(client, db_session):
    cliente = db_session.query(Cliente).filter_by(nombre="ALUAR").one()
    ot = OtInterna(numero_interno="710", cliente_id=cliente.id)
    db_session.add(ot)
    db_session.flush()
    db_session.add_all([
        Tarea(ot_interna_id=ot.id, detalle="a", estado_facturacion=EstadoFacturacion.PARA_FACTURAR),
        Tarea(ot_interna_id=ot.id, detalle="b", estado_facturacion=EstadoFacturacion.PARA_FACTURAR),
        Tarea(ot_interna_id=ot.id, detalle="c", estado_facturacion=EstadoFacturacion.FACTURADO),
    ])
    db_session.commit()

    html = client.get("/ordenes-trabajo").text
    # Un punto por estado presente, sin columna de estado propio de la OT.
    assert 'title="2 tareas para facturar"' in html
    assert 'title="1 tarea facturado"' in html
