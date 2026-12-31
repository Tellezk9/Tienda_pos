from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ProductProduct(models.Model):
    _inherit = 'product.product'

    shop_store_id = fields.Many2one('shop.store', 'Tienda online', copy=False, index=True)
    shop_product_id = fields.Char('ID del producto en la tienda', copy=False)
    shop_variant_id = fields.Char('ID de la variante en la tienda', copy=False)
    shop_synced_qty = fields.Integer('Stock publicado', default=-1, copy=False, readonly=True)
    shop_synced_price = fields.Float('Precio en la tienda', default=-1, copy=False, readonly=True)
    shop_web_qty = fields.Integer('Stock distinto visto en la tienda', default=-1, copy=False, readonly=True)

    def action_publicar_ahora(self):
        # La ficha de variantes hereda el botón de la plantilla: se publica la plantilla.
        return self.product_tmpl_id.action_publicar_ahora()


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        # Si se movió un producto publicado en una tienda, adelantar la sincronización.
        if moves.product_id.filtered('shop_store_id'):
            cron = self.env.ref('tienda_online.ir_cron_shop_sync', raise_if_not_found=False)
            if cron:
                cron.sudo()._trigger()
        return moves


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    shop_publicar = fields.Boolean(
        'Publicar en la tienda online', default=lambda self: self._default_shop_publicar(),
        help='Si está marcado, el producto se crea en la tienda online en la próxima sincronización '
             '(cada 5 minutos) o al darle "Publicar ahora".')
    shop_publicado = fields.Boolean('Está en la tienda online', compute='_compute_shop_publicado')
    shop_hay_tienda = fields.Boolean(compute='_compute_shop_publicado')

    @api.model
    def default_get(self, fields_list):
        # Un producto creado desde el menú de la caja lleva inventario de entrada: sin eso no baja al venderlo
        # ni se puede subir a la tienda online. Se puede quitar en la ficha.
        res = super().default_get(fields_list)
        if ('is_storable' in fields_list and self.env.context.get('default_available_in_pos')
                and 'default_is_storable' not in self.env.context and res.get('type', 'consu') == 'consu'):
            res['is_storable'] = True
        return res

    @api.model
    def _default_shop_publicar(self):
        return bool(self.env['shop.store'].sudo().search_count([('company_id', '=', self.env.company.id),
                                                                 ('publicar_nuevos', '=', True)]))

    @api.depends('product_variant_ids.shop_store_id')
    def _compute_shop_publicado(self):
        hay = bool(self.env['shop.store'].sudo().search_count([('company_id', 'in', self.env.companies.ids)]))
        for t in self:
            t.shop_publicado = bool(t.product_variant_ids.filtered('shop_store_id'))
            t.shop_hay_tienda = hay

    def action_publicar_ahora(self):
        self.ensure_one()
        store = self.env['shop.store'].search([('company_id', '=', (self.company_id or self.env.company).id)], limit=1)
        if not store:
            raise UserError(_('No hay ninguna tienda online configurada.'))
        if not self.id:
            raise UserError(_('Guarda el producto primero.'))
        self.shop_publicar = True
        candidates = self.product_variant_ids.filtered(lambda p: not p.shop_store_id)
        if not candidates:
            return store._notify(_('"%s" ya está en la tienda online.') % self.name)
        if not (self.available_in_pos and self.is_storable):
            raise UserError(_('Solo se publican productos del POS que manejan inventario '
                              '(marca "Punto de venta" y "Rastrear inventario").'))
        created, linked, problems = store._export_products(candidates)
        if problems:
            return store._notify('\n'.join(problems), 'warning')
        msg = _('"%s" se creó en la tienda online.') % self.name if created else \
            _('"%s" ya existía en la tienda (mismo SKU) y quedó vinculado.') % self.name
        if created and store.export_status == 'draft':
            msg += ' ' + _('Quedó en borrador: revísalo y publícalo en la tienda.')
        return store._notify(msg)
