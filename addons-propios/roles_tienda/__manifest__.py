{
    'name': 'Roles de la tienda',
    'version': '19.0.1.3.1',
    'summary': 'Dueño de tienda: solo ve el Punto de venta. Cajeros: entran a la caja con su PIN.',
    'category': 'Point of Sale',
    'license': 'LGPL-3',
    'depends': ['point_of_sale', 'pos_hr', 'hr'],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'views/menus.xml',
        'views/res_users_views.xml',
    ],
    'installable': True,
    'application': False,
}
