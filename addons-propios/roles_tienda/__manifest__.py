{
    'name': 'Roles de la tienda',
    'version': '19.0.1.17.0',
    'summary': 'Dueño de tienda: solo ve el Punto de venta. Cajeros: entran a la caja con su PIN.',
    'category': 'Point of Sale',
    'license': 'Other proprietary',
    'depends': ['point_of_sale', 'pos_hr', 'hr'],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'views/menus.xml',
        'views/res_users_views.xml',
        'views/reporte_recibo.xml',
        'views/pos_order_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': ['roles_tienda/static/src/pos/**/*'],
        'web.assets_backend': ['roles_tienda/static/src/backend/**/*'],
    },
    'post_init_hook': '_post_init',
    'installable': True,
    'application': False,
}
