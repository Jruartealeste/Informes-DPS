{
    "name": "Aleste - Presupuestos desde la app OT",
    "summary": "Campos de integración con la app OT para armar presupuestos desde tareas.",
    "version": "19.0.1.6.0",
    "category": "Sales",
    "author": "ALESTE ADS S.A.",
    "license": "LGPL-3",
    "depends": ["sale", "sale_margin", "sale_purchase", "analytic"],
    "data": [
        "security/security.xml",
        "data/analytic_data.xml",
        "views/sale_order_views.xml",
        "report/sale_report.xml",
    ],
    "installable": True,
    "application": False,
}
