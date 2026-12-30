from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero


class TiendaDevolucion(models.TransientModel):
    """Devolver productos desde la ficha de la orden, en un solo paso.

    El motor solo deja un borrador que hay que pagar aparte: mientras tanto el producto no vuelve al
    inventario. Aquí se escogen las cantidades y la forma de devolver la plata, y al confirmar queda
    hecha la devolución completa (inventario, caja y, si aplica, tienda online).
    """
    _name = 'tienda.devolucion'
    _description = 'Devolver productos de una venta'

    order_id = fields.Many2one('pos.order', 'Venta', required=True, readonly=True)
    currency_id = fields.Many2one(related='order_id.currency_id')
    line_ids = fields.One2many('tienda.devolucion.linea', 'devolucion_id', 'Productos')
    metodo_ids = fields.Many2many('pos.payment.method', compute='_compute_metodos')
    payment_method_id = fields.Many2one('pos.payment.method', 'Devolver la plata en', required=True,
                                        domain="[('id', 'in', metodo_ids)]")
    total = fields.Monetary('Total a devolver', compute='_compute_total')

    @api.model
    def _sesion(self, order):
        sesion = order.session_id.config_id.current_session_id
        if not sesion or sesion.state != 'opened':
            raise UserError(_('Para hacer una devolución tiene que estar abierta la caja «%s». Ábrela y vuelve a intentar.',
                              order.session_id.config_id.display_name))
        return sesion

    @api.depends('order_id')
    def _compute_metodos(self):
        for d in self:
            d.metodo_ids = d.order_id.session_id.config_id.payment_method_ids

    @api.depends('line_ids.cantidad')
    def _compute_total(self):
        for d in self:
            d.total = sum(l.subtotal for l in d.line_ids)

    @api.model
    def _abrir(self, order):
        order.ensure_one()
        sesion = self._sesion(order)
        lineas = order.lines.filtered(lambda l: l.qty > 0 and l._tienda_disponible() > 0)
        if not lineas:
            raise UserError(_('Esta venta ya no tiene productos por devolver.'))
        metodos = sesion.config_id.payment_method_ids
        usado = order.payment_ids.filtered(lambda p: not p.is_change).payment_method_id & metodos
        efectivo = metodos.filtered('is_cash_count')
        dev = self.create({
            'order_id': order.id,
            'payment_method_id': (usado or efectivo or metodos)[:1].id,
            'line_ids': [(0, 0, {'order_line_id': l.id, 'cantidad': l._tienda_disponible()}) for l in lineas],
        })
        return {'type': 'ir.actions.act_window', 'name': _('Devolver productos'), 'res_model': self._name,
                'res_id': dev.id, 'view_mode': 'form', 'target': 'new'}

    def action_confirmar(self):
        self.ensure_one()
        order = self.order_id
        self._sesion(order)
        cantidades = {}
        for l in self.line_ids:
            red = l.order_line_id.product_uom_id.rounding or 0.01
            if l.cantidad < 0 or float_compare(l.cantidad, l.disponible, precision_rounding=red) > 0:
                raise UserError(_('De «%(p)s» puedes devolver máximo %(n)g.', p=l.producto, n=l.disponible))
            if not float_is_zero(l.cantidad, precision_rounding=red):
                cantidades[l.order_line_id.id] = l.cantidad
        if not cantidades:
            raise UserError(_('Pon la cantidad que devuelven en al menos un producto.'))
        # Los intentos que quedaron a medias (borradores sin pagar) se anulan: esta devolución los reemplaza.
        borradores = order._tienda_borradores()
        if borradores:
            borradores.with_context(active_ids=False).action_pos_order_cancel()
        self.env.invalidate_all()
        devolucion = order._refund()
        for linea in devolucion.lines:
            cantidad = cantidades.get(linea.refunded_orderline_id.id)
            if not cantidad:
                linea.unlink()
            elif cantidad != -linea.qty:
                linea.qty = -cantidad
                linea._onchange_amount_line_all()
        devolucion._compute_prices()
        self.env['pos.make.payment'].with_context(
            active_id=devolucion.id, active_ids=devolucion.ids, active_model='pos.order',
        ).create({'payment_method_id': self.payment_method_id.id}).check()
        if devolucion.state not in ('paid', 'done'):
            raise UserError(_('No se pudo terminar la devolución. No se cambió nada; intenta otra vez.'))
        return {'type': 'ir.actions.act_window', 'name': _('Devolución'), 'res_model': 'pos.order',
                'res_id': devolucion.id, 'view_mode': 'form', 'target': 'current'}


class TiendaDevolucionLinea(models.TransientModel):
    _name = 'tienda.devolucion.linea'
    _description = 'Producto por devolver'

    devolucion_id = fields.Many2one('tienda.devolucion', required=True, ondelete='cascade')
    order_line_id = fields.Many2one('pos.order.line', required=True, readonly=True)
    currency_id = fields.Many2one(related='order_line_id.currency_id')
    producto = fields.Char('Producto', compute='_compute_datos')
    disponible = fields.Float('Se puede devolver', compute='_compute_datos')
    cantidad = fields.Float('Devuelve')
    subtotal = fields.Monetary('Valor', compute='_compute_subtotal')

    @api.depends('order_line_id')
    def _compute_datos(self):
        for l in self:
            ol = l.order_line_id
            l.producto = ol.full_product_name or ol.product_id.display_name
            l.disponible = ol._tienda_disponible()

    @api.depends('cantidad', 'order_line_id')
    def _compute_subtotal(self):
        for l in self:
            ol = l.order_line_id
            l.subtotal = ol.price_subtotal_incl / ol.qty * l.cantidad if ol.qty else 0.0


class PosOrderLineDevolucion(models.Model):
    _inherit = 'pos.order.line'

    def _tienda_disponible(self):
        """Cuánto se puede devolver todavía. Un borrador sin pagar no cuenta como devuelto."""
        self.ensure_one()
        hechas = self.refund_orderline_ids.filtered(
            lambda l: l.order_id.state != 'cancel' and l.order_id not in self.order_id._tienda_borradores())
        return self.qty + sum(hechas.mapped('qty'))


class PosOrderDevolucion(models.Model):
    _inherit = 'pos.order'

    tienda_devolucion = fields.Selection([('si', 'Se puede devolver'), ('total', 'Ya se devolvió todo'), ('no', 'No aplica')],
                                         compute='_compute_tienda_devolucion')

    def _tienda_borradores(self):
        return self.lines.refund_orderline_ids.order_id.filtered(lambda o: o.state == 'draft' and not o.payment_ids)

    @api.depends('state', 'lines.qty', 'lines.refund_orderline_ids.order_id.state')
    def _compute_tienda_devolucion(self):
        for o in self:
            vendidas = o.lines.filtered(lambda l: l.qty > 0)
            if o.state in ('draft', 'cancel') or not vendidas:
                o.tienda_devolucion = 'no'
            else:
                o.tienda_devolucion = 'si' if any(l._tienda_disponible() > 0 for l in vendidas) else 'total'

    def action_tienda_devolver(self):
        return self.env['tienda.devolucion']._abrir(self)
