{
    "name": "Aleste - Ingreso unificado desde la app OT",
    "summary": "Odoo se entra solo por la app OT: token firmado de un solo uso, sin login propio.",
    "version": "19.0.2.0.0",
    "category": "Hidden",
    "author": "ALESTE ADS S.A.",
    "license": "LGPL-3",
    "depends": ["auth_oauth"],
    "data": [
        "security/ir.model.access.csv",
        "data/auth_oauth_data.xml",
        "data/menu_app_ot.xml",
        "views/login_templates.xml",
    ],
    "installable": True,
    "application": False,
}
