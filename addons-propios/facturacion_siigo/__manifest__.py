{
    'name': 'Facturación electrónica: Siigo',
    'version': '19.0.1.0.0',
    'summary': 'Proveedor Siigo Nube para la facturación electrónica del POS',
    'description': """
Adaptador de Siigo Nube (API de Siigo Colombia) para el módulo Facturación electrónica (base).

* Factura electrónica de venta (FV) por cada venta y nota crédito (NC) por cada devolución.
* Crea en Siigo los clientes y productos que no existan.
* Clave de idempotencia: un reintento nunca duplica la factura.
* Modo simulación para probar sin credenciales.
""",
    'category': 'Sales/Point of Sale',
    'author': 'Equipo POS',
    'license': 'Other proprietary',
    'depends': ['facturacion_electronica'],
    'data': [
        'views/res_config_settings_views.xml',
        'views/fe_ajustes_views.xml',
    ],
    'installable': True,
    'application': False,
}
