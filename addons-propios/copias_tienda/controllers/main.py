import datetime
import os
import tempfile

from odoo import _, http
from odoo.exceptions import AccessError
from odoo.http import content_disposition, request

from ..models.copia import hacer_copia, producto


class CopiasTienda(http.Controller):

    @http.route('/tienda/copia/descargar', type='http', auth='user')
    def descargar(self, **kw):
        if not request.env.user.has_group('point_of_sale.group_pos_manager'):
            raise AccessError(_('Solo el dueño puede descargar copias.'))
        fd, ruta = tempfile.mkstemp(suffix='.zip')
        os.close(fd)
        try:
            hacer_copia(request.db, ruta)
            with open(ruta, 'rb') as f:
                datos = f.read()
        finally:
            os.remove(ruta)
        nombre = '%s - copia %s.zip' % (producto().get('nombre') or 'Tienda Pos',
                                         datetime.datetime.now().strftime('%Y-%m-%d_%H-%M'))
        return request.make_response(datos, [('Content-Type', 'application/zip'),
                                             ('Content-Length', str(len(datos))),
                                             ('Content-Disposition', content_disposition(nombre))])
