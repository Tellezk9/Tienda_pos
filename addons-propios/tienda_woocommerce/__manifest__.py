{
    'name': 'Tienda online: WooCommerce',
    'version': '19.0.1.0.0',
    'summary': 'Plataforma WooCommerce (WordPress) para la tienda online del POS',
    'description': """
Adaptador de WooCommerce para el módulo Tienda online (base), usando la API REST oficial (wc/v3).
Soporta productos simples y variables (variaciones), y pedidos con estados configurables.
""",
    'category': 'Sales/Point of Sale',
    'author': 'Equipo POS',
    'license': 'Other proprietary',
    'depends': ['tienda_online'],
    'data': ['views/shop_store_views.xml'],
    'installable': True,
    'application': False,
}
