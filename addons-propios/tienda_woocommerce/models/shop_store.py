from odoo import fields, models


class ShopStore(models.Model):
    _inherit = 'shop.store'

    provider = fields.Selection(selection_add=[('woocommerce', 'WooCommerce')], ondelete={'woocommerce': 'cascade'})
    woo_consumer_key = fields.Char('Clave de API (Consumer key)', groups='point_of_sale.group_pos_manager',
                                   help='Empieza por ck_. Se crea en WordPress (ver los pasos abajo).')
    woo_consumer_secret = fields.Char('Secreto de API (Consumer secret)', groups='point_of_sale.group_pos_manager',
                                      help='Empieza por cs_. Sale junto con la clave, una sola vez: cópialo apenas aparezca.')
    woo_order_statuses = fields.Char(
        'Pedidos que descuentan inventario', default='processing,on-hold,completed',
        help='Estados del pedido en WooCommerce que cuentan como venta. Lo normal: processing (procesando), '
             'on-hold (en espera) y completed (completado). Separados por coma.')
    woo_release_statuses = fields.Char('Pedidos que devuelven inventario', default='cancelled,refunded,failed',
                                       help='Si un pedido pasa a uno de estos estados (cancelado, reembolsado, fallido), las unidades vuelven al inventario.')
