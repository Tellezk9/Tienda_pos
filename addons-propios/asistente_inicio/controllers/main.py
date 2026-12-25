import base64
import json
import logging
import os
import re
import socket

from odoo import http, sql_db
from odoo.http import request
from odoo.tools import config, file_open

from odoo.addons.web.controllers.database import Database

from . import creador

_logger = logging.getLogger(__name__)
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
CORREO = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
MAX_LOGO = 2 * 1024 * 1024


def _nombre_producto():
    try:
        with file_open('marca_producto/producto.json', 'r') as f:
            return json.load(f).get('nombre') or 'Tienda Pos'
    except (OSError, ValueError):
        return 'Tienda Pos'


def _producto():
    try:
        with file_open('marca_producto/producto.json', 'r') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _nombre_tienda():
    bases = http.db_list(force=True)
    if not bases:
        return ''
    try:
        with sql_db.db_connect(bases[0]).cursor() as cr:
            cr.execute("SELECT name FROM res_company ORDER BY id LIMIT 1")
            fila = cr.fetchone()
            return fila[0] if fila else ''
    except Exception:  # noqa: BLE001 - es solo informativo
        _logger.debug('No se pudo leer el nombre de la tienda', exc_info=True)
        return ''


def _hay_tienda():
    return bool(http.db_list(force=True))


def _es_local():
    addr = request.httprequest.remote_addr or ''
    return addr in ('127.0.0.1', '::1', 'localhost') or addr.startswith('::ffff:127.')


def _json(data, status=200):
    return request.make_response(json.dumps(data, ensure_ascii=False), [('Content-Type', 'application/json; charset=utf-8')],
                                 status=status)


def _guardar_clave(resultado):
    """Deja la clave de soporte junto al archivo de configuración (carpeta solo para administradores)."""
    try:
        conf = config.get('config') or ''
        carpeta = os.path.dirname(conf) or config.get('data_dir')
        ruta = os.path.join(carpeta, 'clave_soporte.txt')
        with open(ruta, 'w', encoding='utf-8') as f:
            f.write('Tienda: %s\nUsuario de soporte: admin\nClave de soporte: %s\n'
                    % (resultado['dbname'], resultado['clave_soporte']))
        return ruta
    except OSError:
        _logger.warning('Asistente: no se pudo guardar la clave de soporte en disco')
        return None


