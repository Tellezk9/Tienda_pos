{
    'name': 'Marca de la empresa',
    'version': '19.0.1.1.0',
    'summary': 'Logo, colores, fuente e ícono propios de cada empresa en el POS, el ticket y el inicio de sesión',
    'category': 'Point of Sale',
    'license': 'Other proprietary',
    'depends': ['point_of_sale', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'views/res_company_views.xml',
        'views/marca_ajustes_views.xml',
        'views/templates.xml',
    ],
    'installable': True,
    'application': False,
}
