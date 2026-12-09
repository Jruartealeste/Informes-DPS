from odoo import fields, models


class AccountAnalyticAccount(models.Model):
    _inherit = "account.analytic.account"

    aleste_ref = fields.Char(
        string="Ref. app OT",
        index=True,
        copy=False,
        readonly=True,
        help="ID de la OT interna en la app OT (OT-INT-<id>). Evita duplicar la cuenta si la app reintenta.",
    )

    _aleste_ref_uniq = models.Constraint(
        "unique(aleste_ref)",
        "Ya existe una cuenta analítica con esa referencia de la app OT.",
    )
