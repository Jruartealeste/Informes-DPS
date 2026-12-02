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

    aleste_tipo = fields.Selection(
        [("propia", "Propia"), ("fee", "Fee"), ("terceros", "Terceros")],
        string="Tipo de servicio",
        help="Propia: sale del tarifario. Fee: abono. Terceros: lo hace un proveedor y tiene costo y margen.",
    )
    aleste_proveedor_id = fields.Many2one(
        "res.partner",
        string="Proveedor (terceros)",
        domain="[('supplier_rank', '>', 0)]",
        help="Quién hace el trabajo cuando el tipo es Terceros. El costo va en 'Costo' (sale_margin).",
    )

    # ------------------------------------------------------------------
    # Compra automática a terceros (módulo estándar sale_purchase)
    #
    # Al confirmar el presupuesto, Odoo crea solo la solicitud de compra al
    # proveedor de cada línea de terceros, con su cantidad, su costo y su
    # imputación analítica. sale_purchase elige el proveedor desde la lista de
    # proveedores del producto; como acá el proveedor se elige por ítem, se usa
    # su gancho oficial `_retrieve_purchase_partner` y se da de alta al
    # proveedor en el producto genérico "Servicios de terceros" al vuelo.
    # ------------------------------------------------------------------
    def _aleste_es_terceros(self):
        self.ensure_one()
        return self.aleste_tipo == "terceros" and bool(self.aleste_proveedor_id)

    def _retrieve_purchase_partner(self):
        self.ensure_one()
        if self._aleste_es_terceros():
            return self.aleste_proveedor_id
        return super()._retrieve_purchase_partner()

    def _aleste_asegurar_proveedor(self):
        """Deja al proveedor de cada línea de terceros como vendor del producto y
        marca el producto para comprar al vender (el precio no sale de ahí: se
        toma del costo de la línea)."""
        for line in self.filtered(lambda l: l.aleste_tipo == "terceros" and l.aleste_proveedor_id):
            tmpl = line.product_id.product_tmpl_id.sudo()
            if not tmpl.seller_ids.filtered(lambda s: s.partner_id == line.aleste_proveedor_id):
                self.env["product.supplierinfo"].sudo().create(
                    {"product_tmpl_id": tmpl.id, "partner_id": line.aleste_proveedor_id.id, "price": 0.0}
                )
            if not tmpl.service_to_purchase:
                tmpl.service_to_purchase = True  # va después de tener al menos un vendor (restricción de Odoo)

    def _purchase_service_generation(self):
        self._aleste_asegurar_proveedor()
        return super()._purchase_service_generation()

    def _purchase_service_get_price_unit_and_taxes(self, supplierinfo, purchase_order):
        price_unit, taxes = super()._purchase_service_get_price_unit_and_taxes(supplierinfo, purchase_order)
        if self.aleste_tipo == "terceros" and self.purchase_price:
            price_unit = self.purchase_price
        return price_unit, taxes

    def _purchase_service_get_product_name(self, supplierinfo, purchase_order, quantity):
        if self.aleste_tipo == "terceros":
            return self.name
        return super()._purchase_service_get_product_name(supplierinfo, purchase_order, quantity)
