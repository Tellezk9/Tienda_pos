import base64
import io
import socket

from odoo import _, api, fields, models
from odoo.tools import config


def ips_del_equipo():
    """Direcciones de este computador en la red del local (sin la interna 127.0.0.1)."""
    ips = []
    # La interfaz que se usaría para salir: no envía nada, solo pregunta la ruta.
    for destino in ('10.255.255.255', '192.168.255.255', '8.8.8.8'):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((destino, 1))
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith('127.') and ip not in ips:
                ips.append(ip)
                break
        except OSError:
            continue
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith('127.') and not ip.startswith('169.254.') and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


class TiendaConectarCaja(models.TransientModel):
    _name = 'tienda.conectar.caja'
    _description = 'Conectar otra caja del local'

    equipo = fields.Char('Nombre de este computador', readonly=True)
    direccion = fields.Char('Dirección para las cajas', readonly=True)
    direccion_ip = fields.Char('Dirección con número', readonly=True)
    otras = fields.Text('Otras direcciones', readonly=True)
    qr = fields.Binary('Código QR', readonly=True)
    sin_red = fields.Boolean(readonly=True)

    @api.model
    def default_get(self, campos):
        res = super().default_get(campos)
        puerto = int(config.get('http_port') or 8069)
        equipo = socket.gethostname()
        ips = ips_del_equipo()
        principal_ip = 'http://%s:%s' % (ips[0], puerto) if ips else ''
        res.update({
            'equipo': equipo,
            'direccion': 'http://%s:%s' % (equipo.lower(), puerto),
            'direccion_ip': principal_ip,
            'otras': '\n'.join('http://%s:%s' % (ip, puerto) for ip in ips[1:]),
            'sin_red': not ips,
            # El QR lleva el número: las tabletas y celulares no siempre encuentran el nombre del equipo.
            'qr': self._qr(principal_ip) if principal_ip else False,
        })
        return res

    @api.model
    def _qr(self, texto):
        try:
            import qrcode
        except ImportError:
            return False
        img = qrcode.make(texto, box_size=8, border=2)
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return base64.b64encode(buf.getvalue())

    def action_cerrar(self):
        return {'type': 'ir.actions.act_window_close'}
