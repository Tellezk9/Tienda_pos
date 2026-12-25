from odoo import _, fields, models


class TiendaNuevaCaja(models.TransientModel):
    _name = 'tienda.nueva.caja'
    _description = 'Crear una caja nueva'

    name = fields.Char('Nombre de la caja', required=True, default=lambda self: self._default_name())
    empleado_ids = fields.Many2many('hr.employee', string='Quién puede usarla',
                                    help='Cajeros y supervisores que podrán entrar a esta caja con su PIN. '
                                         'El dueño siempre puede entrar.')

    def _default_name(self):
        n = self.env['pos.config'].search_count([('company_id', '=', self.env.company.id)]) + 1
        return _('Caja %s', n)

    def action_crear(self):
        self.ensure_one()
        cajeros = self.empleado_ids.filtered(lambda e: e.rol_caja != 'supervisor')
        supervisores = self.empleado_ids - cajeros
        config = self.env['pos.config'].create({
            'name': self.name,
            'module_pos_hr': True,
            'minimal_employee_ids': [(6, 0, cajeros.ids)],
            'advanced_employee_ids': [(6, 0, supervisores.ids)],
        })
        if not config.payment_method_ids.filtered('is_cash_count'):
            # Cada caja necesita su propio efectivo (su propio cajón).
            cash = config.sudo().with_company(config.company_id)._create_cash_payment_method(
                {'name': _('Efectivo %s', config.name)})
            cash.name = _('Efectivo')
            config.sudo().payment_method_ids = [(4, cash.id)]
        action = self.env['ir.actions.act_window']._for_xml_id('point_of_sale.action_pos_config_kanban')
        action['target'] = 'main'
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'title': _('Caja creada'), 'sticky': False,
                       'message': _('"%(name)s" está lista. Dale "Abrir caja" para empezar a vender.', name=config.name),
                       'next': action},
        }
