from odoo import api, fields, models

KINDS = [
    ('document_fv', 'Tipo de documento: factura'),
    ('document_nc', 'Tipo de documento: nota crédito'),
    ('tax', 'Impuesto'),
    ('payment', 'Forma de pago'),
    ('seller', 'Vendedor'),
    ('cost_center', 'Centro de costo'),
    ('product_group', 'Grupo de productos'),
]


class FeCatalog(models.Model):
    """Copia local de los catálogos del proveedor (ids que su API exige en cada documento)."""
    _name = 'fe.catalog'
    _description = 'Catálogo del proveedor de facturación'
    _order = 'provider, kind, name'

    provider = fields.Char('Proveedor', required=True, index=True)
    name = fields.Char(required=True)
    kind = fields.Selection(KINDS, required=True)
    external_id = fields.Char('Id en el proveedor', required=True)
    code = fields.Char()
    percentage = fields.Float('Porcentaje')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)

    _unique_item = models.Constraint('unique (company_id, provider, kind, external_id)',
                                     'Ese registro del proveedor ya existe.')

    @api.depends('name', 'external_id', 'percentage')
    def _compute_display_name(self):
        for rec in self:
            pct = f' ({rec.percentage:g}%)' if rec.kind == 'tax' else ''
            rec.display_name = f'{rec.name}{pct} [{rec.external_id}]'

    @api.model
    def _fe_store(self, company, provider, data):
        """Guarda lo que devolvió ``adapter._fe_sync_catalogs``. Desactiva lo que ya no existe."""
        counts = {}
        labels = dict(KINDS)
        for kind, rows in data.items():
            seen = self.browse()
            for row in rows:
                vals = {
                    'provider': provider, 'kind': kind, 'company_id': company.id,
                    'external_id': str(row['external_id']), 'name': row.get('name') or str(row['external_id']),
                    'code': row.get('code'), 'percentage': row.get('percentage') or 0.0,
                    'active': row.get('active', True),
                }
                rec = self.with_context(active_test=False).search([
                    ('company_id', '=', company.id), ('provider', '=', provider),
                    ('kind', '=', kind), ('external_id', '=', vals['external_id'])], limit=1)
                if rec:
                    rec.write(vals)
                else:
                    rec = self.create(vals)
                seen |= rec
            (self.search([('company_id', '=', company.id), ('provider', '=', provider),
                          ('kind', '=', kind)]) - seen).write({'active': False})
            counts[labels.get(kind, kind)] = len(seen)
        return counts
