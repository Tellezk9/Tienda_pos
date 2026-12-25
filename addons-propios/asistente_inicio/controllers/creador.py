"""Crea y configura la base de datos de una tienda nueva (corre en un hilo aparte)."""
import base64
import logging
import re
import secrets
import threading
import time
import unicodedata

import odoo
from odoo.exceptions import UserError
from odoo.service import db as db_service

_logger = logging.getLogger(__name__)

MODULOS = [
    'point_of_sale', 'l10n_co_pos', 'pos_hr', 'tienda_woocommerce', 'facturacion_siigo',
    'importador_productos', 'marca_empresa', 'roles_tienda', 'marca_producto', 'copias_tienda',
]
PESOS_NIT = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)

ESTADO = {'paso': None, 'pasos': [], 'error': None, 'listo': False, 'resultado': {}}
_LOCK = threading.Lock()


def nombre_base(negocio):
    s = unicodedata.normalize('NFKD', negocio or '').encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
    return (s or 'tienda')[:40]


def digito_verificacion(nit):
    digits = [int(c) for c in nit][::-1]
    total = sum(d * PESOS_NIT[i] for i, d in enumerate(digits))
    r = total % 11
    return r if r in (0, 1) else 11 - r


def normalizar_nit(texto):
    """'900.123.456-7' -> '900123456-7'. Devuelve (nit, error)."""
    texto = (texto or '').strip()
    if not texto:
        return '', None
    limpio = re.sub(r'[\s.]', '', texto)
    m = re.fullmatch(r'(\d{5,15})-?(\d)?', limpio)
    if not m:
        return None, 'El NIT solo puede tener números y un guion antes del dígito de verificación.'
    numero, dv = m.group(1), m.group(2)
    esperado = digito_verificacion(numero)
    if dv is None:
        return f'{numero}-{esperado}', None
    if int(dv) != esperado:
        return None, f'El dígito de verificación de ese NIT debería ser {esperado}. Revísalo en el RUT.'
    return f'{numero}-{dv}', None


def _instalar_modulos(dbname, intentos=12, espera=15):
    """Instala todos los módulos de una vez. Si el motor está ocupado con una tarea programada, espera y reintenta."""
    for intento in range(1, intentos + 1):
        try:
            reg = odoo.modules.registry.Registry(dbname)
            with reg.cursor() as cr:
                env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {})
                env['ir.module.module'].update_list()
                mods = env['ir.module.module'].search([('name', 'in', MODULOS)])
                faltan = set(MODULOS) - set(mods.mapped('name'))
                if faltan:
                    raise RuntimeError('Faltan módulos: %s. Reinstala el programa.' % ', '.join(sorted(faltan)))
                pendientes = mods.filtered(lambda m: m.state != 'installed')
                if pendientes:
                    pendientes.button_immediate_install()
            return
        except UserError as e:
            if intento == intentos:
                raise
            _logger.info('Asistente: motor ocupado (%s); reintento %s en %ss', e, intento, espera)
            _paso('El sistema está terminando una tarea; reintentando en unos segundos…')
            time.sleep(espera)


def _paso(texto):
    with _LOCK:
        ESTADO['paso'] = texto
        ESTADO['pasos'].append(texto)
    _logger.info('Asistente: %s', texto)


def en_curso():
    return bool(ESTADO['paso']) and not ESTADO['listo'] and not ESTADO['error']


def iniciar(datos):
    with _LOCK:
        if en_curso():
            return False
        ESTADO.update(paso='Preparando…', pasos=[], error=None, listo=False, resultado={})
    threading.Thread(target=_crear, args=(datos,), daemon=True, name='asistente_inicio').start()
    return True


def _nombre_libre(base):
    """El nombre de base de datos sin repetir uno que ya exista en el servidor (de cualquier dueño)."""
    with odoo.sql_db.db_connect('postgres').cursor() as cr:
        cr.execute('SELECT datname FROM pg_database')
        existentes = {r[0] for r in cr.fetchall()}
    nombre, n = base, 1
    while nombre in existentes:
        n += 1
        nombre = '%s_%s' % (base[:36], n)
    return nombre


