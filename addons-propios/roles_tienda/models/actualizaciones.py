import json
import logging
import os
import subprocess
import sys
import urllib.error
import urllib.request

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import file_open

_logger = logging.getLogger(__name__)

ESTADOS = [
    ('desarrollo', 'Equipo de desarrollo'),
    ('desconocido', 'Sin revisar todavía'),
    ('buscando', 'Buscando...'),
    ('al_dia', 'Al día'),
    ('disponible', 'Hay una versión nueva'),
    ('actualizando', 'Actualizando...'),
    ('actualizado', 'Actualizado'),
    ('instalador', 'Necesita el instalador completo'),
    ('sin_conexion', 'Sin conexión'),
    ('error', 'No se pudo actualizar'),
]


def _producto():
    try:
        with file_open('marca_producto/producto.json', 'r') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {'nombre': 'Tienda Pos', 'id': 'TiendaPos'}


def _instalacion(id_producto):
    """Carpeta del programa y de los datos, según lo que dejó el instalador en Windows."""
    if sys.platform != 'win32':
        return None
    import winreg
    # Primero la parte de 64 bits; las instalaciones hechas con el instalador anterior quedaron en la de 32.
    for vista in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\%s' % id_producto, 0,
                                winreg.KEY_READ | vista) as k:
                datos = {}
                for nombre in ('InstallDir', 'DataDir', 'Version', 'Tarea'):
                    try:
                        datos[nombre] = winreg.QueryValueEx(k, nombre)[0]
                    except OSError:
                        datos[nombre] = ''
                if datos.get('InstallDir'):
                    return datos
        except OSError:
            continue
    return None


def _version(v):
    try:
        return tuple(int(x) for x in str(v).split('.'))
    except ValueError:
        return (0,)


class TiendaActualizaciones(models.TransientModel):
    _name = 'tienda.actualizaciones'
    _description = 'Actualizaciones del programa'

    version_instalada = fields.Char('Versión instalada', readonly=True)
    version_nueva = fields.Char('Versión disponible', readonly=True)
    estado = fields.Selection(ESTADOS, readonly=True)
    mensaje = fields.Char(readonly=True)
    fecha = fields.Char('Última revisión', readonly=True)
    puede_actualizar = fields.Boolean(readonly=True)

    @api.model
    def default_get(self, campos):
        res = super().default_get(campos)
        res.update(self._leer_estado())
        return res

    @api.model
    def _leer_estado(self):
        p = _producto()
        inst = _instalacion(p.get('id') or 'TiendaPos')
        if not inst:
            return {'estado': 'desconocido', 'version_instalada': p.get('version') or '',
                    'mensaje': _('Este equipo no se instaló con el instalador: puedes buscar, pero no instalar desde aquí.'),
                    'puede_actualizar': False}
        res = {'version_instalada': inst['Version'], 'estado': 'desconocido', 'puede_actualizar': True,
               'mensaje': _('Se revisa sola cada madrugada y al prender el computador.')}
        archivo = os.path.join(inst['DataDir'], 'registros', 'actualizacion_estado.json')
        try:
            with open(archivo, encoding='utf-8-sig') as f:
                e = json.load(f)
            res.update({'estado': e.get('estado') or 'desconocido', 'mensaje': e.get('mensaje') or '',
                        'fecha': e.get('fecha') or '', 'version_nueva': e.get('version_nueva') or ''})
        except (OSError, ValueError):
            pass
        return res

    @api.model
    def _url_actualizaciones(self, inst):
        if inst:
            try:
                with open(os.path.join(inst['InstallDir'], 'scripts', 'actualizaciones.json'), encoding='utf-8-sig') as f:
                    return (json.load(f).get('url') or '').rstrip('/')
            except (OSError, ValueError):
                pass
        return (_producto().get('actualizaciones_url') or '').rstrip('/')

    @api.model
    def _version_publicada(self, url):
        """Devuelve (versión, error). Solo consulta: no instala nada."""
        if not url:
            return '', _('No hay una dirección de actualizaciones configurada.')
        try:
            with urllib.request.urlopen(url + '/version.json', timeout=10) as r:
                return json.loads(r.read().decode('utf-8')).get('version') or '', ''
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return '', _('Todavía no hay versiones publicadas.')
            return '', _('El servidor de actualizaciones respondió con un error (%s).', e.code)
        except Exception:  # noqa: BLE001 - sin internet
            _logger.info('No se pudo consultar la versión publicada', exc_info=True)
            return '', _('No hay conexión a internet o el servidor de actualizaciones no responde.')

    def _reabrir(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new', 'name': _('Buscar actualizaciones')}

    def action_consultar(self):
        """Botón "Buscar": pregunta si hay una versión nueva y lo muestra aquí mismo."""
        self.ensure_one()
        p = _producto()
        inst = _instalacion(p.get('id') or 'TiendaPos')
        actual = (inst or {}).get('Version') or p.get('version') or ''
        nueva, error = self._version_publicada(self._url_actualizaciones(inst))
        ahora = fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%Y-%m-%d %H:%M')
        if error:
            self.write({'estado': 'sin_conexion', 'mensaje': error, 'fecha': ahora, 'version_nueva': False})
        elif nueva and _version(nueva) > _version(actual):
            self.write({'estado': 'disponible', 'version_nueva': nueva, 'fecha': ahora,
                        'mensaje': _('Hay una versión nueva: %s. Dale "Instalar ahora" o se instala sola esta madrugada.', nueva)
                        if inst else _('Hay una versión nueva: %s. Instálala con el instalador nuevo.', nueva)})
        else:
            self.write({'estado': 'al_dia', 'version_nueva': False, 'fecha': ahora,
                        'mensaje': _('Todo está al día. Tienes la última versión (%s).', actual)})
        return self._reabrir()

    def action_buscar(self):
        p = _producto()
        inst = _instalacion(p.get('id') or 'TiendaPos')
        if not inst:
            raise UserError(_('Este equipo no tiene el programa instalado con el instalador.'))
        # El nombre con el que se creó la tarea (no cambia aunque después se le cambie el nombre al producto)
        tarea = inst.get('Tarea') or '%s - actualizaciones' % (p.get('nombre') or 'Tienda Pos')
        # La tarea programada corre aparte del programa: puede detenerlo, actualizarlo y volverlo a prender.
        r = subprocess.run(['schtasks.exe', '/Run', '/TN', tarea], capture_output=True, text=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if r.returncode != 0:
            raise UserError(_('No se pudo iniciar la búsqueda de actualizaciones:\n%s', (r.stderr or r.stdout).strip()))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'info', 'sticky': True, 'title': _('Buscando actualizaciones'),
                       'message': _('Si hay una versión nueva se instala sola: el programa se cierra y vuelve '
                                    'a abrir en unos minutos. Si estás vendiendo, termina la venta primero. '
                                    'Abre esta pantalla otra vez para ver cómo va.')},
        }
