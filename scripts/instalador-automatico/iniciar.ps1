$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$pgbin = "$Root\pgsql\bin"
& "$pgbin\pg_ctl.exe" -D "$Root\pgdata" status | Out-Null
if ($LASTEXITCODE -ne 0) {
  & "$pgbin\pg_ctl.exe" -D "$Root\pgdata" -l "$Root\logs\postgres.log" -o "-p 5433" -w start
}
Write-Host "Arrancando el POS en http://localhost:8069 (deja esta ventana abierta; cerrarla apaga el POS)"
Start-Job { Start-Sleep 12; Start-Process "http://localhost:8069/odoo/point-of-sale" } | Out-Null
& "$Root\python\tools\python.exe" "$Root\odoo\odoo-bin" -c "$Root\odoo.conf" --logfile=
