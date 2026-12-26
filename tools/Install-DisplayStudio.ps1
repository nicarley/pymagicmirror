param([string]$Target = 'D:\projects\MagicMirror')

$ErrorActionPreference = 'Stop'
$Source = Split-Path $PSScriptRoot -Parent
$Files = @('Main.py', 'web_server.py', 'interface_theme.py', 'app_version.py')
# SHA-256 of the LF files in upstream commit 1acea35ab794f423cad3ffca1d6d46ebdad67a83.
# Only CRLF line endings are normalized; all other content must match.
$OriginalHashes = @{
    'Main.py' = '34875a321fb3cd488769493480e35c6c9a7cb28e2d5c22e21e5053cb55f68d2c'
    'web_server.py' = '831f1395e9ed4efd5401657cf9169ddb6d9660c3b54461bc4ecf2f8e7fec499e'
    'app_version.py' = 'bf87307859f93d479b095ac4dc4b5a065515ffd56bf8ac7c0f7540d365c8810a'
}

function Get-SourceHash([string]$Path) {
    $Utf8 = [System.Text.UTF8Encoding]::new($false, $true)
    $Content = $Utf8.GetString([System.IO.File]::ReadAllBytes($Path)).Replace("`r`n", "`n")
    $Hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        return [System.BitConverter]::ToString($Hasher.ComputeHash($Utf8.GetBytes($Content))).Replace('-', '').ToLowerInvariant()
    } finally {
        $Hasher.Dispose()
    }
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
    $NewHash = Get-SourceHash $NewFile
    if (Test-Path $CurrentFile) {
        $CurrentHash = Get-SourceHash $CurrentFile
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
