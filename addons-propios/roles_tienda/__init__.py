import os

# El programa que arma los PDF (wkhtmltopdf) viene en addons_tienda\herramientas: lo ponemos a la
# vista del motor antes de que lo busque, así los PDF funcionan sin instalar nada aparte.
_HERRAMIENTAS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'herramientas')
if os.path.isdir(_HERRAMIENTAS) and _HERRAMIENTAS not in os.environ.get('PATH', '').split(os.pathsep):
    os.environ['PATH'] = _HERRAMIENTAS + os.pathsep + os.environ.get('PATH', '')
    try:
        from odoo.addons.base.models.ir_actions_report import _wkhtml
        _wkhtml.cache_clear()
    except (ImportError, AttributeError):
        pass

from . import controllers, models


def _sin_qr_factura(env):
    """El QR "¿Necesita factura?" del recibo lleva al portal en localhost: el cliente no lo puede abrir."""
    env['res.company'].sudo().search([('point_of_sale_use_ticket_qr_code', '=', True)]).write(
        {'point_of_sale_use_ticket_qr_code': False})


def _iva_incluido(env):
    """Precios de góndola: el precio guardado es el que paga el cliente (IVA incluido)."""
    return env['account.tax']._tienda_iva_incluido()


def _post_init(env):
    _sin_qr_factura(env)
    _iva_incluido(env)
