import json
import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .shop_adapter import ShopError

_logger = logging.getLogger(__name__)


class ShopStore(models.Model):
    _name = 'shop.store'
    _description = 'Tienda online conectada'

    name = fields.Char('Nombre', required=True, default='Tienda online')
    provider = fields.Selection([], 'Plataforma', required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda s: s.env.company)
    url = fields.Char('Dirección de WordPress', help='La dirección donde está instalado WordPress con WooCommerce. '
                      'Normalmente es la misma de la tienda que ven los clientes. Ej: https://mitienda.com')
    warehouse_id = fields.Many2one(
        'stock.warehouse', 'Bodega', required=True,
        default=lambda s: s.env['stock.warehouse'].search([('company_id', '=', s.env.company.id)], limit=1),
        help='De qué bodega sale el inventario que ve la tienda y de dónde se descuentan los pedidos online. '
             'Solo importa si tienes varias bodegas.')
    sync_stock = fields.Boolean('Mandar el inventario a la tienda', default=True,
                                help='Cada venta en el POS actualiza las cantidades en la tienda online, para que no venda lo que ya no hay.')
    sync_price = fields.Boolean('Mandar los precios a la tienda', default=False,
                                help='Si cambias un precio en el POS, también cambia en la tienda (con IVA incluido). '
                                     'Apagado: cada lado maneja sus precios.')
    import_orders = fields.Boolean('Traer los pedidos de la tienda', default=True,
                                   help='Lo que se vende en la tienda online se descuenta del inventario del POS y queda en "Pedidos online".')
    last_order_sync = fields.Datetime('Último pedido revisado')
    last_sync = fields.Datetime('Última sincronización', readonly=True)
    last_error = fields.Text('Último aviso', readonly=True)
    product_count = fields.Integer(compute='_compute_counts')
    order_count = fields.Integer(compute='_compute_counts')

    def _compute_counts(self):
        for store in self:
            sid = store._origin.id
            store.product_count = sid and self.env['product.product'].search_count([('shop_store_id', '=', sid)])
            store.order_count = sid and self.env['shop.order'].search_count([('store_id', '=', sid)])

    def _adapter(self):
        self.ensure_one()
        name = f'shop.adapter.{self.provider}'
        if name not in self.env:
            raise UserError(_('La plataforma "%s" no está instalada.') % self.provider)
        return self.env[name]

    def _notify(self, message, kind='success'):
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': self.name, 'message': message, 'type': kind, 'sticky': kind != 'success'}}

    # ------------------------------------------------------------- acciones
    def action_test(self):
        try:
            return self._notify(self._adapter()._shop_test(self))
        except ShopError as e:
            raise UserError(str(e))

    def action_link_products(self):
        """Empareja los productos de la tienda con los del POS por SKU = referencia interna."""
        self.ensure_one()
        try:
            remote = self._adapter()._shop_list_products(self)
        except ShopError as e:
            raise UserError(str(e))
        Product = self.env['product.product'].with_context(active_test=False)
        linked, missing, dupes = 0, [], []
        for item in remote:
            if item.get('is_bundle'):
                continue  # los kits no se vinculan: su stock sale de sus productos
            sku = (item.get('sku') or '').strip()
            if not sku:
                missing.append(_('%s (sin SKU)') % item.get('name'))
                continue
            prods = Product.search([('default_code', '=', sku), ('company_id', 'in', [False, self.company_id.id])])
            if not prods:
                missing.append(_('%(n)s — SKU %(s)s no existe en el POS', n=item.get('name'), s=sku))
                continue
            if len(prods) > 1:
                dupes.append(sku)
                continue
            prods.write({'shop_store_id': self.id, 'shop_product_id': str(item['product_id']),
                         'shop_variant_id': str(item['variant_id']) if item.get('variant_id') else False,
                         'shop_synced_qty': -1, 'shop_synced_price': -1})
            linked += 1
        notes = []
        if missing:
            notes += [_('Sin vincular (%s):', len(missing))] + missing[:100]
        if dupes:
            notes += [_('SKU repetidos en el POS: %s', ', '.join(dupes[:50]))]
        self.last_error = '\n'.join(notes) or False
        msg = _('Productos vinculados: %s', linked)
        return self._notify(msg + (_(' — revise el aviso en la tienda.') if notes else ''), 'warning' if notes else 'success')

    def action_sync_now(self):
        self.ensure_one()
        r = self._sync(raise_errors=True)
        msg = _('Productos nuevos publicados: %(n)s · Inventario publicado: %(s)s · Precios publicados: %(p)s · '
                'Pedidos nuevos: %(o)s · Devoluciones: %(r)s',
                n=r['published'], s=r['stock'], p=r['price'], o=r['orders'], r=r['released'])
        errors = self.env['shop.order'].search_count([('store_id', '=', self.id), ('state', '=', 'error')])
        if errors:
            msg += _(' · Pedidos que requieren atención: %s') % errors
        if r['warning']:
            return self._notify(msg + '\n' + r['warning'], 'warning')
        return self._notify(msg, 'warning' if errors else 'success')

    # ----------------------------------------------------------------- sync
    @api.model
    def _cron_sync(self):
        for store in self.search([]):
            try:
                store._sync()
                self.env.cr.commit()
            except Exception:
                self.env.cr.rollback()
                _logger.exception('Tienda online: fallo sincronizando %s', store.name)

    def _sync(self, raise_errors=False):
        self.ensure_one()
        result = {'stock': 0, 'price': 0, 'orders': 0, 'released': 0, 'published': 0, 'warning': False}
        try:
            # Primero los pedidos (descuentan stock), luego se publica el stock resultante.
            if self.import_orders:
                result['orders'], result['released'] = self._import_orders()
            published, problems = self._publicar_pendientes()
            result['published'] = published
            if self.sync_stock or self.sync_price:
                result['stock'], result['price'], result['warning'] = self._push_products()
            if problems:
                extra = _('Productos que no se pudieron publicar:') + '\n' + '\n'.join(problems[:20])
                result['warning'] = (result['warning'] + '\n' if result['warning'] else '') + extra
            self.write({'last_sync': fields.Datetime.now(), 'last_error': result['warning'] or False})
        except (ShopError, UserError) as e:
            self.write({'last_error': str(e)})
            if raise_errors:
                raise UserError(str(e))
        return result

    def _product_price(self, product):
        taxes = product.taxes_id.filtered(lambda t: t.company_id == self.company_id)
        res = taxes.compute_all(product.lst_price, self.company_id.currency_id, 1.0, product=product)
        return self.company_id.currency_id.round(res['total_included'])

    def _push_products(self):
        products = self.env['product.product'].search([('shop_store_id', '=', self.id)])
        if not products:
            return 0, 0, False
        products = products.with_context(location=self.warehouse_id.lot_stock_id.id)
        updates, touched = [], []
        for p in products:
            upd = {}
            if self.sync_stock and p.is_storable:
                qty = max(0, int(p.free_qty))
                if qty != p.shop_synced_qty:
                    upd['qty'] = qty
            if self.sync_price:
                price = self._product_price(p)
                if price != p.shop_synced_price:
                    upd['price'] = price
            if upd:
                upd.update(product_id=p.shop_product_id, variant_id=p.shop_variant_id or False)
                updates.append(upd)
                touched.append((p, upd))
        failed = set()
        if updates:
            failed = set(self._adapter()._shop_push(self, updates) or [])
        n_stock = n_price = 0
        rejected = []
        for p, upd in touched:
            if (str(upd['product_id']), str(upd['variant_id'] or '')) in failed:
                rejected.append(p.default_code or p.display_name)
                continue  # no se marca como publicado: se reintenta en la próxima sincronización
            vals = {}
            if 'qty' in upd:
                vals['shop_synced_qty'] = upd['qty']
                n_stock += 1
            if 'price' in upd:
                vals['shop_synced_price'] = upd['price']
                n_price += 1
            p.write(vals)
        warning = False
        if rejected:
            warning = _('La tienda rechazó %(n)s producto(s): %(l)s. Revise que sigan existiendo en la tienda y vuelva a '
                        'vincular por SKU.', n=len(rejected), l=', '.join(rejected[:20]))
        return n_stock, n_price, warning

    def _import_orders(self):
        since = self.last_order_sync or (fields.Datetime.now() - timedelta(days=2))
        # Margen de 5 minutos por diferencias de reloj; los pedidos ya traídos se reconocen por su id.
        orders = self._adapter()._shop_fetch_orders(self, since - timedelta(minutes=5))
        ShopOrder = self.env['shop.order']
        new = released = 0
        newest = since
        for data in orders:
            try:
                with self.env.cr.savepoint():
                    existing = ShopOrder.search([('store_id', '=', self.id), ('external_id', '=', str(data['external_id']))], limit=1)
                    if existing:
                        existing.status = data.get('status')
                        if data['action'] == 'release' and existing.state == 'done':
                            existing._release_stock()
                            released += 1
                        elif data['action'] == 'take' and existing.state == 'released':
                            # Pedido reabierto en la tienda: vuelve a descontar.
                            existing.return_picking_id = False
                            existing.refunded_json = False
                            existing._take_stock(self, data.get('lines', []))
                        elif data.get('refund_lines') and existing._apply_refunds(self, data['refund_lines']):
                            released += 1
                    elif data['action'] == 'take':
                        order = ShopOrder._create_from_shop(self, data)
                        new += 1
                        if data.get('refund_lines'):
                            order._apply_refunds(self, data['refund_lines'])
            except Exception as e:  # un pedido malo no detiene los demás
                _logger.warning('Tienda %s: pedido %s falló: %s', self.name, data.get('external_id'), e)
                failed = ShopOrder.search([('store_id', '=', self.id), ('external_id', '=', str(data['external_id']))], limit=1)
                if not failed and data['action'] == 'take':
                    failed = ShopOrder.create({'store_id': self.id, 'external_id': str(data['external_id']),
                                               'name': '#%s' % (data.get('number') or data['external_id']),
                                               'status': data.get('status'),
                                               'lines_json': json.dumps(data.get('lines', []), default=str)})
                if failed:
                    failed.write({'state': 'error', 'message': _('No se pudo mover el inventario: %s') % e})
            if data.get('modified'):
                newest = max(newest, data['modified'])
        self.last_order_sync = newest
        return new, released
