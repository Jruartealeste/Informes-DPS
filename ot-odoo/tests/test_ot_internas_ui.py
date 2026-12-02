from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "public" / "static" / "css" / "app.css"


def test_listado_sin_nada_de_advertys(client):
    html = client.get("/ordenes-trabajo").text
    assert "OT de sistema" not in html and "Advertys" not in html
    assert "form-asignar-lote" not in html and "/ordenes-trabajo/solicitudes" not in html


def test_tiene_buscador_y_filtros(client):
    html = client.get("/ordenes-trabajo").text
    for id_ in ("filtro-q", "filtro-estado", "filtro-cerradas"):
        assert f'id="{id_}"' in html


def test_tabla_de_ot_internas_ocupa_todo_el_ancho():
    css = CSS.read_text(encoding="utf-8")
    bloque = css.split(".table-card--ot-list {")[1].split("}")[0]
    assert "max-width" not in bloque
