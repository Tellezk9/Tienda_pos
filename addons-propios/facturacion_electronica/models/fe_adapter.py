"""Contrato que cumple cada proveedor de facturación electrónica.

Un proveedor es un módulo aparte (p. ej. facturacion_siigo) que:

1. Agrega su opción al campo ``res.company.fe_provider`` con ``selection_add``.
2. Define un modelo abstracto ``fe.adapter.<clave>`` que hereda de ``fe.adapter``
   e implementa los métodos de abajo.

La base se encarga de la cola, los reintentos, los estados, las pantallas y de
preparar los datos de la venta en un formato neutro (``fe.document._fe_*``).
El adaptador solo traduce esos datos al formato de su API.
"""
from odoo import models


class FeError(Exception):
    """Error del proveedor o de red. ``retryable``: tiene sentido reintentar solo."""

    def __init__(self, message, retryable=True, payload=None):
        super().__init__(message)
        self.retryable = retryable
        self.payload = payload


class FeConfigError(Exception):
    """Falta configuración: el documento espera a que alguien la corrija."""


class FeAdapter(models.AbstractModel):
    _name = 'fe.adapter'
    _description = 'Proveedor de facturación electrónica (contrato)'

    # Tipos de catálogo que usa este proveedor (los demás se ocultan en pantalla).
    _fe_catalog_kinds = ('document_fv', 'document_nc', 'tax', 'payment', 'seller', 'cost_center', 'product_group')

    def _fe_test(self, company):
        """Verifica credenciales. Devuelve un mensaje para el usuario o lanza FeError."""
        raise NotImplementedError

    def _fe_sync_catalogs(self, company):
        """Trae los catálogos del proveedor.

        Debe devolver ``{kind: [{'external_id', 'name', 'code'?, 'percentage'?, 'active'?}, ...]}``;
        la base los guarda en ``fe.catalog``.
        """
        raise NotImplementedError

    def _fe_send(self, doc):
        """Envía un ``fe.document``. Devuelve el resultado normalizado:

        ``{'state': 'sent'|'accepted'|'rejected', 'external_id', 'number', 'dian_status',
        'cufe', 'errors', 'request', 'response'}``.
        Lanza FeConfigError o FeError(retryable=...).
        """
        raise NotImplementedError

    def _fe_refresh(self, doc):
        """Consulta el estado de un documento ya enviado. Mismo resultado que ``_fe_send``."""
        raise NotImplementedError