def _crear(d):
    dbname = d['dbname'] = _nombre_libre(d['dbname'])
    creada = False
    try:
        clave_soporte = secrets.token_urlsafe(12)
        _paso('Creando la base de datos de la tienda (esto es lo que más tarda)…')
        # Las funciones internas, sin el candado de "list_db": el asistente ya solo corre desde el PC
        # de la tienda y solo cuando todavía no existe ninguna base.
        db_service._create_empty_database(dbname)
        creada = True
        db_service._initialize_db(dbname, False, 'es_419', clave_soporte, 'admin', 'co', d.get('telefono') or '')

        _paso('Instalando el punto de venta y sus módulos (2 a 4 minutos)…')
        _instalar_modulos(dbname)

        reg = odoo.modules.registry.Registry(dbname)
        with reg.cursor() as cr:
            env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {'lang': 'es_419', 'tz': 'America/Bogota'})
            _paso('Poniendo los datos y la marca de la tienda…')
            company = env.company
            vals = {'name': d['negocio'], 'phone': d.get('telefono') or False, 'email': d.get('correo') or False,
                    'street': d.get('direccion') or False, 'city': d.get('ciudad') or False}
            for color_field, key in (('primary_color', 'color_principal'), ('secondary_color', 'color_secundario'),
                                     ('marca_color_texto', 'color_texto'), ('marca_color_fondo', 'color_fondo')):
                if d.get(key):
                    vals[color_field] = d[key]
            if d.get('logo'):
                vals['logo'] = d['logo']
                vals['marca_icono'] = d['logo']
            company.write(vals)
            if d.get('nit'):
                try:
                    with cr.savepoint():
                        company.vat = d['nit']
                except Exception as e:  # noqa: BLE001
                    _logger.warning('NIT no aceptado: %s', e)
            env['ir.config_parameter'].sudo().set_param('asistente_inicio.codigo_cliente', d.get('codigo_cliente') or '')
            admin = env.ref('base.user_admin')
            admin.write({'name': 'Soporte', 'tz': 'America/Bogota', 'lang': 'es_419'})

            _paso('Creando la caja principal…')
            if not env['pos.config'].search_count([]):
                env['pos.config'].create({'name': 'Caja principal', 'module_pos_hr': True})

            _paso('Creando el usuario del dueño…')
            owner = env['res.users'].with_context(no_reset_password=True).create({
                'name': d['dueno_nombre'], 'login': d['dueno_correo'], 'email': d['dueno_correo'],
                'password': d['dueno_clave'], 'lang': 'es_419', 'tz': 'America/Bogota',
                'company_id': company.id, 'company_ids': [(6, 0, [company.id])],
                'group_ids': [(6, 0, [env.ref('base.group_user').id, env.ref('roles_tienda.group_dueno_tienda').id])],
            })
            env['pos.config'].search([])._agregar_duenos()
            if d.get('dueno_pin'):
                # Con el PIN, el dueño abre la caja escribiéndolo (sin buscar su nombre en la lista).
                owner.with_company(company).employee_id.sudo().pin = d['dueno_pin']
            cr.commit()

        with _LOCK:
            ESTADO['resultado'] = {'dbname': dbname, 'clave_soporte': clave_soporte, 'usuario': d['dueno_correo']}
            ESTADO['listo'] = True
            ESTADO['paso'] = '¡Listo!'
        _logger.info('Asistente: tienda %s creada', dbname)
    except Exception as e:  # noqa: BLE001
        _logger.exception('Asistente: falló la creación')
        with _LOCK:
            ESTADO['error'] = str(e) or e.__class__.__name__
        try:
            if creada and dbname in db_service.list_dbs(True):
                db_service.exp_drop.__wrapped__(dbname) if hasattr(db_service.exp_drop, '__wrapped__') else db_service.exp_drop(dbname)
        except Exception:  # noqa: BLE001
            _logger.exception('Asistente: no se pudo limpiar la base a medio crear')
