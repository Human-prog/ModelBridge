<#
.SYNOPSIS
    Create or remove ModelBridge shortcuts on Windows.

.DESCRIPTION
    Creates real .lnk shortcuts (not .url internet shortcuts, which cannot
    launch a batch file) on the Desktop and in the Start Menu so ModelBridge
    is discoverable through Windows Search.

    The main shortcut runs modelbridge.bat with no arguments, which starts the
    local API and dashboard. A second "ModelBridge CLI" shortcut opens a
    command prompt with the CLI help.

.PARAMETER Root
    Repository root. Defaults to the parent of this script's folder.

.PARAMETER Remove
    Remove the shortcuts instead of creating them.
#>
[CmdletBinding()]
param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath($Root)

$Desktop = [Environment]::GetFolderPath('Desktop')
$Programs = [Environment]::GetFolderPath('Programs')
$StartFolder = Join-Path $Programs 'ModelBridge'
$Bat = Join-Path $Root 'modelbridge.bat'
$Python = Join-Path $Root '.venv\Scripts\python.exe'

$Shortcuts = @(
    @{
        Path        = Join-Path $Desktop 'ModelBridge.lnk'
        Target      = $Bat
        Arguments   = ''
        Description = 'ModelBridge dashboard and local API'
    },
    @{
        Path        = Join-Path $StartFolder 'ModelBridge.lnk'
        Target      = $Bat
        Arguments   = ''
        Description = 'ModelBridge dashboard and local API'
    },
    @{
        Path        = Join-Path $StartFolder 'ModelBridge CLI.lnk'
        Target      = $env:ComSpec
        Arguments   = '/k ""{0}" --help"' -f $Bat
        Description = 'ModelBridge command line interface'
    }
)

$Legacy = @(
    (Join-Path $Desktop 'ModelBridge.url'),
    (Join-Path $StartFolder 'ModelBridge.url')
)

if ($Remove) {
    foreach ($path in ($Shortcuts | ForEach-Object { $_.Path }) + $Legacy) {
        if (Test-Path -LiteralPath $path) {
            Remove-Item -LiteralPath $path -Force
            Write-Host "Removed $path"
        }
    }
    if ((Test-Path -LiteralPath $StartFolder) -and
        -not (Get-ChildItem -LiteralPath $StartFolder -Force | Select-Object -First 1)) {
        Remove-Item -LiteralPath $StartFolder -Force
        Write-Host "Removed $StartFolder"
    }
    return
}

if (-not (Test-Path -LiteralPath $Bat)) {
    throw "modelbridge.bat not found at $Bat"
}
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Virtual environment not found at $Python. Run installer\install.bat first."
}

$Shell = New-Object -ComObject WScript.Shell
foreach ($shortcut in $Shortcuts) {
    $folder = Split-Path -Parent $shortcut.Path
    if (-not (Test-Path -LiteralPath $folder)) {
        New-Item -ItemType Directory -Path $folder | Out-Null
    }
    $link = $Shell.CreateShortcut($shortcut.Path)
    $link.TargetPath = $shortcut.Target
    $link.Arguments = $shortcut.Arguments
    $link.WorkingDirectory = $Root
    $link.Description = $shortcut.Description
    $link.IconLocation = "$Python,0"
    $link.Save()
    Write-Host "Created $($shortcut.Path)"
}

# Remove the old .url shortcuts that pointed at a batch file and could not
# actually launch it.
foreach ($path in $Legacy) {
    if (Test-Path -LiteralPath $path) {
        Remove-Item -LiteralPath $path -Force
        Write-Host "Removed legacy shortcut $path"
    }
}

Write-Host ''
Write-Host 'ModelBridge is now available from the Desktop and Windows Search.'
