"""Cambia "Odoo" por el nombre del producto en los textos que muestra el programa.

1. Textos traducidos del motor (mensajes de Python y de las pantallas): se corrigen al cargarlos.
2. Nombres de campos, ayudas y opciones de listas (ej. "Notificación: En Odoo").
Se lee el nombre de producto.json, así que cambiar el nombre del producto también cambia estos textos.
"""
import json
import os
import re

from odoo import api, models
from odoo.tools import translate

_ODOO = re.compile(r'\bOdoo\b')
_BOT = re.compile(r'\bOdooBot\b')


def _nombre():
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'producto.json'), encoding='utf-8') as f:
            return json.load(f).get('nombre') or 'Tienda Pos'
    except (OSError, ValueError):
        return 'Tienda Pos'


NOMBRE = _nombre()


# Textos del motor que se cambian completos (por el texto original en inglés)
FIJOS = {
    'Backend': 'Volver al menú',
}
_NIP = re.compile(r'\bNIP\b')


def cambiar(texto):
    if isinstance(texto, str) and 'Odoo' in texto:
        return _ODOO.sub(NOMBRE, _BOT.sub('Asistente', texto))
    return texto


def cambiar_motor(original, texto):
    if original in FIJOS:
        return FIJOS[original]
    if isinstance(texto, str) and 'NIP' in texto:
        texto = _NIP.sub('PIN', texto)
    return cambiar(texto)


def cambiar_campo(texto):
    if isinstance(texto, str) and 'NIP' in texto:
        texto = _NIP.sub('PIN', texto)
    return cambiar(texto)


# 1. Textos traducidos del motor
_original = translate.CodeTranslations._get_code_translations


def _get_code_translations(module_name, lang, filter_func):
    return {src: cambiar_motor(src, valor) for src, valor in _original(module_name, lang, filter_func).items()}


if not getattr(translate.CodeTranslations._get_code_translations, '_marca_producto', False):
    _get_code_translations._marca_producto = True
    translate.CodeTranslations._get_code_translations = staticmethod(_get_code_translations)
    # Lo que ya estaba cargado se vuelve a leer con el cambio
    translate.code_translations.python_translations.clear()
    translate.code_translations.web_translations.clear()


# 2. Nombres de campos, ayudas y opciones
class IrModelFields(models.Model):
    _inherit = 'ir.model.fields'

    @api.model
    def _get_fields_cached(self, model_name):
        res = super()._get_fields_cached(model_name)
        if not any('Odoo' in str(v) or 'NIP' in str(v) for v in res.values()):
            return res
        nuevo = {}
        for campo, datos in res.items():
            d = dict(datos, help=cambiar_campo(datos.get('help')),
                     field_description=cambiar_campo(datos.get('field_description')))
            if 'selection' in datos:
                d['selection'] = [(valor, cambiar_campo(etiqueta)) for valor, etiqueta in datos['selection']]
            nuevo[campo] = d
        return nuevo
