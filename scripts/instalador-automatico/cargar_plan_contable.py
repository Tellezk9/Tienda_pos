# Carga el plan de cuentas e impuestos de Colombia si no quedó cargado.
company = env.company
if not company.chart_template:
    env['account.chart.template'].try_loading('co', company, install_demo=False)
    env.cr.commit()
print('Plan contable:', company.chart_template)
