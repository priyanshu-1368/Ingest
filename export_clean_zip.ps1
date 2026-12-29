param(
    [string]$OutputZip = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $OutputZip) {
    $Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $OutputZip = Join-Path $Root "Ingest-clean-$Stamp.zip"
}

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ExcludeDirNames = @("__pycache__", "logs", "dist", "build", ".git", "data")
$ExcludeFileNames = @("cookies.txt", "settings.json", ".env")
$ExcludeExtensions = @(".pyc", ".pyo", ".zip", ".gz")

function Test-ExcludedPath {
    param([string]$RelPath)
    $Norm = $RelPath.Replace("\", "/")
    $Parts = $Norm.Split("/")
    if ($Parts.Length -gt 1) {
        foreach ($Part in $Parts[0..($Parts.Length - 2)]) {
            if ($ExcludeDirNames -contains $Part) { return $true }
            if ($Part -like ".ingest_tmp_*") { return $true }
        }
    }
    $FileName = $Parts[-1]
    if ($ExcludeFileNames -contains $FileName) { return $true }
    if ($Norm -like "data/*.db*") { return $true }
    $Ext = [System.IO.Path]::GetExtension($FileName).ToLowerInvariant()
    if ($ExcludeExtensions -contains $Ext) { return $true }
    return $false
}

if (Test-Path -LiteralPath $OutputZip) {
    Remove-Item -LiteralPath $OutputZip -Force
}

$OutFull = [System.IO.Path]::GetFullPath($OutputZip)
$RootFull = [System.IO.Path]::GetFullPath($Root).TrimEnd("\")
$Added = 0

$Zip = [System.IO.Compression.ZipFile]::Open($OutFull, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    $Files = Get-ChildItem -LiteralPath $RootFull -Recurse -File -Force
    foreach ($File in $Files) {
        $Full = [System.IO.Path]::GetFullPath($File.FullName)
        if ($Full -eq $OutFull) { continue }
        $Rel = $Full.Substring($RootFull.Length + 1)
        if (Test-ExcludedPath -RelPath $Rel) { continue }
        $EntryName = $Rel.Replace("\", "/")
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $Zip,
            $Full,
            $EntryName,
            [System.IO.Compression.CompressionLevel]::Optimal
        ) | Out-Null
        $Added++
    }
}
finally {
    $Zip.Dispose()
}

Write-Output "Created clean archive: $OutFull ($Added files)"
