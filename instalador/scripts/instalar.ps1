# Instala Tienda Pos paso a paso. El instalador llama este script una vez por paso, así muestra el avance.
#   -Paso: vc | python | librerias | basedatos | configuracion | servicio | modulos | tarea | registro
param(
    [Parameter(Mandatory = $true)][ValidateSet('vc', 'python', 'librerias', 'basedatos', 'configuracion', 'servicio', 'modulos', 'tarea', 'registro')][string]$Paso,
    [Parameter(Mandatory = $true)][string]$App,
    [Parameter(Mandatory = $true)][string]$Datos,
    [Parameter(Mandatory = $true)][string]$Id,
    [Parameter(Mandatory = $true)][string]$Producto,
    [int]$PuertoWeb = 8069,
    [int]$PuertoBD = 5440,
    [string]$Version = '1.0.0'
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$PY_VERSION = '3.12.11'
$PG_VERSION = '16.16'
$PG_ZIP = 'postgresql-16.16-4-windows-x64-binaries.zip'
$PG_URLS = @("https://get.enterprisedb.com/postgresql/$PG_ZIP", 'https://sbp.enterprisedb.com/getfile.jsp?fileid=1260830')
$PG_SHA_URL = "https://get.enterprisedb.com/postgresql/$PG_ZIP.sha256"
$VC_URL = 'https://aka.ms/vs/17/release/vc_redist.x64.exe'
$SID_NETWORK_SERVICE = '*S-1-5-20'
$SID_SYSTEM = '*S-1-5-18'
$SID_ADMINS = '*S-1-5-32-544'

$Config = Join-Path $Datos 'config'
$Conf = Join-Path $Config 'servidor.conf'
$Secretos = Join-Path $Config 'secretos.json'
$PgDir = Join-Path $App 'pgsql'
$PgData = Join-Path $Datos 'basedatos'
$Python = Join-Path $App 'python\python.exe'
$ServicioBD = "$Id-BaseDatos"
$Log = Join-Path $Datos 'registros\instalacion.log'
New-Item -ItemType Directory -Force -Path $Datos, $Config, (Join-Path $Datos 'registros'), (Join-Path $Datos 'datos') | Out-Null

function Escribir([string]$t) { $l = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') [$Paso] $t"; Write-Output $t; Add-Content -Path $Log -Value $l -Encoding UTF8 }
function Clave([int]$n = 24) {
    $b = New-Object byte[] ($n * 2); [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return (([Convert]::ToBase64String($b) -replace '[^A-Za-z0-9]', '').Substring(0, $n))
}
function Leer-Secretos { if (Test-Path $Secretos) { return (Get-Content $Secretos -Raw -Encoding UTF8 | ConvertFrom-Json) } return $null }
function Guardar-Secretos($obj) {
    $obj | ConvertTo-Json | Set-Content -Path $Secretos -Encoding UTF8
}
function Proteger-Carpeta([string]$ruta) {
    # Solo SYSTEM y Administradores pueden leer la configuración (tiene contraseñas).
    & icacls.exe $ruta /inheritance:r /grant:r "${SID_SYSTEM}:(OI)(CI)F" "${SID_ADMINS}:(OI)(CI)F" | Out-Null
}
function Descargar([string[]]$urls, [string]$destino) {
    foreach ($u in $urls) {
        try {
            Escribir "Descargando $u"
            try { Start-BitsTransfer -Source $u -Destination $destino -ErrorAction Stop }
            catch { Invoke-WebRequest -Uri $u -OutFile $destino -UseBasicParsing }
            if ((Test-Path $destino) -and (Get-Item $destino).Length -gt 1MB) { return $true }
        } catch { Escribir "  falló: $($_.Exception.Message)" }
    }
    return $false
}
function Ejecutar([string]$exe, [string[]]$argumentos, [string]$que) {
    # Windows PowerShell trata lo que un programa escribe en stderr como error: aquí solo cuenta el código de salida.
    $antes = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $exe @argumentos 2>&1 | ForEach-Object { Add-Content -Path $Log -Value ("    " + $_.ToString()) -Encoding UTF8 }
        $codigo = $LASTEXITCODE
    } finally { $ErrorActionPreference = $antes }
    if ($codigo -ne 0) { throw "$que falló (código $codigo). Revisa $Log" }
}

try {
# Si la base de datos ya existe, manda el puerto que ella tiene configurado (no el que se eligió al
# revisar el equipo): en un reintento, el puerto de la base ya creada aparece "ocupado" por ella misma.
$ConfPg = Join-Path $PgData 'postgresql.conf'
if (Test-Path $ConfPg) {
    $m = Select-String -Path $ConfPg -Pattern '^\s*port\s*=\s*(\d+)' | Select-Object -Last 1
    if ($m) {
        $real = [int]$m.Matches[0].Groups[1].Value
        if ($real -ne $PuertoBD) { Escribir "La base de datos ya existente usa el puerto $real (no $PuertoBD): se usa ese."; $PuertoBD = $real }
    }
}

function Esperar-BaseDatos {
    for ($i = 0; $i -lt 60; $i++) {
        $c = New-Object Net.Sockets.TcpClient
        try { $c.Connect('127.0.0.1', $PuertoBD); $c.Close(); return } catch { $c.Dispose(); Start-Sleep -Seconds 1 }
    }
    throw "La base de datos no responde en el puerto $PuertoBD."
}

switch ($Paso) {

'vc' {
    Escribir 'Instalando componentes de Microsoft Visual C++...'
    $tmp = Join-Path $env:TEMP 'vc_redist.x64.exe'
    if (-not (Descargar @($VC_URL) $tmp)) { throw 'No se pudo descargar Visual C++.' }
    $p = Start-Process -FilePath $tmp -ArgumentList '/install', '/quiet', '/norestart' -Wait -PassThru
    if ($p.ExitCode -notin 0, 1638, 3010) { throw "Visual C++ no se instaló (código $($p.ExitCode))." }
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}

'python' {
    Escribir "Instalando Python $PY_VERSION propio..."
    $destino = Join-Path $App 'python'
    if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
    Ejecutar "$env:SystemRoot\System32\tar.exe" @('-xzf', (Join-Path $App 'componentes\python.tar.gz'), '-C', $App) 'Descomprimir Python'
    if (-not (Test-Path $Python)) { throw 'Python no quedó instalado.' }
}

'librerias' {
    Escribir 'Instalando librerías (sin internet, vienen en el instalador)...'
    $wheels = Join-Path $App 'componentes\librerias'
    Ejecutar $Python @('-m', 'pip', 'install', '--no-index', '--find-links', $wheels, '--no-warn-script-location',
                       '--disable-pip-version-check', '-r', (Join-Path $wheels 'requisitos.txt')) 'Instalar librerías'
}

'basedatos' {
    $sec = Leer-Secretos
    if ((Get-Service -Name $ServicioBD -ErrorAction SilentlyContinue) -and $sec) {
        Escribir 'La base de datos propia ya existe: se conserva.'
        Start-Service -Name $ServicioBD -ErrorAction SilentlyContinue
        Esperar-BaseDatos
        Escribir "La base de datos responde en el puerto $PuertoBD."
        break
    }
    if (-not (Test-Path (Join-Path $PgDir 'bin\pg_ctl.exe'))) {
        Escribir "Descargando PostgreSQL $PG_VERSION (unos 300 MB)..."
        $zip = Join-Path $env:TEMP $PG_ZIP
        if (-not (Descargar $PG_URLS $zip)) { throw 'No se pudo descargar PostgreSQL. Revisa la conexión a internet.' }
        try {
            $esperado = ((Invoke-WebRequest -Uri $PG_SHA_URL -UseBasicParsing -TimeoutSec 30).Content -split '\s+')[0].Trim().ToLower()
            $real = (Get-FileHash -Path $zip -Algorithm SHA256).Hash.ToLower()
            if ($esperado -and $esperado.Length -eq 64 -and $esperado -ne $real) { Remove-Item $zip -Force; throw 'La descarga de PostgreSQL llegó dañada. Vuelve a intentarlo.' }
            Escribir 'Descarga verificada.'
        } catch { if ($_.Exception.Message -like '*dañada*') { throw }; Escribir 'No se pudo verificar la descarga (se continúa).' }
        Escribir 'Descomprimiendo PostgreSQL...'
        if (Test-Path $PgDir) { Remove-Item $PgDir -Recurse -Force }
        Ejecutar "$env:SystemRoot\System32\tar.exe" @('-xf', $zip, '-C', $App, '--exclude', 'pgsql/pgAdmin*', '--exclude', 'pgsql/doc',
                                                        '--exclude', 'pgsql/StackBuilder', '--exclude', 'pgsql/symbols') 'Descomprimir PostgreSQL'
        Remove-Item $zip -Force -ErrorAction SilentlyContinue
    }
    if (-not (Test-Path (Join-Path $PgDir 'bin\pg_ctl.exe'))) { throw 'PostgreSQL no quedó instalado.' }
    & icacls.exe $PgDir /grant "${SID_NETWORK_SERVICE}:(OI)(CI)RX" | Out-Null

    $reusar = $sec -and (Test-Path (Join-Path $PgData 'PG_VERSION'))
    if ($reusar) {
        Escribir 'Se encontraron los datos de una instalación anterior: se recuperan.'
    } else {
        Escribir 'Creando la base de datos...'
        $superClave = Clave; $appClave = Clave
        if (Test-Path $PgData) {
            $respaldo = "$PgData.anterior-$(Get-Date -Format yyyyMMddHHmmss)"
            Escribir "Había una carpeta de datos incompleta: se guarda como $respaldo"
            Move-Item $PgData $respaldo
        }
        New-Item -ItemType Directory -Force -Path $PgData | Out-Null
        # initdb se quita a sí mismo los permisos de administrador (PostgreSQL no corre como admin),
        # así que el usuario que instala necesita permiso propio en la carpeta mientras se crea.
        $yo = '*' + [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        & icacls.exe $PgData /inheritance:r /grant:r "${SID_SYSTEM}:(OI)(CI)F" "${SID_ADMINS}:(OI)(CI)F" "${SID_NETWORK_SERVICE}:(OI)(CI)F" "${yo}:(OI)(CI)F" | Out-Null
        $pw = Join-Path $env:TEMP ("pg_" + [guid]::NewGuid().ToString('N') + '.txt')
        [System.IO.File]::WriteAllText($pw, $superClave, (New-Object System.Text.UTF8Encoding($false)))
        try {
            Ejecutar (Join-Path $PgDir 'bin\initdb.exe') @('-D', $PgData, '-U', 'postgres', '-E', 'UTF8', '--no-locale', '-A', 'scram-sha-256', "--pwfile=$pw") 'Crear la base de datos'
        } finally {
            Remove-Item $pw -Force -ErrorAction SilentlyContinue
            # Listo: solo el sistema, los administradores y el servicio de la base de datos.
            & icacls.exe $PgData /remove:g $yo /T /C /Q | Out-Null
        }
    }
    Add-Content -Path (Join-Path $PgData 'postgresql.conf') -Value "`r`n# $Producto`r`nport = $PuertoBD`r`nlisten_addresses = 'localhost'`r`n" -Encoding ASCII

    Escribir 'Registrando la base de datos como servicio de Windows...'
    Ejecutar (Join-Path $PgDir 'bin\pg_ctl.exe') @('register', '-N', $ServicioBD, '-U', 'NT AUTHORITY\NetworkService', '-D', $PgData, '-S', 'auto', '-w') 'Registrar servicio de base de datos'
    & sc.exe description $ServicioBD "Base de datos de $Producto" | Out-Null
    & sc.exe failure $ServicioBD reset= 86400 actions= restart/10000/restart/10000/restart/30000 | Out-Null
    Start-Service -Name $ServicioBD
    Start-Sleep -Seconds 3

    if (-not $reusar) {
        $env:PGPASSWORD = $superClave
        $rol = $Id.ToLower()
        Ejecutar (Join-Path $PgDir 'bin\psql.exe') @('-h', '127.0.0.1', '-p', "$PuertoBD", '-U', 'postgres', '-d', 'postgres', '-v', 'ON_ERROR_STOP=1',
                                                     '-c', "CREATE ROLE `"$rol`" LOGIN CREATEDB PASSWORD '$appClave';") 'Crear el usuario de la base de datos'
        Remove-Item Env:\PGPASSWORD
        Guardar-Secretos ([ordered]@{ postgres = $superClave; usuario = $rol; clave = $appClave; admin_passwd = (Clave 32) })
    }
    Proteger-Carpeta $Config
    Esperar-BaseDatos
    Escribir "La base de datos responde en el puerto $PuertoBD."
}

'configuracion' {
    $sec = Leer-Secretos
    if (-not $sec) { throw 'Falta la configuración de la base de datos. Reinstala.' }
    Escribir 'Escribiendo la configuración...'
    $addons = @((Join-Path $App 'app\odoo\addons'), (Join-Path $App 'app\addons'), (Join-Path $App 'app\addons_tienda')) -join ','
    $lineas = @(
        '[options]',
        "addons_path = $addons",
        "data_dir = $(Join-Path $Datos 'datos')",
        'db_host = 127.0.0.1',
        "db_port = $PuertoBD",
        "db_user = $($sec.usuario)",
        "db_password = $($sec.clave)",
        "admin_passwd = $($sec.admin_passwd)",
        'http_interface = ',
        "http_port = $PuertoWeb",
        'list_db = False',
        'proxy_mode = False',
        'server_wide_modules = base,rpc,web,asistente_inicio',
        'default_productivity_apps = False',
        'max_cron_threads = 1'
    )
    [System.IO.File]::WriteAllLines($Conf, [string[]]$lineas, (New-Object System.Text.UTF8Encoding($false)))
    Proteger-Carpeta $Config
}

'servicio' {
    Escribir "Registrando el servicio $Producto..."
    $dir = Join-Path $App 'servicio'
    $exe = Join-Path $dir "$Id.exe"
    $xml = Join-Path $dir "$Id.xml"
    $existe = Get-Service -Name $Id -ErrorAction SilentlyContinue
    if ($existe) {
        if ($existe.Status -ne 'Stopped') { Stop-Service -Name $Id -Force }
        & $exe uninstall 2>&1 | Out-Null
        Start-Sleep -Seconds 2
    }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Copy-Item (Join-Path $App 'componentes\servicio.exe') $exe -Force
    $cfg = @"
<service>
  <id>$Id</id>
  <name>$Producto</name>
  <description>${Producto} - punto de venta. Arranca solo con el equipo.</description>
  <executable>$Python</executable>
  <arguments>"$(Join-Path $App 'app\odoo-bin')" -c "$Conf"</arguments>
  <workingdirectory>$(Join-Path $App 'app')</workingdirectory>
  <startmode>Automatic</startmode>
  <depend>$ServicioBD</depend>
  <onfailure action="restart" delay="10 sec"/>
  <onfailure action="restart" delay="30 sec"/>
  <resetfailure>1 hour</resetfailure>
  <stoptimeout>20 sec</stoptimeout>
  <logpath>$(Join-Path $Datos 'registros')</logpath>
  <log mode="roll-by-size"><sizeThreshold>10240</sizeThreshold><keepFiles>8</keepFiles></log>
</service>
"@
    [System.IO.File]::WriteAllText($xml, $cfg, (New-Object System.Text.UTF8Encoding($false)))
    Ejecutar $exe @('install') 'Registrar el servicio'
    Start-Service -Name $Id

    Escribir 'Esperando a que el programa responda (la primera vez tarda un poco)...'
    $listo = $false
    for ($i = 0; $i -lt 120; $i++) {
        try { Invoke-WebRequest -Uri "http://localhost:$PuertoWeb/web/login" -UseBasicParsing -TimeoutSec 5 -MaximumRedirection 0 -ErrorAction Stop | Out-Null; $listo = $true; break }
        catch { if ($_.Exception.Response) { $listo = $true; break }; Start-Sleep -Seconds 2 }
    }
    if (-not $listo) { throw "El programa no respondió. Revisa los registros en $(Join-Path $Datos 'registros')." }

    # Otras cajas o tabletas del local pueden entrar por la red privada.
    try {
        Get-NetFirewallRule -DisplayName $Producto -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        New-NetFirewallRule -DisplayName $Producto -Direction Inbound -Protocol TCP -LocalPort $PuertoWeb -Profile Private -Action Allow | Out-Null
    } catch { Escribir 'No se pudo abrir el puerto en el firewall (solo afecta a otros equipos del local).' }
}

'modulos' {
    # Solo en actualizaciones: pone al día los módulos de la tienda en cada base de datos existente.
    $sec = Leer-Secretos
    if (-not $sec) { break }
    $env:PGPASSWORD = $sec.clave
    $bases = & (Join-Path $PgDir 'bin\psql.exe') -h 127.0.0.1 -p "$PuertoBD" -U $sec.usuario -d postgres -At -c "SELECT datname FROM pg_database WHERE datdba = (SELECT oid FROM pg_roles WHERE rolname = current_user) AND NOT datistemplate"
    Remove-Item Env:\PGPASSWORD
    $mods = (Get-ChildItem (Join-Path $App 'app\addons_tienda') -Directory | Where-Object { Test-Path (Join-Path $_.FullName '__manifest__.py') } | ForEach-Object { $_.Name }) -join ','
    if (Get-Service -Name $Id -ErrorAction SilentlyContinue) { Stop-Service -Name $Id -Force -ErrorAction SilentlyContinue }
    foreach ($db in ($bases | Where-Object { $_ })) {
        Escribir ("Actualizando la tienda '{0}'..." -f $db)
        Ejecutar $Python @((Join-Path $App 'app\odoo-bin'), '-c', $Conf, '-d', $db, '-i', $mods, '-u', $mods, '--stop-after-init', '--no-http') ("Actualizar " + $db)
    }
}

'tarea' {
    Escribir 'Programando la búsqueda de actualizaciones (cada madrugada y al prender el equipo)...'
    $nombre = "$Producto - actualizaciones"
    $accion = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}"' -f (Join-Path $App 'scripts\actualizar.ps1'))
    $diaria = New-ScheduledTaskTrigger -Daily -At '3:00'
    $inicio = New-ScheduledTaskTrigger -AtStartup
    $inicio.Delay = 'PT10M'
    $quien = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Register-ScheduledTask -TaskName $nombre -Action $accion -Trigger $diaria, $inicio -Principal $quien -Settings $ajustes -Force | Out-Null
}

'registro' {
    $k = "HKLM:\SOFTWARE\$Id"
    New-Item -Path $k -Force | Out-Null
    $info = Get-Content (Join-Path $App 'componentes\version.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $valores = @{ InstallDir = $App; DataDir = $Datos; PuertoWeb = "$PuertoWeb"; PuertoBD = "$PuertoBD"; PythonVersion = $info.python;
                  PgVersion = $PG_VERSION; Version = $info.version; Motor = $info.motor; Librerias = $info.librerias
                  Tarea = "$Producto - actualizaciones" }
    foreach ($n in $valores.Keys) { Set-ItemProperty -Path $k -Name $n -Value $valores[$n] }
    # Instalaciones hechas con el instalador anterior quedaron en la parte de 32 bits del registro.
    Remove-Item -Path "HKLM:\SOFTWARE\WOW6432Node\$Id" -Recurse -Force -ErrorAction SilentlyContinue
    Escribir 'Instalación registrada.'
}
}
exit 0
} catch {
    Escribir "ERROR: $($_.Exception.Message)"
    exit 1
}