class Bienvenida(http.Controller):

    @http.route('/bienvenida', type='http', auth='none', save_session=False)
    def bienvenida(self, **kw):
        if _hay_tienda():
            return request.redirect('/odoo', 303)
        if not _es_local():
            return request.make_response('La primera configuración solo se hace desde el computador de la tienda.', status=403)
        with file_open('asistente_inicio/static/src/bienvenida.html', 'r') as f:
            html = f.read()
        html = html.replace('{{PRODUCTO}}', _nombre_producto())
        return request.make_response(html, [('Content-Type', 'text/html; charset=utf-8')])

    @http.route('/bienvenida/crear', type='http', auth='none', methods=['POST'], csrf=False, save_session=False)
    def crear(self, **kw):
        if not _es_local():
            return _json({'error': 'Solo desde el computador de la tienda.'}, 403)
        if _hay_tienda():
            return _json({'error': 'Esta tienda ya está configurada.'}, 409)
        if creador.en_curso():
            return _json({'error': 'Ya hay una configuración en curso.'}, 409)
        try:
            d = json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except ValueError:
            return _json({'error': 'Datos inválidos.'}, 400)

        errores = {}
        negocio = (d.get('negocio') or '').strip()
        if len(negocio) < 2:
            errores['negocio'] = 'Escribe el nombre del negocio.'
        nit, err = creador.normalizar_nit(d.get('nit'))
        if err:
            errores['nit'] = err
        dueno_nombre = (d.get('dueno_nombre') or '').strip()
        if not dueno_nombre:
            errores['dueno_nombre'] = 'Escribe el nombre del dueño.'
        correo = (d.get('dueno_correo') or '').strip().lower()
        if not CORREO.match(correo):
            errores['dueno_correo'] = 'Escribe un correo válido.'
        clave = d.get('dueno_clave') or ''
        if len(clave) < 8:
            errores['dueno_clave'] = 'La contraseña debe tener al menos 8 caracteres.'
        elif clave != (d.get('dueno_clave2') or ''):
            errores['dueno_clave2'] = 'Las contraseñas no coinciden.'
        pin = (d.get('dueno_pin') or '').strip()
        if pin and not (pin.isdigit() and 4 <= len(pin) <= 6):
            errores['dueno_pin'] = 'El PIN debe tener de 4 a 6 números.'
        for key in ('color_principal', 'color_secundario', 'color_texto', 'color_fondo'):
            if d.get(key) and not HEX.match(d[key]):
                errores[key] = 'Color inválido.'
        logo = d.get('logo') or ''
        if logo:
            logo = logo.split(',', 1)[-1]
            try:
                raw = base64.b64decode(logo, validate=True)
            except ValueError:
                raw = b''
                errores['logo'] = 'No se pudo leer la imagen.'
            if len(raw) > MAX_LOGO:
                errores['logo'] = 'El logo pesa más de 2 MB. Usa una imagen más liviana.'
            elif raw and not (raw[:8] == b'\x89PNG\r\n\x1a\n' or raw[:3] == b'\xff\xd8\xff'):
                errores['logo'] = 'El logo debe ser PNG o JPG.'
        if errores:
            return _json({'errores': errores}, 422)

        datos = {
            'negocio': negocio, 'dbname': creador.nombre_base(negocio), 'nit': nit,
            'telefono': (d.get('telefono') or '').strip(), 'ciudad': (d.get('ciudad') or '').strip(),
            'direccion': (d.get('direccion') or '').strip(), 'correo': correo,
            'color_principal': d.get('color_principal'), 'color_secundario': d.get('color_secundario'),
            'color_texto': d.get('color_texto'), 'color_fondo': d.get('color_fondo'),
            'logo': logo or False, 'dueno_nombre': dueno_nombre, 'dueno_correo': correo, 'dueno_clave': clave, 'dueno_pin': pin,
            'codigo_cliente': (d.get('codigo_cliente') or '').strip(),
        }
        if not creador.iniciar(datos):
            return _json({'error': 'Ya hay una configuración en curso.'}, 409)
        return _json({'ok': True})

    @http.route('/bienvenida/estado', type='http', auth='none', save_session=False)
    def estado(self, **kw):
        if not _es_local():
            return _json({'error': 'Solo desde el computador de la tienda.'}, 403)
        e = creador.ESTADO
        data = {'paso': e['paso'], 'pasos': e['pasos'][-12:], 'error': e['error'], 'listo': e['listo']}
        if e['listo'] and e['resultado'].get('clave_soporte'):
            # La clave se muestra una sola vez y queda guardada en un archivo del servidor.
            ruta = _guardar_clave(e['resultado'])
            data['resultado'] = {'usuario': e['resultado']['usuario'], 'clave_soporte': e['resultado']['clave_soporte'],
                                 'archivo': ruta}
            e['resultado'] = {'usuario': e['resultado']['usuario']}
        elif e['listo']:
            data['resultado'] = e['resultado']
        return _json(data)


class Descubrir(http.Controller):

    @http.route('/tienda/descubrir', type='http', auth='none', save_session=False, cors='*')
    def descubrir(self, **kw):
        """Las cajas adicionales del local preguntan aquí para encontrar el computador principal.
        Solo dice qué programa es, el nombre de la tienda y el del equipo: nada privado."""
        p = _producto()
        return _json({'producto': p.get('nombre') or 'Tienda Pos', 'id': p.get('id') or 'TiendaPos',
                      'tienda': _nombre_tienda(), 'equipo': socket.gethostname(),
                      'puerto': int(config.get('http_port') or 8069), 'lista': _hay_tienda()})


class DatabaseBienvenida(Database):

    @http.route()
    def selector(self, **kw):
        # Sin ninguna tienda creada, en vez de la pantalla técnica del motor se abre el asistente.
        if not _hay_tienda() and _es_local():
            return request.redirect('/bienvenida', 303)
        return super().selector(**kw)
