from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    # Ruta absoluta (no ".env" relativo) — un ".env" relativo depende del
    # cwd del proceso que arranca la app, que no siempre es la raíz de
    # ot/ (systemd, un launcher externo, etc.).
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    database_url: str

    # Login (Google OAuth, ver "Auth" en CLAUDE.md). A diferencia de los
    # settings de Gmail de abajo, estos son requeridos sin default: la app
    # no debe arrancar dejando todas las páginas abiertas por falta de
    # config. Credencial distinta a la de Gmail (tipo "Web application",
    # con redirect URI registrada) — un cliente "Desktop app" como el de
    # Gmail no sirve para un flujo de login por navegador.
    session_secret: str
    auth_google_client_id: str
    auth_google_client_secret: str

    # Envío de mail a responsables (Gmail API desde la cuenta de cada
    # usuario, ver "Mail a responsables" en CLAUDE.md). Clave Fernet con la
    # que se cifran los refresh tokens en `usuarios`; el OAuth client es el
    # mismo del login. Opcional para que el resto de la app funcione sin
    # esto: "Conectar Gmail" y el envío fallan con un error claro si falta.
    mail_token_enc_key: str | None = None

    # Integración con Odoo (solo en la copia ot-odoo, 2026-12-02). La API
    # JSON-2 de Odoo 19 se llama con una API key del usuario técnico. Sin
    # key, los presupuestos se arman pero no se pueden enviar. Acepta Odoo en
    # localhost o en un host de ODOO_HOSTS_PERMITIDOS, y a ese solo por https
    # (ver app/odoo_client.py).
    odoo_url: str = "http://127.0.0.1:8069"
    # Hosts remotos de Odoo permitidos, separados por coma (p.ej. "odoo.aleste.ar").
    # Vacío = solo localhost.
    odoo_hosts_permitidos: str = ""
    # Ingreso unificado con Odoo: sin sesión, /auth/login manda directo a Google
    # (si ya hay sesión de Google, entra sin pantalla intermedia).
    login_directo_google: bool = False
    odoo_api_key: str | None = None
    # Secreto compartido con Odoo (ALESTE_SSO_SECRET) para firmar el token de
    # ingreso unificado: la app es la única puerta de entrada a Odoo.
    sso_odoo_secret: str | None = None
    # default_code del producto genérico de Odoo con el que se arman las
    # líneas de los presupuestos (lleva el IVA de venta).
    odoo_producto_ref: str = "SRV-AGENCIA"
    # Prefijo de los aleste_ref que la app crea en Odoo (OT-APP-<id> del
    # presupuesto, OT-INT-<id> de la cuenta analítica de cada OT). Los ids son
    # de esta base: si dos bases de la app comparten un mismo Odoo (p.ej. la de
    # prueba local y la copia de Neon contra staging), cada una necesita su
    # prefijo o un "OT-APP-1" de una pisa al de la otra. Vacío = sin prefijo
    # (lo de siempre; producción, con una sola base, no lo necesita).
    odoo_ref_prefijo: str = ""


settings = Settings()
