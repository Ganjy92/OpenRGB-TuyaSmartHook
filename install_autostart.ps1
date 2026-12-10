# Creates (or updates) the shortcut in the Windows Startup folder that
# launches the OpenRGB -> Tuya bridge at logon, without a window.
#
# Usage:   powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1
# Remove:  powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1 -Remove

param(
    [switch]$Remove,
    # keep devices.json outside synced folders (e.g. OneDrive): it contains the local key
    [string]$DevicesJson = "$env:USERPROFILE\devices.json"
)

$ErrorActionPreference = 'Stop'

$scriptDir = $PSScriptRoot
$script    = Join-Path $scriptDir 'tuya_openrgb_bridge.py'
$startup   = [Environment]::GetFolderPath('Startup')
$shortcut  = Join-Path $startup 'Tuya OpenRGB bridge.lnk'

if ($Remove) {
    if (Test-Path $shortcut) {
        Remove-Item $shortcut
        Write-Host "Autostart removed."
    } else {
        Write-Host "No autostart to remove."
    }
    return
}

if (-not (Test-Path $script))      { throw "Script not found: $script" }
if (-not (Test-Path $DevicesJson)) { throw "devices.json not found: $DevicesJson" }

$pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonw) { throw "pythonw.exe not found in PATH." }

$s = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
$s.TargetPath       = $pythonw
$s.Arguments        = "`"$script`" --devices `"$DevicesJson`""
$s.WorkingDirectory = $scriptDir
$s.WindowStyle      = 7   # minimized
$s.Description      = 'OpenRGB (E1.31) -> Tuya bridge'
$s.Save()

Write-Host "Autostart created: $shortcut"
Write-Host "  $pythonw $($s.Arguments)"

# Start the bridge now, unless it is already running
$running = Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
           Where-Object { $_.CommandLine -like '*tuya_openrgb_bridge.py*' }
if ($running) {
    Write-Host "The bridge is already running (PID $($running.ProcessId -join ', '))."
} else {
    Start-Process -FilePath $pythonw -ArgumentList $s.Arguments -WorkingDirectory $scriptDir -WindowStyle Hidden
    Write-Host "Bridge started."
}
