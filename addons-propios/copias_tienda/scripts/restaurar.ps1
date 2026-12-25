# La lanza una tarea de Windows (como SYSTEM) cuando el dueño pide recuperar una copia.
# Lee la solicitud que dejó el programa y corre restaurar.py con el Python de la instalación.
$ErrorActionPreference = 'Continue'
$Aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$sol = Get-Content (Join-Path $Aqui 'pendiente\solicitud.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$Id = $sol.id
$reg = Get-ItemProperty -Path "HKLM:\SOFTWARE\$Id" -ErrorAction SilentlyContinue
if (-not $reg) { $reg = Get-ItemProperty -Path "HKLM:\SOFTWARE\WOW6432Node\$Id" -ErrorAction SilentlyContinue }
if (-not $reg) { exit 1 }
$mutex = New-Object System.Threading.Mutex($false, "Global\$Id-actualizar")
if (-not $mutex.WaitOne(0)) { exit 1 }   # no se cruza con una actualización
try {
    & (Join-Path $reg.InstallDir 'python\python.exe') (Join-Path $Aqui 'restaurar.py') `
        --app $reg.InstallDir --datos $reg.DataDir --id $Id --zip $sol.zip --puerto $reg.PuertoWeb --tarea $sol.tarea
    exit $LASTEXITCODE
} finally {
    Remove-Item (Join-Path $Aqui 'pendiente\solicitud.json') -Force -ErrorAction SilentlyContinue
    $mutex.ReleaseMutex()
}
