# Abre la caja en una ventana propia. Si el computador principal cambió de dirección
# (por ejemplo, el router le dio otro número), lo vuelve a buscar en la red y lo recuerda.
param([string]$Producto = 'Tienda Pos', [string]$Id = 'TiendaPos')
$ErrorActionPreference = 'Continue'
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$ini = Join-Path $env:ProgramData "$Producto Caja\caja.ini"

function Leer([string]$archivo) {
    $d = @{}
    if (Test-Path $archivo) {
        foreach ($l in [IO.File]::ReadAllLines($archivo, [Text.Encoding]::Unicode)) {
            $i = $l.IndexOf('='); if ($i -gt 0 -and -not $l.StartsWith('[')) { $d[$l.Substring(0, $i)] = $l.Substring($i + 1) }
        }
    }
    return $d
}
function Responde([string]$url) {
    if (-not $url) { return $false }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $aqui 'buscar_principal.ps1') -Id $Id -Probar $url | Out-Null
    return ($LASTEXITCODE -eq 0)
}
function Aviso([string]$texto, [string]$botones = 'OK') {
    Add-Type -AssemblyName System.Windows.Forms
    return [System.Windows.Forms.MessageBox]::Show($texto, $Producto, $botones, 'Warning')
}

$cfg = Leer $ini
$url = $null
foreach ($u in @($cfg['url'], $cfg['url_ip'])) { if (Responde $u) { $url = $u; break } }

if (-not $url) {
    # Buscar otra vez en la red, prefiriendo la misma tienda
    $tmp = Join-Path $env:TEMP "$Id-buscar.ini"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $aqui 'buscar_principal.ps1') -Id $Id -Salida $tmp | Out-Null
    $todo = [IO.File]::ReadAllLines($tmp, [Text.Encoding]::Unicode) -join "`n"
    Remove-Item $tmp -ErrorAction SilentlyContinue
    $bloques = $todo -split '\n\[\d+\]\n' | Select-Object -Skip 1
    $elegido = $null
    foreach ($b in $bloques) {
        $d = @{}; foreach ($l in ($b -split '\n')) { $i = $l.IndexOf('='); if ($i -gt 0) { $d[$l.Substring(0, $i)] = $l.Substring($i + 1).Trim() } }
        if (-not $elegido -or $d['tienda'] -eq $cfg['tienda']) { $elegido = $d }
        if ($d['tienda'] -eq $cfg['tienda']) { break }
    }
    if ($elegido) {
        foreach ($u in @($elegido['url'], $elegido['url_ip'])) { if (Responde $u) { $url = $u; break } }
        if ($url) {
            $texto = "[caja]`r`nurl={0}`r`nurl_ip={1}`r`ntienda={2}`r`n" -f $elegido['url'], $elegido['url_ip'], $elegido['tienda']
            try { [IO.File]::WriteAllText($ini, $texto, [Text.Encoding]::Unicode) } catch { }
        }
    }
}

if (-not $url) {
    $r = Aviso ("No encuentro el computador principal de la tienda.`r`n`r`nRevisa que esté prendido y que este equipo esté en la misma red (Wi-Fi o cable).`r`n`r`n¿Abrir de todas formas con la última dirección conocida?`r`n" + $cfg['url']) 'YesNo'
    if ($r -ne 'Yes' -or -not $cfg['url']) { exit 1 }
    $url = $cfg['url']
}

# Ventana propia (sin barra del navegador) con Edge; si no hay Edge, el navegador de siempre.
$edge = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe' -ErrorAction SilentlyContinue).'(default)'
if (-not $edge) { $edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1 }
$destino = $url.TrimEnd('/') + '/odoo'
if ($edge) { Start-Process -FilePath $edge -ArgumentList "--app=$destino" }
else { Start-Process $destino }
