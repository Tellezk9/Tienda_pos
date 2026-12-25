import json

from odoo import http
from odoo.http import request

from ..models.actualizaciones import estado_actualizacion


class ActualizacionTienda(http.Controller):

    @http.route('/tienda/actualizacion/estado', type='http', auth='user', methods=['GET'], save_session=False)
    def estado(self, **kw):
        if not request.env.user.has_group('point_of_sale.group_pos_manager'):
            return request.make_response('{}', [('Content-Type', 'application/json')], status=403)
        return request.make_response(json.dumps(estado_actualizacion(), ensure_ascii=False),
                                     [('Content-Type', 'application/json; charset=utf-8'), ('Cache-Control', 'no-store')])
