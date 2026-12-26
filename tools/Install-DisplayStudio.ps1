param([string]$Target = 'D:\projects\MagicMirror')

$ErrorActionPreference = 'Stop'
$Source = Split-Path $PSScriptRoot -Parent
$Files = @('Main.py', 'web_server.py', 'interface_theme.py')
$OriginalHashes = @{
    'Main.py' = 'd49058453f12f33df02b7762d31662ed88cc8cbef0c64f0ffb0d04aea64c0dc5'
    'web_server.py' = '5459e50f1fe48801eed631cf98d5688f3ed6d46b40c9c369ee4752403798c28c'
}

if (-not (Test-Path (Join-Path $Target 'Main.py') -PathType Leaf)) {
    throw "No MagicMirror project found at $Target. Download the project there first."
}

# Check every file before changing anything. Preserve local improvements.
$NeedsUpdate = $false
foreach ($Name in $Files) {
    $NewFile = Join-Path $Source $Name
    $CurrentFile = Join-Path $Target $Name
    if (-not (Test-Path $NewFile -PathType Leaf)) { throw "Update is missing $Name." }
    $NewHash = (Get-FileHash -LiteralPath $NewFile -Algorithm SHA256).Hash.ToLowerInvariant()
    if (Test-Path $CurrentFile) {
        $CurrentHash = (Get-FileHash -LiteralPath $CurrentFile -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($CurrentHash -eq $NewHash) { continue }
        if (-not $OriginalHashes.ContainsKey($Name) -or $CurrentHash -ne $OriginalHashes[$Name]) {
            throw "$Name contains other changes. The update stopped without replacing any files."
        }
    } elseif ($OriginalHashes.ContainsKey($Name)) {
        throw "The existing project is missing $Name. No files were changed."
    }
    $NeedsUpdate = $true
}
if (-not $NeedsUpdate) { Write-Host 'Display Studio is already installed.'; return }

$Backup = Join-Path $Target ('studio-backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 6))
New-Item -ItemType Directory -Path $Backup | Out-Null
$ExistingFiles = @()
foreach ($Name in $Files) {
    $CurrentFile = Join-Path $Target $Name
    if (Test-Path $CurrentFile) {
        Copy-Item -LiteralPath $CurrentFile -Destination (Join-Path $Backup $Name)
        $ExistingFiles += $Name
    }
}
try {
    foreach ($Name in $Files) {
        Copy-Item -LiteralPath (Join-Path $Source $Name) -Destination (Join-Path $Target $Name) -Force
    }
} catch {
    foreach ($Name in $Files) {
        $CurrentFile = Join-Path $Target $Name
        if ($ExistingFiles -contains $Name) {
            Copy-Item -LiteralPath (Join-Path $Backup $Name) -Destination $CurrentFile -Force
        } elseif (Test-Path $CurrentFile) {
            Remove-Item -LiteralPath $CurrentFile
        }
    }
    throw
}
Write-Host "Display Studio installed in $Target. Restart MagicMirror to use it."
Write-Host "Previous files are saved in $Backup. Your configuration was not changed."
