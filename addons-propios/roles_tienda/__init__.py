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
