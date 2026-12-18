# Creates a "File Converter" shortcut on the desktop, and the same in the
# right-click "Send to" menu, so you can select files in Explorer and choose
# Send to > File Converter. Dropping files on the desktop icon works too.
# Double-click "Create Desktop Shortcut.bat" to run this.
# Run it again if you ever move the program folder.

$ErrorActionPreference = 'Stop'
$appFolder = Split-Path -Parent $MyInvocation.MyCommand.Path

# Finds Python, or offers to install it when it is missing.
$pythonw = & (Join-Path $appFolder 'tools\ensure_python.ps1') | Select-Object -Last 1
if (-not $pythonw) {
    Read-Host 'Press Enter to close'
    exit 1
}

$shell = New-Object -ComObject WScript.Shell
$icon = Join-Path $appFolder 'icon.ico'
$places = @(
    [Environment]::GetFolderPath('Desktop'),
    [Environment]::GetFolderPath('SendTo')
)
foreach ($folder in $places) {
    $path = Join-Path $folder 'File Converter.lnk'
    $shortcut = $shell.CreateShortcut($path)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = '"' + (Join-Path $appFolder 'FileConverter.pyw') + '"'
    $shortcut.WorkingDirectory = $appFolder
    $shortcut.Description = 'File Converter: convert audio, video, pictures and documents'
    if (Test-Path $icon) { $shortcut.IconLocation = "$icon,0" }
    $shortcut.Save()
    Write-Host "Shortcut created: $path"
}

# Windows caches icons; ask it to reload them so the new icon shows.
try { & "$env:windir\System32\ie4uinit.exe" -show } catch { }

Write-Host "It starts the program from: $appFolder"
Read-Host 'Press Enter to close'
