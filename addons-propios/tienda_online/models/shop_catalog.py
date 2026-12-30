"""Catálogo en los dos sentidos: traer productos de la tienda al POS, publicar los del POS en la tienda,
y una comparación en Excel para revisar todo de un vistazo."""
import base64
import io
import logging

import requests

from odoo import _, fields, models
from odoo.exceptions import UserError

from .shop_adapter import ShopError

_logger = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 10 * 1024 * 1024


class ShopStore(models.Model):
    _inherit = 'shop.store'

    last_order_sync = fields.Datetime(default=fields.Datetime.now,
                                      help='Solo se traen pedidos creados o modificados después de esta fecha. '
                                           'Al conectar una tienda arranca en "ahora" para no descontar ventas viejas.')
    prices_include_tax = fields.Boolean(
        'Los precios de la tienda incluyen IVA', default=True,
        help='Si la tienda muestra el precio final al cliente (lo normal en Colombia), al traer productos el POS '
             'separa el IVA, y al publicar precios los envía con IVA incluido.')
    import_tax_id = fields.Many2one(
        'account.tax', 'IVA de los productos que se traen',
        domain="[('type_tax_use', '=', 'sale'), ('company_id', '=', company_id)]",
        default=lambda self: self.env.company.account_sale_tax_id,
        help='Impuesto que se pone a los productos que se crean en el POS desde la tienda. '
             'Arranca con el impuesto de venta por defecto de la empresa. Vacío = sin impuesto.')
    import_stock = fields.Boolean(
        'Al traer productos, usar las cantidades de la tienda', default=True,
        help='Si la tienda controla el stock de ese producto, el POS arranca con esa cantidad. '
             'Desde ahí el POS manda en el inventario.')
    export_status = fields.Selection(
        [('draft', 'Borrador (revisar antes de publicar)'), ('publish', 'Publicado de una vez')],
        'Productos que el POS sube a la tienda quedan', default='draft',
        help='Borrador: aparecen en WordPress para que les pongas fotos y descripción antes de que los vean los clientes.')
    publicar_nuevos = fields.Boolean(
        'Subir a la tienda los productos nuevos del POS', default=True,
        help='Al crear un producto en el POS, la casilla "Publicar en la tienda online" viene marcada.')
    sku_prefix = fields.Char('Inicio de los códigos (SKU) nuevos', default='WEB-',
                             help='El SKU es el código que une un producto del POS con el de la tienda. Los productos de la '
                                  'tienda que no tienen uno reciben uno nuevo que empieza así (ej. WEB-123).')
    comparison_file = fields.Binary(attachment=False, readonly=True)
    comparison_filename = fields.Char(readonly=True)

    # ------------------------------------------------------------ utilidades
    def _remote_products(self):
        try:
            return self._adapter()._shop_list_products(self)
        except ShopError as e:
            raise UserError(str(e))

    def _pos_by_sku(self):
        Product = self.env['product.product'].with_context(active_test=False)
        products = Product.search([('default_code', '!=', False), ('company_id', 'in', [False, self.company_id.id])])
        by_sku = {}
        for p in products:
            by_sku.setdefault(p.default_code.strip(), p)
        return by_sku

    def _link(self, product, item):
        product.write({'shop_store_id': self.id, 'shop_product_id': str(item['product_id']),
                       'shop_variant_id': str(item['variant_id']) if item.get('variant_id') else False,
                       'shop_synced_qty': -1, 'shop_synced_price': -1})

    def _pos_category(self, names):
        """Categoría de caja para un producto traído de la tienda: la primera categoría real de la tienda,
        o "General". Si alguna caja muestra solo ciertas categorías, se le agrega."""
        generic = {'uncategorized', 'sin categoría', 'sin categoria', ''}
        name = next((n for n in (names or []) if (n or '').strip().lower() not in generic), None) or _('General')
        Categ = self.env['pos.category']
        categ = Categ.search([('name', '=ilike', name)], limit=1) or Categ.create({'name': name})
        self.env['pos.config'].search([('limit_categories', '=', True),
                                       ('iface_available_categ_ids', 'not in', categ.ids)]).sudo().write(
            {'iface_available_categ_ids': [(4, categ.id)]})
        return categ

    def _import_tax(self):
        """Con precios de góndola (IVA incluido) se usa el mismo IVA pero incluido en el precio: así el POS guarda
        y cobra exactamente el precio de la tienda online (75.000 y no 63.025,21 + IVA)."""
        tax = self.import_tax_id
        if self.prices_include_tax and tax and hasattr(tax, '_tienda_incluido'):
            tax = tax._tienda_incluido()
        return tax

    def _price_excl(self, price, tax):
        if self.prices_include_tax and tax and not any(tax.mapped('price_include')):
            rate = sum(tax.filtered(lambda t: t.amount_type == 'percent').mapped('amount'))
            return round(price / (1 + rate / 100.0), 2)
        return price

    # ------------------------------------------------ tienda -> POS
    def action_import_products(self):
        """Crea en el POS los productos de la tienda que no existen (por SKU) y los vincula."""
        self.ensure_one()
        remote = self._remote_products()
        by_sku = self._pos_by_sku()
        location = self.warehouse_id.lot_stock_id
        created = linked = images = 0
        skipped, new_skus, no_image = [], [], []
        for item in remote:
            if item.get('is_bundle'):
                skipped.append(_('%s (kit: su stock sale de sus productos)') % item.get('name'))
                continue
            sku = (item.get('sku') or '').strip()
            if not sku:
                sku = f"{self.sku_prefix or 'WEB-'}{item['variant_id'] or item['product_id']}"
                try:
                    self._adapter()._shop_set_sku(self, item, sku)
                except ShopError as e:
                    skipped.append(_('%(n)s: no se pudo asignar SKU en la tienda (%(e)s)', n=item.get('name'), e=e))
                    continue
                new_skus.append(f"{item.get('name')} → {sku}")
                item['sku'] = sku
            product = by_sku.get(sku)
            if product:
                self._link(product, item)
                if not product.image_1920 and self._set_image(product, item.get('image_url')):
                    images += 1
                if not product.pos_categ_ids:
                    product.pos_categ_ids = [(6, 0, self._pos_category(item.get('categories')).ids)]
                linked += 1
                continue
            tax = self._import_tax()
            price = float(item.get('price') or 0.0)
            template = self.env['product.template'].create({
                'name': item.get('name') or sku,
                'default_code': sku,
                'list_price': self._price_excl(price, tax),
                'type': 'consu',
                'is_storable': True,
                'available_in_pos': True,
                'taxes_id': [(6, 0, tax.ids)],
                'pos_categ_ids': [(6, 0, self._pos_category(item.get('categories')).ids)],
                'company_id': False,
            })
            product = template.product_variant_id
            by_sku[sku] = product
            self._link(product, item)
            if self._set_image(product, item.get('image_url')):
                images += 1
            elif item.get('image_url'):
                no_image.append(item.get('name') or sku)
            if self.import_stock and item.get('manage_stock') and item.get('stock') is not None:
                quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
                    'product_id': product.id, 'location_id': location.id,
                    'inventory_quantity': max(0.0, float(item['stock']))})
                quant.action_apply_inventory()
            created += 1
        lines = [_('Creados en el POS: %(c)s · Ya existían y se vincularon: %(l)s · Imágenes traídas: %(i)s',
                   c=created, l=linked, i=images)]
        if new_skus:
            lines += ['', _('SKU nuevos asignados en la tienda:')] + new_skus[:100]
        if skipped:
            lines += ['', _('Omitidos:')] + skipped[:100]
        if no_image:
            lines += ['', _('No se pudo descargar la imagen de:')] + no_image[:100]
        self.last_error = '\n'.join(lines[1:]) or False
        return self._notify(lines[0] + (_(' — ver detalle en la tienda.') if len(lines) > 1 else ''),
                            'success' if not skipped else 'warning')

    def _set_image(self, product, url):
        """Descarga la imagen de la tienda y la pone al producto. Si falla, el producto queda sin imagen."""
        if not url:
            return False
        try:
            resp = requests.get(url, timeout=20, stream=True)
            resp.raise_for_status()
            if not (resp.headers.get('Content-Type') or '').startswith('image/'):
                return False
            data = resp.raw.read(MAX_IMAGE_BYTES + 1, decode_content=True)
            if len(data) > MAX_IMAGE_BYTES:
                return False
            with self.env.cr.savepoint():
                product.product_tmpl_id.image_1920 = base64.b64encode(data)
            return True
        except Exception as e:  # imagen dañada, URL caída, formato no soportado...
            _logger.info('No se pudo traer la imagen %s: %s', url, e)
            return False

    # ------------------------------------------------ POS -> tienda
    def _sku_para(self, product):
        """SKU del producto; si no tiene, le asigna uno (POS-<id>) que no choque con otro."""
        sku = (product.default_code or '').strip()
        if sku:
            return sku
        base = 'POS-%s' % product.id
        sku, n = base, 1
        while self.env['product.product'].search_count([('default_code', '=', sku), ('id', '!=', product.id)]):
            n += 1
            sku = '%s-%s' % (base, n)
        product.default_code = sku
        return sku

    def _export_products(self, candidates, remote=None):
        """Crea en la tienda los productos dados (o los vincula si ya existen por SKU).
        Devuelve (creados, vinculados, problemas)."""
        self.ensure_one()
        if not candidates:
            return 0, 0, []
        if remote is None:
            remote = self._remote_products()
        remote_skus = {(r.get('sku') or '').strip(): r for r in remote if r.get('sku')}
        candidates = candidates.with_context(location=self.warehouse_id.lot_stock_id.id)
        to_create, linked, problems = [], 0, []
        for p in candidates:
            if p.product_tmpl_id.product_variant_count > 1:
                problems.append(_('%s: tiene variantes; créalo en la tienda y vincúlalo por SKU.') % p.display_name)
                continue
            sku = self._sku_para(p)
            if sku in remote_skus:
                self._link(p, remote_skus[sku])
                linked += 1
                continue
            to_create.append({'product': p, 'name': p.name, 'sku': sku,
                              'price': self._product_price(p) if self.prices_include_tax else p.lst_price,
                              'qty': max(0, int(p.free_qty)), 'status': self.export_status})
        created = 0
        if to_create:
            try:
                results = self._adapter()._shop_create_products(self, to_create)
            except ShopError as e:
                raise UserError(str(e))
            for vals, res in zip(to_create, results):
                if res.get('product_id'):
                    self._link(vals['product'], res)
                    vals['product'].write({'shop_synced_qty': vals['qty'], 'shop_synced_price': vals['price']})
                    created += 1
                else:
                    problems.append(_('%(n)s: la tienda lo rechazó (%(e)s)', n=vals['name'], e=res.get('error')))
        return created, linked, problems

    def _export_domain(self):
        return [('available_in_pos', '=', True), ('is_storable', '=', True),
                ('company_id', 'in', [False, self.company_id.id]), ('shop_store_id', '=', False)]

    def action_export_products(self):
        """Publica en la tienda los productos del POS que no están allá (por SKU) y los vincula."""
        self.ensure_one()
        candidates = self.env['product.product'].search(self._export_domain())
        created, linked, problems = self._export_products(candidates)
        lines = [_('Creados en la tienda: %(c)s · Ya existían y se vincularon: %(l)s', c=created, l=linked)]
        if created and self.export_status == 'draft':
            lines[0] += _(' (quedaron en borrador: revíselos y publíquelos en la tienda)')
        if problems:
            lines += ['', _('No se publicaron:')] + problems[:100]
        self.last_error = '\n'.join(lines[1:]) or False
        return self._notify(lines[0], 'success' if not problems else 'warning')

    def _publicar_pendientes(self):
        """Productos marcados "Publicar en la tienda online" que aún no están allá (lo usa la sincronización)."""
        self.ensure_one()
        # Candado: solo con la sincronización de inventario activa (una tienda "en prueba" nunca recibe productos).
        if not self.sync_stock:
            return 0, []
        pending = self.env['product.product'].search(self._export_domain() + [('product_tmpl_id.shop_publicar', '=', True)])
        if not pending:
            return 0, []
        created, linked, problems = self._export_products(pending)
        return created + linked, problems

    # ------------------------------------------------ comparación en Excel
    def action_download_comparison(self):
        self.ensure_one()
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        remote = self._remote_products()
        pos = self._pos_by_sku()
        pos_stock = {p.id: p for p in self.env['product.product'].browse([p.id for p in pos.values()])
                     .with_context(location=self.warehouse_id.lot_stock_id.id)}
        rows = []
        seen = set()
        for r in remote:
            sku = (r.get('sku') or '').strip()
            p = pos.get(sku) if sku else None
            if r.get('is_bundle'):
                state = _('Kit (no se vincula)')
            elif not sku:
                state = _('Sin SKU en la tienda')
            elif not p:
                state = _('Solo en la tienda')
            elif p.shop_store_id == self:
                state = _('Vinculado')
            else:
                state = _('Mismo SKU, sin vincular')
            if p:
                seen.add(p.id)
            q = pos_stock.get(p.id) if p else None
            rows.append([state, sku, p.name if p else '', r.get('name'),
                         q.free_qty if q else None, r.get('stock') if r.get('manage_stock') else _('sin control'),
                         self._product_price(p) if p else None, float(r.get('price') or 0) or None])
        for sku, p in pos.items():
            if p.id in seen or not p.available_in_pos:
                continue
            q = pos_stock.get(p.id)
            rows.append([_('Solo en el POS'), sku, p.name, '', q.free_qty if q else None, '',
                         self._product_price(p), None])
        order = {_('Solo en la tienda'): 0, _('Solo en el POS'): 1, _('Sin SKU en la tienda'): 2,
                 _('Mismo SKU, sin vincular'): 3, _('Vinculado'): 4, _('Kit (no se vincula)'): 5}
        rows.sort(key=lambda r: (order.get(r[0], 9), r[1] or ''))

        wb = Workbook()
        ws = wb.active
        ws.title = 'Comparación'
        ws.append([_('Estado'), 'SKU', _('Producto en el POS'), _('Producto en la tienda'), _('Stock POS'),
                   _('Stock tienda'), _('Precio POS (con IVA)'), _('Precio tienda')])
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='1F4E79')
        for r in rows:
            ws.append(r)
        for col, width in zip('ABCDEFGH', (26, 16, 34, 34, 11, 13, 20, 15)):
            ws.column_dimensions[col].width = width
        ws.freeze_panes = 'A2'
        buf = io.BytesIO()
        wb.save(buf)
        self.write({'comparison_file': base64.b64encode(buf.getvalue()),
                    'comparison_filename': f'comparacion_{self.name}.xlsx'.replace(' ', '_')})
        return {'type': 'ir.actions.act_url', 'target': 'self',
                'url': f'/web/content/shop.store/{self.id}/comparison_file/{self.comparison_filename}?download=true'}
