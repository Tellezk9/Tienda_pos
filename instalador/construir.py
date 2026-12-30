"""Compila el instalador de Windows a partir de producto.json.

Uso:  python construir.py            (no necesita nada más: baja solo lo que falte)
      opciones: --motor RUTA  (usar un motor ya descargado)  --modulos RUTA  --sin-compilar

0. Baja el motor en la versión exacta de motor.json (solo la primera vez; queda en cache/motor).

1. Copia producto.json al módulo marca_producto y regenera la marca (nombre, ícono, textos).
2. Arma el paquete: motor (solo los módulos necesarios, solo en español, sin pruebas),
   nuestros módulos, Python para Windows, librerías y el programa de servicio.
3. Compila Instalar-<Nombre>-<versión>.exe con NSIS (makensis).

Para cambiar el nombre del producto: edita producto.json y vuelve a correr este archivo.
"""
import argparse
import ast
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(AQUI, 'cache')
BUILD = os.path.join(AQUI, 'build')
SALIDA = os.path.join(AQUI, 'salida')
LLAVE_PUBLICA = os.path.join(AQUI, 'llave_publica.xml')
LLAVE_PRIVADA = os.path.join(AQUI, '..', 'claves', 'llave_privada.pem')
PY_VERSION = '3.12.11'

NUESTROS = ['facturacion_electronica', 'facturacion_siigo', 'importador_productos', 'tienda_online',
            'tienda_woocommerce', 'marca_empresa', 'roles_tienda', 'asistente_inicio', 'marca_producto', 'copias_tienda']
EXTRAS = [
    'websocket-client==1.8.0',   # conexión permanente con la nube (bot, panel)
]
RAICES = ['point_of_sale', 'l10n_co_pos', 'pos_hr']
PYTHON_URL = ('https://github.com/astral-sh/python-build-standalone/releases/download/20250604/'
              'cpython-3.12.11%2B20250604-x86_64-pc-windows-msvc-install_only.tar.gz')
WINSW_URL = 'https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW.NET461.exe'
# Base de datos y componente de Microsoft: se bajan en el PC de la tienda (tamaños aproximados;
# el instalador pregunta el tamaño real de la descarga al revisar el equipo).
PG_DESCARGA_MB = 300
PG_DISCO_MB = 260
VC_DESCARGA_MB = 25
VC_DISCO_MB = 25
IDIOMAS = ('es.po', 'es_419.po', 'es_CO.po')


def log(t):
    print(t, flush=True)


def leer_producto():
    with open(os.path.join(AQUI, 'producto.json'), encoding='utf-8') as f:
        p = json.load(f)
    for k in ('nombre', 'id', 'version'):
        if not p.get(k):
            sys.exit('producto.json: falta "%s"' % k)
    if not p['id'].isalnum():
        sys.exit('producto.json: "id" solo puede tener letras y números (se usa para el servicio de Windows)')
    return p


def generar_marca(p, modulos):
    destino = os.path.join(modulos, 'marca_producto')
    shutil.copy(os.path.join(AQUI, 'producto.json'), os.path.join(destino, 'producto.json'))
    subprocess.check_call([sys.executable, os.path.join(destino, 'generar.py')])


def manifiestos(raices):
    man = {}
    for r in raices:
        for d in sorted(os.listdir(r)):
            f = os.path.join(r, d, '__manifest__.py')
            if os.path.isfile(f):
                try:
                    man.setdefault(d, (r, ast.literal_eval(open(f, encoding='utf-8').read())))
                except (ValueError, SyntaxError):
                    pass
    return man


def modulos_necesarios(motor, modulos):
    """Los módulos que se instalan (dependencias + los que el motor instala solos), solo de Colombia o genéricos."""
    man = manifiestos([os.path.join(motor, 'addons'), os.path.join(motor, 'odoo', 'addons'), modulos])
    falta = [m for m in NUESTROS if m not in man]
    if falta:
        sys.exit('No encuentro estos módulos: %s' % ', '.join(falta))
    need, pila = set(), ['base', 'web', 'rpc'] + NUESTROS + RAICES
    while pila:
        x = pila.pop()
        if x in need:
            continue
        if x not in man:
            sys.exit('Falta el módulo %s en el motor (revisa motor_partes.txt).' % x)
        need.add(x)
        pila += man[x][1].get('depends', [])
    cambio = True
    while cambio:
        cambio = False
        for n, (r, m) in man.items():
            paises = m.get('countries')
            if n in need or (paises and 'co' not in paises):
                continue
            ai, deps = m.get('auto_install'), set(m.get('depends', []))
            if (ai is True and deps <= need) or (isinstance(ai, list) and set(ai) <= need and deps <= need):
                need.add(n)
                cambio = True
    return sorted(n for n in need if man[n][0] == os.path.join(motor, 'addons'))


