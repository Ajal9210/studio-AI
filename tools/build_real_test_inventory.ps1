[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$OutputRoot,
    [Parameter(Mandatory=$true)][string]$InventoryPath,
    [Parameter(Mandatory=$true)][string[]]$MediaFiles,
    [string]$FFprobeExe = (Join-Path $PSScriptRoot '..\tools\ffmpeg\bin\ffprobe.exe')
)

$ErrorActionPreference = 'Stop'
$AllowedExtensions = @('.mp4', '.mov', '.m4v', '.avi', '.mkv', '.mts', '.m2ts', '.wav', '.mp3', '.aac', '.m4a', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.heic')

function Get-FullPath {
    param([string]$Value)
    $full = [System.IO.Path]::GetFullPath($Value)
    $root = [System.IO.Path]::GetPathRoot($full)
    if ($full.Length -gt $root.Length) {
        $full = $full.TrimEnd([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
    }
    return $full
}

function Test-ChildPath {
    param([string]$Parent, [string]$Candidate)
    $prefix = Get-FullPath $Parent
    if ($prefix -ne [System.IO.Path]::GetPathRoot($prefix)) {
        $prefix += [System.IO.Path]::DirectorySeparatorChar
    }
    return (Get-FullPath $Candidate).StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)
}

function Get-Sha256 {
    param([string]$LiteralPath)
    return (Get-FileHash -LiteralPath $LiteralPath -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Assert-NoReparsePath {
    param([string]$Root, [string]$Candidate)
    $rootFull = Get-FullPath $Root
    $cursor = Get-FullPath $Candidate
    if ($cursor -ne $rootFull -and -not (Test-ChildPath $rootFull $cursor)) {
        throw "Path is not contained by its expected root: $Candidate"
    }
    while ($true) {
        $node = Get-Item -LiteralPath $cursor -Force
        if (($node.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "Reparse point/junction rejected in protected path: $cursor"
        }
        if ($cursor -eq $rootFull) { break }
        $cursor = Split-Path -Parent $cursor
    }
}

$source = Get-FullPath $SourceRoot
$output = Get-FullPath $OutputRoot
$inventory = [System.IO.Path]::GetFullPath($InventoryPath)
$ffprobe = [System.IO.Path]::GetFullPath($FFprobeExe)

if (-not (Test-Path -LiteralPath $source -PathType Container)) { throw "Staged source root not found: $source" }
if (-not (Test-Path -LiteralPath $output -PathType Container)) { throw "Output root not found: $output" }
Assert-NoReparsePath -Root $source -Candidate $source
Assert-NoReparsePath -Root $output -Candidate $output
if ($source -eq $output -or (Test-ChildPath $source $output) -or (Test-ChildPath $output $source)) {
    throw 'SourceRoot and OutputRoot must be separate, non-overlapping folders.'
}
if (-not (Test-ChildPath $output $inventory)) { throw 'InventoryPath must be inside OutputRoot.' }
if (Test-Path -LiteralPath $inventory) { throw "Inventory already exists; refusing to overwrite: $inventory" }
if (-not (Test-Path -LiteralPath $ffprobe -PathType Leaf)) { throw "Pinned FFprobe executable not found: $ffprobe" }

$lockPath = Join-Path (Split-Path -Parent (Split-Path -Parent $ffprobe)) 'VERSION.lock'
if (-not (Test-Path -LiteralPath $lockPath -PathType Leaf)) { throw "FFmpeg pin manifest not found: $lockPath" }
$lockText = Get-Content -LiteralPath $lockPath -Raw
$match = [regex]::Match($lockText, '(?ms)^\s*ffprobe\.exe:\s*\r?\n\s*size:\s*(\d+)\s*\r?\n\s*sha256:\s*([0-9a-f]{64})')
if (-not $match.Success) { throw 'Could not read ffprobe.exe size/hash from VERSION.lock.' }
$expectedSize = [int64]$match.Groups[1].Value
$expectedHash = $match.Groups[2].Value.ToLowerInvariant()
$actualSize = (Get-Item -LiteralPath $ffprobe).Length
$actualHash = Get-Sha256 $ffprobe
if ($actualSize -ne $expectedSize -or $actualHash -ne $expectedHash) {
    throw 'FFprobe does not match tools/ffmpeg/VERSION.lock. No inventory was generated.'
}

if (-not $MediaFiles -or $MediaFiles.Count -eq 0) { throw 'Provide an explicit list of staged relative media paths.' }
$seen = @{}
$files = @()
foreach ($relative in $MediaFiles) {
    if ([System.IO.Path]::IsPathRooted($relative)) { throw "MediaFiles entries must be relative: $relative" }
    $target = [System.IO.Path]::GetFullPath((Join-Path $source $relative))
    if (-not (Test-ChildPath $source $target)) { throw "Media path escapes staged source root: $relative" }
    if (-not (Test-Path -LiteralPath $target -PathType Leaf)) { throw "Staged media file not found: $relative" }
    Assert-NoReparsePath -Root $source -Candidate $target
    $item = Get-Item -LiteralPath $target -Force
    if ($AllowedExtensions -notcontains $item.Extension.ToLowerInvariant()) { throw "Unsupported media extension: $relative" }
    $key = $relative.Replace('\','/').ToLowerInvariant()
    if ($seen.ContainsKey($key)) { throw "Duplicate media selection: $relative" }
    $seen[$key] = $true

    $beforeHash = Get-Sha256 $target
    $ffprobeArgs = @('-v','error','-show_format','-show_streams','-of','json',$target)
    $raw = & $ffprobe @ffprobeArgs
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) { throw "FFprobe failed for $relative (exit $exitCode). No inventory published." }
    $jsonText = ($raw | Out-String).Trim()
    try { $probe = $jsonText | ConvertFrom-Json } catch { throw "FFprobe returned invalid JSON for $relative." }
    if ($null -eq $probe.format -or $null -eq $probe.streams) { throw "FFprobe metadata incomplete for $relative." }
    $afterHash = Get-Sha256 $target
    if ($beforeHash -ne $afterHash) { throw "Staged media changed during probing: $relative" }

    $files += [pscustomobject]@{
        source_relative_path = $relative.Replace('\','/')
        format = $probe.format
        streams = @($probe.streams)
    }
    Write-Host ("PROBED + HASH-VERIFIED  {0}" -f $relative) -ForegroundColor Green
}

$report = [pscustomobject]@{
    report_type = 'READ_ONLY_MEDIA_TECHNICAL_INVENTORY'
    created_local = [DateTimeOffset]::Now.ToString('o')
    source_root = $source
    files_found = $files.Count
    files = $files
}
$parent = Split-Path -Parent $inventory
if (-not (Test-Path -LiteralPath $parent -PathType Container)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
$report | ConvertTo-Json -Depth 14 | Set-Content -LiteralPath $inventory -Encoding UTF8
Write-Host ''
Write-Host ("FFPROBE INVENTORY READY: {0} files" -f $files.Count) -ForegroundColor Green
Write-Host ("Inventory: {0}" -f $inventory)
Write-Host 'Only the staged copies were probed. Source media was not written.'
