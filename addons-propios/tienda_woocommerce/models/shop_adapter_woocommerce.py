"""WooCommerce: traduce entre la API REST wc/v3 y el formato neutro de tienda_online."""
import logging

from odoo import _, fields, models

from .woo_client import WooClient, WooError

_logger = logging.getLogger(__name__)

BATCH = 100  # máximo de WooCommerce por llamada batch


def _dt(value):
    return fields.Datetime.to_datetime(value.replace('T', ' ')[:19]) if value else False


class ShopAdapterWooCommerce(models.AbstractModel):
    _name = 'shop.adapter.woocommerce'
    _inherit = 'shop.adapter'
    _description = 'Plataforma de tienda online: WooCommerce'

    def _client(self, store):
        if not store.url:
            raise WooError(_('Falta la URL de la tienda.'))
        if not store.sudo().woo_consumer_key or not store.sudo().woo_consumer_secret:
            raise WooError(_('Falta la clave o el secreto de la API de WooCommerce.'))
        return WooClient(store)

    def _shop_test(self, store):
        products = self._client(store).get('/products', {'per_page': 1})
        return _('Conexión correcta. La tienda respondió (%s producto(s) en la prueba).') % len(products)

    @staticmethod
    def _is_bundle(wp):
        """Kits del plugin de la tienda (o paquetes 'bundle'/'grouped' de WooCommerce)."""
        if wp.get('type') in ('grouped', 'bundle', 'composite'):
            return True
        return any(m.get('key') == '_solia_es_kit' and m.get('value') == 'yes' for m in wp.get('meta_data') or [])

    @staticmethod
    def _stock_info(obj):
        managed = bool(obj.get('manage_stock')) and obj.get('manage_stock') != 'parent'
        return managed, obj.get('stock_quantity') if managed else None

    def _shop_list_products(self, store):
        client = self._client(store)
        out = []
        for wp in client.get_all('/products', {'status': 'any'}):
            bundle = self._is_bundle(wp)
            categories = [c.get('name') for c in wp.get('categories') or []]
            main_image = ((wp.get('images') or [{}])[0] or {}).get('src')
            if wp.get('type') == 'variable':
                for var in client.get_all(f"/products/{wp['id']}/variations"):
                    managed, stock = self._stock_info(var)
                    out.append({'product_id': wp['id'], 'variant_id': var['id'], 'sku': var.get('sku'),
                                'name': f"{wp.get('name')} ({var.get('sku') or var['id']})",
                                'price': var.get('regular_price') or var.get('price'),
                                'sale_price': var.get('price') or var.get('regular_price'), 'status': wp.get('status'),
                                'manage_stock': managed, 'stock': stock, 'is_bundle': bundle,
                                'categories': categories,
                                'image_url': (var.get('image') or {}).get('src') or main_image})
            else:
                managed, stock = self._stock_info(wp)
                out.append({'product_id': wp['id'], 'variant_id': False, 'sku': wp.get('sku'), 'name': wp.get('name'),
                            'price': wp.get('regular_price') or wp.get('price'),
                            'sale_price': wp.get('price') or wp.get('regular_price'), 'status': wp.get('status'),
                            'manage_stock': managed, 'stock': stock, 'is_bundle': bundle,
                            'categories': categories, 'image_url': main_image})
        return out

    def _shop_set_sku(self, store, item, sku):
        client = self._client(store)
        if item.get('variant_id'):
            client.request('PUT', f"/products/{item['product_id']}/variations/{item['variant_id']}", json={'sku': sku})
        else:
            client.request('PUT', f"/products/{item['product_id']}", json={'sku': sku})

    def _shop_create_products(self, store, items):
        client = self._client(store)
        results = []
        for i in range(0, len(items), BATCH):
            chunk = items[i:i + BATCH]
            payload = [{
                'name': it['name'],
                'type': 'simple',
                'status': it.get('status') or 'draft',
                'sku': it['sku'],
                'regular_price': ('%.2f' % it['price']).rstrip('0').rstrip('.'),
                'manage_stock': True,
                'stock_quantity': it['qty'],
            } for it in chunk]
            resp = client.post('/products/batch', {'create': payload})
            created = resp.get('create', [])
            for j, it in enumerate(chunk):
                r = created[j] if j < len(created) else {}
                if r.get('id') and not r.get('error'):
                    results.append({'product_id': r['id'], 'variant_id': False, 'sku': it['sku']})
                else:
                    err = (r.get('error') or {}).get('message') or _('sin respuesta')
                    results.append({'error': err})
        return results

    def _shop_push(self, store, updates):
        client = self._client(store)
        by_path = {}
        for upd in updates:
            vals = {}
            if 'qty' in upd:
                vals.update(manage_stock=True, stock_quantity=upd['qty'])
            if 'price' in upd:
                vals['regular_price'] = ('%.2f' % upd['price']).rstrip('0').rstrip('.')
            if upd.get('variant_id'):
                vals['id'] = int(upd['variant_id'])
                path = f"/products/{upd['product_id']}/variations/batch"
            else:
                vals['id'] = int(upd['product_id'])
                path = '/products/batch'
            by_path.setdefault(path, []).append(vals)
        failed = []
        for path, items in by_path.items():
            parent = path.split('/')[2] if '/variations/' in path else None
            for i in range(0, len(items), BATCH):
                resp = client.post(path, {'update': items[i:i + BATCH]})
                for r in resp.get('update', []):
                    if r.get('error'):
                        _logger.warning('WooCommerce rechazó %s: %s', r.get('id'), r['error'])
                        failed.append((parent, str(r.get('id'))) if parent else (str(r.get('id')), ''))
        return failed

    @staticmethod
    def _meta(line, key):
        for m in line.get('meta_data') or []:
            if m.get('key') == key or m.get('display_key') == key:
                return m.get('value') if m.get('key') == key else m.get('display_value')
        return None

    def _lines(self, items):
        """Líneas del pedido. Los kits (paquetes) vienen como una línea del kit con su precio más una línea a $0
        por cada producto que trae; el inventario sale de esos productos, así que la línea del kit se omite.
        Se reconoce por las marcas que deja el plugin de la tienda (_solia_kit_linea / "Incluido en")."""
        parent_ids, parent_names = set(), set()
        for l in items:
            ref = self._meta(l, '_solia_kit_linea')
            if ref:
                parent_ids.add(str(ref))
            name = self._meta(l, 'Incluido en')
            if name:
                parent_names.add(str(name).strip())
        out = []
        for l in items:
            is_component = bool(self._meta(l, '_solia_kit_linea') or self._meta(l, 'Incluido en'))
            is_kit = not is_component and (str(l.get('id')) in parent_ids or (l.get('name') or '').strip() in parent_names)
            out.append({'product_id': l.get('product_id'), 'variant_id': l.get('variation_id') or False,
                        'sku': l.get('sku'), 'name': l.get('name'), 'quantity': l.get('quantity'),
                        'skip': is_kit})
        return out

    def _shop_fetch_orders(self, store, since):
        params = {'modified_after': since.strftime('%Y-%m-%dT%H:%M:%S'), 'orderby': 'modified',
                  'order': 'asc', 'dates_are_gmt': 'true'}
        take = {s.strip() for s in (store.woo_order_statuses or '').split(',') if s.strip()}
        release = {s.strip() for s in (store.woo_release_statuses or '').split(',') if s.strip()}
        out = []
        client = self._client(store)
        for o in client.get_all('/orders', params):
            status = o.get('status')
            # Reembolsos parciales: el pedido sigue "completado" pero trae reembolsos con productos.
            refund_lines = []
            if o.get('refunds') and status in take:
                try:
                    for r in client.get_all('/orders/%s/refunds' % o['id']):
                        refund_lines += self._lines(r.get('line_items') or [])
                except Exception as e:  # noqa: BLE001 - se reintenta en la próxima sincronización
                    _logger.warning('WooCommerce: no se pudieron leer los reembolsos del pedido %s: %s', o['id'], e)
            billing = o.get('billing') or {}
            out.append({
                'external_id': o['id'],
                'number': o.get('number') or o['id'],
                'status': status,
                'action': 'take' if status in take else 'release' if status in release else 'ignore',
                'date': _dt(o.get('date_created_gmt')),
                'modified': _dt(o.get('date_modified_gmt')),
                'customer': ' '.join(filter(None, [billing.get('first_name'), billing.get('last_name')])) or billing.get('company'),
                'email': billing.get('email'),
                'phone': billing.get('phone'),
                'total': o.get('total'),
                'currency': o.get('currency'),
                'payment_method': o.get('payment_method_title'),
                'lines': self._lines(o.get('line_items', [])),
                'refund_lines': refund_lines,
                'raw': o,
            })
        return out
