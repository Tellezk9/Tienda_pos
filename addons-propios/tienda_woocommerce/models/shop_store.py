from odoo import fields, models


class ShopStore(models.Model):
    _inherit = 'shop.store'

    provider = fields.Selection(selection_add=[('woocommerce', 'WooCommerce')], ondelete={'woocommerce': 'cascade'})
    woo_consumer_key = fields.Char('Clave del cliente (ck_…)', groups='base.group_system')
    woo_consumer_secret = fields.Char('Secreto del cliente (cs_…)', groups='base.group_system')
    woo_order_statuses = fields.Char(
        'Estados que descuentan inventario', default='processing,on-hold,completed',
        help='Estados de WooCommerce (separados por coma) en los que el pedido descuenta stock.')
    woo_release_statuses = fields.Char('Estados que devuelven inventario', default='cancelled,refunded,failed')
