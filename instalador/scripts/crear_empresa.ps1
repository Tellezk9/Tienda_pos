# Crea la tienda (base de datos, empresa y usuario del dueño) desde el instalador.
# Usa el mismo asistente que corre en el navegador (/bienvenida), así la lógica es una sola.
#   -Revisar               sale con 3 si la tienda ya existe, 0 si falta crearla
#   -Ini <archivo>         datos que llenó la persona (se borra apenas se lee: trae la contraseña)
#   -Resultado <archivo>   aquí queda estado y mensaje para el instalador
# Códigos de salida: 0 listo · 2 datos con errores · 3 ya existía · 1 falló
param(
    [Parameter(Mandatory = $true)][int]$Puerto,
    [switch]$Revisar,
    [string]$Ini,
    [string]$Resultado,
    [string]$Log
)
$ErrorActionPreference = 'Stop'
$base = "http://127.0.0.1:$Puerto"

function Anotar([string]$t) {
    if ($Log) { Add-Content -Path $Log -Value ("{0} [empresa] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $t) -Encoding UTF8 }
}

function Responder([string]$estado, [string]$mensaje, [string]$usuario = '', [string]$archivo = '') {
    if (-not $Resultado) { return }
    $limpio = { param($s) ($s -replace '[\r\n]+', ' ').Trim() }
    $texto = "[resultado]`r`nestado={0}`r`nmensaje={1}`r`nusuario={2}`r`narchivo={3}`r`n" -f $estado, (& $limpio $mensaje), (& $limpio $usuario), (& $limpio $archivo)
    [IO.File]::WriteAllText($Resultado, $texto, [Text.Encoding]::Unicode)
}

function Pedir([string]$metodo, [string]$ruta, [string]$json = $null) {
    $req = [Net.HttpWebRequest]::Create($base + $ruta)
    $req.Method = $metodo
    $req.AllowAutoRedirect = $false
    $req.Timeout = 60000
    if ($json) {
        $bytes = [Text.Encoding]::UTF8.GetBytes($json)
        $req.ContentType = 'application/json; charset=utf-8'
        $req.ContentLength = $bytes.Length
        $s = $req.GetRequestStream(); $s.Write($bytes, 0, $bytes.Length); $s.Close()
    }
    try { $resp = $req.GetResponse() }
    catch [Net.WebException] {
        if (-not $_.Exception.Response) { throw }
        $resp = $_.Exception.Response
    }
    $lector = New-Object IO.StreamReader($resp.GetResponseStream(), [Text.Encoding]::UTF8)
    $cuerpo = $lector.ReadToEnd(); $lector.Close()
    $r = @{ codigo = [int]$resp.StatusCode; texto = $cuerpo; destino = $resp.Headers['Location'] }
    $resp.Close()
    return $r
}

function Leer-Ini([string]$archivo) {
    $datos = @{}
    foreach ($linea in [IO.File]::ReadAllLines($archivo, [Text.Encoding]::Unicode)) {
        $i = $linea.IndexOf('=')
        if ($i -gt 0 -and -not $linea.StartsWith('[')) { $datos[$linea.Substring(0, $i).Trim()] = $linea.Substring($i + 1) }
    }
    return $datos
}

try {
    # ¿Ya hay tienda? /bienvenida manda a la pantalla de entrar cuando ya existe.
    $r = Pedir 'GET' '/bienvenida'
    if ($r.codigo -ge 300 -and $r.codigo -lt 400) { Anotar 'La tienda ya existía.'; Responder 'ya' 'La tienda ya estaba creada.'; exit 3 }
    if ($Revisar) { exit 0 }

    $d = Leer-Ini $Ini
    Remove-Item $Ini -Force -ErrorAction SilentlyContinue
    $cuerpo = [ordered]@{}
    foreach ($k in 'negocio', 'nit', 'ciudad', 'telefono', 'direccion', 'dueno_nombre', 'dueno_correo', 'dueno_clave', 'dueno_clave2', 'dueno_pin') {
        $cuerpo[$k] = [string]$d[$k]
    }
    $logo = [string]$d['logo']
    if ($logo) {
        if (-not (Test-Path -LiteralPath $logo)) { Responder 'datos' "No encuentro el logo: $logo"; exit 2 }
        $bytes = [IO.File]::ReadAllBytes($logo)
        if ($bytes.Length -gt 2MB) { Responder 'datos' 'El logo pesa más de 2 MB. Usa una imagen más liviana o déjalo vacío.'; exit 2 }
        $cuerpo['logo'] = [Convert]::ToBase64String($bytes)
    }
    Anotar ('Creando la tienda "{0}"...' -f $cuerpo['negocio'])
    $r = Pedir 'POST' '/bienvenida/crear' ($cuerpo | ConvertTo-Json -Compress)
    $cuerpo = $null
    $resp = $null
    if ($r.texto) { try { $resp = $r.texto | ConvertFrom-Json } catch { } }
    if ($r.codigo -eq 422) {
        $errores = @($resp.errores.PSObject.Properties | ForEach-Object { $_.Value })
        Anotar ('Datos con errores: ' + ($errores -join ' / '))
        Responder 'datos' ($errores -join '  ·  ')
        exit 2
    }
    if ($r.codigo -eq 409 -and $resp.error -like '*configurada*') { Responder 'ya' 'La tienda ya estaba creada.'; exit 3 }
    if ($r.codigo -ne 200 -and $r.codigo -ne 409) {
        $m = if ($resp.error) { $resp.error } else { "El servidor respondió $($r.codigo)." }
        Anotar "Falló al iniciar: $m"; Responder 'error' $m; exit 1
    }

    # Esperar a que termine (instala los módulos y configura todo: un par de minutos)
    $ultimo = ''
    $cambio = Get-Date
    $limite = (Get-Date).AddMinutes(20)
    while ((Get-Date) -lt $limite) {
        Start-Sleep -Seconds 3
        try { $e = (Pedir 'GET' '/bienvenida/estado').texto | ConvertFrom-Json } catch { continue }
        if ($e.paso -and $e.paso -ne $ultimo) { $ultimo = $e.paso; $cambio = Get-Date; Anotar $e.paso }
        # Crear la base es lo que más tarda (unos minutos); si nada avanza en 10 minutos, algo está mal.
        if (((Get-Date) - $cambio).TotalMinutes -gt 10 -and -not $e.listo -and -not $e.error) {
            Anotar "Se quedó quieto en: $ultimo"
            Responder 'error' "Se quedó quieto en: $ultimo. Revisa que el servicio de la base de datos esté prendido."
            exit 1
        }
        if ($e.error) { Anotar "Falló: $($e.error)"; Responder 'error' $e.error; exit 1 }
        if ($e.listo) {
            $u = [string]$e.resultado.usuario
            Anotar "Tienda creada. Usuario del dueño: $u"
            Responder 'listo' '' $u ([string]$e.resultado.archivo)
            exit 0
        }
    }
    Anotar 'Se acabó el tiempo de espera.'
    Responder 'error' 'Tardó demasiado. Abre el programa desde el escritorio para ver cómo va.'
    exit 1
} catch {
    Anotar "Error: $($_.Exception.Message)"
    Responder 'error' $_.Exception.Message
    exit 1
}
