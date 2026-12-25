from odoo import fields, models

CONSUMIDOR_FINAL = '222222222222'


class ResCompany(models.Model):
    _inherit = 'res.company'

    fe_provider = fields.Selection([('none', 'Ninguno (solo tiquete)')], 'Proveedor de facturación electrónica',
                                   default='none', required=True)
    fe_simulation = fields.Boolean(
        'Modo simulación', default=True,
        help='No se conecta al proveedor: responde con datos de prueba. Desactívelo cuando tenga credenciales reales.')
    fe_send_to_dian = fields.Boolean('Transmitir a la DIAN al crear', default=True)
    fe_send_mail = fields.Boolean('Enviar por correo al cliente', default=False)
    fe_create_products = fields.Boolean('Crear en el proveedor los productos que no existan', default=True)
    fe_consumer_identification = fields.Char('Identificación consumidor final', default=CONSUMIDOR_FINAL)
    fe_seller_id = fields.Many2one('fe.catalog', 'Vendedor', domain=[('kind', '=', 'seller')])
    fe_cost_center_id = fields.Many2one('fe.catalog', 'Centro de costo', domain=[('kind', '=', 'cost_center')])
    fe_product_group_id = fields.Many2one(
        'fe.catalog', 'Grupo para productos nuevos', domain=[('kind', '=', 'product_group')],
        help='Si un producto no existe en el proveedor se crea con este grupo.')
    fe_state_code = fields.Char('Código DANE departamento (clientes nuevos)', default='11',
                                help='Se usa al crear clientes sin ciudad. 11 = Bogotá D.C.')
    fe_city_code = fields.Char('Código DANE ciudad (clientes nuevos)', default='11001')
