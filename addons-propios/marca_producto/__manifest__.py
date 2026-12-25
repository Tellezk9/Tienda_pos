{
    'name': 'Marca del producto',
    'version': '19.0.1.0.0',
    'summary': 'Pone el nombre y el ícono del producto (producto.json) en lugar de la marca del motor en pantallas, ticket y correos',
    'category': 'Hidden',
    'license': 'Other proprietary',
    'depends': ['web', 'mail', 'point_of_sale'],
    'data': [
        'views/marca_producto_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'marca_producto/static/src/producto_datos.js',
            'marca_producto/static/src/titulo.js',
            'marca_producto/static/src/menu_usuario.js',
        ],
        'web.assets_frontend': [
            'marca_producto/static/src/producto_datos.js',
            'marca_producto/static/src/titulo.js',
        ],
        'point_of_sale._assets_pos': [
            'marca_producto/static/src/producto_datos.js',
            'marca_producto/static/src/titulo.js',
            'marca_producto/static/src/pos_textos.xml',
        ],
        'point_of_sale.customer_display_assets': [
            'marca_producto/static/src/pos_textos.xml',
        ],
    },
    'post_init_hook': '_aplicar_nombre',
    'installable': True,
    'auto_install': False,
}
