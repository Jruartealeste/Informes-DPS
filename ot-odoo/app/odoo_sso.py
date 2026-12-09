"""Token firmado para entrar a Odoo desde la app (ingreso unificado).

Formato: base64url(JSON) + "." + HMAC-SHA256 hex, con el secreto compartido
(SSO_ODOO_SECRET en la app, ALESTE_SSO_SECRET en Odoo). El mismo formato lo
valida odoo/addons/aleste_login. Vence a los 60 s y lleva un jti de un solo uso.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

VIDA_S = 60


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def firmar(secreto: str, email: str, destino: str, ahora: float | None = None) -> str:
    payload = {
        "email": email,
        "next": destino,
        "exp": int((ahora if ahora is not None else time.time()) + VIDA_S),
        "jti": secrets.token_urlsafe(12),
    }
    cuerpo = _b64(json.dumps(payload, separators=(",", ":")).encode())
    firma = hmac.new(secreto.encode(), cuerpo.encode(), hashlib.sha256).hexdigest()
    return f"{cuerpo}.{firma}"


def destino_local(destino: str) -> str:
    """Solo rutas de Odoo (evita usarlo de open redirect)."""
    ok = destino.startswith("/") and not destino.startswith("//") and "\\" not in destino
    return destino if ok else "/odoo"
