import base64
import json
import re
import unicodedata

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

# Lo que viaja en un archivo de marca (no incluye el nombre del negocio ni sus datos)
CAMPOS_MARCA = ['primary_color', 'secondary_color', 'marca_color_texto', 'marca_color_fondo', 'marca_categorias',
                'marca_nombre_app']
BINARIOS_MARCA = ['logo', 'marca_icono', 'marca_fuente']
TIPO = 'tienda_pos_marca'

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
    archivo_marca = fields.Binary('Archivo de marca', help='Un archivo de marca descargado de otra tienda (ej. "Marca - Soliá.json").')
    archivo_marca_nombre = fields.Char()
    descarga = fields.Binary(readonly=True)
    descarga_nombre = fields.Char(readonly=True)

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

    def _reabrir(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new', 'name': _('Personalizar tienda')}

    def action_descargar_marca(self):
        """Descarga la marca que se ve en pantalla (aunque no se haya guardado) en un archivo."""
        self.ensure_one()
        self._verificar()
        datos = {'tipo': TIPO, 'version': 1, 'negocio': self.name}
        datos.update({k: self[k] for k in CAMPOS_MARCA})
        for k in BINARIOS_MARCA:
            valor = self[k]
            datos[k] = valor.decode() if isinstance(valor, bytes) else (valor or False)
        datos['marca_fuente_nombre'] = self.marca_fuente_nombre or False
        texto = json.dumps(datos, ensure_ascii=False, indent=1).encode('utf-8')
        limpio = unicodedata.normalize('NFKD', self.name or 'tienda').encode('ascii', 'ignore').decode()
        limpio = re.sub(r'[^A-Za-z0-9 _-]+', '', limpio).strip() or 'tienda'
        self.write({'descarga': base64.b64encode(texto), 'descarga_nombre': 'Marca - %s.json' % limpio})
        return {'type': 'ir.actions.act_url', 'target': 'self',
                'url': '/web/content?model=%s&id=%s&field=descarga&filename_field=descarga_nombre&download=true'
                       % (self._name, self.id)}

    def action_cargar_marca(self):
        """Pone en pantalla la marca de un archivo (logo, colores, fuente). Falta darle Guardar."""
        self.ensure_one()
        self._verificar()
        if not self.archivo_marca:
            raise UserError(_('Primero elige el archivo de marca.'))
        try:
            datos = json.loads(base64.b64decode(self.archivo_marca).decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            datos = {}
        if not isinstance(datos, dict) or datos.get('tipo') != TIPO:
            raise UserError(_('Ese archivo no es un archivo de marca de la tienda.'))
        valores = {k: datos.get(k) or False for k in CAMPOS_MARCA if k in datos}
        if 'marca_categorias' in datos:
            valores['marca_categorias'] = bool(datos['marca_categorias'])
        for k in BINARIOS_MARCA + ['marca_fuente_nombre']:
            if datos.get(k):
                valores[k] = datos[k]
        valores.update({'archivo_marca': False, 'archivo_marca_nombre': False})
        self.write(valores)
        return self._reabrir()

    def action_guardar(self):
        self.ensure_one()
        self._verificar()
        self.env.company.sudo().write({k: self[k] for k in CAMPOS})
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'type': 'success', 'title': _('Tienda personalizada'),
                           'message': _('Listo. En la caja, recarga (F5) para ver los cambios.'),
                           'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}
