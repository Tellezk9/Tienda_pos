# Busca en la red del local el computador principal de la tienda (el que tiene la base de datos).
#   -Salida <archivo.ini>   deja la lista de tiendas encontradas
#   -Probar <dirección>     revisa si esa dirección es una tienda (sale con 0 si sí)
# Las tiendas se reconocen porque responden en /tienda/descubrir con el id del producto.
param(
    [string]$Id = 'TiendaPos',
    [string]$Salida,
    [string]$Probar,
    [int]$PuertoDesde = 8069,
    [int]$PuertoHasta = 8079
)
$ErrorActionPreference = 'Continue'

function Preguntar([string]$base) {
    try {
        $req = [Net.HttpWebRequest]::Create(($base.TrimEnd('/')) + '/tienda/descubrir')
        $req.Timeout = 2500; $req.ReadWriteTimeout = 2500; $req.Proxy = $null
        $resp = $req.GetResponse()
        $lector = New-Object IO.StreamReader($resp.GetResponseStream(), [Text.Encoding]::UTF8)
        $datos = $lector.ReadToEnd() | ConvertFrom-Json
        $lector.Close(); $resp.Close()
        if ($datos.id -eq $Id) { return $datos }
    } catch { }
    return $null
}

function Escribir-Ini([string]$archivo, [string[]]$lineas) {
    if ($archivo) { [IO.File]::WriteAllText($archivo, (($lineas -join "`r`n") + "`r`n"), [Text.Encoding]::Unicode) }
}

function Limpio([string]$s) { return (($s -replace '[\r\n=\[\]]', ' ').Trim()) }

if ($Probar) {
    $url = $Probar.Trim()
    if ($url -notmatch '^https?://') { $url = 'http://' + $url }
    if ($url -notmatch ':\d+(/|$)') { $url = $url.TrimEnd('/') + ':8069' }
    $d = Preguntar $url
    if ($d) {
        Escribir-Ini $Salida @('[probar]', ('url=' + $url.TrimEnd('/')), ('tienda=' + (Limpio $d.tienda)), ('equipo=' + (Limpio $d.equipo)))
        exit 0
    }
    Escribir-Ini $Salida @('[probar]', ('url=' + $url.TrimEnd('/')))
    exit 1
}

# Redes IPv4 de este equipo (se revisa la parte /24 de cada una: la red normal de un local)
$redes = @()
foreach ($nic in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    if ($nic.OperationalStatus -ne 'Up' -or $nic.NetworkInterfaceType -eq 'Loopback') { continue }
    foreach ($u in $nic.GetIPProperties().UnicastAddresses) {
        if ($u.Address.AddressFamily -ne 'InterNetwork') { continue }
        $ip = $u.Address.ToString()
        if ($ip.StartsWith('127.') -or $ip.StartsWith('169.254.')) { continue }
        $base = ($ip -split '\.')[0..2] -join '.'
        if ($redes -notcontains $base) { $redes += $base }
    }
}

# Puertos abiertos: se prueban todos a la vez, por tandas, con poco tiempo de espera
$candidatos = New-Object System.Collections.Generic.List[string]
$objetivos = foreach ($r in $redes) { foreach ($h in 1..254) { foreach ($p in $PuertoDesde..$PuertoHasta) { "$r.$h`:$p" } } }
$tanda = 400
for ($i = 0; $i -lt $objetivos.Count; $i += $tanda) {
    $pendientes = @()
    foreach ($o in $objetivos[$i..([Math]::Min($i + $tanda, $objetivos.Count) - 1)]) {
        $ip, $p = $o -split ':'
        $c = New-Object Net.Sockets.TcpClient
        $pendientes += [pscustomobject]@{ o = $o; c = $c; t = $c.ConnectAsync($ip, [int]$p) }
    }
    try { [void][Threading.Tasks.Task]::WaitAll(@($pendientes.t), 700) } catch { }
    foreach ($x in $pendientes) {
        if ($x.t.Status -eq 'RanToCompletion' -and $x.c.Connected) { $candidatos.Add($x.o) }
        $x.c.Dispose()
    }
}

# Confirmar cuáles son tiendas, y preferir el nombre del equipo (no cambia si el router reparte otro número)
$lineas = @('[encontrados]')
$n = 0
foreach ($o in $candidatos) {
    $ip, $p = $o -split ':'
    $d = Preguntar "http://$ip`:$p"
    if (-not $d) { continue }
    $n++
    $porNombre = "http://$(([string]$d.equipo).ToLower())`:$p"
    $lineas += "[$n]", ('tienda=' + (Limpio $d.tienda)), ('equipo=' + (Limpio $d.equipo)), ("url=$porNombre"), ("url_ip=http://$ip`:$p")
}
$lineas[0] = "[encontrados]`r`ntotal=$n"
Escribir-Ini $Salida $lineas
Write-Output "Tiendas encontradas: $n"
exit 0
