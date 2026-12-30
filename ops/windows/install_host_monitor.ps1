# Instala o monitor do notebook (host_monitor.ps1) como tarefa do Windows: começa no login do usuário, sem janela,
# e reinicia se cair. Não precisa de administrador. Rodar de novo só substitui a tarefa.
#
# Gatilho a cada 15 min (30/12/2026): em 28/12 o Windows fechou a tarefa (código 0xC000013A) e ela ficou parada até o
# login seguinte; a repetição religa o monitor se ele tiver parado. Com MultipleInstances IgnoreNew, se já estiver
# rodando, o disparo é ignorado (nunca abre uma segunda cópia).
#
#   powershell -ExecutionPolicy Bypass -File "ops\windows\install_host_monitor.ps1"
#   Unregister-ScheduledTask -TaskName "IntelliSports host monitor" -Confirm:$false    # para remover

$script = Join-Path $PSScriptRoot 'host_monitor.ps1'
$arguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$every15 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$trigger = @($logon, $every15)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -Hidden `
    -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'IntelliSports host monitor' -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Tomada, bateria e internet do notebook da coleta (IntelliSports).' -Force | Out-Null
Start-ScheduledTask -TaskName 'IntelliSports host monitor'
Write-Output 'Monitor instalado e iniciado.'
