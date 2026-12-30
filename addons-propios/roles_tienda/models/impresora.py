"""Impresión directa de recibos en impresoras térmicas (ESC/POS).

El navegador le manda el recibo a Windows como una página con letras, y
muchos controladores de impresoras térmicas genéricas no la saben dibujar:
sacan papel en blanco o una hoja larguísima. Aquí la caja nos manda el recibo
ya convertido en imagen y nosotros se lo mandamos a la impresora en su propio
idioma (ESC/POS), del largo justo y con corte de papel. Funciona con casi
cualquier impresora de recibos de 80 mm o 58 mm.
"""
import base64
import ctypes
import io
import logging
import os
import sys
from datetime import datetime

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

PARAM_NOMBRE = 'tienda_pos.impresora'
PARAM_ANCHO = 'tienda_pos.impresora_ancho'
PARAM_DIRECTA = 'tienda_pos.impresion_directa'

# Impresoras que no son de papel: no se escogen solas.
_VIRTUALES = ('pdf', 'xps', 'onenote', 'fax', 'anydesk', 'print to', 'send to', 'enviar a', 'nitro', 'cutepdf')
# Pistas de que es una impresora de recibos.
_PISTAS = ('pos', 'térmica', 'termica', 'thermal', 'receipt', 'ticket', 'recibo', '80', '58',
           'xp-', 'tm-', 'jaltech', 'jal', 'epson', 'bixolon', 'star', '3nstar', 'digital pos', 'sat')


# ---------------------------------------------------------------- Windows

# Solo para pruebas fuera de Windows: guarda lo que se imprimiría en ese archivo.
_PRUEBA = os.environ.get('TIENDA_IMPRESORA_PRUEBA')


def es_windows():
    return sys.platform == 'win32' or bool(_PRUEBA)


def impresoras_windows():
    """Nombres de las impresoras instaladas en este computador (las locales y las conectadas)."""
    if _PRUEBA:
        return ['Microsoft Print to PDF', 'POS-80(copy of 5)', 'OneNote (Desktop)']
    if not es_windows():
        return []
    from ctypes import wintypes
    winspool = ctypes.WinDLL('winspool.drv')

    class PRINTER_INFO_4(ctypes.Structure):
        _fields_ = [('pPrinterName', wintypes.LPWSTR), ('pServerName', wintypes.LPWSTR),
                    ('Attributes', wintypes.DWORD)]

    winspool.EnumPrintersW.argtypes = [wintypes.DWORD, wintypes.LPWSTR, wintypes.DWORD, ctypes.c_void_p,
                                       wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                       ctypes.POINTER(wintypes.DWORD)]
    winspool.EnumPrintersW.restype = wintypes.BOOL
    flags = 0x2 | 0x4  # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    necesario, cuantas = wintypes.DWORD(0), wintypes.DWORD(0)
    winspool.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(necesario), ctypes.byref(cuantas))
    if not necesario.value:
        return []
    buf = ctypes.create_string_buffer(necesario.value)
    if not winspool.EnumPrintersW(flags, None, 4, buf, necesario, ctypes.byref(necesario), ctypes.byref(cuantas)):
        return []
    lista = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_4 * cuantas.value)).contents
    return [p.pPrinterName for p in lista if p.pPrinterName]


def escoger_sola(nombres):
    """La impresora de recibos más probable entre las instaladas."""
    reales = [n for n in nombres if not any(v in n.lower() for v in _VIRTUALES)]
    if not reales:
        return ''
    puntaje = lambda n: sum(1 for p in _PISTAS if p in n.lower())
    reales.sort(key=lambda n: (-puntaje(n), n.lower()))
    return reales[0]


def imprimir_raw(nombre, datos, documento='Recibo Tienda Pos'):
    """Manda bytes tal cual a la impresora (tipo RAW, sin pasar por el controlador)."""
    if _PRUEBA:
        with open(_PRUEBA, 'ab') as f:
            f.write(datos)
        return
    from ctypes import wintypes
    winspool = ctypes.WinDLL('winspool.drv')

    class DOC_INFO_1(ctypes.Structure):
        _fields_ = [('pDocName', wintypes.LPWSTR), ('pOutputFile', wintypes.LPWSTR),
                    ('pDatatype', wintypes.LPWSTR)]

    winspool.OpenPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
    winspool.OpenPrinterW.restype = wintypes.BOOL
    winspool.StartDocPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(DOC_INFO_1)]
    winspool.StartDocPrinterW.restype = wintypes.DWORD
    winspool.StartPagePrinter.argtypes = [wintypes.HANDLE]
    winspool.WritePrinter.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD)]
    winspool.WritePrinter.restype = wintypes.BOOL
    for f in ('EndPagePrinter', 'EndDocPrinter', 'ClosePrinter'):
        getattr(winspool, f).argtypes = [wintypes.HANDLE]

    h = wintypes.HANDLE()
    if not winspool.OpenPrinterW(nombre, ctypes.byref(h), None):
        raise OSError(_('No encontré la impresora «%s».', nombre))
    try:
        info = DOC_INFO_1(documento, None, 'RAW')
        if not winspool.StartDocPrinterW(h, 1, ctypes.byref(info)):
            raise OSError(_('La impresora «%s» no recibió el trabajo.', nombre))
        try:
            winspool.StartPagePrinter(h)
            escrito = wintypes.DWORD(0)
            ok = winspool.WritePrinter(h, datos, len(datos), ctypes.byref(escrito))
            winspool.EndPagePrinter(h)
            if not ok or escrito.value != len(datos):
                raise OSError(_('La impresora «%s» no recibió el recibo completo.', nombre))
        finally:
            winspool.EndDocPrinter(h)
    finally:
        winspool.ClosePrinter(h)


