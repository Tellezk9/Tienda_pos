"""Siigo Nube: traduce los datos neutros de fe.document al formato de la API de Siigo."""
from odoo import _, models

from odoo.addons.facturacion_electronica.models.fe_adapter import FeConfigError, FeError

from .siigo_client import SiigoClient, SiigoError

CATALOGS = {
    'document_fv': ('/v1/document-types', {'type': 'FV'}),
    'document_nc': ('/v1/document-types', {'type': 'NC'}),
    'tax': ('/v1/taxes', None),
    'payment': ('/v1/payment-types', {'document_type': 'FV'}),
    'seller': ('/v1/users', None),
    'cost_center': ('/v1/cost-centers', None),
    'product_group': ('/v1/account-groups', None),
}


def _as_fe_error(e):
    return FeError(str(e), retryable=e.retryable, payload=e.payload)


class FeAdapterSiigo(models.AbstractModel):
    _name = 'fe.adapter.siigo'
    _inherit = 'fe.adapter'
    _description = 'Proveedor de facturación electrónica: Siigo'

    # ------------------------------------------------------------ conexión
    def _fe_test(self, company):
        try:
            SiigoClient(company)._token(force=True)
        except SiigoError as e:
            raise _as_fe_error(e)
        return _('Conexión correcta: Siigo entregó un token de acceso.')

    def _fe_sync_catalogs(self, company):
        client = SiigoClient(company)
        data = {}
        for kind, (path, params) in CATALOGS.items():
            try:
                rows = client.get_all(path, params)
            except SiigoError as e:
                raise FeError(f'{path}: {e}', retryable=e.retryable)
            out = []
            for row in rows:
                if kind == 'seller':
                    name = ' '.join(filter(None, [row.get('first_name'), row.get('last_name')])) or row.get('username')
                else:
                    name = row.get('name')
                out.append({'external_id': row['id'], 'name': name, 'code': row.get('code'),
                            'percentage': row.get('percentage'), 'active': row.get('active', True)})
            data[kind] = out
        return data

    # --------------------------------------------------------------- envío
    def _fe_send(self, doc):
        client = SiigoClient(doc.company_id)
        payload = self._payload(client, doc)
        path = '/v1/invoices' if doc.kind == 'invoice' else '/v1/credit-notes'
        try:
            data = client.request('POST', path, payload, idem_key=doc.idempotency_key)
        except SiigoError as e:
            err = _as_fe_error(e)
            err.payload = {'request': payload, 'response': e.payload}
            raise err
        return self._result(data, payload)

    def _fe_refresh(self, doc):
        path = '/v1/invoices/' if doc.kind == 'invoice' else '/v1/credit-notes/'
        try:
            data = SiigoClient(doc.company_id).request('GET', path + doc.external_id)
        except SiigoError as e:
            raise _as_fe_error(e)
        return self._result(data, None)

    def _result(self, data, payload):
        stamp = data.get('stamp') or {}
        status = stamp.get('status') or ''
        return {
            'state': {'Accepted': 'accepted', 'Rejected': 'rejected'}.get(status, 'sent'),
            'external_id': data.get('id'),
            'number': data.get('name'),
            'dian_status': status,
            'cufe': stamp.get('cufe') or stamp.get('cude'),
            'errors': stamp.get('errors'),
            'request': payload,
            'response': data,
        }

    # ------------------------------------------------------------- formato
    def _payload(self, client, doc):
        company = doc.company_id
        date = doc._fe_date()
        doc_type = doc._fe_document_type()
        seller = doc._fe_default('fe_seller_id', _('el vendedor'))
        cost_center = doc._fe_default('fe_cost_center_id', _('el centro de costo'), required=False)
        customer = self._ensure_customer(client, doc, doc._fe_customer())
        items = []
        for line in doc._fe_lines():
            item = {
                'code': self._ensure_product(client, doc, line),
                'description': line['description'],
                'quantity': line['quantity'],
                'price': line['price_unit'],
                'taxes': [{'id': int(t.external_id)} for t in line['taxes']],
            }
            items.append(item)
        payload = {
            'document': {'id': int(doc_type.external_id)},
            'date': date,
            'customer': {'identification': customer, 'branch_office': 0},
            'seller': int(seller.external_id),
            'observations': f'POS {doc.pos_order_id.name} - {doc.config_id.name}',
            'items': items,
            'payments': [{'id': int(p['catalog'].external_id), 'value': p['amount'], 'due_date': date}
                         for p in doc._fe_payments()],
        }
        if cost_center:
            payload['cost_center'] = int(cost_center.external_id)
        if doc.kind == 'invoice':
            payload['stamp'] = {'send': company.fe_send_to_dian}
            payload['mail'] = {'send': company.fe_send_mail and bool(doc.pos_order_id.partner_id.email)}
        else:
            payload['invoice'] = doc._fe_original().external_id
            payload['reason'] = '2' if doc._fe_is_full_refund() else '1'  # DIAN: 1 devolución parcial, 2 anulación
        return payload

    def _ensure_customer(self, client, doc, c):
        partner = c['partner']
        if partner and partner._fe_is_synced('siigo', doc.company_id) and not doc.company_id.fe_simulation:
            return c['identification']
        try:
            found = client.request('GET', '/v1/customers', params={'identification': c['identification']})
            if not (found.get('results') if isinstance(found, dict) else found):
                client.request('POST', '/v1/customers', self._customer_vals(doc.company_id, c))
        except SiigoError as e:
            raise _as_fe_error(e)
        if partner and not doc.company_id.fe_simulation:  # en simulación no existe de verdad en Siigo
            partner._fe_mark_synced('siigo', doc.company_id)
        return c['identification']

    def _customer_vals(self, company, c):
        names = c['names']
        vals = {
            'type': 'Customer',
            'person_type': c['person_type'],
            'id_type': c['id_type'],
            'identification': c['identification'],
            'name': names,
            'fiscal_responsibilities': [{'code': 'R-99-PN'}],
            'address': {
                'address': c['street'] or 'Sin dirección',
                'city': {'country_code': 'Co', 'state_code': company.fe_state_code or '11',
                         'city_code': company.fe_city_code or '11001'},
            },
        }
        if c.get('check_digit'):
            vals['check_digit'] = c['check_digit']
        if c['email']:
            vals['contacts'] = [{'first_name': names[0][:50], 'last_name': (names[1] if len(names) > 1 else '.')[:50],
                                 'email': c['email']}]
        if c['phone']:
            vals['phones'] = [{'number': c['phone']}]
        return vals

    def _ensure_product(self, client, doc, line):
        product, code = line['product'], line['code']
        if product._fe_is_synced('siigo', doc.company_id):
            return code
        company = doc.company_id
        try:
            found = client.request('GET', '/v1/products', params={'code': code})
            if not (found.get('results') if isinstance(found, dict) else found):
                if not company.fe_create_products:
                    raise FeConfigError(_('El producto "%(p)s" (código %(c)s) no existe en Siigo.',
                                          p=product.display_name, c=code))
                group = doc._fe_default('fe_product_group_id', _('el grupo de productos para crear productos nuevos'))
                taxes = product.taxes_id.filtered(lambda t: t.company_id == company and t.fe_tax_id.provider == 'siigo')
                client.request('POST', '/v1/products', {
                    'code': code,
                    'name': product.display_name[:100],
                    'account_group': int(group.external_id),
                    'type': 'Product' if product.type == 'consu' else 'Service',
                    'stock_control': False,
                    'tax_classification': 'Taxed' if taxes else 'Excluded',
                    'taxes': [{'id': int(t.fe_tax_id.external_id)} for t in taxes],
                    'prices': [{'currency_code': 'COP', 'price_list': [{'position': 1, 'value': product.lst_price}]}],
                })
        except SiigoError as e:
            raise _as_fe_error(e)
        if not company.fe_simulation:  # en simulación no existe de verdad en Siigo
            product._fe_mark_synced('siigo', company)
        return code
