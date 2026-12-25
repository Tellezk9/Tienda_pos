# Revisa el computador antes de instalar y deja el resultado en dos archivos:
#   revision.ini  (datos para el instalador)   y   revision.txt (resumen para mostrar en pantalla)
param(
    [Parameter(Mandatory = $true)][string]$Salida,
    [Parameter(Mandatory = $true)][string]$Producto,
    [Parameter(Mandatory = $true)][string]$Id,
    [string]$PythonVersion = '3.12',
    [string]$PgVersion = '16',
    [string]$PgZip = '16.16-4'
)
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Force -Path $Salida | Out-Null
$ini = [ordered]@{}
$lineas = New-Object System.Collections.Generic.List[string]
$bloqueo = @()

function Puerto-Libre([int]$puerto) {
    try {
        $l = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $puerto)
        $l.Start(); $l.Stop(); return $true
    } catch { return $false }
}

# --- Instalación anterior de este mismo producto
$previa = Get-ItemProperty -Path "HKLM:\SOFTWARE\$Id" -ErrorAction SilentlyContinue
if (-not $previa) { $previa = Get-ItemProperty -Path "HKLM:\SOFTWARE\WOW6432Node\$Id" -ErrorAction SilentlyContinue }
$esActualizacion = [bool]$previa
$ini['actualizacion'] = [int]$esActualizacion

# --- Windows
$os = Get-CimInstance Win32_OperatingSystem
$x64 = [Environment]::Is64BitOperatingSystem
$build = [int]$os.BuildNumber
$lineas.Add('EQUIPO')
$lineas.Add(('  Windows: {0} ({1})' -f $os.Caption, $(if ($x64) { '64 bits' } else { '32 bits' })))
if (-not $x64) { $bloqueo += 'Se necesita Windows de 64 bits.' }
if ($build -lt 17763) { $bloqueo += 'Se necesita Windows 10 (versión 1809) o más reciente.' }

function Tamano([double]$mb) {
    if ($mb -ge 1024) { return ('{0:N1} GB' -f ($mb / 1024)) }
    return ('{0:N0} MB' -f $mb)
}

$ramGb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$lineas.Add(('  Memoria: {0} GB{1}' -f $ramGb, $(if ($ramGb -lt 4) { '  (recomendado 4 GB o más)' } else { '' })))

$disco = Get-CimInstance Win32_LogicalDisk -Filter ("DeviceID='{0}'" -f $env:SystemDrive)
$libreMb = [math]::Floor($disco.FreeSpace / 1MB)
$lineas.Add(('  Espacio libre en el disco {0} {1}' -f $env:SystemDrive, (Tamano $libreMb)))

# Tamaños de cada parte (los calcula construir.py al armar el instalador)
$tam = @{ python_mb = 90; librerias_mb = 250; programa_mb = 170; pg_descarga_mb = 300; pg_disco_mb = 260; vc_descarga_mb = 25; vc_disco_mb = 25 }
$archivoTam = Join-Path $PSScriptRoot 'tamanos.json'
if (Test-Path $archivoTam) {
    (Get-Content $archivoTam -Raw -Encoding UTF8 | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $tam[$_.Name] = [int]$_.Value }
}
$totalDisco = 0; $totalDescarga = 0
function Sumar([int]$disco, [int]$descarga) { $script:totalDisco += $disco; $script:totalDescarga += $descarga }

# --- Internet (solo hace falta si hay que descargar algo)
$internet = $false
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $r = Invoke-WebRequest -Uri ('https://get.enterprisedb.com/postgresql/postgresql-{0}-windows-x64-binaries.zip' -f $PgZip) -Method Head -UseBasicParsing -TimeoutSec 15 -ErrorAction Stop
    $internet = $true
    $largo = [int64]($r.Headers['Content-Length'] | Select-Object -First 1)
    if ($largo -gt 50MB) { $tam['pg_descarga_mb'] = [int]($largo / 1MB) }
} catch { if ($_.Exception.Response) { $internet = $true } }
$ini['internet'] = [int]$internet

$lineas.Add('')
$lineas.Add('SE VA A INSTALAR')

# --- Componente de Microsoft (Visual C++ 2015-2022)
$vc = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
if (-not $vc) { $vc = Get-ItemProperty -Path 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue }
$vcOk = $vc -and $vc.Installed -eq 1 -and [int]$vc.Minor -ge 30
$ini['instalar_vc'] = [int](-not $vcOk)
if ($vcOk) { $lineas.Add(('  [ya está]  Componentes de Microsoft Visual C++ {0}.{1}' -f $vc.Major, $vc.Minor)) }
else {
    Sumar $tam.vc_disco_mb $tam.vc_descarga_mb
    $lineas.Add(('  [instalar] Componentes de Microsoft Visual C++ 2015-2022  (se descarga: {0}, ocupa {1})' -f (Tamano $tam.vc_descarga_mb), (Tamano $tam.vc_disco_mb)))
}

