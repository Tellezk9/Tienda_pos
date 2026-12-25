import json
import logging
import re
from datetime import timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .fe_adapter import FeConfigError, FeError

_logger = logging.getLogger(__name__)

# Tipo de identificación del motor (l10n_co_document_code) -> código DIAN (tabla 13.2.1 del anexo técnico)
ID_TYPES = {
    'rut': '31', 'national_citizen_id': '13', 'civil_registration': '11', 'id_card': '12',
    'foreign_colombian_card': '21', 'foreign_resident_card': '22', 'passport': '41',
    'foreign_id_card': '42', 'PEP': '47', 'PPT': '48', 'external_id': '50', 'niup_id': '91',
}
BATCH = 50          # documentos por corrida del cron
MAX_BACKOFF = 60    # minutos máximos entre reintentos


def idempotency_key(text):
    """Alfanumérico, máximo 30 caracteres (el formato más restrictivo entre proveedores)."""
    return re.sub(r'[^A-Za-z0-9]', '', text or '')[:30]


class FeDocument(models.Model):
    _name = 'fe.document'
    _description = 'Documento de facturación electrónica'
    _order = 'id desc'
    _rec_name = 'display_label'

    pos_order_id = fields.Many2one('pos.order', 'Orden POS', required=True, ondelete='restrict', index=True)
    company_id = fields.Many2one(related='pos_order_id.company_id', store=True)
    config_id = fields.Many2one(related='pos_order_id.config_id', string='Caja', store=True)
    amount_total = fields.Monetary(related='pos_order_id.amount_total', string='Total')
    currency_id = fields.Many2one(related='pos_order_id.currency_id')
    provider = fields.Char('Clave del proveedor', readonly=True, required=True)
    provider_name = fields.Char('Proveedor', compute='_compute_provider_name')
    kind = fields.Selection([('invoice', 'Factura electrónica'), ('credit_note', 'Nota crédito')], 'Tipo', required=True)
    state = fields.Selection(string='Estado', selection=[
        ('pending', 'En cola'),
        ('sent', 'Enviado'),
        ('accepted', 'Aceptado DIAN'),
        ('rejected', 'Rechazado DIAN'),
        ('error', 'Error'),
    ], default='pending', required=True, index=True)
    idempotency_key = fields.Char('Clave de idempotencia', readonly=True, copy=False)
    simulated = fields.Boolean('Simulado', readonly=True, copy=False,
                               help='Documento generado en modo simulación: no existe en el proveedor real.')
    attempts = fields.Integer('Intentos', readonly=True)
    next_try = fields.Datetime('Próximo intento', default=fields.Datetime.now, index=True)
    last_error = fields.Text('Último error', readonly=True)
    needs_attention = fields.Boolean('Requiere revisión', readonly=True,
                                     help='El error no se arregla reintentando: falta configuración o el proveedor rechazó los datos.')
    external_id = fields.Char('Id en el proveedor', readonly=True, copy=False)
    number = fields.Char('Número', readonly=True, copy=False)
    dian_status = fields.Char('Estado DIAN', readonly=True)
    cufe = fields.Char('CUFE / CUDE', readonly=True)
    request_payload = fields.Text('Datos enviados', readonly=True)
    response_payload = fields.Text('Respuesta', readonly=True)
    display_label = fields.Char(compute='_compute_display_label')

    def _compute_provider_name(self):
        labels = dict(self.env['res.company']._fields['fe_provider']._description_selection(self.env))
        for doc in self:
            doc.provider_name = labels.get(doc.provider, doc.provider)

    @api.depends('pos_order_id', 'number', 'kind')
    def _compute_display_label(self):
        for doc in self:
            doc.display_label = doc.number or f"{dict(self._fields['kind'].selection)[doc.kind]} {doc.pos_order_id.name}"

    @api.model_create_multi
    def create(self, vals_list):
        docs = super().create(vals_list)
        for doc in docs:
            doc.idempotency_key = idempotency_key(f'{doc.kind[0].upper()}{(doc.pos_order_id.uuid or str(doc.pos_order_id.id)).replace("-", "")}')
        return docs

    def _adapter(self):
        self.ensure_one()
        name = f'fe.adapter.{self.provider}'
        if name not in self.env:
            raise FeConfigError(_('El proveedor "%s" no está instalado.') % self.provider)
        return self.env[name]

    # ================================================================ envío
    @api.model
    def _cron_send(self):
        docs = self.search([
            ('state', 'in', ('pending', 'error')), ('needs_attention', '=', False),
            ('next_try', '<=', fields.Datetime.now()),
        ], order='id', limit=BATCH)
        for doc in docs:
            doc._send()
            self.env.cr.commit()  # cada documento queda guardado aunque el siguiente falle

    def action_send_now(self):
        for doc in self.filtered(lambda d: d.state in ('pending', 'error')):
            doc.needs_attention = False
            doc._send()

    def action_refresh_status(self):
        for doc in self.filtered('external_id'):
            try:
                doc._apply_result(doc._adapter()._fe_refresh(doc))
            except (FeError, FeConfigError) as e:
                raise UserError(str(e))

    def _send(self):
        self.ensure_one()
        try:
            if self.company_id.fe_provider != self.provider:
                raise FeConfigError(_('La compañía ya no usa el proveedor "%s". Emita este documento manualmente '
                                      'o vuelva a activar ese proveedor.') % self.provider)
            result = self._adapter()._fe_send(self)
        except FeConfigError as e:
            self._fail(str(e), retryable=False)
            return
        except FeError as e:
            if e.payload:
                self.response_payload = json.dumps(e.payload, indent=2, ensure_ascii=False)[:20000]
            self._fail(str(e), retryable=e.retryable)
            return
        except Exception as e:  # nunca dejar que un documento tumbe la cola
            _logger.exception('Error inesperado enviando %s (%s)', self.pos_order_id.name, self.provider)
            self._fail(f'Error inesperado: {e}', retryable=True)
            return
        self._apply_result(result)

    def _fail(self, message, retryable):
        self.attempts += 1
        minutes = min(MAX_BACKOFF, 2 ** min(self.attempts, 6))
        self.write({
            'state': 'error',
            'last_error': message,
            'needs_attention': not retryable,
            'next_try': fields.Datetime.now() + timedelta(minutes=minutes),
        })
        _logger.warning('Facturación %s %s: %s', self.pos_order_id.name,
                        'reintentará' if retryable else 'requiere revisión', message)

    def _apply_result(self, res):
        state = res.get('state') or 'sent'
        vals = {
            'state': state,
            'external_id': res.get('external_id') or self.external_id,
            'number': res.get('number') or self.number,
            'dian_status': (('SIMULADO - ' + res['dian_status']) if self.company_id.fe_simulation and res.get('dian_status')
                            else res.get('dian_status')) or self.dian_status,
            'cufe': res.get('cufe') or self.cufe,
            'last_error': res.get('errors') if state == 'rejected' else False,
            'needs_attention': state == 'rejected',
            'attempts': self.attempts + 1,
            'simulated': self.company_id.fe_simulation,
        }
        if res.get('request') is not None:
            vals['request_payload'] = json.dumps(res['request'], indent=2, ensure_ascii=False)[:20000]
        if res.get('response') is not None:
            vals['response_payload'] = json.dumps(res['response'], indent=2, ensure_ascii=False)[:20000]
        self.write(vals)

    # ================================================ datos neutros para adaptadores
    def _fe_sign(self):
        return -1 if self.kind == 'credit_note' else 1

    def _fe_date(self):
        tz = pytz.timezone(self.company_id.partner_id.tz or 'America/Bogota')
        return pytz.utc.localize(self.pos_order_id.date_order).astimezone(tz).strftime('%Y-%m-%d')

    def _fe_document_type(self):
        config = self.pos_order_id.config_id
        doc_type = config.fe_document_id if self.kind == 'invoice' else config.fe_credit_document_id
        if not doc_type or doc_type.provider != self.provider:
            raise FeConfigError(_('La caja "%(caja)s" no tiene tipo de documento de %(t)s para este proveedor. '
                                  'Configúrelo en Punto de venta > Configuración > Puntos de venta > Facturación electrónica.',
                                  caja=config.name, t=_('factura') if self.kind == 'invoice' else _('nota crédito')))
        return doc_type

    def _fe_default(self, field, label, required=True):
        """Valor por defecto de la compañía (vendedor, centro de costo…), validado contra el proveedor."""
        value = self.pos_order_id.config_id[field] if field in self.pos_order_id.config_id._fields else False
        value = value or self.company_id[field]
        if value and value.provider != self.provider:
            value = False
        if required and not value:
            raise FeConfigError(_('Falta %s en Ajustes > Punto de venta > Facturación electrónica.') % label)
        return value

    def _fe_customer(self):
        """Cliente en formato neutro. Sin cliente o sin identificación = consumidor final."""
        partner = self.pos_order_id.partner_id
        consumer = self.company_id.fe_consumer_identification or '222222222222'
        ident = (partner.vat or '').split('-')[0].replace('.', '').replace(' ', '') if partner else ''
        if not partner or not ident or ident == consumer:
            return {'partner': partner.browse(), 'identification': consumer, 'is_consumer': True,
                    'id_type': '13', 'person_type': 'Person', 'names': ['Consumidor', 'Final'],
                    'email': '', 'phone': '', 'street': ''}
        code = partner.l10n_latam_identification_type_id.l10n_co_document_code
        id_type = ID_TYPES.get(code, '13')
        is_company = partner.is_company or id_type == '31'
        if is_company:
            names = [partner.name]
        else:
            parts = (partner.name or '').split()
            names = [' '.join(parts[:-1]) or partner.name, parts[-1] if len(parts) > 1 else '.']
        return {
            'partner': partner, 'identification': ident, 'is_consumer': False,
            'id_type': id_type, 'person_type': 'Company' if is_company else 'Person', 'names': names,
            'check_digit': (partner.vat or '').split('-')[1] if '-' in (partner.vat or '') else '',
            'email': partner.email or '', 'phone': ''.join(c for c in (partner.phone or '') if c.isdigit())[-10:],
            'street': partner.street or '',
        }

    def _fe_lines(self):
        """Líneas en formato neutro.

        ``price_unit`` es el precio por unidad SIN impuestos y CON el descuento ya aplicado,
        con 6 decimales, calculado desde el subtotal de la línea para que el total cuadre con los pagos.
        """
        order = self.pos_order_id
        sign = self._fe_sign()
        signs = {1 if l.qty > 0 else -1 for l in order.lines if not order.currency_id.is_zero(l.qty)}
        if len(signs) > 1:
            raise FeConfigError(_('La orden %s mezcla productos devueltos y vendidos (un cambio). '
                                  'Hágalo como dos operaciones en la caja: primero la devolución y luego la venta nueva.') % order.name)
        lines = []
        for line in order.lines:
            if order.currency_id.is_zero(line.qty):
                continue
            if line.qty * sign < 0:
                raise FeConfigError(_('La línea "%s" no corresponde al tipo de documento.') % line.full_product_name)
            if line.price_subtotal * sign < 0:
                raise FeConfigError(_('La línea "%s" tiene precio negativo (descuento global o recompensa). '
                                      'Por ahora se debe facturar manualmente.') % line.full_product_name)
            all_taxes = line.tax_ids_after_fiscal_position
            # Un 0% (exento/excluido) sin vincular no se envía: lo define el producto en el proveedor.
            taxes = all_taxes.filtered(lambda t: t.fe_tax_id.provider == self.provider or t.amount)
            missing = taxes.filtered(lambda t: t.fe_tax_id.provider != self.provider)
            if missing:
                raise FeConfigError(_('El impuesto "%s" no está vinculado a un impuesto del proveedor '
                                      '(Contabilidad > Configuración > Impuestos).') % missing[0].name)
            qty = abs(line.qty)
            lines.append({
                'line': line,
                'product': line.product_id,
                'code': line.product_id._fe_code(),
                'description': (line.full_product_name or line.product_id.display_name)[:200],
                'quantity': qty,
                'price_unit': round(abs(line.price_subtotal) / qty, 6),
                'discount': 0.0,  # ya incluido en price_unit
                'subtotal': abs(line.price_subtotal),
                'taxes': taxes.mapped('fe_tax_id'),
            })
        return lines

    def _fe_payments(self):
        """Pagos agrupados por forma de pago del proveedor, con el signo del documento (vueltas descontadas)."""
        order = self.pos_order_id
        by_method = {}
        for pay in order.payment_ids:
            by_method[pay.payment_method_id] = by_method.get(pay.payment_method_id, 0.0) + pay.amount
        result = []
        for method, amount in by_method.items():
            if order.currency_id.is_zero(amount):
                continue
            if method.fe_payment_id.provider != self.provider:
                raise FeConfigError(_('El método de pago "%s" no está vinculado a una forma de pago del proveedor '
                                      '(Punto de venta > Configuración > Métodos de pago).') % method.name)
            result.append({'method': method, 'catalog': method.fe_payment_id,
                           'amount': order.currency_id.round(abs(amount))})
        if not result:
            raise FeConfigError(_('La orden %s no tiene pagos.') % order.name)
        return result

    def _fe_original(self):
        """Para notas crédito: el documento de la factura original, ya creado en el proveedor."""
        refunded = self.pos_order_id.refunded_order_id
        docs = refunded.fe_document_ids.filtered(lambda d: d.kind == 'invoice')
        if not docs:
            raise FeConfigError(_('La venta original %s no tiene factura electrónica (se hizo antes de activar la '
                                  'facturación o con otro sistema). Emita la nota crédito manualmente.') % refunded.name)
        original = docs.filtered(lambda d: d.provider == self.provider and d.external_id)[:1]
        if not original:
            # La factura original aún no llega (p. ej. estaba sin internet): se espera y se reintenta.
            raise FeError(_('La factura original %s todavía no está en el proveedor; se reintentará.') % refunded.name,
                          retryable=True)
        if original.simulated and not self.company_id.fe_simulation:
            raise FeConfigError(_('La factura original %s se hizo en modo simulación: no existe en el proveedor real. '
                                  'Emita la nota crédito manualmente.') % refunded.name)
        return original

    def _fe_is_full_refund(self):
        order = self.pos_order_id
        return order.currency_id.is_zero(order.refunded_order_id.amount_total + order.amount_total)
