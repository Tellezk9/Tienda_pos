import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.roles_tienda import _iva_incluido

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    n = _iva_incluido(api.Environment(cr, SUPERUSER_ID, {}))
    _logger.info('Precios con IVA incluido: %s productos ajustados', n)
