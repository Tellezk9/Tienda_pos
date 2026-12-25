# POS (Odoo 19 Community, recortado)

Solo trae lo del POS: 114 de los 649 módulos de Odoo (Punto de venta, Inventario, Compras,
Facturación con localización Colombia, Empleados para el PIN de cajeros, descuentos, promociones
y tienda online). De los demás módulos solo baja el `__manifest__.py`, que Odoo necesita para arrancar.

Probado: arranca con la empresa en Colombia (COP), plan de cuentas colombiano y una caja
"Caja principal" con Efectivo, Tarjeta y Cuenta de cliente.

## Requisitos (una vez)
```powershell
winget install Python.Python.3.12
winget install PostgreSQL.PostgreSQL.16    # te pide una clave para el usuario "postgres"
winget install Git.Git                     # si no tienes git
```

## Instalación (PowerShell, dentro de esta carpeta)
```powershell
# 1. Traer solo lo necesario de Odoo 19 (~700 MB)
git clone --filter=blob:none --no-checkout --depth 1 -b 19.0 https://github.com/odoo/odoo odoo
cd odoo
git config core.sparseCheckout true
git config core.sparseCheckoutCone false
Copy-Item ..\scripts\sparse-checkout.txt .git\info\sparse-checkout
git checkout 19.0          # si no baja archivos: git read-tree -mu HEAD
cd ..

# 2. "npm install"
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r odoo\requirements.txt

# 3. Usuario de PostgreSQL para Odoo (pide la clave de "postgres")
& "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -c "CREATE USER odoo WITH CREATEDB PASSWORD 'odoo';"

# 4. Crear la base "pos" (solo la primera vez)
.\venv\Scripts\python.exe odoo\odoo-bin -c odoo.conf -i base --load-language=es_419 --stop-after-init
Get-Content scripts\preparar_base.py | .\venv\Scripts\python.exe odoo\odoo-bin shell -c odoo.conf --no-http
.\venv\Scripts\python.exe odoo\odoo-bin -c odoo.conf -i account,l10n_co,point_of_sale,l10n_co_pos,stock,purchase,hr,pos_hr,pos_discount,pos_loyalty,website_sale --stop-after-init
Get-Content scripts\crear_caja.py | .\venv\Scripts\python.exe odoo\odoo-bin shell -c odoo.conf --no-http
```

## El "npm run dev"
```powershell
.\venv\Scripts\python.exe odoo\odoo-bin -c odoo.conf --dev=all
```
Abre http://localhost:8069 , usuario `admin`, clave `admin` (cámbiala).

## Carpetas
- `odoo/`: código de Odoo (no se modifica).
- `addons-propios/`: nuestros módulos (conector Siigo, conector a tiendas online existentes, marca propia, copiloto IA).
- `scripts/`: lista de módulos a bajar y scripts de preparación.
- `scripts/instalador-automatico/`: versión anterior con .bat (opcional, no hace falta).

## Pendiente (se agrega después como módulos)
- Facturación electrónica vía Siigo (documento equivalente POS, factura, notas crédito, contingencia).
- Conector a tiendas online existentes (WooCommerce primero; luego Shopify u otras).
- Marca propia y app instalable (PWA).