# --- Python propio
$pyPropio = $false
if ($previa -and $previa.PythonVersion -and $previa.PythonVersion.StartsWith($PythonVersion) -and (Test-Path (Join-Path $previa.InstallDir 'python\python.exe'))) { $pyPropio = $true }
$otrosPy = @()
foreach ($k in @('HKLM:\SOFTWARE\Python\PythonCore', 'HKCU:\SOFTWARE\Python\PythonCore')) {
    if (Test-Path $k) { $otrosPy += (Get-ChildItem $k | ForEach-Object { $_.PSChildName }) }
}
$ini['instalar_python'] = [int](-not $pyPropio)
if ($pyPropio) { $lineas.Add(('  [ya está]  Python {0} propio de {1}' -f $previa.PythonVersion, $Producto)) }
else {
    $nota = ''
    if ($otrosPy.Count) { $nota = ('  (este PC tiene Python {0} de otro programa: no se toca)' -f (($otrosPy | Select-Object -Unique) -join ', ')) }
    Sumar $tam.python_mb 0
    $lineas.Add(('  [instalar] Python {0} propio, en su propia carpeta  (incluido, ocupa {1}){2}' -f $PythonVersion, (Tamano $tam.python_mb), $nota))
}
Sumar $tam.librerias_mb 0
$lineas.Add(('  [instalar] Librerías del sistema  (incluidas, ocupan {0})' -f (Tamano $tam.librerias_mb)))

# --- Base de datos propia (PostgreSQL)
$pgPropio = $false
if ($previa -and $previa.PuertoBD -and (Get-Service -Name ("$Id-BaseDatos") -ErrorAction SilentlyContinue)) { $pgPropio = $true }
$otrosPg = @()
if (Test-Path 'HKLM:\SOFTWARE\PostgreSQL\Installations') {
    $otrosPg += Get-ChildItem 'HKLM:\SOFTWARE\PostgreSQL\Installations' | ForEach-Object { (Get-ItemProperty $_.PSPath).Version }
}
$otrosPg += Get-Service | Where-Object { $_.Name -like 'postgresql*' -and $_.Name -notlike "$Id*" } | ForEach-Object { $_.Name }
$ini['instalar_pg'] = [int](-not $pgPropio)
if ($pgPropio) {
    $ini['puerto_bd'] = $previa.PuertoBD
    $lineas.Add(('  [ya está]  Base de datos PostgreSQL propia (puerto {0}). Tus ventas se conservan.' -f $previa.PuertoBD))
} else {
    $puertoBD = 5440
    while (-not (Puerto-Libre $puertoBD) -and $puertoBD -lt 5490) { $puertoBD++ }
    $ini['puerto_bd'] = $puertoBD
    $nota = ''
    if ($otrosPg.Count) { $nota = ('  (este PC ya tiene PostgreSQL de otro programa: no se toca; la nueva usa otro puerto)' -f '') }
    Sumar $tam.pg_disco_mb $tam.pg_descarga_mb
    $lineas.Add(('  [instalar] Base de datos PostgreSQL {0} propia, puerto {1}  (se descarga: {2}, ocupa {3}){4}' -f $PgVersion, $puertoBD, (Tamano $tam.pg_descarga_mb), (Tamano $tam.pg_disco_mb), $nota))
}

# --- Puerto del programa
if ($previa -and $previa.PuertoWeb) { $puertoWeb = [int]$previa.PuertoWeb }
else {
    $puertoWeb = 8069
    while (-not (Puerto-Libre $puertoWeb) -and $puertoWeb -lt 8099) { $puertoWeb++ }
}
$ini['puerto_web'] = $puertoWeb
Sumar $tam.programa_mb 0
$lineas.Add(('  [instalar] {0} y su servicio de Windows, arranca solo con el equipo  (ocupa {1}; dirección: http://localhost:{2})' -f $Producto, (Tamano $tam.programa_mb), $puertoWeb))

# Durante la instalación también se usa espacio temporal (la descarga de la base de datos y el Python comprimido)
$temporal = $totalDescarga + 100
$necesario = $totalDisco + $temporal + 500
$lineas.Add('')
$lineas.Add('TOTAL')
$lineas.Add(('  Espacio que va a ocupar: {0}  (más las ventas y productos, que crecen con el uso)' -f (Tamano $totalDisco)))
if ($totalDescarga -gt 0) { $lineas.Add(('  Descarga de internet: {0}' -f (Tamano $totalDescarga))) }
else { $lineas.Add('  Descarga de internet: nada, todo viene en el instalador') }
if ($libreMb -lt $necesario) {
    $bloqueo += ('Se necesitan unos {0} libres en {1} (hay {2}). Libera espacio y vuelve a abrir el instalador.' -f (Tamano $necesario), $env:SystemDrive, (Tamano $libreMb))
}

if (-not $internet -and ($ini['instalar_pg'] -or $ini['instalar_vc'])) {
    $bloqueo += 'No hay conexión a internet y hay componentes que se deben descargar. Conéctate y vuelve a abrir el instalador.'
}

$lineas.Add('')
if ($esActualizacion) { $lineas.Add('Es una ACTUALIZACIÓN: se reemplaza el programa y se conservan todos los datos de la tienda.') }
if ($bloqueo.Count) {
    $lineas.Add('NO SE PUEDE INSTALAR:')
    $bloqueo | ForEach-Object { $lineas.Add('  - ' + $_) }
} else {
    $lineas.Add('Todo listo. Dale "Instalar" para continuar.')
}
$ini['bloqueo'] = [int]($bloqueo.Count -gt 0)

# revision.ini (ASCII) y revision.txt (UTF-16 con BOM, para el instalador)
$texto = @('[revision]') + ($ini.GetEnumerator() | ForEach-Object { '{0}={1}' -f $_.Key, $_.Value })
[System.IO.File]::WriteAllLines((Join-Path $Salida 'revision.ini'), [string[]]$texto, [System.Text.Encoding]::ASCII)
[System.IO.File]::WriteAllText((Join-Path $Salida 'revision.txt'), ($lineas -join "`r`n"), [System.Text.Encoding]::Unicode)
exit 0