def copiar_podado(origen, destino):
    def ignorar(carpeta, nombres):
        fuera = {'__pycache__', 'tests', '.git'}
        base = os.path.basename(carpeta)
        res = [n for n in nombres if n in fuera or n.endswith(('.pyc', '.pyo'))]
        if base in ('i18n', 'i18n_extra'):
            res += [n for n in nombres if n.endswith(('.po', '.pot')) and n not in IDIOMAS]
        return res
    shutil.copytree(origen, destino, ignore=ignorar, dirs_exist_ok=True)


# wkhtmltopdf arma los PDF del programa (facturas, informes de ventas, etc.). Va dentro de
# addons_tienda para que también les llegue a las tiendas ya instaladas con la actualización normal.
WKHTML_URL = 'https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6-1/wkhtmltox-0.12.6-1.msvc2015-win64.exe'
WKHTML_SHA256 = '1efcfaf8472871268fd399865a3e62b435b91d4413009b80830eaaff7a57d088'


def herramienta_pdf(destino):
    exe = os.path.join(CACHE, 'wkhtml', 'wkhtmltopdf.exe')
    if not os.path.exists(exe):
        inst = os.path.join(CACHE, 'wkhtml', os.path.basename(WKHTML_URL))
        descargar(WKHTML_URL, inst)
        if hashlib.sha256(open(inst, 'rb').read()).hexdigest() != WKHTML_SHA256:
            os.remove(inst)
            sys.exit('El instalador de wkhtmltopdf descargado no coincide (sha256). No se usa.')
        siete = shutil.which('7z') or r'C:\Program Files\7-Zip\7z.exe'
        if not os.path.exists(siete) and not shutil.which('7z'):
            sys.exit('Falta 7-Zip para sacar wkhtmltopdf del instalador oficial.')
        tmp = os.path.join(CACHE, 'wkhtml', 'x')
        shutil.rmtree(tmp, ignore_errors=True)
        subprocess.check_call([siete, 'x', '-y', '-o' + tmp, inst], stdout=subprocess.DEVNULL)
        shutil.copy(os.path.join(tmp, 'bin', 'wkhtmltopdf.exe'), exe)
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(destino, exist_ok=True)
    shutil.copy(exe, os.path.join(destino, 'wkhtmltopdf.exe'))
    log('wkhtmltopdf incluido para armar los PDF.')


def descargar(url, destino):
    if os.path.exists(destino) and os.path.getsize(destino) > 100000:
        return
    log('Descargando %s' % url)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    urllib.request.urlretrieve(url, destino + '.part')
    os.replace(destino + '.part', destino)


