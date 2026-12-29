import json
import socket
import threading
import time

from odoo import http
from odoo.http import request

from ..models.actualizaciones import estado_actualizacion


_INTERNET = {'hora': 0.0, 'hay': None}
_REVISANDO = threading.Lock()
# IPs fijas (sin depender del DNS): Cloudflare, Google y Quad9.
_DESTINOS = (('1.1.1.1', 443), ('8.8.8.8', 443), ('9.9.9.9', 443))


def hay_internet():
    """Revisa si este computador sale a internet. Guarda la respuesta 15 s para no revisar en cada pedido."""
    if _INTERNET['hay'] is not None and time.time() - _INTERNET['hora'] < 15:
        return _INTERNET['hay']
    with _REVISANDO:
        if _INTERNET['hay'] is not None and time.time() - _INTERNET['hora'] < 15:
            return _INTERNET['hay']
        hay = False
        for destino in _DESTINOS:
            try:
                socket.create_connection(destino, timeout=2).close()
                hay = True
                break
            except OSError:
                continue
        _INTERNET.update(hora=time.time(), hay=hay)
        return hay


class ActualizacionTienda(http.Controller):

    @http.route('/tienda/internet', type='http', auth='user', methods=['GET'], save_session=False)
    def internet(self, **kw):
        return request.make_response(json.dumps({'internet': hay_internet()}),
                                     [('Content-Type', 'application/json'), ('Cache-Control', 'no-store')])


    @http.route('/tienda/actualizacion/estado', type='http', auth='user', methods=['GET'], save_session=False)
    def estado(self, **kw):
        if not request.env.user.has_group('point_of_sale.group_pos_manager'):
            return request.make_response('{}', [('Content-Type', 'application/json')], status=403)
        return request.make_response(json.dumps(estado_actualizacion(), ensure_ascii=False),
                                     [('Content-Type', 'application/json; charset=utf-8'), ('Cache-Control', 'no-store')])
