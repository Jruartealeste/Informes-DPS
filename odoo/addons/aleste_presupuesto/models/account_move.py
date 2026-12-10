"""Partición contable costo/markup de las ventas de terceros, solo en los libros.

El cliente ve UNA línea por ítem (presupuesto y factura). Al confirmar la
factura se agregan dos líneas ocultas (display_type 'cogs', el mismo mecanismo
que usa Odoo para el costo de ventas de stock: no entran en invoice_line_ids, ni
en el PDF, ni en los importes ni en los impuestos) que mueven el markup de la
cuenta de venta de terceros a la cuenta de diferencia, como hace Advertys:

    411040 VTA SERVICIOS DE TERCEROS (OC)  = lo que cuesta el tercero
    411035 VTA X DIFERENCIA DE SERV 3EROS  = precio de venta - costo

El costo es el de la línea del presupuesto (`purchase_price`), no el de la O.C.
La cuenta de diferencia se configura en la compañía.
"""
from odoo import _, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = "res.company"

    aleste_cuenta_dif_terceros_id = fields.Many2one(
        "account.account",
        string="Cuenta de diferencia en ventas de terceros",
        help="Recibe el markup (precio de venta menos costo) de los ítems de terceros al "
        "confirmar la factura. La venta de terceros queda en la cuenta del producto, al costo.",
    )


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    aleste_particion = fields.Boolean(
        string="Partición costo/markup de terceros",
        copy=True,  # se copia en "Revertir": así un borrador/reconfirmación posterior la reconoce y no la duplica
        help="Línea oculta que pasa el markup de la venta de terceros a la cuenta de diferencia.",
    )
    aleste_split_origin_id = fields.Many2one(
        "account.move.line",
        string="Línea de factura de la que sale la partición",
        copy=False,
        index="btree_not_null",
        ondelete="cascade",
    )


class AccountMove(models.Model):
    _inherit = "account.move"

    def _aleste_particion_vals(self):
        vals_list = []
        for move in self:
            if move.state != "draft" or move.move_type not in ("out_invoice", "out_refund"):
                continue
            if move.line_ids.filtered("aleste_particion"):
                continue  # ya está hecha: no duplicar
            sign = -1 if move.move_type == "out_refund" else 1
            company_currency = move.company_currency_id
            for line in move.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
                sale_line = line.sale_line_ids.filtered(lambda s: s.aleste_tipo == "terceros")[:1]
                if not sale_line:
                    continue
                cuenta_dif = move.company_id.aleste_cuenta_dif_terceros_id
                if not cuenta_dif:
                    raise UserError(
                        _("Falta la cuenta de diferencia en ventas de terceros (Compañía): no se puede confirmar "
                          "una factura con ítems de terceros sin partir el markup.")
                    )

                # Venta: el importe de la propia línea en moneda de la compañía (respeta una cotización manual).
                # Costo: el de la línea del presupuesto, pasado con la cotización de la factura.
                venta = -sign * line.balance
                costo = company_currency.round(
                    sale_line.purchase_price * line.quantity / (move.invoice_currency_rate or 1.0)
                )
                dif = company_currency.round(venta - costo)
                if company_currency.is_zero(dif):
                    continue
                comunes = {
                    "name": (line.name or "")[:64],
                    "move_id": move.id,
                    "partner_id": move.commercial_partner_id.id,
                    "product_id": line.product_id.id,
                    "analytic_distribution": line.analytic_distribution,
                    "display_type": "cogs",
                    "tax_ids": [],
                    "aleste_particion": True,
                    "aleste_split_origin_id": line.id,
                }
                # Factura: se debita la venta de terceros y se acredita la diferencia. Nota de crédito: al revés.
                vals_list.append({**comunes, "account_id": line.account_id.id, "amount_currency": sign * dif})
                vals_list.append({**comunes, "account_id": cuenta_dif.id, "amount_currency": -sign * dif})
        return vals_list

    def _post(self, soft=True):
        if self.env.context.get("move_reverse_cancel"):
            return super()._post(soft)
        vals_list = self._aleste_particion_vals()
        if vals_list:
            self.env["account.move.line"].create(vals_list)
        return super()._post(soft)

    def _aleste_borrar_particion(self):
        lineas = self.mapped("line_ids").filtered("aleste_particion")
        if lineas:
            with self.env.protecting(self.env["account.move"]._get_protected_vals({}, self)):
                lineas.unlink()

    def button_draft(self):
        res = super().button_draft()
        self._aleste_borrar_particion()
        return res

    def button_cancel(self):
        res = super().button_cancel()
        self._aleste_borrar_particion()
        return res

    def copy_data(self, default=None):
        # Una copia (o la nota de crédito) no hereda la partición (el link de origen no se copia, por
        # eso se filtra por display_type, igual que stock_account): se arma de nuevo al confirmarla.
        vals_list = super().copy_data(default=default)
        if not self.env.context.get("move_reverse_cancel"):
            for vals in vals_list:
                if "line_ids" in vals:
                    vals["line_ids"] = [
                        v for v in vals["line_ids"] if v[0] != 0 or v[2].get("display_type") != "cogs"
                    ]
        return vals_list