def librerias(motor, destino):
    """Descarga (una vez) las librerías de Python para Windows 64 bits, Python 3.12."""
    from packaging.requirements import Requirement
    env = {'python_version': '3.12', 'python_full_version': '3.12.11', 'sys_platform': 'win32',
           'platform_system': 'Windows', 'os_name': 'nt', 'platform_machine': 'AMD64',
           'implementation_name': 'cpython', 'platform_python_implementation': 'CPython', 'extra': '',
           'platform_release': '10', 'platform_version': '10.0.19045', 'implementation_version': '3.12.11'}
    reqs = []
    for line in open(os.path.join(motor, 'requirements.txt'), encoding='utf-8'):
        line = line.split('#')[0].strip()
        if line:
            r = Requirement(line)
            if r.marker is None or r.marker.evaluate(env):
                reqs.append(str(r).split(';')[0].strip())
    reqs.append('pywin32')
    # Librerías que no pide el motor pero sí los módulos de la tienda (o los que vienen, como el bot).
    # Agregarlas desde ya evita que una actualización futura necesite el instalador completo.
    reqs += EXTRAS
    wheels = os.path.join(CACHE, 'librerias')
    os.makedirs(wheels, exist_ok=True)
    plat = ['--platform', 'win_amd64', '--python-version', '3.12', '--implementation', 'cp',
            '--abi', 'cp312', '--abi', 'abi3', '--abi', 'none', '--only-binary=:all:']
    # rjsmin no publica versión para Windows: se arma su versión en Python puro (la librería la soporta).
    rj = os.path.join(AQUI, 'rjsmin_puro')
    if not any(f.startswith('rjsmin-') for f in os.listdir(wheels)) and os.path.isdir(rj):
        subprocess.check_call([sys.executable, '-m', 'pip', 'wheel', '-q', '--no-deps', rj, '-w', wheels])
    for _ in range(8):
        r = subprocess.run([sys.executable, '-m', 'pip', 'download', '-q', *reqs, *plat, '--find-links', wheels, '-d', wheels],
                           capture_output=True, text=True)
        if r.returncode == 0:
            break
        falta = None
        for palabra in r.stderr.split():
            if palabra.startswith(tuple('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ')) and ('>=' in palabra or '==' in palabra):
                falta = palabra
                break
        if not falta:
            sys.exit('No se pudieron reunir las librerías:\n' + r.stderr[-2000:])
        log('Armando %s en Python puro (no publica versión para Windows)' % falta)
        subprocess.check_call([sys.executable, '-m', 'pip', 'wheel', '-q', '--no-deps', falta, '-w', wheels])
    completar_windows(wheels, env, plat)
    shutil.copytree(wheels, destino, dirs_exist_ok=True)
    with open(os.path.join(destino, 'requisitos.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(reqs) + '\n')
    probar_en_windows(destino)


def probar_en_windows(carpeta):
    """Resuelve las librerías como lo hará el PC de la tienda (Windows, sin internet).
    Si falta algo, el instalador no se arma."""
    try:
        subprocess.check_call([sys.executable, '-m', 'uv', '--version'], stdout=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        log('Instalando uv para revisar las librerías...')
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', 'uv'])
    r = subprocess.run([sys.executable, '-m', 'uv', 'pip', 'compile', 'requisitos.txt', '--python-platform',
                        'x86_64-pc-windows-msvc', '--python-version', '3.12', '--no-index', '--find-links', '.',
                        '-q', '-o', os.devnull], cwd=carpeta, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit('Las librerías NO se podrían instalar en Windows:\n' + r.stderr[-3000:])
    log('Librerías revisadas como Windows: se instalan completas sin internet.')


def _nombre(n):
    return n.lower().replace('_', '-').replace('.', '-')


def faltantes_windows(wheels, env):
    """pip descarga evaluando las condiciones del equipo que arma (Linux), así que se salta lo que
    solo pide Windows (por ejemplo colorama). Aquí se revisa cada librería como si fuera Windows."""
    from packaging.requirements import Requirement
    from packaging.utils import parse_wheel_filename
    from packaging.version import Version
    hay = {}
    metas = []
    for f in os.listdir(wheels):
        if not f.endswith('.whl'):
            continue
        nombre, version, _, _ = parse_wheel_filename(f)
        hay[_nombre(nombre)] = Version(str(version))
        with zipfile.ZipFile(os.path.join(wheels, f)) as z:
            meta = next(n for n in z.namelist() if n.endswith('.dist-info/METADATA'))
            metas.append((f, z.read(meta).decode('utf-8', 'replace')))
    versiones = {}
    for f in hay_archivos(wheels):
        versiones.setdefault(_nombre(f.split('-')[0]), []).append(f)
    faltan = []
    for f, texto in metas:
        for linea in texto.splitlines():
            if not linea.startswith('Requires-Dist:'):
                continue
            r = Requirement(linea.split(':', 1)[1].strip())
            if r.marker is not None and not r.marker.evaluate(env):
                continue
            v = hay.get(_nombre(r.name))
            if v is None:
                faltan.append((f, str(r).split(';')[0].strip(), None))
            elif r.specifier and not r.specifier.contains(v, prereleases=True):
                # Choca con la versión que ya hay (normalmente la que fija el motor). Si de esta librería
                # hay otra versión, se descarta la que choca; si no, se pide la versión correcta.
                otra = len(versiones.get(_nombre(f.split('-')[0]), [])) > 1
                faltan.append((f, str(r).split(';')[0].strip(), 'descartar' if otra else None))
    return faltan


def hay_archivos(wheels):
    return [f for f in os.listdir(wheels) if f.endswith('.whl')]


def completar_windows(wheels, env, plat):
    for _ in range(10):
        faltan = faltantes_windows(wheels, env)
        if not faltan:
            return
        bajar = []
        for origen, req, accion in faltan:
            if accion == 'descartar':
                log('Descartando %s (pide %s, que no es la versión del motor)' % (origen, req))
                os.makedirs(os.path.join(CACHE, 'descartadas'), exist_ok=True)
                os.replace(os.path.join(wheels, origen), os.path.join(CACHE, 'descartadas', origen))
            else:
                log('Agregando %s (la pide %s en Windows)' % (req, origen.split('-')[0]))
                bajar.append(req)
        if not bajar:
            continue
        r = subprocess.run([sys.executable, '-m', 'pip', 'download', '-q', *bajar, *plat,
                            '--find-links', wheels, '-d', wheels], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit('No se pudieron reunir las librerías para Windows:\n' + r.stderr[-2000:])
    sys.exit('Las librerías para Windows no quedaron completas: %s' % faltantes_windows(wheels, env))


def armar(p, motor, modulos):
    if os.path.isdir(BUILD):
        shutil.rmtree(BUILD)
    app = os.path.join(BUILD, 'app')
    os.makedirs(os.path.join(app, 'addons'))
    log('Copiando el motor...')
    shutil.copy(os.path.join(motor, 'odoo-bin'), app)
    copiar_podado(os.path.join(motor, 'odoo'), os.path.join(app, 'odoo'))
    necesarios = modulos_necesarios(motor, modulos)
    log('Copiando %d módulos del motor...' % len(necesarios))
    for m in necesarios:
        copiar_podado(os.path.join(motor, 'addons', m), os.path.join(app, 'addons', m))
    # De los demás módulos solo va el manifiesto, marcado como no instalable: el motor los necesita
    # para armar las categorías al crear una base, pero nadie los puede activar.
    resto = 0
    for m in sorted(os.listdir(os.path.join(motor, 'addons'))):
        f = os.path.join(motor, 'addons', m, '__manifest__.py')
        if m in necesarios or not os.path.isfile(f):
            continue
        try:
            man = ast.literal_eval(open(f, encoding='utf-8').read())
        except (ValueError, SyntaxError):
            continue
        man['installable'] = False
        os.makedirs(os.path.join(app, 'addons', m))
        with open(os.path.join(app, 'addons', m, '__manifest__.py'), 'w', encoding='utf-8') as out:
            out.write(repr(man))
        resto += 1
    log('Manifiestos de módulos no usados: %d' % resto)
    for m in NUESTROS:
        copiar_podado(os.path.join(modulos, m), os.path.join(app, 'addons_tienda', m))
    herramienta_pdf(os.path.join(app, 'addons_tienda', 'herramientas'))
    comp = os.path.join(BUILD, 'componentes')
    os.makedirs(comp)
    descargar(PYTHON_URL, os.path.join(CACHE, 'python.tar.gz'))
    shutil.copy(os.path.join(CACHE, 'python.tar.gz'), os.path.join(comp, 'python.tar.gz'))
    descargar(WINSW_URL, os.path.join(CACHE, 'servicio.exe'))
    shutil.copy(os.path.join(CACHE, 'servicio.exe'), os.path.join(comp, 'servicio.exe'))
    log('Reuniendo librerías...')
    librerias(motor, os.path.join(comp, 'librerias'))
    shutil.copytree(os.path.join(AQUI, 'scripts'), os.path.join(BUILD, 'scripts'))
    info = version_info(p, motor, os.path.join(comp, 'librerias'))
    with open(os.path.join(comp, 'version.json'), 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=2)
    with open(os.path.join(BUILD, 'scripts', 'tamanos.json'), 'w', encoding='utf-8') as f:
        json.dump(tamanos(comp), f, indent=2)
    with open(os.path.join(BUILD, 'scripts', 'actualizaciones.json'), 'w', encoding='utf-8') as f:
        json.dump({'id': p['id'], 'url': p.get('actualizaciones_url', '')}, f, indent=2)
    if not os.path.exists(LLAVE_PUBLICA):
        sys.exit('Falta llave_publica.xml. Créala una sola vez con:  python construir.py --crear-llaves')
    shutil.copy(LLAVE_PUBLICA, os.path.join(BUILD, 'scripts', 'llave_publica.xml'))
    shutil.copy(os.path.join(modulos, 'marca_producto', 'static', 'img', 'icono.ico'), os.path.join(BUILD, 'icono.ico'))
    with open(os.path.join(BUILD, 'LICENCIAS.txt'), 'w', encoding='utf-8') as f:
        f.write(open(os.path.join(AQUI, 'LICENCIAS.txt'), encoding='utf-8').read())
    tam = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(BUILD) for f in fs)
    log('Paquete armado: %.0f MB sin comprimir' % (tam / 1e6))


def obtener_motor(ruta):
    """Devuelve la carpeta del motor. Sin ruta, lo baja (una sola vez) en la versión fija de motor.json."""
    if ruta:
        if not os.path.isfile(os.path.join(ruta, 'odoo-bin')):
            sys.exit('En %s no está el motor completo.' % ruta)
        return os.path.abspath(ruta)
    fijo = json.load(open(os.path.join(AQUI, 'motor.json'), encoding='utf-8'))
    motor = os.path.join(CACHE, 'motor')
    if os.path.isfile(os.path.join(motor, 'odoo-bin')) and motor_commit(motor) == fijo['commit']:
        log('Motor ya descargado (%s).' % fijo['commit'][:10])
        return motor
    if not shutil.which('git'):
        sys.exit('Para bajar el motor hace falta git (https://git-scm.com/download/win).')
    log('Bajando el motor %s (solo esta vez, ~1 minuto)...' % fijo['commit'][:10])
    if os.path.isdir(motor):
        shutil.rmtree(motor)
    os.makedirs(motor)
    g = lambda *a: subprocess.check_call(['git', '-C', motor] + list(a))
    g('init', '-q')
    g('remote', 'add', 'origin', fijo['repo'])
    g('config', 'core.sparseCheckout', 'true')
    shutil.copy(os.path.join(AQUI, 'motor_partes.txt'), os.path.join(motor, '.git', 'info', 'sparse-checkout'))
    g('fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', fijo['commit'])
    g('checkout', '-q', 'FETCH_HEAD')
    return motor


def peso_carpeta(c):
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(c) for f in fs)


def tamanos(comp):
    """Cuánto baja y cuánto ocupa cada parte, para mostrarlo en la pantalla de revisión."""
    mb = lambda b: int(round(b / 1e6))
    with tarfile.open(os.path.join(comp, 'python.tar.gz')) as t:
        py = sum(m.size for m in t.getmembers() if m.isfile())
    lib = 0
    for f in os.listdir(os.path.join(comp, 'librerias')):
        if f.endswith('.whl'):
            with zipfile.ZipFile(os.path.join(comp, 'librerias', f)) as z:
                lib += sum(i.file_size for i in z.infolist())
    programa = peso_carpeta(os.path.join(BUILD, 'app')) + peso_carpeta(os.path.join(BUILD, 'scripts'))
    return {
        'python_mb': mb(py),
        'librerias_mb': mb(lib + peso_carpeta(os.path.join(comp, 'librerias'))),  # instaladas + copia para reparar
        'programa_mb': mb(programa + os.path.getsize(os.path.join(comp, 'servicio.exe'))),
        'pg_descarga_mb': PG_DESCARGA_MB, 'pg_disco_mb': PG_DISCO_MB,
        'vc_descarga_mb': VC_DESCARGA_MB, 'vc_disco_mb': VC_DISCO_MB,
    }


def motor_commit(motor):
    try:
        return subprocess.check_output(['git', '-C', motor, 'rev-parse', 'HEAD'], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        f = os.path.join(AQUI, 'motor.json')
        return json.load(open(f, encoding='utf-8'))['commit'] if os.path.exists(f) else 'desconocido'


def version_info(p, motor, librerias):
    ruedas = sorted(f for f in os.listdir(librerias) if f.endswith('.whl'))
    return {'id': p['id'], 'version': p['version'], 'motor': motor_commit(motor), 'python': PY_VERSION,
            'librerias': hashlib.sha256('\n'.join(ruedas).encode()).hexdigest()[:16]}


def crear_llaves():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    if os.path.exists(LLAVE_PRIVADA):
        sys.exit('Ya existe %s. No se sobreescribe (las tiendas instaladas solo confían en esa).' % LLAVE_PRIVADA)
    k = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    os.makedirs(os.path.dirname(LLAVE_PRIVADA), exist_ok=True)
    with open(LLAVE_PRIVADA, 'wb') as f:
        f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    n = k.public_key().public_numbers()
    b = lambda x: base64.b64encode(x.to_bytes((x.bit_length() + 7) // 8, 'big')).decode()
    with open(LLAVE_PUBLICA, 'w', encoding='utf-8') as f:
        f.write('<RSAKeyValue><Modulus>%s</Modulus><Exponent>%s</Exponent></RSAKeyValue>' % (b(n.n), b(n.e)))
    log('Llaves creadas. GUARDA %s en un lugar seguro (y como secreto en GitHub). NUNCA la subas al repositorio.' % os.path.abspath(LLAVE_PRIVADA))


def comprimir(carpeta, destino, nombre_raiz):
    with zipfile.ZipFile(destino, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for r, _, fs in os.walk(carpeta):
            for f in fs:
                ruta = os.path.join(r, f)
                z.write(ruta, os.path.join(nombre_raiz, os.path.relpath(ruta, carpeta)))
    return hashlib.sha256(open(destino, 'rb').read()).hexdigest()


def paquetes_actualizacion(p, instalar_nuevos):
    """Arma los paquetes que bajan las tiendas instaladas y el version.json firmado."""
    os.makedirs(SALIDA, exist_ok=True)
    info = json.load(open(os.path.join(BUILD, 'componentes', 'version.json'), encoding='utf-8'))
    v = p['version']
    mod = '%s-modulos-%s.zip' % (p['id'], v)
    com = '%s-completa-%s.zip' % (p['id'], v)
    info['paquete_modulos'] = {'archivo': mod, 'sha256': comprimir(os.path.join(BUILD, 'app', 'addons_tienda'), os.path.join(SALIDA, mod), 'addons_tienda')}
    info['paquete_completo'] = {'archivo': com, 'sha256': comprimir(os.path.join(BUILD, 'app'), os.path.join(SALIDA, com), 'app')}
    info['instalar'] = instalar_nuevos
    info['notas'] = p.get('notas', '')
    datos = json.dumps(info, ensure_ascii=False, indent=2).encode('utf-8')
    with open(os.path.join(SALIDA, 'version.json'), 'wb') as f:
        f.write(datos)
    pem = os.environ.get('TP_LLAVE_PRIVADA', '').encode() or (open(LLAVE_PRIVADA, 'rb').read() if os.path.exists(LLAVE_PRIVADA) else b'')
    if not pem:
        log('AVISO: sin llave privada; version.json queda SIN firmar y las tiendas no lo aceptarán.')
        return
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    k = serialization.load_pem_private_key(pem, password=None)
    with open(os.path.join(SALIDA, 'version.json.sig'), 'w', encoding='ascii') as f:
        f.write(base64.b64encode(k.sign(datos, padding.PKCS1v15(), hashes.SHA256())).decode())
    log('Paquetes de actualización firmados en %s' % SALIDA)


def compilar(p):
    makensis = shutil.which('makensis') or r'C:\Program Files (x86)\NSIS\makensis.exe'
    if not os.path.exists(makensis) and not shutil.which('makensis'):
        sys.exit('No encuentro NSIS (makensis). Instálalo desde https://nsis.sourceforge.io')
    os.makedirs(SALIDA, exist_ok=True)
    args = [makensis, '-V2', '-DPRODUCTO=%s' % p['nombre'], '-DID=%s' % p['id'], '-DVERSION=%s' % p['version'],
            '-DBUILD=%s' % BUILD, '-DSALIDA=%s' % SALIDA, os.path.join(AQUI, 'instalador.nsi')]
    subprocess.check_call(args)
    log('Listo: salida/Instalar-%s-%s.exe' % (p['id'], p['version']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--motor', dest='motor', default=None,
                    help='carpeta con el motor ya descargado (si no se da, se baja solo en la versión de motor.json)')
    ap.add_argument('--modulos', default=os.path.join(AQUI, '..', 'addons-propios'), help='carpeta con nuestros módulos')
    ap.add_argument('--sin-compilar', action='store_true', help='solo arma el paquete')
    ap.add_argument('--crear-llaves', action='store_true', help='crea las llaves de firma (una sola vez)')
    a = ap.parse_args()
    if a.crear_llaves:
        crear_llaves()
        return
    p = leer_producto()
    log('Producto: %s %s' % (p['nombre'], p['version']))
    generar_marca(p, a.modulos)
    armar(p, obtener_motor(a.motor), os.path.abspath(a.modulos))
    if not a.sin_compilar:
        compilar(p)
    paquetes_actualizacion(p, [])


if __name__ == '__main__':
    main()
