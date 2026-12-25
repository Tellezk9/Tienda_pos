# Uso: python odoo\odoo-bin shell -c odoo.conf --no-http < scripts\preparar_base.py  (o con Get-Content en PowerShell)
# Deja la empresa en Colombia con pesos (COP) y el usuario admin en español.
cop = env.ref('base.COP')
cop.active = True
env.company.write({'country_id': env.ref('base.co').id, 'currency_id': cop.id})
env.user.write({'lang': 'es_419', 'tz': 'America/Bogota'})
env.cr.commit()
print('OK: empresa en Colombia / COP')
