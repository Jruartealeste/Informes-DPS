from odoo import api, models

DOMINIO = "aleste.ar"


class ResUsers(models.Model):
    _inherit = "res.users"

    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        """Deja entrar con Google a un usuario de Odoo ya creado cuyo login es
        su mail @aleste.ar, sin tener que cargar su ID de Google a mano: la
        primera vez se vincula por mail (Google verifica el mail). No crea
        usuarios: quien no existe en Odoo no entra (alta por un administrador)."""
        uid = validation.get("user_id")
        ya_vinculado = self.search(
            [("oauth_uid", "=", uid), ("oauth_provider_id", "=", provider)], limit=1
        )
        if not ya_vinculado:
            email = (validation.get("email") or "").strip().lower()
            if email.endswith("@" + DOMINIO) and validation.get("email_verified") in (True, "true"):
                usuario = self.sudo().search([("login", "=ilike", email)], limit=1)
                if usuario and not usuario.oauth_uid:
                    usuario.write({"oauth_provider_id": provider, "oauth_uid": uid})
        return super()._auth_oauth_signin(provider, validation, params)
