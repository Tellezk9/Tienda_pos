{
    'name': 'Importador de productos (POS Colombia)',
    'version': '19.0.1.0.0',
    'summary': 'Carga o actualiza productos, precios con IVA, costos, categorías y stock desde un solo Excel',
    'description': """
Importador pensado para cargar una tienda completa en un paso:

* Plantilla de Excel descargable con las columnas en español.
* Precio de venta con IVA incluido (como se maneja en Colombia): se convierte solo al precio sin IVA que usa el sistema.
* IVA por porcentaje (0, 5, 19): busca el impuesto colombiano correspondiente.
* Crea categorías, marca los productos para la caja y fija el stock inicial en la bodega.
* Productos por peso (kg) para frutas, carnes, etc.
* Si el producto ya existe (por código de barras o referencia) lo actualiza.
* Reporte de resultados con el error de cada fila.
""",
    'category': 'Sales/Point of Sale',
    'author': 'Equipo POS',
    'license': 'Other proprietary',
    'depends': ['point_of_sale', 'stock', 'l10n_co'],
    'external_dependencies': {'python': ['openpyxl']},
    'data': [
        'security/ir.model.access.csv',
        'views/importador_views.xml',
    ],
    'installable': True,
}
