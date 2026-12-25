# Crea la caja "Caja principal" (Efectivo, Tarjeta, Cuenta de cliente) si no existe.
if not env['pos.config'].search([]):
    cfg = env['pos.config'].create({'name': 'Caja principal'})
    env.cr.commit()
    print('OK: caja creada con', cfg.payment_method_ids.mapped('name'))
else:
    print('Ya hay cajas:', env['pos.config'].search([]).mapped('name'))
