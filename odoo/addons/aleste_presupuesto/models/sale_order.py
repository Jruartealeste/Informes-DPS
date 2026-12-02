from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    aleste_ref = fields.Char(
        string="Ref. app OT",
        index=True,
        copy=False,
        readonly=True,
        help="ID del presupuesto en la app OT. Evita duplicar si la app reintenta el alta.",
    )

    _aleste_ref_uniq = models.Constraint(
        "unique(aleste_ref)",
        "Ya existe un presupuesto con esa referencia de la app OT.",
    )


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    aleste_links_trabajos = fields.Text(
        string="Links a los trabajos",
        help="Links opcionales a los trabajos realizados, uno por línea. Salen en el PDF del presupuesto.",
    )
