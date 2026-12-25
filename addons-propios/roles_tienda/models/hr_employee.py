from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

LISTAS = ('minimal_employee_ids', 'basic_employee_ids', 'advanced_employee_ids')


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    caja_ids = fields.Many2many(
        'pos.config', string='Cajas donde trabaja', compute='_compute_caja_ids', inverse='_inverse_caja_ids',
        help='Cajas en las que esta persona puede entrar con su PIN.')
    rol_caja = fields.Selection(
        [('cajero', 'Cajero'), ('supervisor', 'Supervisor')], string='Rol en la caja',
        compute='_compute_rol_caja', inverse='_inverse_rol_caja',
        help='Cajero: solo vende. Supervisor: además hace descuentos, cambia precios, saca o mete efectivo y cierra la caja.')

    @api.model
    def _cajas_empresa(self):
        return self.env['pos.config'].sudo().search([('company_id', 'in', self.env.companies.ids)])

    def _cajas_actuales(self, configs):
        """Cajas donde está hoy, leídas directo de las cajas (no del campo calculado)."""
        self.ensure_one()
        origin = self._origin
        if not origin:
            return configs.browse()
        return configs.filtered(lambda c: origin in (c.minimal_employee_ids | c.basic_employee_ids | c.advanced_employee_ids))

    def _rol_actual(self, configs):
        self.ensure_one()
        return 'supervisor' if any(self._origin in c.advanced_employee_ids for c in self._cajas_actuales(configs)) else 'cajero'

    def _compute_caja_ids(self):
        configs = self._cajas_empresa()
        for emp in self:
            emp.caja_ids = emp._cajas_actuales(configs)

    def _compute_rol_caja(self):
        configs = self._cajas_empresa()
        for emp in self:
            emp.rol_caja = emp._rol_actual(configs)

    def _aplicar_cajas(self, configs, cajas, rol):
        """Deja a la persona exactamente en `cajas`, con el rol `rol`."""
        self.ensure_one()
        target = 'advanced_employee_ids' if rol == 'supervisor' else 'minimal_employee_ids'
        for config in configs:
            vals = {f: [(3, self.id)] for f in LISTAS if self in config[f]}
            if config in cajas:
                vals[target] = vals.get(target, []) + [(4, self.id)]
                if not config.module_pos_hr:
                    vals['module_pos_hr'] = True
            if vals:
                config.write(vals)
                config.invalidate_recordset(list(LISTAS))

    def _inverse_caja_ids(self):
        configs = self._cajas_empresa()
        for emp in self:
            cajas = configs.browse(emp.caja_ids.ids)
            emp._aplicar_cajas(configs, cajas, emp._rol_actual(configs) if emp._cajas_actuales(configs) else (emp.rol_caja or 'cajero'))

    def _inverse_rol_caja(self):
        configs = self._cajas_empresa()
        for emp in self:
            emp._aplicar_cajas(configs, emp._cajas_actuales(configs), emp.rol_caja or 'cajero')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get('tienda_nuevo_cajero'):
            if 'caja_ids' in fields_list and not res.get('caja_ids'):
                res['caja_ids'] = [(6, 0, self._cajas_empresa().ids)]
            if 'rol_caja' in fields_list and not res.get('rol_caja'):
                res['rol_caja'] = 'cajero'
        return res

    @api.constrains('pin', 'company_id')
    def _check_pin_tienda(self):
        for emp in self:
            if not emp.pin:
                continue
            if not emp.pin.isdigit() or not 4 <= len(emp.pin) <= 6:
                raise ValidationError(_('El PIN debe tener entre 4 y 6 números.'))
            other = self.sudo().search([('id', '!=', emp.id), ('pin', '=', emp.pin),
                                        ('company_id', '=', emp.company_id.id)], limit=1)
            if other:
                raise ValidationError(_('Ese PIN ya lo usa %(name)s. Elige otro.', name=other.name))
