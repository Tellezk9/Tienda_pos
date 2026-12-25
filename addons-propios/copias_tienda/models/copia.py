import base64
import datetime
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import config, file_open

_logger = logging.getLogger(__name__)
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts')


def producto():
    try:
        with file_open('marca_producto/producto.json', 'r') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {'nombre': 'Tienda Pos', 'id': 'TiendaPos'}


def instalacion():
    """Carpetas y puertos de la instalación (lo que dejó el instalador en Windows). None si no hay."""
    if sys.platform != 'win32':
        return None
    import winreg
    pid = producto().get('id') or 'TiendaPos'
    for vista in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\%s' % pid, 0, winreg.KEY_READ | vista) as k:
                datos = {}
                for n in ('InstallDir', 'DataDir', 'PuertoWeb'):
                    try:
                        datos[n] = winreg.QueryValueEx(k, n)[0]
                    except OSError:
                        datos[n] = ''
                if datos['InstallDir']:
                    return datos
        except OSError:
            continue
    return None


def programa_pg(nombre):
    inst = instalacion()
    if inst:
        exe = os.path.join(inst['InstallDir'], 'pgsql', 'bin', nombre + '.exe')
        if os.path.exists(exe):
            return exe
    return shutil.which(nombre) or nombre


def hacer_copia(dbname, destino):
    """Copia completa: base de datos (formato pg_dump) + fotos y adjuntos. Mismo formato que la del desinstalador."""
    trabajo = tempfile.mkdtemp(prefix='copia-')
    try:
        dump = os.path.join(trabajo, dbname + '.dump')
        args = [programa_pg('pg_dump'), '-Fc', '-f', dump]
        if config.get('db_host'):
            args += ['-h', config['db_host']]
        if config.get('db_port'):
            args += ['-p', str(config['db_port'])]
        if config.get('db_user'):
            args += ['-U', config['db_user']]
        env = dict(os.environ, PGPASSWORD=config.get('db_password') or '')
        r = subprocess.run(args + [dbname], env=env, capture_output=True, text=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if r.returncode != 0:
            raise UserError(_('No se pudo hacer la copia de la base de datos:\n%s', (r.stderr or '')[-500:]))
        archivos = config.filestore(dbname)
        with zipfile.ZipFile(destino, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            z.writestr('LEEME.txt', 'Copia de la tienda hecha el %s.\r\nPara recuperarla: Configuración > Copias de '
                       'seguridad > Recuperar una copia.\r\n' % datetime.datetime.now().strftime('%d/%m/%Y %H:%M'))
            z.write(dump, '%s/%s.dump' % (dbname, dbname))
            if os.path.isdir(archivos):
                for raiz, _dirs, nombres in os.walk(archivos):
                    for n in nombres:
                        ruta = os.path.join(raiz, n)
                        z.write(ruta, '%s/archivos/%s' % (dbname, os.path.relpath(ruta, archivos).replace(os.sep, '/')))
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)


def revisar_copia(ruta):
    """Devuelve el nombre de la tienda de la copia, o lanza un error claro."""
    try:
        with zipfile.ZipFile(ruta) as z:
            nombres = [n.lstrip('./') for n in z.namelist()]
    except zipfile.BadZipFile:
        raise UserError(_('Ese archivo no es una copia de la tienda (debe ser el .zip de una copia).'))
    dumps = [n for n in nombres if re.fullmatch(r'[^/]+/[^/]+\.dump', n)]
    if not dumps:
        raise UserError(_('Ese .zip no trae una copia de la tienda.'))
    return dumps[0].split('/')[0]


class TiendaCopia(models.TransientModel):
    _name = 'tienda.copia'
    _description = 'Copias de seguridad de la tienda'

    archivo = fields.Binary('Copia a recuperar', help='El .zip de una copia (descargada aquí o la que deja el desinstalador en Documentos).')
    archivo_nombre = fields.Char()
    entiendo = fields.Boolean('Entiendo que se reemplaza todo lo que hay ahora por lo de la copia')
    estado = fields.Char(readonly=True)
    mensaje = fields.Char(readonly=True)
    fecha = fields.Char(readonly=True)
    instalado = fields.Boolean(readonly=True)

    def _verificar(self):
        if not self.env.user.has_group('point_of_sale.group_pos_manager'):
            raise AccessError(_('Solo el dueño puede manejar las copias de seguridad.'))

    @api.model
    def default_get(self, campos):
        self._verificar()
        res = super().default_get(campos)
        inst = instalacion()
        res['instalado'] = bool(inst)
        if inst:
            try:
                with open(os.path.join(inst['DataDir'], 'registros', 'restauracion_estado.json'), encoding='utf-8-sig') as f:
                    e = json.load(f)
                res.update({'estado': e.get('estado'), 'mensaje': e.get('mensaje'), 'fecha': e.get('fecha')})
            except (OSError, ValueError):
                pass
        return res

    def action_descargar(self):
        self._verificar()
        return {'type': 'ir.actions.act_url', 'url': '/tienda/copia/descargar', 'target': 'self'}

    def action_recuperar(self):
        self.ensure_one()
        self._verificar()
        inst = instalacion()
        if not inst:
            raise UserError(_('Recuperar copias solo funciona en un computador instalado con el instalador.'))
        if not self.archivo:
            raise UserError(_('Elige el .zip de la copia.'))
        if not self.entiendo:
            raise UserError(_('Marca la casilla para confirmar que se reemplaza todo lo actual.'))
        carpeta = os.path.join(inst['DataDir'], 'copias')
        pendiente = os.path.join(carpeta, 'pendiente')
        os.makedirs(pendiente, exist_ok=True)
        zip_path = os.path.join(pendiente, 'copia.zip')
        with open(zip_path, 'wb') as f:
            f.write(base64.b64decode(self.archivo))
        tienda = revisar_copia(zip_path)
        # Los scripts se copian fuera del programa: la recuperación lo apaga y lo pone al día.
        for n in ('restaurar.ps1', 'restaurar.py'):
            shutil.copy(os.path.join(SCRIPTS, n), os.path.join(carpeta, n))
        p = producto()
        tarea = '%s - recuperar copia' % (p.get('nombre') or 'Tienda Pos')
        with open(os.path.join(pendiente, 'solicitud.json'), 'w', encoding='utf-8') as f:
            json.dump({'id': p.get('id') or 'TiendaPos', 'zip': zip_path, 'tarea': tarea,
                       'usuario': self.env.user.login, 'fecha': fields.Datetime.now().isoformat()}, f)
        with open(os.path.join(inst['DataDir'], 'registros', 'restauracion_estado.json'), 'w', encoding='utf-8') as f:
            json.dump({'estado': 'recuperando', 'mensaje': _('Empezando...'), 'fecha': ''}, f)
        comando = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%s"' % os.path.join(carpeta, 'restaurar.ps1')
        sin_ventana = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        r = subprocess.run(['schtasks.exe', '/Create', '/TN', tarea, '/TR', comando, '/SC', 'ONCE', '/ST', '23:59',
                            '/RU', 'SYSTEM', '/RL', 'HIGHEST', '/F'], capture_output=True, text=True, creationflags=sin_ventana)
        if r.returncode == 0:
            r = subprocess.run(['schtasks.exe', '/Run', '/TN', tarea], capture_output=True, text=True, creationflags=sin_ventana)
        if r.returncode != 0:
            raise UserError(_('No se pudo empezar a recuperar la copia:\n%s', (r.stderr or r.stdout).strip()))
        _logger.info('Recuperación de la copia "%s" pedida por %s', tienda, self.env.user.login)
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'type': 'warning', 'sticky': True, 'title': _('Recuperando la copia'),
                           'message': _('El programa se cierra y vuelve a abrir en unos minutos con la copia "%s". '
                                        'Después entra con el usuario y la contraseña que había en esa copia.', tienda)}}
