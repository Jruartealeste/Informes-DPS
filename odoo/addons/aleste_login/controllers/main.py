import logging
import os
from datetime import timedelta
from urllib.parse import quote

from odoo import SUPERUSER_ID, api, fields, http
from odoo.http import request

from odoo.addons.web.controllers.home import Home
from odoo.addons.web.controllers.session import Session

from .. import sso

_logger = logging.getLogger(__name__)


def app_url():
    return os.environ.get("ALESTE_APP_URL", "http://127.0.0.1:8130").rstrip("/")


def _destino_local(destino):
    ok = destino and destino.startswith("/") and not destino.startswith("//") and "\\" not in destino
    return destino if ok else "/odoo"


class AlesteLogin(Home):
    """Ingreso unificado: la app OT es la única puerta de entrada.

    Sin sesión, /web/login manda a la app (que hace el login con Google y vuelve
    con un token firmado a /aleste/sso). Salida para el administrador, por si la
    app está caída: /web/login?manual=1 (usuario y clave).
    """

    @http.route()
    def web_login(self, *args, **kw):
        p = request.params
        if (
            request.httprequest.method == "GET"
            and not request.session.uid
            and not p.get("manual")
            and not p.get("error")
        ):
            destino = p.get("redirect")
            sufijo = f"?next={quote(_destino_local(destino), safe='')}" if destino else ""
            return request.redirect(f"{app_url()}/odoo/ingresar{sufijo}", local=False)
        return super().web_login(*args, **kw)

    @http.route("/aleste/sso", type="http", auth="none", methods=["GET"], readonly=False)
    def sso(self, token=None, **kw):
        payload = sso.validar(token)
        if not payload or not request.db:
            _logger.warning("Ingreso unificado: token inválido o base no determinada")
            return self._rechazo("El enlace de ingreso no es válido o venció. Volvé a entrar desde la app.")
        # mismo cursor que el request: se confirma al terminar y la sesión se guarda bien
        env = api.Environment(request.env.cr, SUPERUSER_ID, {})
        jti = env["aleste.sso.jti"]
        jti.search([("create_date", "<", fields.Datetime.now() - timedelta(hours=1))]).unlink()
        if jti.search_count([("jti", "=", payload["jti"])]):
            return self._rechazo("El enlace de ingreso ya se usó. Volvé a entrar desde la app.")
        jti.create({"jti": payload["jti"]})
        usuario = env["res.users"].search(
            [("login", "=", payload["email"].strip().lower()), ("active", "=", True)], limit=1
        )
        if not usuario:
            return self._rechazo(
                f"Tu usuario ({payload['email']}) no existe en Odoo. Pedile el alta a un administrador."
            )
        credential = {"login": usuario.login, "token": token, "type": "aleste_sso"}
        request.session.authenticate(env, credential)
        return request.redirect(_destino_local(payload.get("next")))

    def _rechazo(self, mensaje):
        return request.redirect(f"/web/login?manual=1&error={quote(mensaje)}")


class AlesteSession(Session):
    @http.route("/web/session/logout", type="http", auth="none", readonly=True)
    def logout(self, redirect=None):
        # al salir de Odoo se vuelve a la app (que sigue con su propia sesión)
        request.session.logout(keep_db=True)
        return request.redirect(f"{app_url()}/", local=False)
