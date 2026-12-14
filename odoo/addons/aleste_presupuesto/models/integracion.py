from odoo import _, models
from odoo.exceptions import AccessError, UserError


def _es_integracion(env):
    return env.user.has_group("aleste_presupuesto.group_integracion_app_ot")


def _negar(env, accion):
    # env.su solo se da en código del servidor (sudo()), nunca por la API:
    # lo usa aleste_anular_desde_app después de validar todo.
    if _es_integracion(env) and not env.su:
        raise AccessError(_("El usuario de la integración no puede %s.", accion))


class SaleOrderIntegracion(models.Model):
    """La app solo crea borradores: lo demás es decisión de una persona en Odoo.
    Ventas "todos los documentos" permitiría más, así que se cierra acá."""

    _inherit = "sale.order"

    def action_confirm(self):
        _negar(self.env, "confirmar presupuestos")
        return super().action_confirm()

    def action_cancel(self):
        _negar(self.env, "cancelar presupuestos")
        return super().action_cancel()

    def write(self, vals):
        # Solo borradores: un presupuesto ya confirmado o cancelado no se toca.
        if self.filtered(lambda o: o.state not in ("draft", "sent")):
            _negar(self.env, "modificar presupuestos confirmados o cancelados")
        return super().write(vals)

    def unlink(self):
        _negar(self.env, "borrar presupuestos")
        return super().unlink()

    def aleste_anular_desde_app(self, ref):
        """Anula un presupuesto que la app OT envió por error (decidido con
        Javier 2026-12-14). Única excepción a "la integración no cancela":
        solo el presupuesto que creó la app (aleste_ref == ref), en borrador,
        sin facturas ni compras. Lo cancela y libera la referencia para que la
        app lo pueda reenviar; la ref original queda en el chatter.

        Si ya estaba cancelado (lo anuló una persona en Odoo), solo libera la
        referencia: así un reintento de la app también termina bien."""
        self.ensure_one()
        if not ref or self.aleste_ref != ref:
            raise UserError(_("%(pedido)s no es el presupuesto %(ref)s de la app OT.", pedido=self.name, ref=ref))
        # Solo borrador (decidido con Javier): "enviado" ya le llegó al cliente por mail.
        if self.state not in ("draft", "cancel"):
            raise UserError(
                _("%s ya no es un borrador en Odoo (se envió al cliente o se confirmó): anulalo desde Odoo.", self.name)
            )
        # sudo: la integración no ve compras (campo del grupo Compras).
        pedido = self.sudo()
        if pedido.invoice_ids or pedido.purchase_order_count:
            raise UserError(_("%s ya tiene facturas o compras: anulalo desde Odoo.", self.name))
        pedido.message_post(body=_("Anulado desde la app OT (envío por error). Referencia de la app: %s", ref))
        pedido.write({"aleste_ref": False})
        if pedido.state != "cancel":
            pedido._action_cancel()
        return True


class AnalyticAccountIntegracion(models.Model):
    _inherit = "account.analytic.account"

    def unlink(self):
        _negar(self.env, "borrar cuentas analíticas")
        return super().unlink()


class AnalyticPlanIntegracion(models.Model):
    _inherit = "account.analytic.plan"

    def unlink(self):
        _negar(self.env, "borrar planes analíticos")
        return super().unlink()
