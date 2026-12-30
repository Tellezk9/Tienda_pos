import base64
import json
import logging
import os

from markupsafe import Markup

from odoo import api, models

_logger = logging.getLogger(__name__)
_MODULO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_RUTA = os.path.join(_MODULO, 'producto.json')
_AVATAR = os.path.join(_MODULO, 'static', 'img', 'asistente.png')
_AVATAR_VERSION = '1'   # subirlo si cambia la imagen del asistente
_BIENVENIDA_GENERAL = ('Bienvenido al canal general. Aquí puede escribir todo el equipo de la tienda '
                       'para compartir avisos y novedades.')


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
        if bot and sudo.get_param('marca_producto.avatar_asistente') != _AVATAR_VERSION:
            self._marca_asistente(bot.sudo())
            sudo.set_param('marca_producto.avatar_asistente', _AVATAR_VERSION)

    @api.model
    def _marca_asistente(self, bot):
        """Imagen propia del asistente y mensajes de bienvenida sin el nombre del motor (una sola vez)."""
        from .textos import cambiar
        with open(_AVATAR, 'rb') as f:
            bot.image_1920 = base64.b64encode(f.read())
        if 'mail.message' not in self.env:
            return
        Mensaje = self.env['mail.message'].sudo()
        for m in Mensaje.search([('author_id', '=', bot.id), ('body', 'ilike', 'Odoo')]):
            m.body = Markup(cambiar(str(m.body)))
        for m in Mensaje.search([('author_id', '=', bot.id), ('body', 'ilike', 'Welcome to the #general channel')]):
            m.body = Markup('<p>%s</p>') % _BIENVENIDA_GENERAL

    def _register_hook(self):
        super()._register_hook()
        try:
            self._marca_producto_aplicar()
        except Exception:  # noqa: BLE001 - nunca impedir que arranque el sistema por esto
            _logger.exception('marca_producto: no se pudo aplicar el nombre')
