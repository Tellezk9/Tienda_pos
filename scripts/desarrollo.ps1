# Arranca Tienda Pos en modo desarrollo en este PC.
#   .\scripts\desarrollo.ps1                          (arranca)
#   .\scripts\desarrollo.ps1 -Actualizar roles_tienda (aplica cambios de esos módulos)
param(
    [string]$Actualizar,
    [int]$Puerto = 8070
)
$raiz = Split-Path -Parent $PSScriptRoot
$motor = @((Join-Path $raiz 'odoo'), (Join-Path $raiz 'instalador\cache\motor')) | Where-Object { Test-Path (Join-Path $_ 'odoo-bin') } | Select-Object -First 1
if (-not $motor) { Write-Host 'No encuentro el motor. Corre una vez: cd instalador; python construir.py --sin-compilar'; exit 1 }
$argumentos = @((Join-Path $motor 'odoo-bin'), '-c', (Join-Path $raiz 'odoo.conf'), "--http-port=$Puerto", '--dev=xml')
if ($Actualizar) { $argumentos += @('-u', $Actualizar) }
Write-Host "Abriendo en http://localhost:$Puerto"
& (Join-Path $raiz 'venv\Scripts\python.exe') @argumentos
