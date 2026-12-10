"""El asistente "Registrar pago" del core (ADHOC lo usa solo al pagar facturas de varios
proveedores juntos; con uno solo abre la orden de pago de payment pro) postea el pago
antes de que exista la posición fiscal y NO calcula retenciones: el pago sale completo,
con una línea de retención en $ 0. Para proveedores alcanzados por una posición fiscal de
retención se bloquea y se manda a la orden de pago, de a un proveedor."""
from odoo import _, models
from odoo.exceptions import UserError


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    def _aleste_exigir_orden_de_pago(self):
        for asistente in self:
            if asistente.payment_type != "outbound":
                continue
            proveedores = asistente.line_ids.move_id.commercial_partner_id or asistente.partner_id.commercial_partner_id
            for proveedor in proveedores:
                posicion = (
                    self.env["account.fiscal.position"]
                    .with_company(asistente.company_id)
                    .with_context(l10n_ar_withholding=True)
                    ._get_fiscal_position(proveedor)
                )
                if posicion and posicion.l10n_ar_tax_ids.filtered(lambda x: x.tax_type == "withholding"):
                    raise UserError(
                        _(
                            "Este asistente no calcula las retenciones de Ganancias (%(proveedor)s). Pagá desde la "
                            "factura con el botón Pagar de cada proveedor (orden de pago), de a un proveedor.",
                            proveedor=proveedor.display_name,
                        )
                    )

    def action_create_payments(self):
        self._aleste_exigir_orden_de_pago()
        return super().action_create_payments()
