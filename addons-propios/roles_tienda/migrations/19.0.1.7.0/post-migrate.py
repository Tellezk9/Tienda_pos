from odoo import SUPERUSER_ID, api

from odoo.addons.roles_tienda import _sin_qr_factura


def migrate(cr, version):
    _sin_qr_factura(api.Environment(cr, SUPERUSER_ID, {}))
