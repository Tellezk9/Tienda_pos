import json
import logging
import os

from odoo import api, models

_logger = logging.getLogger(__name__)
_RUTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'producto.json')


def producto():
    """Datos del producto (nombre, colores...) desde producto.json, el único lugar donde se definen."""
    try:
        with open(_RUTA, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        _logger.warning('marca_producto: no se pudo leer producto.json; se usa "Tienda Pos"')
        return {'nombre': 'Tienda Pos'}


class IrConfigParameter(models.Model):
    _inherit = 'ir.config_parameter'

    @api.model
    def _marca_producto_aplicar(self):
        nombre = producto().get('nombre') or 'Tienda Pos'
        sudo = self.sudo()
        if sudo.get_param('web.web_app_name') != nombre:
            sudo.set_param('web.web_app_name', nombre)   # nombre de la app instalada (manifiesto)
        # El bot interno del chat ("OdooBot") aparece en el historial de los registros
        bot = self.env.ref('base.partner_root', raise_if_not_found=False)
        if bot and 'Odoo' in (bot.sudo().name or ''):
            bot.sudo().name = 'Asistente'

    def _register_hook(self):
        super()._register_hook()
        try:
            self._marca_producto_aplicar()
        except Exception:  # noqa: BLE001 - nunca impedir que arranque el sistema por esto
            _logger.exception('marca_producto: no se pudo aplicar el nombre')
