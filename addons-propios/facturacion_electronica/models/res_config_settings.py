from odoo import _, fields, models
from odoo.exceptions import UserError

from .fe_adapter import FeConfigError, FeError


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    fe_provider = fields.Selection(related='company_id.fe_provider', readonly=False)
    fe_simulation = fields.Boolean(related='company_id.fe_simulation', readonly=False)
    fe_send_to_dian = fields.Boolean(related='company_id.fe_send_to_dian', readonly=False)
    fe_send_mail = fields.Boolean(related='company_id.fe_send_mail', readonly=False)
    fe_create_products = fields.Boolean(related='company_id.fe_create_products', readonly=False)
    fe_consumer_identification = fields.Char(related='company_id.fe_consumer_identification', readonly=False)
    fe_seller_id = fields.Many2one(related='company_id.fe_seller_id', readonly=False)
    fe_cost_center_id = fields.Many2one(related='company_id.fe_cost_center_id', readonly=False)
    fe_product_group_id = fields.Many2one(related='company_id.fe_product_group_id', readonly=False)
    fe_state_code = fields.Char(related='company_id.fe_state_code', readonly=False)
    fe_city_code = fields.Char(related='company_id.fe_city_code', readonly=False)

    def _fe_adapter(self):
        provider = self.company_id.fe_provider
        if provider == 'none' or f'fe.adapter.{provider}' not in self.env:
            raise UserError(_('Primero elija un proveedor de facturación electrónica y guarde.'))
        return self.env[f'fe.adapter.{provider}']

    def action_fe_test(self):
        self.ensure_one()
        self.execute()
        try:
            if self.company_id.fe_simulation:
                msg = _('Modo simulación activo: no se contactó al proveedor.')
            else:
                msg = self._fe_adapter()._fe_test(self.company_id)
        except (FeError, FeConfigError) as e:
            raise UserError(str(e))
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Facturación electrónica'), 'message': msg, 'type': 'success', 'sticky': False}}

    def action_fe_sync_catalogs(self):
        self.ensure_one()
        self.execute()
        company = self.company_id
        try:
            data = self._fe_adapter()._fe_sync_catalogs(company)
        except (FeError, FeConfigError) as e:
            raise UserError(_('No se pudieron traer los catálogos: %s') % e)
        counts = self.env['fe.catalog']._fe_store(company, company.fe_provider, data)
        msg = ', '.join(f'{k}: {v}' for k, v in counts.items())
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Catálogos actualizados'), 'message': msg, 'type': 'success', 'sticky': False,
                           'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}}}
