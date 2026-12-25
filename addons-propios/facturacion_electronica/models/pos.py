from odoo import fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    fe_provider = fields.Selection(related='company_id.fe_provider')

    fe_document_id = fields.Many2one(
        'fe.catalog', 'Tipo de documento: factura', domain=[('kind', '=', 'document_fv')],
        help='Tipo de documento del proveedor que usa esta caja. Cada caja puede tener su propia numeración.')
    fe_credit_document_id = fields.Many2one(
        'fe.catalog', 'Tipo de documento: nota crédito', domain=[('kind', '=', 'document_nc')])
    fe_cost_center_id = fields.Many2one(
        'fe.catalog', 'Centro de costo', domain=[('kind', '=', 'cost_center')],
        help='Opcional. Si está vacío se usa el de Ajustes.')


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    fe_provider = fields.Selection(related='company_id.fe_provider')

    fe_payment_id = fields.Many2one('fe.catalog', 'Forma de pago (facturación electrónica)',
                                    domain=[('kind', '=', 'payment')])

    def _is_write_forbidden(self, fields):
        # Vincular la forma de pago no afecta las cajas abiertas: se permite con sesiones abiertas.
        return super()._is_write_forbidden(fields - {'fe_payment_id', 'fe_provider'})


class AccountTax(models.Model):
    _inherit = 'account.tax'

    fe_provider = fields.Selection(related='company_id.fe_provider')

    fe_tax_id = fields.Many2one('fe.catalog', 'Impuesto (facturación electrónica)', domain=[('kind', '=', 'tax')])


class ProductProduct(models.Model):
    _inherit = 'product.product'

    fe_synced = fields.Char('Existe en proveedores', copy=False, readonly=True,
                            help='Proveedores de facturación donde ya se creó este producto.')

    def _fe_code(self):
        self.ensure_one()
        return self.default_code or self.barcode or f'ODOO{self.id}'

    def _fe_key(self, provider, company):
        return f'{provider}:{company.id}'

    def _fe_is_synced(self, provider, company):
        return self._fe_key(provider, company) in (self.fe_synced or '').split(',')

    def _fe_mark_synced(self, provider, company):
        if not self._fe_is_synced(provider, company):
            self.sudo().fe_synced = ','.join(filter(None, [self.fe_synced, self._fe_key(provider, company)]))


class ResPartner(models.Model):
    _inherit = 'res.partner'

    fe_synced = fields.Char('Existe en proveedores', copy=False, readonly=True)

    def _fe_key(self, provider, company):
        return f'{provider}:{company.id}'

    def _fe_is_synced(self, provider, company):
        return self._fe_key(provider, company) in (self.fe_synced or '').split(',')

    def _fe_mark_synced(self, provider, company):
        if not self._fe_is_synced(provider, company):
            self.sudo().fe_synced = ','.join(filter(None, [self.fe_synced, self._fe_key(provider, company)]))


class PosOrder(models.Model):
    _inherit = 'pos.order'

    fe_document_ids = fields.One2many('fe.document', 'pos_order_id', 'Facturación electrónica')
    fe_state = fields.Selection(related='fe_document_ids.state', string='Estado FE')
    fe_number = fields.Char(related='fe_document_ids.number', string='Número FE')

    def action_pos_order_paid(self):
        res = super().action_pos_order_paid()
        self._fe_enqueue()
        return res

    def _fe_enqueue(self):
        # El cajero no tiene permiso de crear documentos: la cola la escribe el sistema.
        docs = self.env['fe.document'].sudo()
        for order in self:
            provider = order.company_id.fe_provider
            if provider == 'none' or order.fe_document_ids or not order.lines:
                continue
            docs |= docs.create({
                'pos_order_id': order.id,
                'provider': provider,
                'kind': 'credit_note' if order.amount_total < 0 or (order.refunded_order_id and not order.amount_total) else 'invoice',
            })
        if docs:
            # Intento inmediato en segundo plano; si no hay internet queda en cola para el cron.
            cron = self.env.ref('facturacion_electronica.ir_cron_fe_send', raise_if_not_found=False)
            if cron:
                cron.sudo()._trigger()
        return docs

    def action_fe_enqueue(self):
        """Botón manual para órdenes pagadas antes de activar la facturación electrónica."""
        self.filtered(lambda o: o.state in ('paid', 'done', 'invoiced'))._fe_enqueue()
