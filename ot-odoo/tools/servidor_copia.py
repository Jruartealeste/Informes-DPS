"""Levanta ot-odoo en local contra la COPIA de datos reales (base nueva del 4.3).

Datos reales (copia de producción al 2026-12-10, migrada, sin lo de Advertys),
login real de Google. Desde 2026-12-14 la copia vive en un Postgres local
(`tools/levantar_pg_copia.sh`, 127.0.0.1:15435); la de Neon ("Aleste new OT app")
queda para cuando se pase a la nube, que es el último paso. Lee la URL de
ot-odoo/.env.copia-local (ignorado por git).

Guardarraíles:
- aborta si la base no es la copia local (nunca la de producción);
- NO carga las credenciales de Gmail: la app no puede mandar mails reales;
- SESSION_SECRET propio de esta corrida (no el de producción);
- prefijo COPIA- en las referencias de Odoo (ver config.odoo_ref_prefijo).

Uso: bash ot-odoo/tools/levantar_pg_copia.sh, después (desde la raíz del repo)
ot/.venv/Scripts/python.exe ot-odoo/tools/servidor_copia.py o preview_start({name: "ot-odoo-copia"}).
Entrar por http://localhost:8000 (el redirect de Google es /auth/callback).
"""
import os
import secrets
import sys
from pathlib import Path

from dotenv import dotenv_values

OT_ODOO = Path(__file__).resolve().parent.parent
RAIZ = OT_ODOO.parent
BASE_COPIA = "@127.0.0.1:15435/ot_copia"
HOST_PROD = "ep-silent-bar-b60hbe5r"
PORT = 8000

copia = dotenv_values(OT_ODOO / ".env.copia-local")
url = copia.get("DATABASE_URL") or ""
if BASE_COPIA not in url or HOST_PROD in url:
    sys.exit("ABORTA: DATABASE_URL no es la copia local (bash tools/levantar_pg_copia.sh).")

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
os.environ["ODOO_REF_PREFIJO"] = "COPIA-"

sys.path.insert(0, str(OT_ODOO))
os.chdir(OT_ODOO)

import uvicorn  # noqa: E402

uvicorn.run("app.main:app", host="127.0.0.1", port=PORT)
