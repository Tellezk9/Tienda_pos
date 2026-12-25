# Instalador del POS (Odoo 19 Community) - todo queda dentro de esta carpeta.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
New-Item -ItemType Directory -Force -Path "$Root\descargas","$Root\logs","$Root\data" | Out-Null
Start-Transcript -Path "$Root\logs\instalacion.log" -Append | Out-Null
function Paso($t) { Write-Host ""; Write-Host "==> $t" -ForegroundColor Cyan }
function Bajar($urls, $dest) {
  if (Test-Path $dest) { return }
  foreach ($u in $urls) {
    try { Write-Host "Descargando $u"; Invoke-WebRequest -Uri $u -OutFile $dest -UseBasicParsing; return }
    catch { Write-Host "  fallo: $($_.Exception.Message)" -ForegroundColor Yellow; Remove-Item $dest -ErrorAction SilentlyContinue }
  }
  throw "No se pudo descargar $dest"
}

# 1. Python portatil (paquete oficial de NuGet), sin tocar el Python del sistema
$py = "$Root\python\tools\python.exe"
if (-not (Test-Path $py)) {
  Paso "Instalando Python 3.12 portatil"
  Bajar @("https://www.nuget.org/api/v2/package/python/3.12.10","https://www.nuget.org/api/v2/package/python/3.12.9","https://www.nuget.org/api/v2/package/python/3.12.8") "$Root\descargas\python.zip"
  tar.exe -xf "$Root\descargas\python.zip" -C (New-Item -ItemType Directory -Force "$Root\python").FullName
}
& $py --version

# 2. PostgreSQL portatil
$pgbin = "$Root\pgsql\bin"
if (-not (Test-Path "$pgbin\pg_ctl.exe")) {
  Paso "Instalando PostgreSQL 16 portatil"
  Bajar @("https://get.enterprisedb.com/postgresql/postgresql-16.16-4-windows-x64-binaries.zip",
          "https://sbp.enterprisedb.com/getfile.jsp?fileid=1260830") "$Root\descargas\pgsql.zip"
  tar.exe -xf "$Root\descargas\pgsql.zip" -C $Root
}
if (-not (Test-Path "$Root\pgdata\PG_VERSION")) {
  Paso "Creando la base de datos de PostgreSQL"
  & "$pgbin\initdb.exe" -D "$Root\pgdata" -U odoo -A trust -E UTF8 --locale=C
}
& "$pgbin\pg_ctl.exe" -D "$Root\pgdata" status | Out-Null
if ($LASTEXITCODE -ne 0) {
  Paso "Arrancando PostgreSQL (puerto 5433)"
  & "$pgbin\pg_ctl.exe" -D "$Root\pgdata" -l "$Root\logs\postgres.log" -o "-p 5433" -w start
}

# 3. Codigo de Odoo 19 Community
if (-not (Test-Path "$Root\odoo\odoo-bin")) {
  Paso "Descargando Odoo 19 Community (puede tardar varios minutos)"
  Bajar @("https://github.com/odoo/odoo/archive/refs/heads/19.0.zip") "$Root\descargas\odoo.zip"
  Paso "Descomprimiendo Odoo"
  tar.exe -xf "$Root\descargas\odoo.zip" -C $Root
  Rename-Item "$Root\odoo-19.0" "odoo"
}

# 4. Librerias de Python
if (-not (Test-Path "$Root\python\.librerias_ok")) {
  Paso "Instalando librerias de Python (puede tardar varios minutos)"
  & $py -m ensurepip --upgrade
  & $py -m pip install --upgrade pip wheel setuptools
  & $py -m pip install -r "$Root\odoo\requirements.txt"
  if ($LASTEXITCODE -ne 0) { throw "Fallo la instalacion de librerias" }
  New-Item "$Root\python\.librerias_ok" | Out-Null
}

# 5. Base de datos "pos" con solo lo del POS
$bin = "$Root\odoo\odoo-bin"
$opts = @("-c", "$Root\odoo.conf", "-d", "pos", "--logfile=")
if (-not (Test-Path "$Root\data\.pos_ok")) {
  Paso "Creando la base 'pos' en espanol"
  & $py $bin @opts -i base --load-language=es_419 --stop-after-init
  Paso "Configurando empresa en Colombia (COP)"
  Get-Content "$Root\scripts\configurar_empresa.py" -Raw | & $py $bin shell @opts --no-http
  Paso "Instalando POS, inventario, compras, facturacion Colombia, empleados y tienda online"
  & $py $bin @opts -i account,l10n_co,point_of_sale,l10n_co_pos,stock,purchase,hr,pos_hr,website_sale --stop-after-init
  Get-Content "$Root\scripts\cargar_plan_contable.py" -Raw | & $py $bin shell @opts --no-http
  New-Item "$Root\data\.pos_ok" | Out-Null
}

Paso "Listo. Ahora ejecuta iniciar.bat"
Stop-Transcript | Out-Null
