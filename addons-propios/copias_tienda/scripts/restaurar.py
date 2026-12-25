"""Recupera una copia de la tienda (.zip con <base>/<base>.dump y <base>/archivos/).

Lo lanza restaurar.ps1 desde una tarea de Windows, fuera del programa, porque hay que apagarlo.
1. Guarda una copia de lo actual.   2. Apaga el programa.   3. Reemplaza la base y las fotos.
4. Pone la base al día con la versión instalada.   5. Prende y revisa.
Si algo falla, vuelve a dejar todo como estaba.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

A = None
ESTADO = None


def ahora():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M')


def anotar(texto):
    linea = '%s %s' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), texto)
    print(linea, flush=True)
    try:
        with open(os.path.join(A.datos, 'registros', 'recuperar_copia.log'), 'a', encoding='utf-8') as f:
            f.write(linea + '\n')
    except OSError:
        pass


def estado(e, mensaje):
    anotar('[%s] %s' % (e, mensaje))
    try:
        with open(ESTADO, 'w', encoding='utf-8') as f:
            json.dump({'estado': e, 'mensaje': mensaje, 'fecha': ahora()}, f, ensure_ascii=False)
    except OSError:
        pass


def correr(args, env=None, que=''):
    r = subprocess.run(args, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.stdout.strip():
        anotar('    ' + r.stdout.strip()[-2000:].replace('\n', '\n    '))
    if r.stderr.strip():
        anotar('    ' + r.stderr.strip()[-2000:].replace('\n', '\n    '))
    return r


def pg(nombre):
    exe = os.path.join(A.pg_bin, nombre + ('.exe' if os.name == 'nt' else ''))
    return exe if os.path.exists(exe) else (shutil.which(nombre) or nombre)


def entorno(clave):
    env = dict(os.environ, PGPASSWORD=clave or '')
    return env


def conexion(usuario):
    return ['-h', A.pg_host, '-p', str(A.pg_port), '-U', usuario]


def sql(consulta, base='postgres'):
    r = correr([pg('psql')] + conexion(A.pg_super) + ['-d', base, '-v', 'ON_ERROR_STOP=1', '-At', '-c', consulta],
               env=entorno(A.pg_super_clave))
    if r.returncode != 0:
        raise RuntimeError('La base de datos no aceptó: %s' % consulta[:80])
    return [x for x in r.stdout.splitlines() if x.strip()]


def bases_actuales():
    return sql("SELECT datname FROM pg_database WHERE datdba = (SELECT oid FROM pg_roles WHERE rolname = '%s') "
               "AND NOT datistemplate" % A.rol.replace("'", "''"))


def servicio(accion):
    if A.sin_servicio:
        return
    subprocess.run(['sc.exe', accion, A.id], capture_output=True)
    objetivo = 'STOPPED' if accion == 'stop' else 'RUNNING'
    for _ in range(60):
        r = subprocess.run(['sc.exe', 'query', A.id], capture_output=True, text=True)
        if objetivo in r.stdout:
            return
        time.sleep(2)


def responde():
    if A.sin_servicio:
        return True
    for _ in range(90):
        try:
            urllib.request.urlopen('http://127.0.0.1:%s/web/login' % A.puerto, timeout=5)
            return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2)
    return False


def leer_copia(zip_path, destino):
    with zipfile.ZipFile(zip_path) as z:
        nombres = [n.lstrip('./') for n in z.namelist()]
        dumps = [n for n in nombres if re.fullmatch(r'[^/]+/[^/]+\.dump', n)]
        if not dumps:
            raise RuntimeError('El archivo no es una copia de la tienda (no trae la base de datos).')
        z.extractall(destino)
    base = dumps[0].split('/')[0]
    dump = os.path.join(destino, dumps[0])
    if not os.path.exists(dump):
        dump = os.path.join(destino, '.', dumps[0])
    archivos = os.path.join(os.path.dirname(dump), 'archivos')
    if not re.fullmatch(r'[A-Za-z0-9_\-]+', base):
        raise RuntimeError('El nombre de la tienda en la copia no es válido.')
    return base, dump, archivos if os.path.isdir(archivos) else None


def modulos():
    carpeta = os.path.join(A.app, 'app', 'addons_tienda')
    return ','.join(sorted(m for m in os.listdir(carpeta) if os.path.exists(os.path.join(carpeta, m, '__manifest__.py'))))


def main():
    global A, ESTADO
    p = argparse.ArgumentParser()
    p.add_argument('--app', required=True)
    p.add_argument('--datos', required=True)
    p.add_argument('--id', required=True)
    p.add_argument('--zip', required=True)
    p.add_argument('--puerto', default='8069')
    p.add_argument('--tarea', default='')
    p.add_argument('--conf', default='')
    p.add_argument('--python', default='')
    p.add_argument('--pg-bin', default='')
    p.add_argument('--pg-host', default='127.0.0.1')
    p.add_argument('--pg-port', default='')
    p.add_argument('--pg-super', default='postgres')
    p.add_argument('--pg-super-clave', default=None)
    p.add_argument('--sin-servicio', action='store_true')
    A = p.parse_args()
    ESTADO = os.path.join(A.datos, 'registros', 'restauracion_estado.json')
    os.makedirs(os.path.join(A.datos, 'registros'), exist_ok=True)

    sec = {}
    try:
        with open(os.path.join(A.datos, 'config', 'secretos.json'), encoding='utf-8-sig') as f:
            sec = json.load(f)
    except (OSError, ValueError):
        pass
    A.rol = sec.get('usuario') or A.id.lower()
    if A.pg_super_clave is None:
        A.pg_super_clave = sec.get('postgres', '')
    A.pg_bin = A.pg_bin or os.path.join(A.app, 'pgsql', 'bin')
    if not A.pg_port:
        A.pg_port = '5440'
        try:
            with open(os.path.join(A.datos, 'basedatos', 'postgresql.conf'), encoding='utf-8', errors='replace') as f:
                puertos = re.findall(r'(?m)^\s*port\s*=\s*(\d+)', f.read())
            if puertos:
                A.pg_port = puertos[-1]
        except OSError:
            pass
    A.conf = A.conf or os.path.join(A.datos, 'config', 'servidor.conf')
    A.python = A.python or os.path.join(A.app, 'python', 'python.exe')
    filestore = os.path.join(A.datos, 'datos', 'filestore')
    fecha = datetime.datetime.now().strftime('%Y%m%d-%H%M')
    respaldos = os.path.join(A.datos, 'respaldos')
    os.makedirs(respaldos, exist_ok=True)
    trabajo = tempfile.mkdtemp(prefix='recuperar-', dir=os.path.join(A.datos, 'copias'))

    copias_previas, movidos, nueva, apagado, creada = {}, {}, None, False, False
    try:
        estado('recuperando', 'Revisando la copia...')
        nueva, dump, archivos = leer_copia(A.zip, trabajo)
        anotar('Copia de la tienda "%s"' % nueva)

        actuales = bases_actuales()
        todas = sql('SELECT datname FROM pg_database')
        if nueva in todas and nueva not in actuales:
            # Nunca se toca una base que no sea de esta tienda.
            raise RuntimeError('Ya existe otra base de datos llamada "%s" que no es de esta tienda.' % nueva)

        estado('recuperando', 'Guardando una copia de lo que hay ahora (por si acaso)...')
        for db in actuales:
            destino = os.path.join(respaldos, '%s-antes-de-recuperar-%s.dump' % (db, fecha))
            r = correr([pg('pg_dump')] + conexion(A.pg_super) + ['-Fc', '-f', destino, db], env=entorno(A.pg_super_clave))
            if r.returncode != 0:
                raise RuntimeError('No se pudo guardar la copia de lo actual (%s).' % db)
            copias_previas[db] = destino

        estado('recuperando', 'Cerrando el programa...')
        servicio('stop')
        apagado = True

        estado('recuperando', 'Cargando la copia...')
        for db in actuales:
            sql('DROP DATABASE "%s" WITH (FORCE)' % db)
        sql('CREATE DATABASE "%s" OWNER "%s" ENCODING \'UTF8\' TEMPLATE template0' % (nueva, A.rol))
        creada = True
        r = correr([pg('pg_restore')] + conexion(A.pg_super) + ['--no-owner', '--role=' + A.rol, '-d', nueva, dump],
                   env=entorno(A.pg_super_clave))
        if r.returncode != 0 and not sql('SELECT 1 FROM pg_tables WHERE tablename = \'res_company\'', base=nueva):
            raise RuntimeError('La copia no se pudo cargar en la base de datos.')

        os.makedirs(filestore, exist_ok=True)
        for db in set(actuales) | {nueva}:
            actual = os.path.join(filestore, db)
            if os.path.isdir(actual):
                movidos[db] = actual + '.anterior-' + fecha
                os.replace(actual, movidos[db])
        if archivos:
            shutil.copytree(archivos, os.path.join(filestore, nueva))

        estado('recuperando', 'Poniendo la copia al día con esta versión del programa...')
        mods = modulos()
        r = correr([A.python, os.path.join(A.app, 'app', 'odoo-bin'), '-c', A.conf, '-d', nueva,
                    '-i', mods, '-u', mods, '--stop-after-init', '--no-http'])
        if r.returncode != 0:
            raise RuntimeError('No se pudo poner la copia al día con esta versión.')

        estado('recuperando', 'Abriendo el programa...')
        servicio('start')
        if not responde():
            raise RuntimeError('El programa no abrió con la copia.')
        estado('listo', 'Copia recuperada (%s). Entra con el usuario y la contraseña que había en esa copia.' % nueva)
        for viejo in movidos.values():
            shutil.rmtree(viejo, ignore_errors=True)
        return 0
    except Exception as e:  # noqa: BLE001
        anotar('FALLÓ: %s. Volviendo a como estaba...' % e)
        try:
            if apagado:
                servicio('stop')
                # Solo se borra la base que creó esta recuperación.
                if creada and nueva not in copias_previas:
                    sql('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % nueva)
                for db, archivo in copias_previas.items():
                    sql('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % db)
                    sql('CREATE DATABASE "%s" OWNER "%s" ENCODING \'UTF8\' TEMPLATE template0' % (db, A.rol))
                    correr([pg('pg_restore')] + conexion(A.pg_super) + ['--no-owner', '--role=' + A.rol, '-d', db, archivo],
                           env=entorno(A.pg_super_clave))
                if creada and nueva not in movidos:
                    shutil.rmtree(os.path.join(filestore, nueva), ignore_errors=True)
                for db, viejo in movidos.items():
                    if os.path.isdir(viejo):
                        shutil.rmtree(os.path.join(filestore, db), ignore_errors=True)
                        os.replace(viejo, os.path.join(filestore, db))
                servicio('start')
        except Exception as e2:  # noqa: BLE001
            anotar('No se pudo volver atrás del todo: %s' % e2)
        estado('error', 'No se pudo recuperar la copia: %s La tienda quedó como estaba.' % e)
        return 1
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)
        try:
            os.remove(A.zip)
        except OSError:
            pass
        if A.tarea and os.name == 'nt':
            subprocess.run(['schtasks.exe', '/Delete', '/TN', A.tarea, '/F'], capture_output=True)


if __name__ == '__main__':
    sys.exit(main())
