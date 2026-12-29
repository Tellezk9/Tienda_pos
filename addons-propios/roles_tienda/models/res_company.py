from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    # Sin QR de autofacturación en el recibo: apunta a este computador y el cliente no lo puede abrir.
    point_of_sale_use_ticket_qr_code = fields.Boolean(default=False)
