from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from app import odoo_client
from app.config import settings
from app.odoo_sso import destino_local, firmar

router = APIRouter()


@router.get("/odoo/ingresar")
def ingresar_a_odoo(request: Request, next: str = "/odoo"):
    """Ingreso unificado: la sesión de la app (ya exigida por el middleware)
    se pasa a Odoo con un token firmado de un solo uso."""
    if not settings.sso_odoo_secret:
        raise HTTPException(503, "Falta configurar SSO_ODOO_SECRET para entrar a Odoo desde la app.")
    try:
        odoo_client.verificar_odoo_url()  # el token abre una sesión: nunca a un host no nombrado
    except odoo_client.OdooError as exc:
        raise HTTPException(503, str(exc)) from exc
    email = request.session.get("email")
    if not email:
        return RedirectResponse("/auth/login")
    token = firmar(settings.sso_odoo_secret, email, destino_local(next))
    return RedirectResponse(f"{settings.odoo_url.rstrip('/')}/aleste/sso?{urlencode({'token': token})}")
