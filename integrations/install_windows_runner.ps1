<#
.SYNOPSIS
  Start the Gotham runner hidden every time you sign in to Windows.

.DESCRIPTION
  Registers a scheduled task, "Gotham Runner", that runs integrations/gotham_runner.py with
  pythonw (no window) when you sign in. The runner runs as you, so it uses your signed-in
  Copilot CLI and the agents linked into ~/.copilot/agents. If Gotham is not up yet, it keeps
  trying every few seconds. Its output goes to the log file.

.EXAMPLE
  .\integrations\install_windows_runner.ps1 -Url http://127.0.0.1:2386 -Vault D:\Notes\MyVault -Start
.EXAMPLE
  .\integrations\install_windows_runner.ps1 -Uninstall
#>
param(
    [string]$Url = "http://127.0.0.1:8000",
    [string]$Vault,
    [string]$Log = (Join-Path $HOME ".gotham\runner.log"),
    [string]$Python = "py",
    [string]$PythonVersion = "3",
    [string]$TaskName = "Gotham Runner",
    [switch]$Start,
    [switch]$Uninstall
)
$ErrorActionPreference = "Stop"

if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Removed the '$TaskName' task. A runner that is still running stops when you sign out, or end pythonw.exe in Task Manager."
    } else {
        Write-Host "There is no '$TaskName' task."
    }
    return
}

if (-not $Vault) { throw "Give the vault folder: -Vault D:\path\to\your\vault" }
if (-not (Test-Path -LiteralPath $Vault -PathType Container)) { throw "Vault folder not found: $Vault" }
if (-not (Get-Command copilot -ErrorAction SilentlyContinue)) {
    Write-Warning "The copilot command is not on PATH. Install GitHub Copilot CLI, or crew steps will fail."
}

$runner = Join-Path $PSScriptRoot "gotham_runner.py"
$exe = & $Python "-$PythonVersion" -c "import sys; print(sys.executable)"
if ($LASTEXITCODE -ne 0 -or -not $exe) { throw "Could not find Python $PythonVersion with '$Python'." }
$pythonw = Join-Path (Split-Path $exe) "pythonw.exe"
if (-not (Test-Path -LiteralPath $pythonw)) { throw "pythonw.exe not found next to $exe" }

$arguments = "`"$runner`" --url $Url --vault `"$Vault`" --log `"$Log`""
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory (Split-Path $PSScriptRoot)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description "Runs Gotham OS crew steps with Copilot CLI ($Url, vault $Vault). Log: $Log" -Force | Out-Null
Write-Host "Registered '$TaskName': starts at sign-in, hidden. Log: $Log"

if ($Start) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host "Started it now."
}
