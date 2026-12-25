from odoo import api, models

ALLOWED_ROOTS = ('point_of_sale.menu_point_root',)


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def _solo_pos(self):
        """El usuario es dueño de tienda y no administrador del sistema."""
        user = self.env.user
        return user.has_group('roles_tienda.group_dueno_tienda') and not user.has_group('base.group_system')

    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug)
        if not self._solo_pos():
            return visible
        roots = [self.env.ref(x, raise_if_not_found=False) for x in ALLOWED_ROOTS]
        prefixes = tuple(f'{r.id}/' for r in roots if r)
        if not prefixes:
            return visible
        menus = self.sudo().with_context(active_test=False).browse(visible)
        menus.fetch(['parent_path'])
        return frozenset(m.id for m in menus if (m.parent_path or '').startswith(prefixes))
