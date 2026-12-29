param(
    [switch]$BundleTools,
    [string]$DeployDir = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $RepoRoot

Write-Output "=== Ingest Portable Build ==="

# Verify PyInstaller is installed in active Python environment
python -m PyInstaller --version
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller not found. Install dev dependencies via: pip install -r packaging\requirements-dev.txt"
}

$SpecPath = Join-Path $PSScriptRoot "Ingest.spec"
$BuildDir = Join-Path $RepoRoot "build"
$DistRoot = Join-Path $RepoRoot "dist"
$DistAppDir = Join-Path $DistRoot "Ingest"

if (Test-Path -LiteralPath $BuildDir) {
    Remove-Item -LiteralPath $BuildDir -Recurse -Force
}
if (Test-Path -LiteralPath $DistAppDir) {
    Remove-Item -LiteralPath $DistAppDir -Recurse -Force
}

python -m PyInstaller $SpecPath --noconfirm --distpath $DistRoot --workpath $BuildDir
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$BinDir = Join-Path $DistAppDir "bin"
New-Item -ItemType Directory -Path $BinDir -Force | Out-Null

# Ensure zero personal runtime files exist inside dist\Ingest
foreach ($Rel in @("settings.json", "cookies.txt", "data", "logs")) {
    $Target = Join-Path $DistAppDir $Rel
    if (Test-Path -LiteralPath $Target) {
        Remove-Item -LiteralPath $Target -Recurse -Force
    }
}

$ToolStatus = @()

function Resolve-StandaloneTool {
    param(
        [string]$ToolName,
        [switch]$SkipPythonShims
    )
    $Paths = @()
    try {
        $Raw = & where.exe $ToolName 2>$null
        if ($Raw) {
            $Paths = @($Raw)
        }
    }
    catch {}
    foreach ($P in $Paths) {
        $Trimmed = $P.Trim()
        if (-not $Trimmed -or -not (Test-Path -LiteralPath $Trimmed)) { continue }
        if ($SkipPythonShims) {
            # Skip pip/Python Scripts launcher shims (require Python env on target PC)
            if ($Trimmed -match "\\Python\d*\\Scripts\\") { continue }
            $Size = (Get-Item -LiteralPath $Trimmed).Length
            if ($Size -lt 2097152) { continue }
        }
        return $Trimmed
    }
    return $null
}

$Tools = @(
    @{ Name = "ffmpeg"; SkipShims = $false },
    @{ Name = "ffprobe"; SkipShims = $false },
    @{ Name = "deno"; SkipShims = $false },
    @{ Name = "yt-dlp"; SkipShims = $true }
)

foreach ($T in $Tools) {
    $ExeName = "$($T.Name).exe"
    $Src = Resolve-StandaloneTool -ToolName $T.Name -SkipPythonShims:$T.SkipShims
    if ($BundleTools -and $Src) {
        Copy-Item -LiteralPath $Src -Destination (Join-Path $BinDir $ExeName) -Force
        $ToolStatus += "  [BUNDLED] $ExeName <- $Src"
    }
    elseif ($Src) {
        $ToolStatus += "  [PATH]    $ExeName (found at $Src; pass -BundleTools to copy)"
    }
    else {
        $ToolStatus += "  [MISSING] $ExeName (install on target PC or place in bin\)"
    }
}

$ExePath = Join-Path $DistAppDir "Ingest.exe"
if (-not (Test-Path -LiteralPath $ExePath)) {
    throw "Build completed without creating $ExePath"
}

