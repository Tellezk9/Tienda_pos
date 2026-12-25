# Uso: Get-Content scripts\preparar_solia.py | .\venv\Scripts\python.exe odoo\odoo-bin shell -c odoo.conf --no-http
# Deja la base lista para Soliá: nombre de la empresa y Siigo en modo simulación.
# El nombre va con códigos \u para que PowerShell no dañe las tildes al pasar el archivo.
c = env.company
c.write({'name': 'Soliá Cosméticos'})
if 'fe_simulation' in c._fields:
    c.fe_simulation = True
env.cr.commit()
print('OK:', c.name.encode('ascii', 'backslashreplace').decode(), '| simulacion FE:', c.fe_simulation if 'fe_simulation' in c._fields else 'n/a')
