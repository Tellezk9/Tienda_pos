"""Si la tienda no tiene logo propio, se pone uno con el nombre del negocio
(en vez de la imagen de ejemplo del motor que dice "Your logo")."""
import base64
import io
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)
PARAM = 'marca_empresa.logo_auto'
FUENTES = ('DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
           'arialbd.ttf', 'C:/Windows/Fonts/arialbd.ttf', 'segoeuib.ttf', 'C:/Windows/Fonts/segoeuib.ttf')


def logo_con_nombre(nombre, color):
    from PIL import Image, ImageDraw, ImageFont
    tam = 96
    fuente = None
    for cand in FUENTES:
        try:
            fuente = ImageFont.truetype(cand, tam)
            break
        except OSError:
            continue
    if fuente is None:
        try:
            fuente = ImageFont.load_default(size=tam)
        except TypeError:
            fuente = ImageFont.load_default()
    nombre = (nombre or '').strip() or 'Mi tienda'
    caja = ImageDraw.Draw(Image.new('RGBA', (1, 1))).textbbox((0, 0), nombre, font=fuente)
    ancho, alto = caja[2] - caja[0], caja[3] - caja[1]
    img = Image.new('RGBA', (ancho + 40, alto + 40), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((20 - caja[0], 20 - caja[1]), nombre, font=fuente, fill=color)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue())


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _marca_ids_auto(self):
        valor = self.env['ir.config_parameter'].sudo().get_param(PARAM) or ''
        return {int(x) for x in valor.split(',') if x.strip().isdigit()}

    def _marca_guardar_ids_auto(self, ids):
        self.env['ir.config_parameter'].sudo().set_param(PARAM, ','.join(str(i) for i in sorted(ids)))

    def _marca_poner_logo_auto(self):
        ids = self._marca_ids_auto()
        for company in self:
            try:
                logo = logo_con_nombre(company.name, company.primary_color or '#333333')
            except Exception:  # noqa: BLE001 - sin Pillow o sin fuentes: se deja como está
                _logger.warning('marca_empresa: no se pudo generar el logo', exc_info=True)
                continue
            company.sudo().with_context(marca_logo_auto=True).write({'logo': logo})
            ids.add(company.id)
        self._marca_guardar_ids_auto(ids)

    def write(self, vals):
        res = super().write(vals)
        if self.env.context.get('marca_logo_auto'):
            return res
        if 'logo' in vals:
            # Pusieron su propio logo (o lo quitaron): se respeta o se vuelve a poner el del nombre
            ids = self._marca_ids_auto() - set(self.ids)
            self._marca_guardar_ids_auto(ids)
            sin_logo = self.filtered(lambda c: not vals.get('logo'))
            if sin_logo:
                sin_logo._marca_poner_logo_auto()
        elif {'name', 'primary_color'} & set(vals):
            auto = self.filtered(lambda c: c.id in self._marca_ids_auto())
            if auto:
                auto._marca_poner_logo_auto()
        return res

    def _register_hook(self):
        super()._register_hook()
        try:
            self.sudo().search([('uses_default_logo', '=', True)])._marca_poner_logo_auto()
        except Exception:  # noqa: BLE001 - nunca impedir que arranque el sistema por esto
            _logger.exception('marca_empresa: no se pudo revisar el logo')
