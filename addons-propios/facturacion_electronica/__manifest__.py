{
    'name': 'Facturación electrónica (base)',
    'version': '19.0.1.0.0',
    'summary': 'Cola de facturación electrónica del POS, independiente del proveedor (Siigo, Alegra, otros)',
    'description': """
Base común para enviar las ventas del punto de venta a un proveedor de facturación electrónica.

* Cada venta pagada queda en una cola y se envía como factura electrónica; cada devolución como nota crédito.
* Reintentos automáticos sin internet, sin duplicar documentos (clave de idempotencia).
* Estados: en cola, enviado, aceptado DIAN, rechazado, requiere atención.
* Catálogos del proveedor (tipos de documento, impuestos, formas de pago…) y vinculación por caja,
  método de pago e impuesto.

El proveedor se elige en Ajustes. Cada proveedor es un módulo adaptador aparte
(por ejemplo facturacion_siigo) que solo traduce la venta al formato de su API.
""",
    'category': 'Sales/Point of Sale',
    'author': 'Equipo POS',
    'license': 'Other proprietary',
    'depends': ['point_of_sale', 'l10n_co'],
    'data': [
        'security/ir.model.access.csv',
        'security/ir_rules.xml',
        'data/ir_cron.xml',
        'views/fe_document_views.xml',
        'views/fe_catalog_views.xml',
        'views/res_config_settings_views.xml',
        'views/pos_views.xml',
        'views/menus.xml',
        'views/fe_ajustes_views.xml',
    ],
    'installable': True,
    'application': False,
}
