"""Un pago a proveedor que cae en una posición fiscal de retención exige que el
proveedor tenga cargado su régimen (registro `l10n_ar.partner.tax` vigente a la fecha
del pago) para cada impuesto de retención de esa posición.

Sin esto ADHOC retiene en silencio con el impuesto por defecto de la posición (régimen
94) a quien no tiene ninguno. En Advertys el régimen es obligatorio al crear el
proveedor; esto replica esa regla. "No retiene" se carga como un régimen más (impuesto
al 0 %, ver tools/cargar_retenciones_ganancias.py)."""
from odoo import _, models
from odoo.exceptions import UserError


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def _aleste_exigir_regimen_de_retencion(self):
        for pago in self:
            if pago.state != "draft" or pago.partner_type != "supplier" or pago.payment_type != "outbound":
                continue
            posicion = pago.l10n_ar_fiscal_position_id
            if not posicion:
                continue
            proveedor = pago.partner_id.commercial_partner_id
            for linea in posicion.l10n_ar_tax_ids.filtered(lambda x: x.tax_type == "withholding"):
                grupo = linea.default_tax_id.tax_group_id
                vigente = proveedor.l10n_ar_partner_tax_ids.filtered(
                    lambda t: t.tax_id.tax_group_id == grupo
                    and (not t.from_date or t.from_date <= pago.date)
                    and (not t.to_date or t.to_date >= pago.date)
                )
                if not vigente:
                    raise UserError(
                        _(
                            "%(proveedor)s no tiene cargado el régimen de %(grupo)s vigente al %(fecha)s. "
                            "Cargalo en el contacto (pestaña Facturación, \"Retención de Compra\") antes de pagar; si no "
                            "se le retiene, elegí \"no retiene\".",
                            proveedor=proveedor.display_name,
                            grupo=grupo.name,
                            fecha=pago.date,
                        )
                    )

    def action_post(self):
        self._aleste_exigir_regimen_de_retencion()
        return super().action_post()
