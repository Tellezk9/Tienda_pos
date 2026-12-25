# Actualizador automático. Lo corre una tarea programada de Windows (cada madrugada y al prender el equipo).
# 1. Descarga version.json y su firma; si la firma no es válida, no hace nada.
# 2. Si hay versión nueva: copia de seguridad de cada base, instala, actualiza la tienda y revisa que responda.
# 3. Si algo falla: vuelve a la versión anterior y restaura la copia de la base.
param([switch]$Forzar)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$cfg = Get-Content (Join-Path $Aqui 'actualizaciones.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$Id = $cfg.id
$reg = Get-ItemProperty -Path "HKLM:\SOFTWARE\$Id" -ErrorAction SilentlyContinue
if (-not $reg) { $reg = Get-ItemProperty -Path "HKLM:\SOFTWARE\WOW6432Node\$Id" -ErrorAction SilentlyContinue }
if (-not $reg) { exit 0 }
$App = $reg.InstallDir; $Datos = $reg.DataDir
$Log = Join-Path $Datos 'registros\actualizaciones.log'
$Python = Join-Path $App 'python\python.exe'
$PgBin = Join-Path $App 'pgsql\bin'
$Conf = Join-Path $Datos 'config\servidor.conf'
$Trabajo = Join-Path $Datos 'actualizacion'
$Respaldos = Join-Path $Datos 'respaldos'

function Escribir([string]$t) { Add-Content -Path $Log -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $t" -Encoding UTF8 }
# Lo que muestra la pantalla "Actualizaciones" dentro del programa.
$EstadoArchivo = Join-Path $Datos 'registros\actualizacion_estado.json'
function Estado([string]$estado, [string]$mensaje, [string]$nueva = '', [int]$porcentaje = 0) {
    $o = [ordered]@{ estado = $estado; mensaje = $mensaje; version_nueva = $nueva; porcentaje = $porcentaje; fecha = (Get-Date -Format 'yyyy-MM-dd HH:mm') }
    try { [IO.File]::WriteAllText($EstadoArchivo, ($o | ConvertTo-Json), (New-Object Text.UTF8Encoding($false))) } catch { }
}
# El puerto real de la base de datos (manda sobre el del registro de Windows)
$confPg = Join-Path $Datos 'basedatos\postgresql.conf'
if (Test-Path $confPg) {
    $m = Select-String -Path $confPg -Pattern '^\s*port\s*=\s*(\d+)' | Select-Object -Last 1
    if ($m) { $reg | Add-Member -NotePropertyName PuertoBD -NotePropertyValue $m.Matches[0].Groups[1].Value -Force }
}
function Ejecutar([string]$exe, [string[]]$argumentos, [string]$que) {
    $antes = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $exe @argumentos 2>&1 | ForEach-Object { Add-Content -Path $Log -Value ("    " + $_.ToString()) -Encoding UTF8 }; $c = $LASTEXITCODE }
    finally { $ErrorActionPreference = $antes }
    if ($c -ne 0) { throw "$que falló (código $c)" }
}
function Firma-Valida([byte[]]$datos, [byte[]]$firma) {
    $rsa = New-Object System.Security.Cryptography.RSACryptoServiceProvider
    $rsa.PersistKeyInCsp = $false
    $rsa.FromXmlString((Get-Content (Join-Path $Aqui 'llave_publica.xml') -Raw))
    return $rsa.VerifyData($datos, [System.Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256'), $firma)
}
function Bajar([string]$url, [string]$destino) { Invoke-WebRequest -Uri $url -OutFile $destino -UseBasicParsing -TimeoutSec 600 }
function Responde([int]$puerto) {
    for ($i = 0; $i -lt 90; $i++) {
        try { Invoke-WebRequest -Uri "http://localhost:$puerto/web/login" -UseBasicParsing -TimeoutSec 5 -MaximumRedirection 0 -ErrorAction Stop | Out-Null; return $true }
        catch { if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -lt 500) { return $true }; Start-Sleep -Seconds 2 }
    }
    return $false
}

if (-not $cfg.url) { exit 0 }   # sin dirección de actualizaciones configurada
$mutex = New-Object System.Threading.Mutex($false, "Global\$Id-actualizar")
if (-not $mutex.WaitOne(0)) { exit 0 }
try {
    Estado 'buscando' 'Buscando una versión nueva...' '' 5
    New-Item -ItemType Directory -Force -Path $Trabajo, $Respaldos | Out-Null
    $base = $cfg.url.TrimEnd('/') + '/'
    $vj = Join-Path $Trabajo 'version.json'; $vs = "$vj.sig"
    try { Bajar ($base + 'version.json') $vj; Bajar ($base + 'version.json.sig') $vs }
    catch { Escribir "Sin conexión con el servidor de actualizaciones: $($_.Exception.Message)"; Estado 'sin_conexion' 'No hay conexión con el servidor de actualizaciones. Se vuelve a intentar sola.'; exit 0 }

    $bytes = [System.IO.File]::ReadAllBytes($vj)
    $firma = [Convert]::FromBase64String(([System.IO.File]::ReadAllText($vs)).Trim())
    if (-not (Firma-Valida $bytes $firma)) { Escribir 'ALERTA: la firma de version.json no es válida. No se actualiza.'; Estado 'error' 'La actualización publicada no tiene una firma válida: no se instaló.'; exit 0 }
    $v = [System.Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json
    if ($v.id -ne $Id) { Escribir 'El paquete es de otro producto. No se actualiza.'; exit 0 }

    $actual = [version]$reg.Version; $nueva = [version]$v.version
    if ($nueva -le $actual -and -not $Forzar) { Estado 'al_dia' "Tienes la última versión ($actual)."; exit 0 }
    if ($v.python -ne $reg.PythonVersion -or $v.librerias -ne $reg.Librerias) {
        Escribir "La versión $($v.version) necesita el instalador completo (cambian Python o librerías). Se avisa y no se aplica sola."
        Estado 'instalador' "La versión $($v.version) necesita el instalador completo. Descárgalo y córrelo en este computador: se conservan todos los datos." $v.version
        exit 0
    }
    $completa = ($v.motor -ne $reg.Motor)
    $paquete = if ($completa) { $v.paquete_completo } else { $v.paquete_modulos }
    Escribir "Actualizando $actual -> $nueva ($(if ($completa) { 'motor y módulos' } else { 'módulos' }))"
    Estado 'actualizando' "Descargando la versión $nueva..." $v.version 15

    $zip = Join-Path $Trabajo $paquete.archivo
    Bajar ($base + $paquete.archivo) $zip
    if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $paquete.sha256.ToLower()) { throw 'El paquete descargado no coincide con la firma (sha256).' }
    $nuevo = Join-Path $Trabajo 'nuevo'
    if (Test-Path $nuevo) { Remove-Item $nuevo -Recurse -Force }
    New-Item -ItemType Directory -Path $nuevo | Out-Null
    Ejecutar "$env:SystemRoot\System32\tar.exe" @('-xf', $zip, '-C', $nuevo) 'Descomprimir la actualización'

    Estado 'actualizando' 'Guardando una copia de la tienda antes de actualizar...' $v.version 35
    # Copia de seguridad de cada tienda antes de tocar nada
    $sec = Get-Content (Join-Path $Datos 'config\secretos.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $env:PGPASSWORD = $sec.clave
    $bases = @(& (Join-Path $PgBin 'psql.exe') -h 127.0.0.1 -p $reg.PuertoBD -U $sec.usuario -d postgres -At -c "SELECT datname FROM pg_database WHERE datdba = (SELECT oid FROM pg_roles WHERE rolname = current_user) AND NOT datistemplate") | Where-Object { $_ }
    $copias = @{}
    foreach ($db in $bases) {
        $archivo = Join-Path $Respaldos ("{0}-antes-de-{1}-{2}.dump" -f $db, $v.version, (Get-Date -Format yyyyMMddHHmm))
        Ejecutar (Join-Path $PgBin 'pg_dump.exe') @('-h', '127.0.0.1', '-p', "$($reg.PuertoBD)", '-U', $sec.usuario, '-Fc', '-f', $archivo, $db) "Copia de $db"
        $copias[$db] = $archivo
    }
    Get-ChildItem $Respaldos -Filter '*-antes-de-*.dump' | Sort-Object LastWriteTime -Descending | Select-Object -Skip 10 | Remove-Item -Force

    Estado 'actualizando' 'Instalando los archivos nuevos (el programa se cierra un momento)...' $v.version 50
    Stop-Service -Name $Id -Force
    Start-Sleep -Seconds 3
    $carpetas = if ($completa) { @('app') } else { @('app\addons_tienda') }
    foreach ($c in $carpetas) {
        $destino = Join-Path $App $c
        $viejo = "$destino.anterior"
        if (Test-Path $viejo) { Remove-Item $viejo -Recurse -Force }
        Move-Item $destino $viejo
        Move-Item (Join-Path $nuevo (Split-Path $c -Leaf)) $destino
    }

    try {
        $mods = (Get-ChildItem (Join-Path $App 'app\addons_tienda') -Directory | Where-Object { Test-Path (Join-Path $_.FullName '__manifest__.py') } | ForEach-Object { $_.Name }) -join ','
        foreach ($db in $bases) {
            Escribir "Actualizando la tienda $db..."
            Estado 'actualizando' 'Poniendo la tienda al día con la versión nueva...' $v.version 65
            # -i instala los módulos que llegan nuevos (por ejemplo el del bot); -u actualiza los que ya estaban.
            $args_ = @((Join-Path $App 'app\odoo-bin'), '-c', $Conf, '-d', $db, '-i', $mods, '-u', $mods, '--stop-after-init', '--no-http')
            Ejecutar $Python $args_ "Actualizar $db"
        }
        Estado 'actualizando' 'Abriendo el programa...' $v.version 85
        Start-Service -Name $Id
        if (-not (Responde ([int]$reg.PuertoWeb))) { throw 'El programa no respondió después de actualizar.' }
        Set-ItemProperty -Path "HKLM:\SOFTWARE\$Id" -Name Version -Value $v.version
        Set-ItemProperty -Path "HKLM:\SOFTWARE\$Id" -Name Motor -Value $v.motor
        Escribir "Listo: versión $($v.version) instalada."
        Estado 'actualizado' "Versión $($v.version) instalada." $v.version 100
    } catch {
        Escribir "FALLÓ: $($_.Exception.Message). Volviendo a la versión anterior..."
        Stop-Service -Name $Id -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 3
        foreach ($c in $carpetas) {
            $destino = Join-Path $App $c
            if (Test-Path "$destino.anterior") {
                if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
                Move-Item "$destino.anterior" $destino
            }
        }
        foreach ($db in $copias.Keys) {
            Escribir "Restaurando la copia de $db..."
            & (Join-Path $PgBin 'pg_restore.exe') -h 127.0.0.1 -p $reg.PuertoBD -U $sec.usuario -d $db --clean --if-exists $copias[$db] 2>&1 | Out-Null
        }
        Start-Service -Name $Id -ErrorAction SilentlyContinue
        Escribir 'Se volvió a la versión anterior.'
        Estado 'error' "La versión $($v.version) no se pudo instalar y se volvió a la anterior. Tus datos están intactos." $v.version
    }
} catch {
    Escribir "ERROR: $($_.Exception.Message)"
    Estado 'error' "No se pudo actualizar: $($_.Exception.Message)"
    if (-not (Get-Service -Name $Id -ErrorAction SilentlyContinue | Where-Object Status -eq 'Running')) { Start-Service -Name $Id -ErrorAction SilentlyContinue }
} finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    $mutex.ReleaseMutex()
}
exit 0
