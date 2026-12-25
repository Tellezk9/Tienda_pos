"""Cliente HTTP mínimo para la API de Siigo Colombia.

Documentación: https://developers.siigo.com
- POST /auth con username y access_key -> access_token (24 h).
- Todas las llamadas llevan Authorization: Bearer <token> y Partner-Id.
- POST /v1/invoices y /v1/credit-notes aceptan Idempotency-Key (alfanumérico, máx. 30).
- Límite de producción reportado: 100 solicitudes por minuto (error too_many_requests).
"""
import json
import logging
import re
import uuid
from datetime import datetime, timedelta

import requests

_logger = logging.getLogger(__name__)

TIMEOUT = 30


class SiigoError(Exception):
    """Error de la API o de red. `retryable` indica si tiene sentido reintentar."""

    def __init__(self, message, status=None, retryable=True, payload=None):
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.payload = payload


def idempotency_key(text):
    """Siigo exige alfanumérico sin espacios ni caracteres especiales, máximo 30."""
    return re.sub(r'[^A-Za-z0-9]', '', text or '')[:30]


class SiigoClient:
    def __init__(self, company):
        self.company = company
        self.base_url = (company.siigo_api_url or 'https://api.siigo.com').rstrip('/')
        self.simulation = company.fe_simulation

    # ------------------------------------------------------------------ auth
    def _token(self, force=False):
        company = self.company.sudo()
        now = datetime.utcnow()
        if (not force and company.siigo_token and company.siigo_token_expiry
                and company.siigo_token_expiry > now + timedelta(minutes=5)):
            return company.siigo_token
        if not (company.siigo_username and company.siigo_access_key and company.siigo_partner_id):
            raise SiigoError('Faltan credenciales de Siigo (usuario, access key o Partner-Id).', retryable=False)
        try:
            resp = requests.post(
                f'{self.base_url}/auth',
                json={'username': company.siigo_username, 'access_key': company.siigo_access_key},
                headers={'Content-Type': 'application/json', 'Partner-Id': company.siigo_partner_id},
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            raise SiigoError(f'Sin conexión con Siigo: {e}', retryable=True)
        if resp.status_code not in (200, 201):
            raise SiigoError(f'Autenticación rechazada por Siigo ({resp.status_code}): {resp.text[:500]}',
                             status=resp.status_code, retryable=resp.status_code >= 500)
        data = resp.json()
        company.write({
            'siigo_token': data['access_token'],
            'siigo_token_expiry': now + timedelta(seconds=int(data.get('expires_in', 86400))),
        })
        return data['access_token']

    # --------------------------------------------------------------- request
    def request(self, method, path, payload=None, params=None, idem_key=None):
        if self.simulation:
            return self._simulate(method, path, payload, params)
        for attempt in (1, 2):
            headers = {
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {self._token(force=attempt == 2)}',
                'Partner-Id': self.company.sudo().siigo_partner_id,
            }
            if idem_key and method == 'POST':
                headers['Idempotency-Key'] = idem_key
            try:
                resp = requests.request(method, f'{self.base_url}{path}', json=payload, params=params,
                                        headers=headers, timeout=TIMEOUT)
            except requests.RequestException as e:
                raise SiigoError(f'Sin conexión con Siigo: {e}', retryable=True)
            if resp.status_code == 401 and attempt == 1:
                continue  # token vencido: se pide uno nuevo y se reintenta una vez
            break
        if resp.status_code in (200, 201):
            return resp.json() if resp.content else {}
        retryable = resp.status_code == 429 or resp.status_code >= 500
        try:
            body = resp.json()
            detail = '; '.join(f"{e.get('Code', '')}: {e.get('Message', '')}" for e in body.get('Errors', [])) or resp.text
        except ValueError:
            body, detail = None, resp.text
        raise SiigoError(f'Siigo respondió {resp.status_code}: {detail[:1000]}',
                         status=resp.status_code, retryable=retryable, payload=body)

    def get_all(self, path, params=None):
        """Recorre la paginación de Siigo (results + pagination)."""
        params = dict(params or {})
        data = self.request('GET', path, params=params)
        if isinstance(data, list):
            return data
        results = list(data.get('results', []))
        pag = data.get('pagination') or {}
        page, total = 1, pag.get('total_results', len(results))
        while len(results) < total and not self.simulation:
            page += 1
            params.update(page=page, page_size=pag.get('page_size', 25))
            more = self.request('GET', path, params=params).get('results', [])
            if not more:
                break
            results += more
        return results

    # ------------------------------------------------------------ simulación
    def _simulate(self, method, path, payload, params):
        """Respuestas falsas con la forma de las reales, para probar sin credenciales."""
        _logger.info('[Siigo SIMULACIÓN] %s %s %s', method, path, json.dumps(payload or params or {})[:500])
        if path.startswith('/v1/document-types'):
            if (params or {}).get('type') == 'NC':
                return [{'id': 9001, 'code': '1', 'name': 'Nota crédito (simulada)', 'type': 'NC', 'active': True}]
            return [{'id': 8001, 'code': '1', 'name': 'Factura electrónica Caja 1 (simulada)', 'type': 'FV', 'active': True},
                    {'id': 8002, 'code': '2', 'name': 'Factura electrónica Caja 2 (simulada)', 'type': 'FV', 'active': True}]
        if path.startswith('/v1/taxes'):
            return [{'id': 7001, 'name': 'IVA 19%', 'type': 'IVA', 'percentage': 19, 'active': True},
                    {'id': 7002, 'name': 'IVA 5%', 'type': 'IVA', 'percentage': 5, 'active': True},
                    {'id': 7003, 'name': 'INC 8%', 'type': 'Impoconsumo', 'percentage': 8, 'active': True}]
        if path.startswith('/v1/payment-types'):
            return [{'id': 6001, 'name': 'Efectivo', 'type': 'FV', 'active': True},
                    {'id': 6002, 'name': 'Tarjeta débito/crédito', 'type': 'FV', 'active': True},
                    {'id': 6003, 'name': 'Transferencia / Nequi', 'type': 'FV', 'active': True}]
        if path.startswith('/v1/users'):
            return {'results': [{'id': 5001, 'username': 'vendedor', 'first_name': 'Vendedor', 'last_name': 'Simulado'}],
                    'pagination': {'total_results': 1}}
        if path.startswith('/v1/cost-centers'):
            return [{'id': 4001, 'code': '1', 'name': 'Tienda principal', 'active': True}]
        if path.startswith('/v1/account-groups'):
            return [{'id': 3001, 'name': 'Productos (simulado)', 'active': True}]
        if path.startswith('/v1/customers') or path.startswith('/v1/products'):
            if method == 'GET':
                return {'results': [], 'pagination': {'total_results': 0}}
            return {'id': str(uuid.uuid4()), **(payload or {})}
        if path in ('/v1/invoices', '/v1/credit-notes') and method == 'POST':
            prefix = 'FV' if path == '/v1/invoices' else 'NC'
            number = int(datetime.utcnow().timestamp()) % 100000
            return {
                'id': str(uuid.uuid4()),
                'name': f'{prefix}-1-{number}',
                'number': number,
                'total': sum(p.get('value', 0) for p in (payload or {}).get('payments', [])),
                'stamp': {'status': 'Accepted', 'cufe': uuid.uuid4().hex + uuid.uuid4().hex},
            }
        if re.match(r'^/v1/(invoices|credit-notes)/[\w-]+$', path):
            return {'id': path.rsplit('/', 1)[1], 'stamp': {'status': 'Accepted', 'cufe': 'SIMULADO'}}
        return {}
