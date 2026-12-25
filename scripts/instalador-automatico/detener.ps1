$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*POS-Odoo*odoo-bin*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
& "$Root\pgsql\bin\pg_ctl.exe" -D "$Root\pgdata" stop
Write-Host "POS detenido."
