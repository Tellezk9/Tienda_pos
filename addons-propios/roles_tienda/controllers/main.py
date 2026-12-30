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


class ImpresionTienda(http.Controller):
    """Impresión directa: solo para la caja que corre en este mismo computador."""

    @staticmethod
    def _es_local():
        return (request.httprequest.remote_addr or '') in ('127.0.0.1', '::1', '::ffff:127.0.0.1')

    @http.route('/tienda/impresora/estado', type='jsonrpc', auth='user')
    def impresora_estado(self):
        from ..models.impresora import ajustes, es_windows
        return {'directa': bool(self._es_local() and es_windows() and ajustes(request.env)['directa'])}

    @http.route('/tienda/imprimir', type='jsonrpc', auth='user')
    def imprimir(self, imagen):
        import base64
        import logging
        from ..models.impresora import imprimir
        if not self._es_local():
            return {'result': False, 'error': 'Esta caja no está en el computador de la impresora.'}
        try:
            nombre = imprimir(request.env, base64.b64decode(imagen))
        except Exception as e:  # la caja muestra el motivo y ofrece imprimir con el navegador
            logging.getLogger(__name__).warning('No se pudo imprimir el recibo: %s', e)
            return {'result': False, 'error': str(e)}
        return {'result': True, 'impresora': nombre}

    @http.route('/tienda/cajon', type='jsonrpc', auth='user')
    def cajon(self):
        from ..models.impresora import abrir_cajon_bytes, impresora_a_usar, imprimir_raw
        if not self._es_local():
            return {'result': False}
        try:
            imprimir_raw(impresora_a_usar(request.env), abrir_cajon_bytes(), 'Abrir cajón')
        except Exception as e:
            return {'result': False, 'error': str(e)}
        return {'result': True}


class LogoRecibo(http.Controller):

    @http.route('/tienda/logo_recibo/<int:compania>', type='http', auth='user', methods=['GET'])
    def logo_recibo(self, compania, **kw):
        import base64
        from ..models.impresora import logo_blanco_negro
        empresa = request.env['res.company'].browse(compania).exists()
        if not empresa or empresa not in request.env.user.company_ids or not empresa.logo:
            return request.not_found()
        try:
            png = logo_blanco_negro(base64.b64decode(empresa.logo))
        except Exception:
            return request.redirect('/web/image/res.company/%d/logo' % empresa.id)
        return request.make_response(png, [('Content-Type', 'image/png'),
                                           ('Cache-Control', 'private, max-age=3600')])
