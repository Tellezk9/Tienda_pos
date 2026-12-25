# Antes de desinstalar: guarda una copia completa de la tienda (base de datos + fotos y archivos)
# en un .zip dentro de la carpeta que se indique (Documentos del usuario).
# Códigos de salida: 0 copia guardada · 4 no había tienda que copiar · 1 falló
param(
    [Parameter(Mandatory = $true)][string]$App,
    [Parameter(Mandatory = $true)][string]$Datos,
    [Parameter(Mandatory = $true)][string]$Id,
    [Parameter(Mandatory = $true)][string]$Producto,
    [Parameter(Mandatory = $true)][string]$Destino,
    [string]$Resultado
)
$ErrorActionPreference = 'Stop'
$PgBin = Join-Path $App 'pgsql\bin'
$Log = Join-Path $Datos 'registros\instalacion.log'

function Anotar([string]$t) {
    Write-Output $t
    try { Add-Content -Path $Log -Value ("{0} [desinstalar] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $t) -Encoding UTF8 } catch { }
}
function Responder([string]$archivo, [string]$mensaje) {
    if ($Resultado) {
        [IO.File]::WriteAllText($Resultado, ("[resultado]`r`narchivo={0}`r`nmensaje={1}`r`n" -f $archivo, ($mensaje -replace '[\r\n]+', ' ')), [Text.Encoding]::Unicode)
    }
}

$tmp = $null
try {
    $secArchivo = Join-Path $Datos 'config\secretos.json'
    if (-not (Test-Path (Join-Path $PgBin 'pg_dump.exe')) -or -not (Test-Path $secArchivo)) {
        Anotar 'No hay base de datos instalada: no hay nada que copiar.'; Responder '' ''; exit 4
    }
    $sec = Get-Content $secArchivo -Raw -Encoding UTF8 | ConvertFrom-Json
    $reg = Get-ItemProperty -Path "HKLM:\SOFTWARE\$Id" -ErrorAction SilentlyContinue
    if (-not $reg) { $reg = Get-ItemProperty -Path "HKLM:\SOFTWARE\WOW6432Node\$Id" -ErrorAction SilentlyContinue }
    $puerto = if ($reg -and $reg.PuertoBD) { [string]$reg.PuertoBD } else { '5440' }

    # El programa se detiene para que la copia quede consistente; la base de datos tiene que estar prendida.
    Stop-Service -Name $Id -Force -ErrorAction SilentlyContinue
    $svc = Get-Service -Name "$Id-BaseDatos" -ErrorAction SilentlyContinue
    if (-not $svc) { throw 'No encuentro el servicio de la base de datos.' }
    if ($svc.Status -ne 'Running') { Start-Service -Name "$Id-BaseDatos"; Start-Sleep -Seconds 5 }

    $env:PGPASSWORD = $sec.clave
    $bases = @(& (Join-Path $PgBin 'psql.exe') -h 127.0.0.1 -p $puerto -U $sec.usuario -d postgres -At -c "SELECT datname FROM pg_database WHERE datdba = (SELECT oid FROM pg_roles WHERE rolname = current_user) AND NOT datistemplate") | Where-Object { $_ }
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo conectar a la base de datos.' }
    if (-not $bases.Count) { Anotar 'No hay tiendas creadas: no hay nada que copiar.'; Responder '' ''; exit 4 }

    $fecha = Get-Date -Format 'yyyy-MM-dd_HH-mm'
    $tmp = Join-Path $env:TEMP "$Id-copia-$fecha"
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    foreach ($db in $bases) {
        Anotar "Copiando la base $db..."
        $carpeta = Join-Path $tmp $db
        New-Item -ItemType Directory -Force -Path $carpeta | Out-Null
        $ErrorActionPreference = 'Continue'
        & (Join-Path $PgBin 'pg_dump.exe') -h 127.0.0.1 -p $puerto -U $sec.usuario -Fc -f (Join-Path $carpeta "$db.dump") $db 2>&1 | ForEach-Object { Anotar "    $_" }
        $codigo = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($codigo -ne 0) { throw "No se pudo copiar la base $db (código $codigo)." }
        # Fotos de productos, logos y archivos adjuntos (se guardan fuera de la base)
        $archivos = Join-Path $Datos "datos\filestore\$db"
        if (Test-Path $archivos) {
            Anotar "Copiando fotos y archivos de $db..."
            Copy-Item $archivos (Join-Path $carpeta 'archivos') -Recurse
        }
    }
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue

    @(
        "Copia de $Producto hecha al desinstalar, el $(Get-Date -Format 'dd/MM/yyyy HH:mm').",
        '',
        'Hay una carpeta por cada tienda con:',
        '  <tienda>.dump   la base de datos (ventas, productos, clientes, cajas, usuarios)',
        '  archivos\       fotos de productos, logos y archivos adjuntos',
        '',
        'Guarda este archivo. Para recuperar la tienda, instala de nuevo el programa y pide soporte',
        'con este .zip (se restaura con pg_restore y copiando la carpeta archivos al filestore).'
    ) | Set-Content -Path (Join-Path $tmp 'LEEME.txt') -Encoding UTF8

    New-Item -ItemType Directory -Force -Path $Destino | Out-Null
    $zip = Join-Path $Destino "$Producto - copia $fecha.zip"
    Anotar "Comprimiendo en $zip..."
    $ErrorActionPreference = 'Continue'
    & "$env:SystemRoot\System32\tar.exe" -a -cf $zip -C $tmp . 2>&1 | ForEach-Object { Anotar "    $_" }
    $codigo = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($codigo -ne 0 -or -not (Test-Path $zip) -or (Get-Item $zip).Length -lt 1KB) { throw 'No se pudo crear el archivo de la copia.' }
    Anotar ("Copia guardada: {0} ({1:N1} MB)" -f $zip, ((Get-Item $zip).Length / 1MB))
    Responder $zip ''
    exit 0
} catch {
    Anotar "ERROR: $($_.Exception.Message)"
    Responder '' $_.Exception.Message
    exit 1
} finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    if ($tmp -and (Test-Path $tmp)) { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}
