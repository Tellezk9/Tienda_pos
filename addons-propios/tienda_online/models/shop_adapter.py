"""Contrato que cumple cada plataforma de tienda online.

Una plataforma es un módulo aparte (p. ej. tienda_woocommerce) que:

1. Agrega su opción a ``shop.store.provider`` con ``selection_add`` (y sus campos de credenciales).
2. Define un modelo abstracto ``shop.adapter.<clave>`` que hereda de ``shop.adapter``.

La base hace el emparejamiento por SKU, el cálculo de stock y precios, los movimientos
de inventario de los pedidos y las devoluciones. El adaptador solo habla con la API.
"""
from odoo import models


class ShopError(Exception):
    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


class ShopAdapter(models.AbstractModel):
    _name = 'shop.adapter'
    _description = 'Plataforma de tienda online (contrato)'

    def _shop_test(self, store):
        """Verifica la conexión. Devuelve un mensaje o lanza ShopError."""
        raise NotImplementedError

    def _shop_list_products(self, store):
        """Productos de la tienda: ``[{'product_id', 'variant_id' (o False), 'sku', 'name', 'price',
        'manage_stock', 'stock', 'is_bundle', 'categories', 'image_url'}]``. ``image_url``: imagen principal
        (opcional; el POS la descarga al importar). ``price``: precio normal. ``sale_price``: el que paga hoy
        el cliente en la tienda, con la oferta si está vigente. ``status``:
        'publish' si los clientes ya lo ven. ``is_bundle``: kit/paquete cuyo stock sale de sus productos."""
        raise NotImplementedError

    def _shop_set_sku(self, store, item, sku):
        """Escribe el SKU en un producto (o variante) de la tienda que no tenía."""
        raise NotImplementedError

    def _shop_create_products(self, store, items):
        """Crea productos en la tienda. ``items``: ``[{'name', 'sku', 'price', 'qty', 'status'}]``.
        Devuelve una lista en el mismo orden: ``{'product_id', 'variant_id': False}`` o ``{'error'}``."""
        raise NotImplementedError

    def _shop_push(self, store, updates):
        """Publica cambios: ``[{'product_id', 'variant_id', 'qty'?, 'price'?}]`` (ids de la plataforma)."""
        raise NotImplementedError

    def _shop_fetch_orders(self, store, since):
        """Pedidos creados o modificados desde ``since`` (datetime UTC). Devuelve una lista de:

        ``{'external_id', 'number', 'status', 'action': 'take'|'release'|'ignore', 'date', 'modified',
        'customer', 'email', 'phone', 'total', 'currency', 'payment_method',
        'lines': [{'product_id', 'variant_id', 'sku', 'name', 'quantity'}], 'raw'}``

        ``action`` dice qué hacer con el inventario según el estado en la plataforma.
        """
        raise NotImplementedError
