from odoo import _, api, fields, models
from odoo.exceptions import AccessError

CAMPOS = ['name', 'logo', 'primary_color', 'secondary_color', 'marca_color_texto', 'marca_color_fondo',
          'marca_categorias', 'marca_nombre_app', 'marca_icono', 'marca_fuente', 'marca_fuente_nombre']


class MarcaAjustes(models.TransientModel):
    """Personalizar la tienda sin entrar a los ajustes técnicos (el dueño no tiene acceso a ellos)."""
    _name = 'marca.ajustes'
    _description = 'Personalizar la tienda'

    name = fields.Char('Nombre del negocio', required=True)
    logo = fields.Binary('Logo', help='Sale en el ticket, en la caja y en el inicio de sesión. Mejor PNG con fondo transparente.')
    primary_color = fields.Char('Color principal', help='Botones, enlaces y selección. Ej: #F25C05')
    secondary_color = fields.Char('Color secundario', help='Etiquetas y avisos informativos.')
    marca_color_texto = fields.Char('Color del texto', help='Títulos y textos principales. Vacío = el color normal.')
    marca_color_fondo = fields.Char('Color de fondo', help='Fondo de la caja y de la pantalla de inicio. Vacío = el color normal.')
    marca_categorias = fields.Boolean('Categorías con el color de la marca',
                                      help='Desmárcalo para que cada categoría use su propio color.')
    marca_nombre_app = fields.Char('Nombre en la pestaña', help='Vacío = el nombre del negocio.')
    marca_icono = fields.Binary('Ícono de la pestaña', help='Imagen cuadrada. Vacío = se usa el logo.')
    marca_fuente = fields.Binary('Fuente (tipo de letra)', help='Archivo .woff2, .woff, .ttf u .otf. Vacío = la letra normal.')
    marca_fuente_nombre = fields.Char()

    def _verificar(self):
        if not self.env.user.has_group('point_of_sale.group_pos_manager'):
            raise AccessError(_('Solo el dueño puede personalizar la tienda.'))

    @api.model
    def default_get(self, campos):
        self._verificar()
        res = super().default_get(campos)
        c = self.env.company.sudo()
        res.update({k: c[k] for k in CAMPOS})
        return res

    def action_guardar(self):
        self.ensure_one()
        self._verificar()
        self.env.company.sudo().write({k: self[k] for k in CAMPOS})
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'type': 'success', 'title': _('Tienda personalizada'),
                           'message': _('Listo. En la caja, recarga (F5) para ver los cambios.'),
                           'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}
