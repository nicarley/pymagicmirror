param([string]$Target = 'D:\projects\MagicMirror')

$ErrorActionPreference = 'Stop'
$Source = Split-Path $PSScriptRoot -Parent
$Files = @(
    'Main.py', 'web_server.py', 'interface_theme.py', 'app_version.py',
    'widget_manager.py', 'widget_layout.py', 'weather_radar.py',
    'liquid_glass.py', 'glass_weather.py', 'glass_sky.py', 'pyproject.toml'
)
# SHA-256 of upstream files at 1acea35 and a240ebd (Display Studio 26.12.26.1).
# Only CRLF line endings are normalized; all other content must match.
$OriginalHashes = @{
    'Main.py' = @(
        '34875a321fb3cd488769493480e35c6c9a7cb28e2d5c22e21e5053cb55f68d2c'
        'de6aeeecbe7cc0d6908d2d24d950147a4621dd67d21cadc0e956790eb694a69e'
    )
    'web_server.py' = @(
        '831f1395e9ed4efd5401657cf9169ddb6d9660c3b54461bc4ecf2f8e7fec499e'
        '09b866e8598353e66d44b192a4f5b98793ad6b9074cba32b19873d15d2766138'
    )
    'app_version.py' = @(
        'bf87307859f93d479b095ac4dc4b5a065515ffd56bf8ac7c0f7540d365c8810a'
        '3434495ee5f95eb6615c2e569cd7736796c0bb3a0b4e72a9fb91b523bb84fcb1'
    )
    'interface_theme.py' = '60809324ca3b75915b6b28b7cd783c95695d4e4be5c93f871ba94e13078291ad'
    'widget_manager.py' = '783c8fb92ccb1cc0ec153b32fff2e6b736871513848c20eb1c6b155953480a9f'
    'widget_layout.py' = '701eb33af9bbe4b93a51dcafa28f6a754e57e44fdc422fa58fa044c18a8246f4'
    'weather_radar.py' = '4b81cf8c92d0c237f024737f237490b63a11a980f1fb3ff01e99489ad10f2799'
    'pyproject.toml' = '72de8e28dee2ba93848086267fb2d0dc8ac5240653932363fee79259f3bbcd62'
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

if (-not (Test-Path -LiteralPath (Join-Path $Target 'Main.py') -PathType Leaf)) {
    throw "No MagicMirror project found at $Target. Download the project there first."
}
$Target = (Resolve-Path -LiteralPath $Target).ProviderPath

# Check every file before changing anything. Preserve local improvements.
$NeedsUpdate = $false
foreach ($Name in $Files) {
    $NewFile = Join-Path $Source $Name
    $CurrentFile = Join-Path $Target $Name
    if (-not (Test-Path -LiteralPath $NewFile -PathType Leaf)) { throw "Update is missing $Name." }
    $NewHash = Get-SourceHash $NewFile
    if (Test-Path -LiteralPath $CurrentFile) {
        $CurrentHash = Get-SourceHash $CurrentFile
        if ($CurrentHash -eq $NewHash) { continue }
        if ($OriginalHashes[$Name] -notcontains $CurrentHash) {
            throw "$Name contains other changes. The update stopped without replacing any files."
        }
    } elseif ($OriginalHashes.ContainsKey($Name) -and $Name -ne 'interface_theme.py') {
        # The original checkout predates interface_theme.py and all three glass modules.
        throw "The existing project is missing $Name. No files were changed."
    }
    $NeedsUpdate = $true
}
if (-not $NeedsUpdate) { Write-Host 'Display Studio with Liquid Glass is already installed.'; return }

$Backup = Join-Path $Target ('studio-backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 6))
New-Item -ItemType Directory -Path $Backup | Out-Null
$ExistingFiles = @()
foreach ($Name in $Files) {
    $CurrentFile = Join-Path $Target $Name
    if (Test-Path -LiteralPath $CurrentFile) {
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
        } elseif (Test-Path -LiteralPath $CurrentFile) {
            Remove-Item -LiteralPath $CurrentFile
        }
    }
    throw
}
Write-Host "Display Studio with Liquid Glass installed in $Target. Restart MagicMirror to use it."
Write-Host "Previous files are saved in $Backup. Your configuration was not changed."
