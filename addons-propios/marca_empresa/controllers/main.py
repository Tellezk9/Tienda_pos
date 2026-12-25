import base64
import json

from odoo import http
from odoo.http import request
from odoo.tools import file_open
from odoo.tools.image import image_process

from odoo.addons.web.controllers.webmanifest import WebManifest

from ..models.res_company import FONT_EXT, HEX

CACHE = [('Cache-Control', 'public, max-age=604800')]


def _company(company_id=None):
    Company = request.env['res.company'].sudo()
    if company_id:
        company = Company.browse(int(company_id)).exists()
        if company:
            return company
    if request.session.uid:
        return request.env.company.sudo()
    return Company.search([], limit=1, order='id')


class MarcaController(http.Controller):

    @http.route('/marca/estilo.css', type='http', auth='public', methods=['GET'], readonly=True)
    def estilo(self, company=None, v=None, **kw):
        css = _company(company)._marca_css()
        headers = [('Content-Type', 'text/css; charset=utf-8')] + (CACHE if v else [('Cache-Control', 'no-cache')])
        return request.make_response(css, headers)

    @http.route('/marca/fuente/<int:company_id>', type='http', auth='public', methods=['GET'], readonly=True)
    def fuente(self, company_id, **kw):
        company = _company(company_id)
        ext = company._marca_font_ext(company.marca_fuente_nombre)
        if not company.marca_fuente or ext not in FONT_EXT:
            return request.not_found()
        return request.make_response(base64.b64decode(company.marca_fuente),
                                     [('Content-Type', FONT_EXT[ext])] + CACHE)

    @http.route('/marca/icono/<int:company_id>/<int:size>.png', type='http', auth='public', methods=['GET'], readonly=True)
    def icono(self, company_id, size, **kw):
        size = max(16, min(int(size), 512))
        company = _company(company_id)
        source = company.marca_icono or company.logo
        if source:
            data = base64.b64decode(source)
        else:
            with file_open('web/static/img/odoo-icon-192x192.png', 'rb') as f:
                data = f.read()
        try:
            image = image_process(data, size=(size, size), expand=True)
        except Exception:  # noqa: BLE001 - imagen dañada: el ícono por defecto
            with file_open('web/static/img/odoo-icon-192x192.png', 'rb') as f:
                image = f.read()
        return request.make_response(image, [('Content-Type', 'image/png')] + CACHE)


class MarcaWebManifest(WebManifest):

    def _marca_icons(self, company):
        v = company._marca_version()
        return [{'src': f'/marca/icono/{company.id}/{s}.png?v={v}', 'sizes': f'{s}x{s}', 'type': 'image/png'}
                for s in (192, 512)]

    def _get_scoped_app_icons(self, app_id):
        if app_id == 'point_of_sale':
            return self._marca_icons(_company())
        return super()._get_scoped_app_icons(app_id)

    @http.route()
    def scoped_app_manifest(self, app_id, path, app_name=''):
        response = super().scoped_app_manifest(app_id, path, app_name=app_name)
        if app_id != 'point_of_sale':
            return response
        company = _company()
        data = json.loads(response.get_data())
        color = company.primary_color if company.primary_color and HEX.match(company.primary_color) else None
        if color:
            data['theme_color'] = color
        if company.marca_color_fondo and HEX.match(company.marca_color_fondo):
            data['background_color'] = company.marca_color_fondo
        elif color:
            data['background_color'] = color
        if not app_name:
            data['name'] = company._marca_app_name()
        return request.make_json_response(data, {'Content-Type': 'application/manifest+json'})
