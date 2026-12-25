from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class FeAjustes(models.TransientModel):
    """Pantalla sencilla para que el dueño prenda o apague la facturación electrónica."""
    _name = 'fe.ajustes'
    _description = 'Facturación electrónica: encender y apagar'

    activa = fields.Boolean('Facturación electrónica activa',
                            help='Apagada: el POS solo imprime el tiquete, como siempre. Prendida: cada venta se envía al proveedor.')
    proveedor = fields.Selection(selection='_proveedores', string='Proveedor')
    simulacion = fields.Boolean('Modo de prueba',
                                help='Arma los documentos pero no los envía a la DIAN. Úsalo para probar antes de facturar de verdad.')
    enviar_correo = fields.Boolean('Enviar la factura por correo al cliente')

    @api.model
    def _proveedores(self):
        return [p for p in self.env['res.company']._fields['fe_provider'].selection if p[0] != 'none']

    def _verificar(self):
        if not self.env.user.has_group('point_of_sale.group_pos_manager'):
            raise AccessError(_('Solo el dueño puede cambiar la facturación electrónica.'))

    @api.model
    def _leer(self, company):
        return {'activa': company.fe_provider != 'none', 'simulacion': company.fe_simulation,
                'enviar_correo': company.fe_send_mail,
                'proveedor': company.fe_provider if company.fe_provider != 'none' else (self._proveedores() or [[False]])[0][0]}

    @api.model
    def default_get(self, campos):
        self._verificar()
        res = super().default_get(campos)
        res.update(self._leer(self.env.company.sudo()))
        return res

    def _valores(self):
        return {'fe_provider': self.proveedor if self.activa else 'none',
                'fe_simulation': self.simulacion, 'fe_send_mail': self.enviar_correo}

    def _revisar(self):
        if self.activa and not self.proveedor:
            raise UserError(_('Elige el proveedor de facturación electrónica.'))

    def action_guardar(self):
        self.ensure_one()
        self._verificar()
        self._revisar()
        self.env.company.sudo().write(self._valores())
        estado = _('prendida (modo de prueba)') if self.activa and self.simulacion else (
            _('prendida') if self.activa else _('apagada: el POS solo imprime el tiquete'))
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'type': 'success', 'title': _('Facturación electrónica'),
                           'message': _('Quedó %s.', estado), 'next': {'type': 'ir.actions.act_window_close'}}}