# ---------------------------------------------------------------- ESC/POS

def escpos_desde_imagen(imagen_bytes, puntos=576, cortar=True):
    """Convierte la imagen del recibo en órdenes ESC/POS (imagen en bloques + avance + corte)."""
    from PIL import Image
    img = Image.open(io.BytesIO(imagen_bytes))
    img.load()
    if img.mode in ('RGBA', 'LA', 'P'):
        fondo = Image.new('RGB', img.size, 'white')
        fondo.paste(img.convert('RGBA'), mask=img.convert('RGBA').split()[-1])
        img = fondo
    img = img.convert('L')
    if img.width != puntos:
        alto = max(1, round(img.height * puntos / img.width))
        img = img.resize((puntos, alto), Image.LANCZOS)
    # Umbral fijo: letras nítidas (el gris claro del fondo del JPEG queda blanco).
    img = img.point(lambda p: 0 if p < 170 else 255, '1')
    # Quitar el blanco de abajo para no gastar papel.
    invertida = Image.eval(img.convert('L'), lambda p: 255 - p)
    caja = invertida.getbbox()
    if caja:
        img = img.crop((0, 0, puntos, min(img.height, caja[3] + 8)))

    ancho_bytes = (puntos + 7) // 8
    salida = bytearray(b'\x1b\x40')            # ESC @: reiniciar
    salida += b'\x1b\x61\x00'                  # alinear a la izquierda
    # En la imagen ESC/POS el bit 1 es negro; en PIL '1' el 0 es negro: invertimos.
    crudo = bytes(255 - b for b in img.tobytes())
    filas_bloque = 128
    for y in range(0, img.height, filas_bloque):
        filas = min(filas_bloque, img.height - y)
        bloque = crudo[y * ancho_bytes:(y + filas) * ancho_bytes]
        salida += b'\x1d\x76\x30\x00' + bytes((ancho_bytes & 0xFF, ancho_bytes >> 8, filas & 0xFF, filas >> 8))
        salida += bloque
    salida += b'\x1b\x64\x04'                  # avanzar 4 líneas
    if cortar:
        salida += b'\x1d\x56\x42\x00'          # corte parcial (las que no cortan lo ignoran)
    return bytes(salida)


