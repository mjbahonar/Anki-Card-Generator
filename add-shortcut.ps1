# Makes "Anki Card Generator" shortcuts with the program's icon: one in this folder and one in the Start menu.
# Run it through "Add to Start menu.bat". After moving this folder, run it again.
$ErrorActionPreference = 'Stop'
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
& $python -c "import tomlkit, genanki, playwright"
if ($LASTEXITCODE -ne 0) { throw "First run: python -m pip install -r requirements.txt" }

$shell = New-Object -ComObject WScript.Shell
foreach ($folder in $PSScriptRoot, [Environment]::GetFolderPath('Programs')) {
    $path = Join-Path $folder 'Anki Card Generator.lnk'
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $python
    $link.Arguments = '"' + (Join-Path $PSScriptRoot 'main.py') + '" --gui'
    $link.WorkingDirectory = $PSScriptRoot
    $link.IconLocation = (Join-Path $PSScriptRoot 'app\gui\static\app.ico') + ',0'
    $link.Description = 'Make Anki decks from a word list'
    $link.WindowStyle = 7  # The console window starts minimized; closing it closes the program.
    $link.Save()
    Write-Host "Made: $path"
}
