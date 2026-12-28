# Monitor do notebook que roda a coleta (28/12/2026): tomada, bateria e internet, a cada 30 s.
#
# Grava backend/data/host_status.json, que o coletor (container) lê para mandar o aviso no WhatsApp
# (intellisports/services/host_status.py). Não envia nada sozinho e não guarda chave nenhuma.
#
# Eventos: unplugged (saiu da tomada), low (abaixo de 30% fora da tomada), plugged (voltou à tomada) e offline
# (sem internet; gravado quando a internet volta, com início e fim). Guarda os 50 últimos.
#
# Instalação (uma vez, sem administrador): ops/windows/install_host_monitor.ps1

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$file = Join-Path $root 'backend\data\host_status.json'
$lowPercent = 30
$hosts = @(@('1.1.1.1', 443), @('8.8.8.8', 53), @('v3.football.api-sports.io', 443))

function Now-Iso { (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ').Replace('Z', '+00:00') }

function Test-Online {
    foreach ($h in $hosts) {
        $client = New-Object System.Net.Sockets.TcpClient
        try {
            $task = $client.ConnectAsync($h[0], $h[1])
            if ($task.Wait(3000) -and $client.Connected) { return $true }
        } catch {
        } finally {
            $client.Dispose()
        }
    }
    return $false
}

function Read-State {
    if (Test-Path $file) {
        try { return Get-Content $file -Raw -Encoding UTF8 | ConvertFrom-Json } catch { }
    }
    return $null
}

$old = Read-State
$events = New-Object System.Collections.ArrayList
if ($old -and $old.events) { foreach ($e in $old.events) { [void]$events.Add($e) } }
$lastAc = if ($old) { $old.on_ac } else { $null }
$lowSent = if ($old) { [bool]$old.low_sent } else { $false }
$offlineSince = if ($old -and $old.offline_since) { $old.offline_since } else { $null }
$fails = 0

while ($true) {
    $battery = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
    $percent = if ($battery) { [int]$battery.EstimatedChargeRemaining } else { $null }
    # BatteryStatus 1 = descarregando (fora da tomada); sem bateria, considera na tomada.
    $onAc = -not ($battery -and $battery.BatteryStatus -eq 1)
    $now = Now-Iso

    if ($null -ne $lastAc -and $lastAc -ne $onAc) {
        $kind = if ($onAc) { 'plugged' } else { 'unplugged' }
        [void]$events.Add([pscustomobject]@{ kind = $kind; at = $now; percent = $percent })
        if ($onAc) { $lowSent = $false }
    }
    if (-not $onAc -and $null -ne $percent -and $percent -lt $lowPercent -and -not $lowSent) {
        [void]$events.Add([pscustomobject]@{ kind = 'low'; at = $now; percent = $percent })
        $lowSent = $true
    }
    $lastAc = $onAc

    if (Test-Online) {
        if ($offlineSince) {
            [void]$events.Add([pscustomobject]@{ kind = 'offline'; from = $offlineSince; to = $now })
            $offlineSince = $null
        }
        $fails = 0
    } else {
        $fails += 1
        if ($fails -ge 2 -and -not $offlineSince) {
            $offlineSince = (Get-Date).ToUniversalTime().AddSeconds(-30).ToString('yyyy-MM-ddTHH:mm:ss') + '+00:00'
        }
    }

    while ($events.Count -gt 50) { $events.RemoveAt(0) }
    $state = [pscustomobject]@{
        at = $now; on_ac = $onAc; percent = $percent; online = (-not $offlineSince)
        offline_since = $offlineSince; low_sent = $lowSent; events = @($events)
    }
    $tmp = "$file.tmp"
    try {
        $state | ConvertTo-Json -Depth 4 | Set-Content -Path $tmp -Encoding UTF8
        Move-Item -Path $tmp -Destination $file -Force
    } catch { }
    Start-Sleep -Seconds 30
}