def logo_blanco_negro(datos, ancho_max=512):
    """Pasa cualquier logo a negro sólido sobre blanco, para impresoras térmicas.

    Las térmicas no imprimen colores ni grises: un logo a color lo convierten en
    puntitos. Aquí todo lo que se distinga del fondo del logo queda negro y el
    fondo blanco, sin importar los colores. Sirve con fondo transparente, blanco
    o de color.
    """
    from collections import Counter
    from PIL import Image, ImageChops
    img = Image.open(io.BytesIO(datos))
    img.load()
    rgba = img.convert('RGBA')
    plano = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
    plano.alpha_composite(rgba)
    rgb = plano.convert('RGB')
    if rgb.width > ancho_max:
        rgb = rgb.resize((ancho_max, max(1, round(rgb.height * ancho_max / rgb.width))), Image.LANCZOS)
    ancho, alto = rgb.size
    px = rgb.load()
    borde = [px[x, 0] for x in range(ancho)] + [px[x, alto - 1] for x in range(ancho)]
    borde += [px[0, y] for y in range(alto)] + [px[ancho - 1, y] for y in range(alto)]
    # El fondo es el color que más se repite en el borde (redondeado para el ruido del JPEG).
    fondo = Counter(tuple(c // 16 * 16 + 8 for c in p) for p in borde).most_common(1)[0][0]
    r, g, b = ImageChops.difference(rgb, Image.new('RGB', rgb.size, fondo)).split()
    distancia = ImageChops.lighter(ImageChops.lighter(r, g), b)
    tinta = distancia.point(lambda d: 255 if d > 60 else 0)
    caja = tinta.getbbox()
    if caja:
        margen = 4
        tinta = tinta.crop((max(0, caja[0] - margen), max(0, caja[1] - margen),
                            min(ancho, caja[2] + margen), min(alto, caja[3] + margen)))
    final = Image.eval(tinta, lambda v: 255 - v)  # tinta negra sobre blanco
    buf = io.BytesIO()
    final.convert('1', dither=Image.NONE).save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def abrir_cajon_bytes():
    return b'\x1b\x40\x1b\x70\x00\x19\xfa'     # ESC p 0: pulso al cajón monedero


def imagen_prueba(puntos=576):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('L', (puntos, 300), 255)
    d = ImageDraw.Draw(img)
    try:
        grande = ImageFont.load_default(size=34)
        normal = ImageFont.load_default(size=24)
    except TypeError:
        grande = normal = ImageFont.load_default()
    d.text((puntos // 2, 40), 'Tienda Pos', fill=0, font=grande, anchor='mm')
    d.text((puntos // 2, 95), 'Prueba de impresión', fill=0, font=normal, anchor='mm')
    d.text((puntos // 2, 135), datetime.now().strftime('%d/%m/%Y %H:%M'), fill=0, font=normal, anchor='mm')
    d.rectangle((10, 175, puntos - 10, 205), outline=0, width=3)
    d.text((puntos // 2, 250), 'Si lees esto, la impresora quedó lista.', fill=0, font=normal, anchor='mm')
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


# ---------------------------------------------------------------- Ajustes

def ajustes(env):
    icp = env['ir.config_parameter'].sudo()
    return {
        'directa': icp.get_param(PARAM_DIRECTA, '1') == '1',
        'nombre': icp.get_param(PARAM_NOMBRE, '') or '',
        'puntos': int(icp.get_param(PARAM_ANCHO, '576') or 576),
    }


def impresora_a_usar(env):
    nombre = ajustes(env)['nombre']
    return nombre or escoger_sola(impresoras_windows())


def imprimir(env, imagen_bytes):
    """Imprime una imagen de recibo. Devuelve el nombre de la impresora usada."""
    if not es_windows():
        raise OSError(_('La impresión directa solo funciona en Windows.'))
    nombre = impresora_a_usar(env)
    if _PRUEBA:
        with open(_PRUEBA + '.imagen', 'wb') as f:
            f.write(imagen_bytes)
    if not nombre:
        raise OSError(_('No hay ninguna impresora instalada en este computador.'))
    imprimir_raw(nombre, escpos_desde_imagen(imagen_bytes, ajustes(env)['puntos']))
    return nombre


class TiendaImpresora(models.TransientModel):
    _name = 'tienda.impresora'
    _description = 'Impresora de recibos'

    @api.model
    def _opciones(self):
        opciones = [('', _('Escoger sola'))]
        opciones += [(n, n) for n in impresoras_windows()]
        actual = ajustes(self.env)['nombre']
        if actual and actual not in dict(opciones):
            opciones.append((actual, _('%s (no conectada)', actual)))
        return opciones

    directa = fields.Boolean('Imprimir directo en la impresora',
                             help='Recomendado. La caja le manda el recibo a la impresora sin pasar por la '
                                  'ventana de imprimir del navegador: sale del largo justo y se corta solo.')
    impresora = fields.Selection('_opciones', string='Impresora')
    ancho = fields.Selection([('576', '80 mm'), ('384', '58 mm')], 'Ancho del papel', default='576')
    escogida = fields.Char('Se va a usar', readonly=True)
    hay_windows = fields.Boolean(readonly=True)

    @api.model
    def default_get(self, campos):
        res = super().default_get(campos)
        a = ajustes(self.env)
        res.update({
            'directa': a['directa'],
            'impresora': a['nombre'] or '',
            'ancho': str(a['puntos']) if str(a['puntos']) in ('576', '384') else '576',
            'escogida': impresora_a_usar(self.env) or _('Ninguna encontrada'),
            'hay_windows': es_windows(),
        })
        return res

    @api.onchange('impresora')
    def _onchange_impresora(self):
        self.escogida = self.impresora or escoger_sola(impresoras_windows()) or _('Ninguna encontrada')

    def _guardar(self):
        icp = self.env['ir.config_parameter'].sudo()
        icp.set_param(PARAM_DIRECTA, '1' if self.directa else '0')
        icp.set_param(PARAM_NOMBRE, self.impresora or '')
        icp.set_param(PARAM_ANCHO, self.ancho or '576')

    def action_guardar(self):
        self._guardar()
        return {'type': 'ir.actions.act_window_close'}

    def action_probar(self):
        self._guardar()
        try:
            nombre = imprimir(self.env, imagen_prueba(int(self.ancho or 576)))
        except OSError as e:
            raise UserError(str(e))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'title': _('Prueba enviada'),
                       'message': _('Revisa la impresora «%s». Si salió en blanco o con símbolos raros, '
                                    'escoge otra impresora o apaga la impresión directa.', nombre)},
        }
