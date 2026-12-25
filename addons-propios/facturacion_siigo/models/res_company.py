from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    fe_provider = fields.Selection(selection_add=[('siigo', 'Siigo')], ondelete={'siigo': 'set default'})
    siigo_api_url = fields.Char('URL de la API de Siigo', default='https://api.siigo.com')
    siigo_username = fields.Char('Usuario API', groups='base.group_system')
    siigo_access_key = fields.Char('Access key', groups='base.group_system')
    siigo_partner_id = fields.Char('Partner-Id', groups='base.group_system',
                                   help='Identificador de la aplicación registrada en Siigo. Va en el encabezado Partner-Id.')
    siigo_token = fields.Char(groups='base.group_system', copy=False)
    siigo_token_expiry = fields.Datetime(groups='base.group_system', copy=False)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    siigo_api_url = fields.Char(related='company_id.siigo_api_url', readonly=False)
    siigo_username = fields.Char(related='company_id.siigo_username', readonly=False)
    siigo_access_key = fields.Char(related='company_id.siigo_access_key', readonly=False)
    siigo_partner_id = fields.Char(related='company_id.siigo_partner_id', readonly=False)
