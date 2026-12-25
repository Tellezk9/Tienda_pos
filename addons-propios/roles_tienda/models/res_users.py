from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    es_dueno_tienda = fields.Boolean(
        'Dueño de tienda', compute='_compute_es_dueno_tienda', inverse='_inverse_es_dueno_tienda',
        help='Solo ve el Punto de venta: cajas, cajeros, productos, reportes y tienda online.')

    def _compute_es_dueno_tienda(self):
        group = self.env.ref('roles_tienda.group_dueno_tienda')
        for user in self:
            user.es_dueno_tienda = group in user.group_ids

    def _inverse_es_dueno_tienda(self):
        group = self.env.ref('roles_tienda.group_dueno_tienda')
        for user in self:
            if user.es_dueno_tienda and group not in user.group_ids:
                user.group_ids = [(4, group.id)]
            elif not user.es_dueno_tienda and group in user.group_ids:
                user.group_ids = [(3, group.id)]

    def _roles_tienda_home(self):
        if any(u.has_group('roles_tienda.group_dueno_tienda') for u in self.sudo()):
            self.env['pos.config'].sudo().search([])._agregar_duenos()
        action = self.env.ref('point_of_sale.action_pos_config_kanban', raise_if_not_found=False)
        if not action:
            return
        for user in self.sudo():
            if not user.action_id and user.has_group('roles_tienda.group_dueno_tienda') \
                    and not user.has_group('base.group_system'):
                user.action_id = action.id

    @api.model_create_multi
    def create(self, vals_list):
        # Mientras se crea, el usuario aún no tiene nombre listo: el ajuste de cajas se hace al final.
        users = super(ResUsers, self.with_context(roles_tienda_creando=True)).create(vals_list)
        users.with_context(roles_tienda_creando=False)._roles_tienda_home()
        return users.with_context(roles_tienda_creando=False)

    def write(self, vals):
        res = super().write(vals)
        if 'group_ids' in vals and not self.env.context.get('roles_tienda_creando'):
            self._roles_tienda_home()
        return res
