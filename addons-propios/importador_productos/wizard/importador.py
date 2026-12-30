import base64
import csv
import io
import logging

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# (encabezado en la plantilla, clave interna, obligatorio, ayuda / ejemplo)
COLUMNS = [
    ('Nombre', 'name', True, 'Arroz Diana 1 kg'),
    ('Referencia interna', 'default_code', False, 'ARR-001'),
    ('Código de barras', 'barcode', False, '7702511000014'),
    ('Categoría', 'category', False, 'Granos'),
    ('Precio de venta', 'price', True, 5950),
    ('Precio incluye IVA (Sí/No)', 'price_incl', False, 'Sí'),
    ('IVA %', 'vat', False, 19),
    ('Costo', 'cost', False, 4100),
    ('Stock', 'qty', False, 50),
    ('Se vende por peso (Sí/No)', 'weight', False, 'No'),
    ('Disponible en caja (Sí/No)', 'pos', False, 'Sí'),
]
EXAMPLES = [
    ['Arroz Diana 1 kg', 'ARR-001', '7702511000014', 'Granos', 5950, 'Sí', 19, 4100, 50, 'No', 'Sí'],
    ['Leche entera 1 L', 'LEC-001', '7702001000017', 'Lácteos', 4200, 'Sí', 0, 3300, 80, 'No', 'Sí'],
    ['Tomate chonto', 'FRU-010', '', 'Frutas y verduras', 3800, 'Sí', 0, 2400, 25.5, 'Sí', 'Sí'],
]
YES = {'si', 'sí', 's', 'yes', 'y', 'x', '1', 'true', 'verdadero'}


def _norm(text):
    return ''.join(c for c in str(text or '').strip().lower() if c.isalnum() or c == '%')


HEADER_MAP = {_norm(h): key for h, key, _req, _ex in COLUMNS}


def _num(value, field):
    """Lee números como los escribe la gente en Colombia: 5.950 · 1.250.000 · 12.500,50 · 0.5 · 0,5 · 19% · $ 3.500."""
    if value in (None, ''):
        return None
    if isinstance(value, bool):
        raise ValueError(f'"{value}" no es un número válido en la columna {field}')
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace('$', '').replace(' ', '').replace('\xa0', '').replace('%', '')
    neg = text.startswith('-')
    text = text.lstrip('-+')
    if ',' in text and '.' in text:
        # El último separador es el decimal.
        if text.rfind(',') > text.rfind('.'):
            text = text.replace('.', '').replace(',', '.')
        else:
            text = text.replace(',', '')
    elif text.count('.') > 1:
        text = text.replace('.', '')          # 1.250.000
    elif text.count(',') > 1:
        text = text.replace(',', '')          # 1,250,000
    elif ',' in text or '.' in text:
        sep = ',' if ',' in text else '.'
        whole, dec = text.split(sep)
        if len(dec) == 3 and whole not in ('', '0'):
            text = whole + dec                # 5.950 / 5,950 = miles
        else:
            text = whole + '.' + dec          # 0.500 / 12,5 = decimales
    try:
        number = float(text)
    except ValueError:
        raise ValueError(f'"{value}" no es un número válido en la columna {field}')
    return -number if neg else number


def _pct(value, field):
    """Porcentaje: acepta 19, "19%", y 0.19 (celda de Excel con formato de porcentaje)."""
    number = _num(value, field)
    if number is not None and 0 < number < 1:
        number = round(number * 100, 4)
    return number


def _bool(value, default):
    if value in (None, ''):
        return default
    return _norm(value) in YES


