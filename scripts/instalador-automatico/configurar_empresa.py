# Se ejecuta con: odoo-bin shell. Deja la empresa en Colombia con pesos (COP).
co = env.ref('base.co')
cop = env.ref('base.COP')
cop.active = True
env.company.write({'country_id': co.id, 'currency_id': cop.id})
env.cr.commit()
print('Empresa configurada: Colombia / COP')
env.user.write({'lang': 'es_419', 'tz': 'America/Bogota'})
env.cr.commit()
print('Usuario admin en espanol, zona horaria Bogota')
