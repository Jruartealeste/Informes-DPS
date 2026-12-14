import base64
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs, urlparse

from app.config import settings
from app.odoo_sso import destino_local, firmar

SECRETO = "secreto-de-prueba"


def _decodificar(token: str, secreto: str):
    cuerpo, firma = token.split(".")
    esperada = hmac.new(secreto.encode(), cuerpo.encode(), hashlib.sha256).hexdigest()
    assert hmac.compare_digest(firma, esperada)
    return json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))


def test_token_firmado_vence_y_no_se_repite():
    t1 = firmar(SECRETO, "a@aleste.ar", "/odoo", ahora=1000)
    t2 = firmar(SECRETO, "a@aleste.ar", "/odoo", ahora=1000)
    p1, p2 = _decodificar(t1, SECRETO), _decodificar(t2, SECRETO)
    assert p1["email"] == "a@aleste.ar" and p1["exp"] == 1060
    assert p1["jti"] != p2["jti"]


def test_destino_solo_local():
    assert destino_local("/odoo/action-1") == "/odoo/action-1"
    for malo in ("//evil.com", "https://evil.com", r"\evil", ""):
        assert destino_local(malo) == "/odoo"


def test_ingresar_redirige_a_odoo_con_token(client, monkeypatch):
    monkeypatch.setattr(settings, "sso_odoo_secret", SECRETO)
    resp = client.get("/odoo/ingresar?next=/odoo/action-9", follow_redirects=False)
    assert resp.status_code in (302, 307)
    url = urlparse(resp.headers["location"])
    assert url.path == "/aleste/sso"
    payload = _decodificar(parse_qs(url.query)["token"][0], SECRETO)
    assert payload["next"] == "/odoo/action-9"
    assert payload["exp"] > time.time()
    assert payload["email"]


def test_ingresar_no_manda_el_token_a_un_odoo_no_permitido(client, monkeypatch):
    monkeypatch.setattr(settings, "sso_odoo_secret", SECRETO)
    monkeypatch.setattr(settings, "odoo_url", "https://odoo.trucho.com")
    monkeypatch.setattr(settings, "odoo_hosts_permitidos", "odoo.aleste.ar")
    resp = client.get("/odoo/ingresar", follow_redirects=False)
    assert resp.status_code == 503
    assert "location" not in resp.headers


def test_ingresar_sin_secreto_da_503(client, monkeypatch):
    monkeypatch.setattr(settings, "sso_odoo_secret", None)
    assert client.get("/odoo/ingresar", follow_redirects=False).status_code == 503


def test_ingresar_sin_sesion_va_al_login(client_anonimo, monkeypatch):
    monkeypatch.setattr(settings, "sso_odoo_secret", SECRETO)
    resp = client_anonimo.get("/odoo/ingresar", follow_redirects=False)
    assert resp.headers["location"].startswith("/auth/login")


def test_validador_de_odoo_acepta_lo_que_firma_la_app(monkeypatch):
    """El formato vive en dos lugares (app y addon de Odoo): que no se desfasen."""
    import importlib.util
    from pathlib import Path

    ruta = Path(__file__).resolve().parents[2] / "odoo" / "addons" / "aleste_login" / "sso.py"
    spec = importlib.util.spec_from_file_location("aleste_sso", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    monkeypatch.setenv("ALESTE_SSO_SECRET", SECRETO)
    payload = modulo.validar(firmar(SECRETO, "a@aleste.ar", "/odoo/x"))
    assert payload["email"] == "a@aleste.ar" and payload["next"] == "/odoo/x"
    assert modulo.validar(firmar("otro-secreto", "a@aleste.ar", "/odoo")) is None
    assert modulo.validar(firmar(SECRETO, "a@aleste.ar", "/odoo", ahora=1)) is None  # vencido
    assert modulo.validar(firmar(SECRETO, "a@aleste.ar", "/odoo") + "0") is None  # firma alterada


def test_sin_sesion_el_login_conserva_el_destino_con_query(client_anonimo):
    resp = client_anonimo.get("/odoo/ingresar?next=/odoo/action-9", follow_redirects=False)
    assert resp.headers["location"] == "/auth/login?next=%2Fodoo%2Fingresar%3Fnext%3D%2Fodoo%2Faction-9"


def test_login_google_solo_acepta_destinos_locales(client_anonimo):
    from app.routers.auth_routes import _destino_local

    assert _destino_local("//evil.com") == "/tareas"
    assert _destino_local("https://evil.com") == "/tareas"
    assert _destino_local("/odoo/ingresar?next=/x") == "/odoo/ingresar?next=/x"
