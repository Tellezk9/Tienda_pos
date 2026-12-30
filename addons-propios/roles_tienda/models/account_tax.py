import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


def precio_gondola(valor):
    """Precio con IVA redondeado al peso cuando la diferencia es solo del redondeo (28.010,92 x 1,19 = 33.333)."""
    entero = round(valor)
    return float(entero) if abs(valor - entero) < 0.02 else round(valor, 2)


class AccountTax(models.Model):
    _inherit = 'account.tax'

    def _tienda_incluido(self):
        """Devuelve los mismos impuestos de venta pero con el IVA incluido en el precio (crea el gemelo si falta).

        En Tienda Pos el precio de un producto es el que paga el cliente, igual que en la góndola y en la tienda
        online. Así la caja cobra exactamente ese valor y el IVA se separa por dentro.
        """
        resultado = self.browse()
        for tax in self:
            if tax.price_include or tax.amount_type != 'percent' or not tax.amount or tax.type_tax_use != 'sale':
                resultado |= tax
                continue
            gemelo = self.sudo().with_context(active_test=False).search([
                ('company_id', '=', tax.company_id.id), ('type_tax_use', '=', 'sale'), ('amount_type', '=', 'percent'),
                ('amount', '=', tax.amount), ('price_include_override', '=', 'tax_included'),
                ('tax_group_id', '=', tax.tax_group_id.id), ('country_id', '=', tax.country_id.id),
            ], limit=1)
            if not gemelo:
                gemelo = tax.sudo().copy({'name': '%s (incluido)' % tax.name, 'price_include_override': 'tax_included'})
            elif not gemelo.active:
                gemelo.active = True
            resultado |= gemelo
        return resultado

    @api.model
    def _tienda_iva_incluido(self):
        """Pasa los productos con IVA "por fuera" a IVA incluido, dejando su precio en el valor de góndola.

        Ej.: un producto traído de la web a 75.000 quedó guardado en 63.025,21 + 19%; aquí vuelve a 75.000 con el
        19% incluido. Se puede correr varias veces: lo que ya está incluido no se toca.
        """
        Template = self.env['product.template'].sudo().with_context(active_test=False)
        cambiados = 0
        for plantilla in Template.search([('taxes_id', '!=', False)]):
            impuestos = plantilla.taxes_id
            por_fuera = impuestos.filtered(lambda t: not t.price_include and t.amount_type == 'percent'
                                           and t.amount and t.type_tax_use == 'sale')
            if not por_fuera:
                continue
            tasa = sum(por_fuera.mapped('amount'))
            plantilla.write({
                'taxes_id': [(6, 0, ((impuestos - por_fuera) | por_fuera._tienda_incluido()).ids)],
                'list_price': precio_gondola(plantilla.list_price * (1 + tasa / 100.0)),
            })
            cambiados += 1
        for empresa in self.env['res.company'].sudo().search([]):
            if empresa.account_sale_tax_id and not empresa.account_sale_tax_id.price_include:
                empresa.account_sale_tax_id = empresa.account_sale_tax_id._tienda_incluido()
        if 'shop.store' in self.env:
            for tienda in self.env['shop.store'].sudo().with_context(active_test=False).search([]):
                if tienda.import_tax_id and not all(tienda.import_tax_id.mapped('price_include')):
                    tienda.import_tax_id = tienda.import_tax_id._tienda_incluido()
        return cambiados

    def _register_hook(self):
        super()._register_hook()
        # Tiendas nuevas: el plan contable se carga después de instalar este módulo, así que se revisa al arrancar.
        try:
            ICP = self.env['ir.config_parameter'].sudo()
            if ICP.get_param('roles_tienda.iva_incluido') == '1':
                return
            if self.env['res.company'].sudo().search_count([('account_sale_tax_id', '!=', False)]):
                n = self._tienda_iva_incluido()
                ICP.set_param('roles_tienda.iva_incluido', '1')
                _logger.info('Precios con IVA incluido: %s productos ajustados', n)
        except Exception:  # noqa: BLE001 - nunca impedir que arranque la tienda
            _logger.exception('No se pudo pasar los precios a IVA incluido')
