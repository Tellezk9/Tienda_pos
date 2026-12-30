import json
import logging

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)


class ShopOrder(models.Model):
    _name = 'shop.order'
    _description = 'Pedido de la tienda online'
    _order = 'date_order desc, id desc'

    store_id = fields.Many2one('shop.store', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='store_id.company_id', store=True)
    provider = fields.Selection(related='store_id.provider', store=True)
    external_id = fields.Char('ID en la tienda', required=True, index=True)
    name = fields.Char('Pedido', required=True)
    status = fields.Char('Estado en la tienda')
    date_order = fields.Datetime('Fecha')
    customer = fields.Char('Cliente')
    email = fields.Char()
    phone = fields.Char('Teléfono')
    total = fields.Float('Total')
    currency = fields.Char('Moneda')
    payment_method = fields.Char('Pago')
    lines_summary = fields.Text('Productos')
    picking_id = fields.Many2one('stock.picking', 'Salida de inventario', readonly=True)
    return_picking_id = fields.Many2one('stock.picking', 'Devolución de inventario', readonly=True)
    refund_picking_ids = fields.Many2many('stock.picking', 'shop_order_refund_picking_rel', 'order_id', 'picking_id',
                                          'Devoluciones parciales', readonly=True)
    refunded_json = fields.Text(readonly=True)  # {product_id: cantidad ya devuelta al inventario}
    state = fields.Selection([
        ('done', 'Inventario descontado'),
        ('released', 'Inventario devuelto'),
        ('error', 'Requiere atención'),
    ], default='done', readonly=True)
    message = fields.Text('Detalle', readonly=True)
    lines_json = fields.Text(readonly=True)
    raw = fields.Text('Datos recibidos', readonly=True)

    _shop_uniq = models.Constraint('unique(store_id, external_id)', 'Este pedido ya fue importado.')

    # ----------------------------------------------------------- creación
    @api.model
    def _create_from_shop(self, store, data):
        vals = {
            'store_id': store.id,
            'external_id': str(data['external_id']),
            'name': '#%s' % (data.get('number') or data['external_id']),
            'status': data.get('status'),
            'date_order': data.get('date'),
            'customer': data.get('customer'),
            'email': data.get('email'),
            'phone': data.get('phone'),
            'total': float(data.get('total') or 0),
            'currency': data.get('currency'),
            'payment_method': data.get('payment_method'),
            'lines_summary': '\n'.join('%s × %s%s' % (l.get('quantity'), l.get('name'), _(' (kit)') if l.get('skip') else '')
                                       for l in data.get('lines', [])),
            'lines_json': json.dumps(data.get('lines', []), ensure_ascii=False, default=str),
            'raw': json.dumps(data.get('raw') or {}, ensure_ascii=False, default=str)[:20000],
        }
        order = self.create(vals)
        order._take_stock(store, data.get('lines', []))
        return order

    def _match_product(self, store, line):
        Product = self.env['product.product'].with_context(active_test=False)
        company = [('company_id', 'in', [False, store.company_id.id])]
        pid, vid, sku = line.get('product_id'), line.get('variant_id'), (line.get('sku') or '').strip()
        product = Product.browse()
        if vid:
            product = Product.search([('shop_store_id', '=', store.id), ('shop_variant_id', '=', str(vid))], limit=1)
        if not product and pid:
            product = Product.search([('shop_store_id', '=', store.id), ('shop_product_id', '=', str(pid)),
                                      ('shop_variant_id', '=', False)], limit=1)
        if not product and sku:
            product = Product.with_context(active_test=True).search([('default_code', '=', sku)] + company, limit=1)
        return product

    def _take_stock(self, store, lines):
        self.ensure_one()
        moves, problems = [], []
        for line in lines:
            if line.get('skip'):
                continue  # p. ej. la línea de un kit: el inventario sale de sus productos
            product = self._match_product(store, line)
            if not product:
                problems.append(_('"%(n)s" (SKU %(s)s) no está en el POS', n=line.get('name'), s=line.get('sku') or '—'))
                continue
            if product.type != 'consu':
                continue
            moves.append((product, float(line.get('quantity') or 0)))
        if problems:
            # No se descuenta nada a medias: el pedido queda para revisar.
            self.write({'state': 'error', 'message': '\n'.join(problems)})
            return
        if not moves:
            self.write({'state': 'done', 'message': _('Sin productos con inventario.')})
            return
        wh = store.warehouse_id
        customers = self.env.ref('stock.stock_location_customers')
        picking = self._make_picking(wh.out_type_id, wh.lot_stock_id, customers, moves, _('%(t)s %(n)s', t=store.name, n=self.name))
        self.write({'picking_id': picking.id, 'state': 'done', 'message': False})

    def _ya_devuelto(self):
        try:
            return {int(k): float(v) for k, v in json.loads(self.refunded_json or '{}').items()}
        except (ValueError, TypeError):
            return {}

    def _release_stock(self):
        for order in self.filtered(lambda o: o.picking_id and not o.return_picking_id):
            wh = order.store_id.warehouse_id
            devuelto = order._ya_devuelto()
            # Lo que ya volvió con reembolsos parciales no se devuelve dos veces.
            moves = [(m.product_id, m.quantity - devuelto.get(m.product_id.id, 0.0))
                     for m in order.picking_id.move_ids if m.quantity]
            moves = [(p, q) for p, q in moves if q > 0]
            if not moves:
                order.write({'state': 'released'})
                continue
            ptype = wh.out_type_id.return_picking_type_id or wh.in_type_id
            ret = order._make_picking(ptype, order.picking_id.location_dest_id, wh.lot_stock_id, moves,
                                      _('Devolución %(t)s %(n)s', t=order.store_id.name, n=order.name))
            order.write({'return_picking_id': ret.id, 'state': 'released'})

    def _apply_refunds(self, store, lines):
        """Reembolsos parciales en la tienda online: devuelve al inventario lo reembolsado que falte.

        ``lines``: todas las líneas reembolsadas del pedido hasta ahora (cantidades positivas). Se compara
        con lo que ya se devolvió, así que se puede llamar cada vez que el pedido cambie.
        Devuelve True si movió inventario.
        """
        self.ensure_one()
        if self.state != 'done' or not self.picking_id:
            return False
        vendido = {}
        for m in self.picking_id.move_ids:
            vendido[m.product_id.id] = vendido.get(m.product_id.id, 0.0) + m.quantity
        pedido = {}
        for line in lines:
            if line.get('skip'):
                continue
            product = self._match_product(store, line)
            if product and product.id in vendido:
                pedido[product.id] = pedido.get(product.id, 0.0) + abs(float(line.get('quantity') or 0))
        devuelto = self._ya_devuelto()
        moves = []
        for pid, qty in pedido.items():
            objetivo = min(qty, vendido[pid])  # nunca más de lo que salió con el pedido
            falta = objetivo - devuelto.get(pid, 0.0)
            if falta > 0:
                moves.append((self.env['product.product'].browse(pid), falta))
                devuelto[pid] = objetivo
        if not moves:
            return False
        wh = store.warehouse_id
        ptype = wh.out_type_id.return_picking_type_id or wh.in_type_id
        ret = self._make_picking(ptype, self.picking_id.location_dest_id, wh.lot_stock_id, moves,
                                 _('Reembolso %(t)s %(n)s', t=store.name, n=self.name))
        self.write({'refund_picking_ids': [(4, ret.id)],
                    'refunded_json': json.dumps({str(k): v for k, v in devuelto.items()})})
        return True

    def _make_picking(self, ptype, src, dest, moves, origin):
        picking = self.env['stock.picking'].create({
            'picking_type_id': ptype.id,
            'location_id': src.id,
            'location_dest_id': dest.id,
            'origin': origin,
            'company_id': self.company_id.id,
            'move_ids': [(0, 0, {
                'product_id': p.id,
                'product_uom_qty': qty,
                'product_uom': p.uom_id.id,
                'location_id': src.id,
                'location_dest_id': dest.id,
            }) for p, qty in moves],
        })
        picking.action_confirm()
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty  # se permite stock negativo: la venta web ya ocurrió
            move.picked = True
        picking.with_context(skip_backorder=True, skip_sanity_check=True,
                             picking_ids_not_to_backorder=picking.ids).button_validate()
        return picking

    def action_retry(self):
        for order in self.filtered(lambda o: o.state == 'error'):
            if order.picking_id and order.picking_id.state != 'done':
                order.picking_id.action_cancel()
                order.picking_id = False
            order._take_stock(order.store_id, json.loads(order.lines_json or '[]'))
