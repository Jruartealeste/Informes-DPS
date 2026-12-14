"""Levanta ot-odoo en local contra la base NUEVA de Neon ("Aleste new OT app").

Datos reales (copia de producción al 2026-12-10, sin lo de Advertys), login real
de Google. Lee la URL de ot-odoo/.env.neon-nueva (ignorado por git).

Guardarraíles:
- aborta si la base no es la del proyecto nuevo (nunca la de producción);
- NO carga las credenciales de Gmail: la app no puede mandar mails reales;
- SESSION_SECRET propio de esta corrida (no el de producción);
- prefijo NEON- en las referencias de Odoo (ver config.odoo_ref_prefijo).

Uso (desde la raíz del repo): ot/.venv/Scripts/python.exe ot-odoo/tools/servidor_neon.py
Entrar por http://localhost:8000 (el redirect de Google es /auth/callback).
"""
import os
import secrets
import sys
from pathlib import Path

from dotenv import dotenv_values

OT_ODOO = Path(__file__).resolve().parent.parent
RAIZ = OT_ODOO.parent
HOST_BASE_NUEVA = "ep-autumn-pine-b6ei6elp"
HOST_PROD = "ep-silent-bar-b60hbe5r"
PORT = 8000

neon = dotenv_values(OT_ODOO / ".env.neon-nueva")
url = neon.get("DATABASE_URL") or ""
if HOST_BASE_NUEVA not in url or HOST_PROD in url:
    sys.exit("ABORTA: DATABASE_URL no es la de la base nueva de Neon.")

# Login de Google: el cliente OAuth de desarrollo de ot/.env.
google = dotenv_values(RAIZ / "ot" / ".env")
# Odoo de staging local: usuario técnico y secreto del ingreso unificado.
odoo = dotenv_values(RAIZ / "odoo" / ".env")

os.environ["DATABASE_URL"] = url
os.environ["SESSION_SECRET"] = secrets.token_urlsafe(32)
os.environ["AUTH_GOOGLE_CLIENT_ID"] = google["AUTH_GOOGLE_CLIENT_ID"]
os.environ["AUTH_GOOGLE_CLIENT_SECRET"] = google["AUTH_GOOGLE_CLIENT_SECRET"]
if odoo.get("ODOO_INTEGRACION_API_KEY"):
    os.environ["ODOO_API_KEY"] = odoo["ODOO_INTEGRACION_API_KEY"]
if odoo.get("ALESTE_SSO_SECRET"):
    os.environ["SSO_ODOO_SECRET"] = odoo["ALESTE_SSO_SECRET"]
# Sin GMAIL_* ni MAIL_TOKEN_ENC_KEY a propósito (ver docstring).
# Esta base y la de prueba local (ot-odoo-pg) comparten el Odoo de staging y sus
# ids se repiten: con prefijo, el P-1 de acá no reusa el OT-APP-1 de la otra.
os.environ["ODOO_REF_PREFIJO"] = "NEON-"

sys.path.insert(0, str(OT_ODOO))
os.chdir(OT_ODOO)

import uvicorn  # noqa: E402

uvicorn.run("app.main:app", host="127.0.0.1", port=PORT)
