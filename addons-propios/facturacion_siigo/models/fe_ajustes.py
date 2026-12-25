from odoo import _, api, fields, models
from odoo.exceptions import UserError


class FeAjustesSiigo(models.TransientModel):
    _inherit = 'fe.ajustes'

    siigo_username = fields.Char('Usuario de la API de Siigo', help='El correo con el que entras a Siigo Nube.')
    siigo_access_key = fields.Char('Access key de Siigo', help='Siigo Nube → Alianzas → Mi credencial API.')
    siigo_partner_id = fields.Char('Partner-Id', help='Nombre de la aplicación que conecta (puede quedar como está).')

    @api.model
    def _leer(self, company):
        res = super()._leer(company)
        res.update({'siigo_username': company.siigo_username, 'siigo_access_key': company.siigo_access_key,
                    'siigo_partner_id': company.siigo_partner_id})
        return res

    def _valores(self):
        res = super()._valores()
        if self.proveedor == 'siigo':
            res.update({'siigo_username': self.siigo_username, 'siigo_access_key': self.siigo_access_key,
                        'siigo_partner_id': self.siigo_partner_id})
        return res

    def _revisar(self):
        super()._revisar()
        if self.activa and self.proveedor == 'siigo' and not self.simulacion \
                and not (self.siigo_username and self.siigo_access_key):
            raise UserError(_('Para facturar de verdad con Siigo pon el usuario y el access key '
                              '(o deja prendido el modo de prueba).'))
