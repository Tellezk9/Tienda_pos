import re
import zlib

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
COLOR_FIELDS = ('primary_color', 'secondary_color', 'marca_color_texto', 'marca_color_fondo')
FONT_EXT = {'woff2': 'font/woff2', 'woff': 'font/woff', 'ttf': 'font/ttf', 'otf': 'font/otf'}


def _mix(color, other, weight):
    """Mezcla dos colores hex. weight = cuánto de `other` (0 a 1)."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(round(x * (1 - weight) + y * weight) for x, y in zip(a, b))


def _rgb(color):
    return ', '.join(str(int(color[i:i + 2], 16)) for i in (1, 3, 5))


def _readable_on(color):
    """Blanco o casi negro, el que se lea mejor encima de `color`."""
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return '#ffffff' if lum < 0.6 else '#1f1f1f'


class ResCompany(models.Model):
    _inherit = 'res.company'

    # primary_color y secondary_color ya existen en el motor (los usan también las facturas impresas).
    marca_color_texto = fields.Char('Color del texto', help='Color de los títulos y textos principales. Vacío = el color normal.')
    marca_color_fondo = fields.Char('Color de fondo', help='Fondo de la caja y de la pantalla de inicio. Vacío = el color normal.')
    marca_nombre_app = fields.Char(
        'Nombre de la app',
        help='Nombre que se ve en la pestaña del navegador y al instalar la caja como app. Vacío = nombre de la empresa.')
    marca_icono = fields.Image(
        'Ícono de la app', max_width=512, max_height=512,
        help='Imagen cuadrada para el ícono de la app instalada y la pestaña. Vacío = se usa el logo.')
    marca_fuente = fields.Binary('Archivo de la fuente', attachment=True,
                                 help='Archivo .woff2, .woff, .ttf u .otf. Vacío = la fuente normal.')
    marca_fuente_nombre = fields.Char('Nombre del archivo de fuente')
    marca_categorias = fields.Boolean(
        'Categorías con el color de la marca', default=True,
        help='Pinta los botones de categoría y la barra de los productos con el color principal. '
             'Desmárcalo para usar el color que tenga cada categoría.')

    @api.constrains(*COLOR_FIELDS)
    def _check_marca_colores(self):
        for company in self:
            for name in COLOR_FIELDS:
                value = company[name]
                if value and not HEX.match(value):
                    raise ValidationError(_('El color "%(v)s" no es válido. Usa el formato #RRGGBB, por ejemplo #F25C05.', v=value))

    @api.constrains('marca_fuente_nombre', 'marca_fuente')
    def _check_marca_fuente(self):
        for company in self:
            if company.marca_fuente and self._marca_font_ext(company.marca_fuente_nombre) not in FONT_EXT:
                raise ValidationError(_('La fuente debe ser un archivo .woff2, .woff, .ttf u .otf.'))

    @staticmethod
    def _marca_font_ext(filename):
        return (filename or '').rsplit('.', 1)[-1].lower()

    def _marca_version(self):
        """Cambia cuando cambia la marca o el código del módulo: el navegador nunca usa un estilo viejo."""
        self.ensure_one()
        stamp = int(self.write_date.timestamp()) if self.write_date else 0
        return '%x%x' % (stamp, zlib.crc32(self._marca_css(versioned=False).encode()))

    def _marca_app_name(self):
        self.ensure_one()
        return self.marca_nombre_app or self.name

    def _marca_css(self, versioned=True):
        """CSS con la marca de la empresa. Solo pisa lo que la empresa haya configurado."""
        self.ensure_one()
        root, rules = [], []
        primary = self.primary_color if self.primary_color and HEX.match(self.primary_color) else None
        secondary = self.secondary_color if self.secondary_color and HEX.match(self.secondary_color) else None
        text = self.marca_color_texto if self.marca_color_texto and HEX.match(self.marca_color_texto) else None
        background = self.marca_color_fondo if self.marca_color_fondo and HEX.match(self.marca_color_fondo) else None

        if self.marca_fuente and self._marca_font_ext(self.marca_fuente_nombre) in FONT_EXT:
            fmt = {'woff2': 'woff2', 'woff': 'woff', 'ttf': 'truetype', 'otf': 'opentype'}[self._marca_font_ext(self.marca_fuente_nombre)]
            rules.append(
                "@font-face { font-family: 'MarcaEmpresa'; font-display: swap; "
                f"src: url('/marca/fuente/{self.id}?v={self._marca_version() if versioned else 0}') format('{fmt}'); }}")
            root.append("--marca-fuente: 'MarcaEmpresa'")
            rules.append("body, .o_web_client, .pos, .pos button:not(.fa):not(.oi), .pos input, .o_main_navbar { "
                         "font-family: 'MarcaEmpresa', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; }")

        if primary:
            hover = _mix(primary, '#000000', 0.12)
            soft = _mix(primary, '#ffffff', 0.85)
            on = _readable_on(primary)
            root += [f'--marca-primario: {primary}', f'--bs-primary: {primary}',
                     f'--bs-primary-rgb: {_rgb(primary)}', f'--bs-link-color: {hover}',
                     f'--bs-link-color-rgb: {_rgb(hover)}', f'--bs-link-hover-color: {hover}']
            rules += [
                f'.btn-primary {{ --bs-btn-bg: {primary}; --bs-btn-border-color: {primary}; --bs-btn-color: {on};'
                f' --bs-btn-hover-bg: {hover}; --bs-btn-hover-border-color: {hover}; --bs-btn-hover-color: {on};'
                f' --bs-btn-active-bg: {hover}; --bs-btn-active-border-color: {hover}; --bs-btn-active-color: {on};'
                f' --bs-btn-disabled-bg: {primary}; --bs-btn-disabled-border-color: {primary}; --bs-btn-disabled-color: {on};'
                f' background-color: var(--bs-btn-bg); border-color: var(--bs-btn-border-color); color: var(--bs-btn-color); }}',
                f'.btn-primary:hover, .btn-primary:focus-visible {{ background-color: {hover}; border-color: {hover}; color: {on}; }}',
                f'.btn-outline-primary {{ --bs-btn-color: {primary}; --bs-btn-border-color: {primary};'
                f' --bs-btn-hover-bg: {primary}; --bs-btn-hover-border-color: {primary}; --bs-btn-hover-color: {on};'
                f' --bs-btn-active-bg: {primary}; --bs-btn-active-color: {on}; }}',
                f'.bg-primary {{ background-color: {primary} !important; color: {on}; }}',
                f'.text-primary {{ color: {primary} !important; }}',
                f'.border-primary {{ border-color: {primary} !important; }}',
                f'a:not(.btn):not(.dropdown-item):not(.nav-link) {{ color: {hover}; }}',
                # POS: línea seleccionada, botón activo del teclado y marca de cambios
                f'.pos .orderline.selected {{ --orderline-selected: {soft}; }}',
                f'.pos .orderline.has-change::before {{ background-color: {primary}; }}',
                f'.pos .numpad button.active, .pos .numpad button:active {{ --bg: {soft}; --hover-bg: {primary}; }}',
                f'.pos .form-check-input:checked, .o_web_client .form-check-input:checked {{ background-color: {primary}; border-color: {primary}; }}',
                # Barra del menú de arriba con el color de la marca
                f'.o_web_client .o_main_navbar {{ background: {primary} !important; border-bottom: 1px solid {hover} !important;'
                f' --NavBar-entry-backgroundColor: {primary}; --NavBar-entry-backgroundColor--hover: {hover};'
                f' --NavBar-entry-backgroundColor--focus: {hover}; --NavBar-entry-backgroundColor--active: {hover};'
                f' --NavBar-entry-color: {on}; --NavBar-entry-color--active: {on}; --NavBar-brand-color: {on};'
                f' --NavBar-entry-borderColor-active: {on}; }}',
                f'.o_main_navbar, .o_main_navbar .o_menu_brand, .o_main_navbar .o_nav_entry, .o_main_navbar .dropdown-toggle,'
                f' .o_main_navbar .o_menu_toggle, .o_main_navbar .o_menu_systray .fa, .o_main_navbar .o_menu_systray .oi'
                f' {{ color: {on} !important; }}',
                f'.o_main_navbar .o_nav_entry:hover, .o_main_navbar .dropdown-toggle:hover, .o_main_navbar .dropdown-toggle.show,'
                f' .o_main_navbar .o_menu_toggle:hover, .o_main_navbar .o_menu_brand:hover'
                f' {{ background-color: {hover} !important; color: {on} !important; }}',
            ]
            if self.marca_categorias:
                cat_bg = _mix(primary, '#ffffff', 0.78)
                cat_hover = _mix(primary, '#ffffff', 0.62)
                cat_text = text or '#1f1f1f'
                rules += [
                    f'.pos .category-button {{ background-color: {cat_bg} !important; color: {cat_text} !important; }}',
                    f'.pos .category-button:hover, .pos .category-button:focus-visible {{ background-color: {cat_hover} !important; }}',
                    f'.pos .product[class*="o_colorlist_item_color"] {{ border-bottom-color: {primary} !important; }}',
                ]
        if secondary:
            root += [f'--marca-secundario: {secondary}', f'--bs-info: {secondary}', f'--bs-info-rgb: {_rgb(secondary)}']
            rules += [f'.bg-info {{ background-color: {secondary} !important; color: {_readable_on(secondary)}; }}',
                      f'.text-info {{ color: {secondary} !important; }}']
        if text:
            root += [f'--marca-texto: {text}', f'--bs-body-color: {text}', f'--bs-heading-color: {text}']
            rules.append(f'.pos, .o_web_client, .oe_login_form, .pos .product, .pos .product.btn-light {{ color: {text}; }}')
        if background:
            root += [f'--marca-fondo: {background}', f'--bs-body-bg: {background}']
            rules += [f'body.pos, div.pos, .pos .pos-content, .pos .rightpane, .pos .product-screen .rightpane, .pos .login-overlay {{ background-color: {background} !important; }}',
                      f'body:has(.oe_login_form) {{ background-color: {background}; }}']

        # Logo de la empresa donde el POS pone el del motor (barra de arriba y pantalla de reposo).
        sello = int(self.write_date.timestamp()) if self.write_date else 0
        rules.append(".pos-logo, .pos .pos-logo { background-image: "
                     f"url('/web/binary/company_logo?company={self.id}&v={sello:x}') !important; }}")

        css = []
        if root:
            css.append(':root { ' + '; '.join(root) + '; }')
        css += rules
        return '\n'.join(css) + '\n'
