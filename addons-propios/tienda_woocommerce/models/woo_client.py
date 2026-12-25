import base64
import hashlib
import hmac
import logging
import secrets
import time
from urllib.parse import quote, unquote

import requests

_logger = logging.getLogger(__name__)


from odoo.addons.tienda_online.models.shop_adapter import ShopError


class WooError(ShopError):
    def __init__(self, message, status=None, retryable=False):
        super().__init__(message, retryable=retryable)
        self.status = status


class WooClient:
    """Cliente mínimo de la API REST de WooCommerce (wc/v3).

    Autenticación: clave y secreto de consumidor por HTTP Basic (requiere HTTPS).
    Para pruebas locales con http:// se envían como parámetros de consulta.
    """

    TIMEOUT = 30

    def __init__(self, store):
        self.store = store
        url = (store.url or '').strip()
        # Si pegan un link de adentro de WordPress (wp-admin, wp-json...), se usa solo el inicio.
        for corte in ('/wp-admin', '/wp-json', '/wp-login', '/?', '/index.php'):
            if corte in url:
                url = url[:url.index(corte)]
        self.base = url.rstrip('/') + '/wp-json/wc/v3'
        self.key = store.sudo().woo_consumer_key or ''
        self.secret = store.sudo().woo_consumer_secret or ''
        self.session = requests.Session()

    def request(self, method, path, params=None, json=None):
        params = dict(params or {})
        kwargs = {'timeout': self.TIMEOUT, 'params': params, 'json': json,
                  'headers': {'Accept': 'application/json', 'User-Agent': 'POS-Woo/1.0'}}
        url = self.base + path
        for attempt in range(3):
            if self.base.startswith('https://'):
                kwargs['auth'] = (self.key, self.secret)
            else:
                # Sin HTTPS WooCommerce exige OAuth 1.0a (firma por petición, nonce nuevo en cada intento).
                kwargs['params'] = self._oauth_params(method, url, params)
            try:
                resp = self.session.request(method, url, **kwargs)
            except requests.RequestException as e:
                if attempt == 2:
                    text = str(e)
                    if 'NameResolution' in text or 'getaddrinfo' in text or 'Name or service not known' in text:
                        msg = 'No se encontró ninguna tienda en esa dirección. Revise la URL (ej: https://mitienda.com).'
                    elif 'SSL' in text or 'certificate' in text:
                        msg = 'La tienda tiene un problema con su certificado HTTPS.'
                    elif 'timed out' in text or 'Timeout' in text:
                        msg = 'La tienda no respondió a tiempo. Intente de nuevo en unos minutos.'
                    else:
                        msg = 'No se pudo conectar con la tienda. Revise la URL y que la página esté en línea.'
                    raise WooError(msg, retryable=True)
                time.sleep(1 + attempt)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == 2:
                    raise WooError(f'La tienda respondió {resp.status_code}', resp.status_code, retryable=True)
                time.sleep(2 + attempt * 2)
                continue
            if resp.status_code in (401, 403):
                raise WooError('WooCommerce rechazó las claves de la API (revise la clave, el secreto y que tengan permiso de lectura/escritura).', resp.status_code)
            if resp.status_code >= 400:
                try:
                    detail = resp.json().get('message') or resp.text
                except ValueError:
                    detail = resp.text
                raise WooError(f'WooCommerce respondió {resp.status_code}: {detail[:300]}', resp.status_code)
            try:
                return resp.json(), resp.headers
            except ValueError:
                raise WooError('La respuesta de la tienda no es JSON. ¿La URL es la de WordPress y los enlaces permanentes están activos?')
        raise WooError('Sin respuesta de la tienda', retryable=True)

    # ------------------------------------------------------------ OAuth 1.0a
    @staticmethod
    def _php_value(val):
        if isinstance(val, bool):
            return '1' if val else ''
        if isinstance(val, float) and val % 1 == 0:
            return str(int(val))
        return str(val)

    def _oauth_params(self, method, url, params):
        """Firma HMAC-SHA256 igual que la hace WooCommerce (misma lógica que su cliente oficial)."""
        signed = {k: self._php_value(v) for k, v in params.items()}
        signed.update(oauth_consumer_key=self.key, oauth_timestamp=str(int(time.time())),
                      oauth_nonce=secrets.token_hex(16), oauth_signature_method='HMAC-SHA256')
        norm = lambda x: quote(unquote(str(x))).replace('%', '%25')  # noqa: E731
        pairs = sorted((norm(k), norm(v)) for k, v in signed.items())
        query = '%26'.join(f'{k}%3D{v}' for k, v in pairs)
        to_sign = f"{method.upper()}&{quote(url, '')}&{query}"
        digest = hmac.new(f'{self.secret}&'.encode(), to_sign.encode(), hashlib.sha256).digest()
        signed['oauth_signature'] = base64.b64encode(digest).decode()
        return signed

    def get(self, path, params=None):
        return self.request('GET', path, params=params)[0]

    def post(self, path, json):
        return self.request('POST', path, json=json)[0]

    def get_all(self, path, params=None, per_page=100):
        params = dict(params or {}, per_page=per_page, page=1)
        out = []
        while True:
            data, headers = self.request('GET', path, params=params)
            out.extend(data)
            pages = int(headers.get('X-WP-TotalPages') or 1)
            if params['page'] >= pages or not data:
                return out
            params['page'] += 1
