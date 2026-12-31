{
    'name': 'Tienda online (base)',
    'version': '19.0.1.2.2',
    'summary': 'Inventario y pedidos compartidos entre el POS y una tienda online, independiente de la plataforma',
    'description': """
Base común para conectar el POS con tiendas online existentes (WooCommerce, Shopify, …).

* El POS es la fuente de verdad del inventario: el stock disponible se publica en la tienda.
* Los productos se emparejan por SKU = referencia interna.
* Los pedidos pagados en la tienda descuentan inventario; si se cancelan, el stock vuelve.
* La tienda online manda en los precios (ofertas opcionales); los productos nuevos pasan solos en los dos sentidos.

Cada plataforma es un módulo adaptador aparte (por ejemplo tienda_woocommerce).
""",
    'category': 'Sales/Point of Sale',
    'author': 'Equipo POS',
    'license': 'Other proprietary',
    'depends': ['stock', 'point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'security/ir_rules.xml',
        'data/ir_cron.xml',
        'views/shop_views.xml',
    ],
    'assets': {
        'web.assets_backend': ['tienda_online/static/src/aviso/*'],
        'point_of_sale._assets_pos': ['tienda_online/static/src/pos/*'],
    },
    'installable': True,
    'application': False,
}
