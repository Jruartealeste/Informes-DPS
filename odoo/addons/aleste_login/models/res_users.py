from odoo import fields, models
from odoo.exceptions import AccessDenied

from .. import sso


class ResUsers(models.Model):
    _inherit = "res.users"

    def _check_credentials(self, credential, env):
        """Acepta el token firmado de la app OT (tipo 'aleste_sso') además de
        usuario y clave. La firma y el vencimiento se revisan acá; el uso único
        lo consume el controlador (aleste.sso.jti)."""
        if credential.get("type") == "aleste_sso":
            self.ensure_one()
            payload = sso.validar(credential.get("token"))
            if not payload or payload["email"].strip().lower() != (self.login or "").strip().lower():
                raise AccessDenied()
            return {"uid": self.id, "auth_method": "aleste_sso", "mfa": "default"}
        if credential.get("type") == "password":
            # Con clave solo entra el administrador (escape si la app OT está caída);
            # el resto entra únicamente por la app.
            self.ensure_one()
            if not self.sudo().has_group("base.group_system"):
                raise AccessDenied()
        return super()._check_credentials(credential, env)


class AlesteSsoJti(models.Model):
    """Tokens de ingreso ya usados: cada token sirve una sola vez."""

    _name = "aleste.sso.jti"
    _description = "Token de ingreso unificado usado"

    jti = fields.Char(required=True, index=True)

    _jti_unico = models.Constraint("UNIQUE(jti)", "Token ya usado.")
