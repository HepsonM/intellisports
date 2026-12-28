# Instala o monitor do notebook (host_monitor.ps1) como tarefa do Windows: começa no login do usuário, sem janela,
# e reinicia se cair. Não precisa de administrador. Rodar de novo só substitui a tarefa.
#
#   powershell -ExecutionPolicy Bypass -File "ops\windows\install_host_monitor.ps1"
#   Unregister-ScheduledTask -TaskName "IntelliSports host monitor" -Confirm:$false    # para remover

$script = Join-Path $PSScriptRoot 'host_monitor.ps1'
$arguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -Hidden
Register-ScheduledTask -TaskName 'IntelliSports host monitor' -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Tomada, bateria e internet do notebook da coleta (IntelliSports).' -Force | Out-Null
Start-ScheduledTask -TaskName 'IntelliSports host monitor'
Write-Output 'Monitor instalado e iniciado.'
