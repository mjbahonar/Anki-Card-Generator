# Makes "Anki Card Generator" shortcuts with the program's icon: in this folder and in the Start menu, or in -Folder.
# Run it through "Add to Start menu.bat", or use the switches on the Setup page. After moving this folder, run it again.
param([string]$Folder = '', [string]$Python = '')
$ErrorActionPreference = 'Stop'
if (-not $Python) { $Python = (Get-Command python -CommandType Application | Select-Object -First 1).Source }
$folders = if ($Folder) { , $Folder } else { $PSScriptRoot, [Environment]::GetFolderPath('Programs') }

$shell = New-Object -ComObject WScript.Shell
foreach ($place in $folders) {
    $path = Join-Path $place 'Anki Card Generator.lnk'
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $Python
    $link.Arguments = '"' + (Join-Path $PSScriptRoot 'main.py') + '" --gui'
    $link.WorkingDirectory = $PSScriptRoot
    $link.IconLocation = (Join-Path $PSScriptRoot 'app\gui\static\app.ico') + ',0'
    $link.Description = 'Make Anki decks from a word list'
    $link.WindowStyle = 7  # The console window starts minimized; closing it closes the program.
    $link.Save()
    Write-Host "Made: $path"
}
