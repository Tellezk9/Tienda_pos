from odoo import _, api, models
from odoo.exceptions import UserError


class PosConfig(models.Model):
    _inherit = 'pos.config'

    def _agregar_duenos(self):
        """Los dueños de tienda entran a todas las cajas de su empresa como supervisores."""
        group = self.env.ref('roles_tienda.group_dueno_tienda', raise_if_not_found=False)
        if not group:
            return
        users = group.sudo().all_user_ids.filtered('active')
        for config in self.sudo():
            employees = self.env['hr.employee'].sudo()
            for user in users.filtered(lambda u: config.company_id in u.company_ids):
                emp = user.with_company(config.company_id).employee_id
                if not emp:
                    emp = self.env['hr.employee'].sudo().create({
                        'name': user.name, 'user_id': user.id, 'company_id': config.company_id.id})
                employees |= emp
            missing = employees - config.advanced_employee_ids
            if missing:
                super(PosConfig, config).write({
                    'advanced_employee_ids': [(4, e.id) for e in missing],
                    'minimal_employee_ids': [(3, e.id) for e in missing],
                    'basic_employee_ids': [(3, e.id) for e in missing],
                })

    @api.model_create_multi
    def create(self, vals_list):
        configs = super().create(vals_list)
        configs._agregar_duenos()
        return configs

    def write(self, vals):
        res = super().write(vals)
        if any(f in vals for f in ('advanced_employee_ids', 'minimal_employee_ids', 'basic_employee_ids', 'module_pos_hr')):
            self._agregar_duenos()
        return res


class PosOrderSinFactura(models.Model):
    _inherit = 'pos.order'

    def action_pos_order_invoice(self):
        # Por si alguien llega a este botón por otro lado: mensaje claro en vez del error del PDF.
        raise UserError(_('Tienda Pos no usa la factura interna. La facturación electrónica se activa en '
                          'Configuración → Facturación electrónica y sale sola con cada venta.'))
