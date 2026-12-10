# Crea (o aggiorna) il collegamento nella cartella Esecuzione automatica di Windows
# che avvia il ponte OpenRGB -> Tuya all'accesso, senza finestra.
#
# Uso:      powershell -ExecutionPolicy Bypass -File .\installa_avvio_automatico.ps1
# Rimuovi:  powershell -ExecutionPolicy Bypass -File .\installa_avvio_automatico.ps1 -Rimuovi

param(
    [switch]$Rimuovi,
    # devices.json resta fuori da OneDrive, perche' contiene la local key
    [string]$DevicesJson = "$env:USERPROFILE\devices.json"
)

$ErrorActionPreference = 'Stop'

$cartellaScript = $PSScriptRoot
$script         = Join-Path $cartellaScript 'tuya_openrgb_bridge.py'
$startup        = [Environment]::GetFolderPath('Startup')
$collegamento   = Join-Path $startup 'Tuya OpenRGB bridge.lnk'

if ($Rimuovi) {
    if (Test-Path $collegamento) {
        Remove-Item $collegamento
        Write-Host "Avvio automatico rimosso."
    } else {
        Write-Host "Nessun avvio automatico da rimuovere."
    }
    return
}

if (-not (Test-Path $script))      { throw "Script non trovato: $script" }
if (-not (Test-Path $DevicesJson)) { throw "devices.json non trovato: $DevicesJson" }

$pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonw) { throw "pythonw.exe non trovato nel PATH." }

$s = (New-Object -ComObject WScript.Shell).CreateShortcut($collegamento)
$s.TargetPath       = $pythonw
$s.Arguments        = "`"$script`" --devices `"$DevicesJson`""
$s.WorkingDirectory = $cartellaScript
$s.WindowStyle      = 7   # ridotta a icona
$s.Description      = 'Ponte OpenRGB (E1.31) -> plafoniera Tuya'
$s.Save()

Write-Host "Avvio automatico creato: $collegamento"
Write-Host "  $pythonw $($s.Arguments)"

# Avvia subito il ponte, se non e' gia' in esecuzione
$attivo = Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
          Where-Object { $_.CommandLine -like '*tuya_openrgb_bridge.py*' }
if ($attivo) {
    Write-Host "Il ponte e' gia' in esecuzione (PID $($attivo.ProcessId -join ', '))."
} else {
    Start-Process -FilePath $pythonw -ArgumentList $s.Arguments -WorkingDirectory $cartellaScript -WindowStyle Hidden
    Write-Host "Ponte avviato."
}
