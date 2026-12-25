{
    'name': 'Tienda online (base)',
    'version': '19.0.1.0.0',
    'summary': 'Inventario y pedidos compartidos entre el POS y una tienda online, independiente de la plataforma',
    'description': """
Base común para conectar el POS con tiendas online existentes (WooCommerce, Shopify, …).

* El POS es la fuente de verdad del inventario: el stock disponible se publica en la tienda.
* Los productos se emparejan por SKU = referencia interna.
* Los pedidos pagados en la tienda descuentan inventario; si se cancelan, el stock vuelve.
* Opcional: publicar precios con IVA incluido.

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
    'installable': True,
    'application': False,
}