$TotalBytes = (Get-ChildItem -LiteralPath $DistAppDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
$SizeMB = [Math]::Round($TotalBytes / 1MB, 2)

Write-Output ""
Write-Output "Build OK: $ExePath ($SizeMB MB total)"
Write-Output "Tool status:"
$ToolStatus | ForEach-Object { Write-Output $_ }

if ($DeployDir) {
    $DeployFull = [System.IO.Path]::GetFullPath($DeployDir)
    Write-Output ""
    Write-Output "=== Data-Safe Portable Deploy (with Rollback) -> $DeployFull ==="
    if (-not (Test-Path -LiteralPath $DeployFull)) {
        New-Item -ItemType Directory -Path $DeployFull -Force | Out-Null
    }

    $DeployExe = Join-Path $DeployFull "Ingest.exe"
    $DeployInternal = Join-Path $DeployFull "_internal"
    $DeployBin = Join-Path $DeployFull "bin"

    # Create pre-deploy backup snapshot of existing binaries and user data
    $BackupStamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $BackupRoot = Join-Path ([System.IO.Path]::GetTempPath()) "ingest-deploy-backup-$BackupStamp-$PID"
    New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null
    $BackedUpItems = @()
    foreach ($ItemName in @("Ingest.exe", "_internal", "data", "logs", "settings.json", "cookies.txt")) {
        $SrcItem = Join-Path $DeployFull $ItemName
        if (Test-Path -LiteralPath $SrcItem) {
            Copy-Item -LiteralPath $SrcItem -Destination (Join-Path $BackupRoot $ItemName) -Recurse -Force
            $BackedUpItems += $ItemName
        }
    }
    if ($BackedUpItems.Count -gt 0) {
        Write-Output ("  [BACKUP]  Snapshot saved for: " + ($BackedUpItems -join ", "))
    }

    try {
        # Replace ONLY Ingest.exe and _internal\ — NEVER touch data\, logs\, settings.json, or cookies.txt
        if (Test-Path -LiteralPath $DeployInternal) {
            Remove-Item -LiteralPath $DeployInternal -Recurse -Force
        }
        Copy-Item -LiteralPath $ExePath -Destination $DeployExe -Force
        Copy-Item -LiteralPath (Join-Path $DistAppDir "_internal") -Destination $DeployInternal -Recurse -Force

        if (-not (Test-Path -LiteralPath $DeployBin)) {
            New-Item -ItemType Directory -Path $DeployBin -Force | Out-Null
        }
        if ($BundleTools) {
            Get-ChildItem -LiteralPath $BinDir -File | ForEach-Object {
                Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $DeployBin $_.Name) -Force
            }
            Write-Output "  [UPDATED] Ingest.exe, _internal\, bin\"
        }
        else {
            Write-Output "  [UPDATED] Ingest.exe, _internal\ (existing bin\ preserved)"
        }

        if (-not (Test-Path -LiteralPath $DeployExe)) {
            throw "Post-deploy verification failed: $DeployExe is missing."
        }
        Write-Output "  [KEPT]    Existing data\, logs\, settings.json, cookies.txt untouched"

        # Clean up temporary backup snapshot only after verified success
        if (Test-Path -LiteralPath $BackupRoot) {
            Remove-Item -LiteralPath $BackupRoot -Recurse -Force -ErrorAction SilentlyContinue
        }

        $DeployBytes = (Get-ChildItem -LiteralPath $DeployFull -Recurse -File | Measure-Object -Property Length -Sum).Sum
        $DeploySizeMB = [Math]::Round($DeployBytes / 1MB, 2)
        Write-Output "Deploy OK: $DeployExe ($DeploySizeMB MB total)"
    }
    catch {
        $DeployErr = $_.Exception.Message
        Write-Error "Deploy failed ($DeployErr). Rolling back previous snapshot..." -ErrorAction Continue
        foreach ($ItemName in $BackedUpItems) {
            $BkItem = Join-Path $BackupRoot $ItemName
            $DstItem = Join-Path $DeployFull $ItemName
            if (Test-Path -LiteralPath $BkItem) {
                if (Test-Path -LiteralPath $DstItem) {
                    Remove-Item -LiteralPath $DstItem -Recurse -Force -ErrorAction SilentlyContinue
                }
                Copy-Item -LiteralPath $BkItem -Destination $DstItem -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
        if (Test-Path -LiteralPath $BackupRoot) {
            Remove-Item -LiteralPath $BackupRoot -Recurse -Force -ErrorAction SilentlyContinue
        }
        throw "Portable deploy aborted and rolled back: $DeployErr"
    }
}
