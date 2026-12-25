{
    'name': 'Copias de seguridad',
    'version': '19.0.1.0.0',
    'summary': 'Descargar una copia completa de la tienda y recuperarla',
    'category': 'Point of Sale',
    'license': 'Other proprietary',
    'depends': ['point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'views/copia_views.xml',
    ],
    'installable': True,
    'application': False,
}
