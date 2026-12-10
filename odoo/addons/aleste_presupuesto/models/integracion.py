from odoo import _, models
from odoo.exceptions import AccessError


def _es_integracion(env):
    return env.user.has_group("aleste_presupuesto.group_integracion_app_ot")


def _negar(env, accion):
    if _es_integracion(env):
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
