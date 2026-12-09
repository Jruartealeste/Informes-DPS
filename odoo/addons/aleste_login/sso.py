"""Validación del token de ingreso unificado emitido por la app OT
(formato en ot-odoo/app/odoo_sso.py: base64url(JSON) + "." + HMAC-SHA256 hex)."""
import base64
import hashlib
import hmac
import json
import os
import time


def secreto():
    return os.environ.get("ALESTE_SSO_SECRET", "")


def validar(token, ahora=None):
    """Devuelve el payload si la firma y el vencimiento son válidos, si no None."""
    clave = secreto()
    if not clave or not token or token.count(".") != 1:
        return None
    cuerpo, firma = token.split(".")
    esperada = hmac.new(clave.encode(), cuerpo.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(firma, esperada):
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))
    except ValueError:
        return None
    if not isinstance(payload, dict) or payload.get("exp", 0) < (ahora if ahora is not None else time.time()):
        return None
    if not payload.get("email") or not payload.get("jti"):
        return None
    return payload