class ImportadorProductos(models.TransientModel):
    _name = 'importador.productos'
    _description = 'Importador de productos'

    file = fields.Binary('Archivo (Excel o CSV)')
    filename = fields.Char()
    update_existing = fields.Boolean('Actualizar productos que ya existen', default=True)
    set_stock = fields.Boolean('Fijar el stock con la columna "Stock"', default=True,
                               help='Reemplaza la cantidad en la bodega principal por la del archivo (conteo inicial).')
    result = fields.Text(readonly=True)
    state = fields.Selection([('draft', 'Subir'), ('done', 'Resultado')], default='draft')

    # ------------------------------------------------------------ plantilla
    def action_download_template(self):
        from openpyxl import Workbook
        from openpyxl.comments import Comment
        from openpyxl.styles import Font, PatternFill

        wb = Workbook()
        ws = wb.active
        ws.title = 'Productos'
        ws.append([c[0] for c in COLUMNS])
        for cell, (_h, _k, required, _ex) in zip(ws[1], COLUMNS):
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='1F4E79' if required else '5B7FA6')
        ws['A1'].comment = Comment('Obligatorio', 'POS')
        ws['E1'].comment = Comment('Obligatorio. Por defecto se toma con IVA incluido, como en el precio de la góndola.', 'POS')
        ws['G1'].comment = Comment('0, 5 o 19. Vacío = 0.', 'POS')
        ws['I1'].comment = Comment('Cantidad en la bodega. En productos por peso, en kilos (ej. 25.5).', 'POS')
        for row in EXAMPLES:
            ws.append(row)
        for col, width in zip('ABCDEFGHIJK', (30, 18, 18, 20, 16, 14, 8, 12, 10, 14, 14)):
            ws.column_dimensions[col].width = width
        help_ws = wb.create_sheet('Instrucciones')
        for line in [
            'Llene una fila por producto en la hoja "Productos". Borre las 3 filas de ejemplo.',
            'Obligatorio: Nombre y Precio de venta.',
            'Si el producto ya existe (mismo código de barras o referencia), se actualiza.',
            'Precio incluye IVA: Sí (por defecto) si el precio es el que paga el cliente.',
            'IVA %: 0, 5 o 19.',
            'Stock: cantidad actual en la bodega (reemplaza la que haya).',
            'Se vende por peso: Sí para frutas, carnes, quesos (unidad en kg).',
        ]:
            help_ws.append([line])
        help_ws.column_dimensions['A'].width = 90
        buf = io.BytesIO()
        wb.save(buf)
        att = self.env['ir.attachment'].create({
            'name': 'plantilla_productos.xlsx',
            'datas': base64.b64encode(buf.getvalue()),
            'res_model': self._name, 'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        return {'type': 'ir.actions.act_url', 'url': f'/web/content/{att.id}?download=true', 'target': 'self'}

    # --------------------------------------------------------------- lectura
    def _read_rows(self):
        if not self.file:
            raise UserError(_('Suba un archivo primero.'))
        data = base64.b64decode(self.file)
        name = (self.filename or '').lower()
        if name.endswith('.csv'):
            text = data.decode('utf-8-sig', errors='replace')
            dialect = csv.Sniffer().sniff(text[:2000], delimiters=',;\t')
            rows = list(csv.reader(io.StringIO(text), dialect))
        else:
            from openpyxl import load_workbook
            try:
                wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            except Exception:
                raise UserError(_('No se pudo leer el archivo. Use la plantilla (.xlsx) o un .csv.'))
            ws = wb['Productos'] if 'Productos' in wb.sheetnames else wb.worksheets[0]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
        if not rows:
            raise UserError(_('El archivo está vacío.'))
        header = [HEADER_MAP.get(_norm(h)) for h in rows[0]]
        if 'name' not in header or 'price' not in header:
            raise UserError(_('No encontré las columnas "Nombre" y "Precio de venta". Descargue la plantilla y úsela como base.'))
        out = []
        for i, row in enumerate(rows[1:], start=2):
            vals = {key: row[j] for j, key in enumerate(header) if key and j < len(row)}
            if any(v not in (None, '') for v in vals.values()):
                out.append((i, vals))
        return out

    # ------------------------------------------------------------- importar
    def action_import(self):
        self.ensure_one()
        rows = self._read_rows()
        company = self.env.company
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
        created = updated = stocked = 0
        errors = []
        cache = {'categ': {}, 'pos_categ': {}, 'tax': {}}
        for line_no, vals in rows:
            try:
                with self.env.cr.savepoint():
                    product, is_new = self._import_row(vals, company, cache)
                    if product is None:
                        errors.append(_('Fila %(n)s: "%(p)s" ya existe (no se actualizó).', n=line_no, p=vals.get('name')))
                        continue
                    qty = _num(vals.get('qty'), 'Stock')
                    did_stock = False
                    if self.set_stock and qty is not None and warehouse:
                        self._set_quantity(product, warehouse.lot_stock_id, qty)
                        did_stock = True
                created += is_new
                updated += not is_new
                stocked += did_stock
            except Exception as e:  # cada fila es independiente
                # Lo que la fila creó se deshizo: olvidar categorías que ya no existen.
                for key in ('categ', 'pos_categ'):
                    cache[key] = {k: v for k, v in cache[key].items() if v.exists()}
                _logger.info('Importador fila %s: %s', line_no, e)
                errors.append(_('Fila %(n)s (%(p)s): %(e)s', n=line_no, p=vals.get('name') or '?', e=e))
        lines = [
            _('Productos nuevos: %s', created),
            _('Productos actualizados: %s', updated),
            _('Con stock fijado: %s', stocked),
            _('Filas con error: %s', len(errors)),
        ]
        if errors:
            lines += ['', _('Errores:')] + errors[:200]
        self.write({'result': '\n'.join(lines), 'state': 'done'})
        return {'type': 'ir.actions.act_window', 'name': _('Importar productos'), 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new'}

    def _import_row(self, vals, company, cache):
        """Crea o actualiza un producto. Al actualizar, solo cambia las columnas que trae el archivo."""
        Template = self.env['product.template']
        has = lambda key: vals.get(key) not in (None, '')  # noqa: E731
        name = str(vals.get('name') or '').strip()
        barcode = str(vals.get('barcode') or '').strip().removesuffix('.0') or False
        code = str(vals.get('default_code') or '').strip() or False

        Product = self.env['product.product']
        company_dom = [('company_id', 'in', [False, company.id])]
        product = Product.browse()
        if barcode:
            product = Product.search([('barcode', '=', barcode)] + company_dom, limit=1)
        if not product and code:
            product = Product.search([('default_code', '=', code)] + company_dom, limit=1)
        if product and not self.update_existing:
            return None, False
        is_new = not product
        if is_new and not name:
            raise ValueError(_('falta el nombre'))
        if is_new and not has('price'):
            raise ValueError(_('falta el precio de venta'))

        # IVA: el del archivo; si no viene y el producto existe, el que ya tiene.
        if has('vat'):
            vat = _pct(vals.get('vat'), 'IVA %')
            if vat not in (0.0, 5.0, 19.0):
                raise ValueError(_('IVA %s no válido (use 0, 5 o 19)') % vat)
            tax = self._find_tax(vat, company, cache)
        elif product:
            tax = product.taxes_id.filtered(lambda t: t.company_id == company)
            vat = sum(tax.filtered(lambda t: t.amount_type == 'percent').mapped('amount'))
        else:
            vat, tax = 0.0, self._find_tax(0.0, company, cache)

        tmpl_vals = {}
        if name:
            tmpl_vals['name'] = name
        if has('price'):
            price = _num(vals.get('price'), 'Precio de venta')
            if price < 0:
                raise ValueError(_('el precio no puede ser negativo'))
            incluido = _bool(vals.get('price_incl'), True)
            if vat and hasattr(tax, '_tienda_incluido'):
                # Precio de góndola: el IVA va incluido en el precio guardado (la caja cobra exactamente ese valor).
                if not incluido:
                    price = price * (1 + vat / 100.0)
                    price = round(price) if abs(price - round(price)) < 0.02 else price
            elif incluido and vat and not any(tax.mapped('price_include')):
                price = price / (1 + vat / 100.0)
            tmpl_vals['list_price'] = round(price, 2)
        if has('vat') or is_new:
            tmpl_vals['taxes_id'] = [(6, 0, tax.ids)]
        if has('pos') or is_new:
            tmpl_vals['available_in_pos'] = _bool(vals.get('pos'), True)
        if has('weight') or is_new:
            weight = _bool(vals.get('weight'), False)
            tmpl_vals['to_weight'] = weight
            if weight:
                tmpl_vals['uom_id'] = self.env.ref('uom.product_uom_kgm').id
        if is_new:
            tmpl_vals.update(type='consu', is_storable=True)
        if code:
            tmpl_vals['default_code'] = code
        if barcode:
            tmpl_vals['barcode'] = barcode
        if has('cost'):
            tmpl_vals['standard_price'] = _num(vals.get('cost'), 'Costo')
        category = str(vals.get('category') or '').strip()
        if category:
            tmpl_vals['categ_id'] = self._find_category(category, cache).id
            tmpl_vals['pos_categ_ids'] = [(6, 0, self._find_pos_category(category, cache).ids)]

        if product:
            product.product_tmpl_id.write(tmpl_vals)
            return product, False
        return Template.create(tmpl_vals).product_variant_id, True

    def _find_tax(self, vat, company, cache):
        if vat in cache['tax']:
            return cache['tax'][vat]
        domain = [('type_tax_use', '=', 'sale'), ('amount_type', '=', 'percent'),
                  ('amount', '=', vat), ('company_id', '=', company.id)]
        taxes = self.env['account.tax'].search(domain)
        # Preferir el IVA "normal" (sin precio incluido, no retención)
        tax = taxes.filtered(lambda t: not t.price_include and 'iva' in (t.name or '').lower())[:1] \
            or taxes.filtered(lambda t: not t.price_include)[:1] or taxes[:1]
        if vat and not tax:
            raise ValueError(_('no existe un impuesto de venta del %s%% en la contabilidad') % vat)
        if vat and hasattr(tax, '_tienda_incluido'):
            tax = tax._tienda_incluido()
        cache['tax'][vat] = tax
        return tax

    def _find_category(self, name, cache):
        if name not in cache['categ']:
            Categ = self.env['product.category']
            cache['categ'][name] = Categ.search([('name', '=ilike', name)], limit=1) or Categ.create({'name': name})
        return cache['categ'][name]

    def _find_pos_category(self, name, cache):
        if name not in cache['pos_categ']:
            Categ = self.env['pos.category']
            categ = Categ.search([('name', '=ilike', name)], limit=1) or Categ.create({'name': name})
            # Si alguna caja muestra solo ciertas categorías, agregarle esta para que el producto aparezca.
            configs = self.env['pos.config'].search([('limit_categories', '=', True),
                                                     ('iface_available_categ_ids', 'not in', categ.ids)])
            configs.sudo().write({'iface_available_categ_ids': [(4, categ.id)]})
            cache['pos_categ'][name] = categ
        return cache['pos_categ'][name]

    def _set_quantity(self, product, location, qty):
        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        quant = Quant.search([('product_id', '=', product.id), ('location_id', '=', location.id)], limit=1)
        if quant:
            quant.inventory_quantity = qty
        else:
            quant = Quant.create({'product_id': product.id, 'location_id': location.id, 'inventory_quantity': qty})
        quant.action_apply_inventory()

    def action_back(self):
        self.write({'state': 'draft', 'result': False, 'file': False})
        return {'type': 'ir.actions.act_window', 'name': _('Importar productos'), 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new'}
