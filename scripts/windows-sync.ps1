param(
    [ValidateSet('Preview','Install','Status','Run','Disable')]
    [string]$Action = 'Status',
    [ValidateRange(10,1440)]
    [int]$IntervalMinutes = 30,
    [string]$PythonWindowless = 'E:\Python\Anaconda\envs\Fuellytics\pythonw.exe'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$taskName = 'FuellyticsSync'
$workerScript = Join-Path $PSScriptRoot 'sync_worker.py'
$taskArguments = '"' + $workerScript + '"'
$description = "Fuellytics: refresh official fuel prices and local recap every $IntervalMinutes minutes (Anaconda Fuellytics + RobCore PostgreSQL)."
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing -and ($existing.Description -notlike 'Fuellytics:*' -or $existing.Actions.Count -ne 1 -or $existing.Actions[0].Execute -ne $pythonWindowless -or $existing.Actions[0].Arguments -ne $taskArguments)) {
    throw 'An unrelated or differently configured task has this name; refusing to change it.'
}
if ($Action -in @('Preview','Install')) {
    if (-not (Test-Path -LiteralPath $pythonWindowless)) { throw 'Anaconda Fuellytics pythonw.exe is missing.' }
    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot '.private\robcore.runtime.json'))) { throw 'RobCore runtime handoff is missing.' }
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $taskAction = New-ScheduledTaskAction -Execute $pythonWindowless -Argument $taskArguments -WorkingDirectory $projectRoot
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes($IntervalMinutes) -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $definition = New-ScheduledTask -Action $taskAction -Trigger $trigger -Principal $principal -Settings $settings -Description $description
    $preview = Join-Path $projectRoot '.private\fuellytics-sync-task.xml'
    $definition | Export-Clixml -LiteralPath (Join-Path $projectRoot '.private\fuellytics-sync-definition.clixml')
    if ($Action -eq 'Preview') {
        [pscustomobject]@{Name=$taskName;Execute=$pythonWindowless;Arguments=$taskArguments;WorkingDirectory=$projectRoot;Interval="PT${IntervalMinutes}M";Principal=$identity;RunLevel='Limited';LogonType='Interactive';ConsoleWindow=$false;TimeLimit='PT10M'} | ConvertTo-Json
        exit 0
    }
    Register-ScheduledTask -TaskName $taskName -InputObject $definition -Force | Out-Null
    Export-ScheduledTask -TaskName $taskName | Set-Content -LiteralPath $preview -Encoding Unicode
} elseif ($Action -eq 'Run') {
    if (-not $existing) { throw 'Fuellytics sync task is not installed.' }
    Start-ScheduledTask -TaskName $taskName
} elseif ($Action -eq 'Disable') {
    if ($existing) { Disable-ScheduledTask -TaskName $taskName | Out-Null }
}
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($task) {
    $info = Get-ScheduledTaskInfo -TaskName $taskName
    [pscustomobject]@{Name=$task.TaskName;State=[string]$task.State;Interval=$task.Triggers[0].Repetition.Interval;LastRunTime=$info.LastRunTime.ToString('o');NextRunTime=$info.NextRunTime.ToString('o');LastTaskResult=$info.LastTaskResult;Execute=$task.Actions[0].Execute;RunLevel=[string]$task.Principal.RunLevel;LogonType=[string]$task.Principal.LogonType} | ConvertTo-Json
} else {
    [pscustomobject]@{Name=$taskName;State='NotInstalled'} | ConvertTo-Json
}
