[CmdletBinding()]
param(
    [ValidateSet('Preflight','Stage','Verify')]
    [string]$Action = 'Preflight',

    [string]$SourceRoot,
    [string]$StageRoot,
    [string[]]$MediaFiles,
    [string]$ManifestPath,
    [string]$ProtectedProject,

    [string]$PremiereExe = (Join-Path $env:ProgramFiles 'Adobe\Adobe Premiere Pro 2023\Adobe Premiere Pro.exe'),
    [double]$MinimumFreeGB = 40
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$AllowedExtensions = @('.mp4', '.mov', '.mxf', '.mts', '.m2ts', '.avi', '.mkv', '.wav', '.mp3', '.aac', '.flac', '.aiff')

function Write-Check {
    param([string]$Name, [bool]$Ok, [string]$Detail)
    $state = if ($Ok) { 'OK' } else { 'BLOCKED' }
    $color = if ($Ok) { 'Green' } else { 'Red' }
    Write-Host ('[{0}] {1}: {2}' -f $state, $Name, $Detail) -ForegroundColor $color
}

function Get-Sha256 {
    param([string]$LiteralPath)
    return (Get-FileHash -LiteralPath $LiteralPath -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-FullPath {
    param([string]$PathValue)
    $full = [System.IO.Path]::GetFullPath($PathValue)
    $root = [System.IO.Path]::GetPathRoot($full)
    if ($full.Length -gt $root.Length) {
        $full = $full.TrimEnd([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
    }
    return $full
}

function Test-ChildPath {
    param([string]$Parent, [string]$Candidate)
    $parentFull = Get-FullPath $Parent
    if ($parentFull -ne [System.IO.Path]::GetPathRoot($parentFull)) {
        $parentFull += [System.IO.Path]::DirectorySeparatorChar
    }
    $candidateFull = Get-FullPath $Candidate
    return $candidateFull.StartsWith($parentFull, [System.StringComparison]::OrdinalIgnoreCase)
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

function Invoke-Preflight {
    $failed = 0
    Write-Host 'Studio AI real-test preflight (read-only)' -ForegroundColor Cyan
    Write-Host ('Repository: {0}' -f $RepoRoot)

    $os = Get-CimInstance Win32_OperatingSystem
    Write-Check 'Windows' ($os.Caption -match 'Windows 10|Windows 11') ($os.Caption + ' / ' + $os.Version)
    if ($os.Caption -notmatch 'Windows 10|Windows 11') { $failed++ }

    $python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $python -PathType Leaf) {
        $pythonVersion = (& $python --version 2>&1 | Out-String).Trim()
        $pythonOk = $pythonVersion -match '^Python 3\.12\.'
        Write-Check 'Project Python' $pythonOk $pythonVersion
        if (-not $pythonOk) { $failed++ }
    } else {
        Write-Check 'Project Python' $false 'Missing .venv\Scripts\python.exe; do not install anything automatically during preflight.'
        $failed++
    }

    $uv = Join-Path $RepoRoot 'tools\uv\uv.exe'
    if (-not (Test-Path -LiteralPath $uv -PathType Leaf)) {
        $uvCommand = Get-Command uv -ErrorAction SilentlyContinue
        if ($uvCommand) { $uv = $uvCommand.Source }
    }
    Write-Check 'uv' (Test-Path -LiteralPath $uv -PathType Leaf) $uv
    if (-not (Test-Path -LiteralPath $uv -PathType Leaf)) { $failed++ }

    $ffmpegLock = Join-Path $RepoRoot 'tools\ffmpeg\VERSION.lock'
    $lockOk = Test-Path -LiteralPath $ffmpegLock -PathType Leaf
    Write-Check 'FFmpeg pin manifest' $lockOk $ffmpegLock
    if (-not $lockOk) { $failed++ }

    $ffmpeg = Join-Path $RepoRoot 'tools\ffmpeg\bin\ffmpeg.exe'
    $ffprobe = Join-Path $RepoRoot 'tools\ffmpeg\bin\ffprobe.exe'
    foreach ($binary in @(@{Name='FFmpeg';Path=$ffmpeg}, @{Name='FFprobe';Path=$ffprobe})) {
        $ok = Test-Path -LiteralPath $binary.Path -PathType Leaf
        Write-Check $binary.Name $ok $binary.Path
        if (-not $ok) { $failed++ }
    }

    $premiereOk = Test-Path -LiteralPath $PremiereExe -PathType Leaf
    Write-Check 'Premiere Pro executable' $premiereOk $PremiereExe
    if (-not $premiereOk) { $failed++ }

    $cep = Join-Path $env:APPDATA 'Adobe\CEP\extensions\AIEditorBridge'
    $cepOk = (Test-Path -LiteralPath (Join-Path $cep 'CSXS\manifest.xml')) -and
             (Test-Path -LiteralPath (Join-Path $cep 'main.js')) -and
             (Test-Path -LiteralPath (Join-Path $cep 'host.jsx'))
    Write-Check 'CEP Bridge files' $cepOk $cep
    if (-not $cepOk) {
        Write-Host '  Install/copy is intentionally not performed by this script.' -ForegroundColor Yellow
        $failed++
    }

    $running = @(Get-Process -Name 'Adobe Premiere Pro' -ErrorAction SilentlyContinue)
    if ($running.Count -gt 0) {
        Write-Check 'Premiere process' $true 'Premiere is already running. This script will not interact with it.'
    } else {
        Write-Check 'Premiere process' $true 'Not running. Preflight will not launch it.'
    }

    $drive = [System.IO.Path]::GetPathRoot($RepoRoot)
    $disk = Get-CimInstance Win32_LogicalDisk -Filter ("DeviceID='" + $drive.TrimEnd('\') + "'")
    $freeGB = [math]::Round($disk.FreeSpace / 1GB, 1)
    $diskOk = $freeGB -ge $MinimumFreeGB
    Write-Check 'Repository disk free space' $diskOk ("{0} GB free; recommended minimum {1} GB" -f $freeGB, $MinimumFreeGB)
    if (-not $diskOk) { $failed++ }

    Write-Host ''
    if ($failed -eq 0) {
        Write-Host 'PREFLIGHT READY: required local components were found.' -ForegroundColor Green
        return 0
    }
    Write-Host ("PREFLIGHT BLOCKED: {0} required check(s) need attention." -f $failed) -ForegroundColor Red
    return 2
}

function Invoke-Stage {
    if ([string]::IsNullOrWhiteSpace($SourceRoot) -or [string]::IsNullOrWhiteSpace($StageRoot)) {
        throw 'Stage requires -SourceRoot and -StageRoot.'
    }
    if (-not $MediaFiles -or $MediaFiles.Count -eq 0) {
        throw 'Stage requires an explicit -MediaFiles list of relative paths. No folder-wide copy is allowed.'
    }

    $source = Get-FullPath $SourceRoot
    if (-not (Test-Path -LiteralPath $source -PathType Container)) { throw "Source root not found: $source" }
    Assert-NoReparsePath -Root $source -Candidate $source
    $stage = Get-FullPath $StageRoot
    $stageDriveRoot = [System.IO.Path]::GetPathRoot($stage)
    if ($stage -eq $stageDriveRoot -or $stage -eq $stageDriveRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar)) {
        throw 'StageRoot cannot be a drive root.'
    }
    if ($stage -eq $source -or (Test-ChildPath $source $stage)) {
        throw 'StageRoot must be outside SourceRoot. Original media must never be overwritten.'
    }
    if ($stage -eq $RepoRoot -or (Test-ChildPath $RepoRoot $stage) -or (Test-ChildPath $stage $RepoRoot)) {
        throw 'StageRoot must be outside the Git repository.'
    }
    if (Test-Path -LiteralPath $stage) { throw "StageRoot already exists. Choose a new empty job-specific folder: $stage" }

    $protectedProjectRecord = $null
    if (-not [string]::IsNullOrWhiteSpace($ProtectedProject)) {
        $protectedPath = Get-FullPath $ProtectedProject
        if (-not (Test-Path -LiteralPath $protectedPath -PathType Leaf)) {
            throw "Protected Premiere project not found: $protectedPath"
        }
        if ([System.IO.Path]::GetExtension($protectedPath).ToLowerInvariant() -ne '.prproj') {
            throw 'ProtectedProject must be a .prproj file.'
        }
        $protectedProjectRecord = [pscustomobject]@{
            path = $protectedPath
            sha256_before = Get-Sha256 $protectedPath
        }
        Write-Host ("Protected project baseline recorded (read-only): {0}" -f $protectedPath) -ForegroundColor Cyan
    }

    $selected = @()
    $totalBytes = [int64]0
    foreach ($relative in $MediaFiles) {
        if ([System.IO.Path]::IsPathRooted($relative)) { throw "MediaFiles entries must be relative: $relative" }
        $candidate = [System.IO.Path]::GetFullPath((Join-Path $source $relative))
        if (-not (Test-ChildPath $source $candidate)) { throw "Path escapes SourceRoot: $relative" }
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { throw "Source file not found: $relative" }
        Assert-NoReparsePath -Root $source -Candidate $candidate
        $item = Get-Item -LiteralPath $candidate -Force
        if ($AllowedExtensions -notcontains $item.Extension.ToLowerInvariant()) {
            throw "Unsupported media extension: $relative"
        }
        $segments = @($relative -split '[\\/]+')
        if ($segments -contains '..' -or $segments -contains '.') {
            throw "Relative media path cannot contain dot-navigation: $relative"
        }
        $relativeKey = $relative.Replace('/','\').ToLowerInvariant()
        if (@($selected | Where-Object { $_.Key -eq $relativeKey }).Count -gt 0) {
            throw "Duplicate media selection: $relative"
        }
        $selected += [pscustomobject]@{ Relative=$relative; Key=$relativeKey; FullPath=$candidate; Length=[int64]$item.Length }
        $totalBytes += [int64]$item.Length
    }

    $stageDrive = [System.IO.Path]::GetPathRoot($stage)
    $driveId = $stageDrive.TrimEnd('\')
    $disk = Get-CimInstance Win32_LogicalDisk -Filter ("DeviceID='" + $driveId + "'")
    $requiredBytes = [int64]($totalBytes * 1.2 + 5GB)
    if ($disk.FreeSpace -lt $requiredBytes) {
        throw ("Not enough free space on {0}. Need about {1:N1} GB; free {2:N1} GB." -f $stageDrive, ($requiredBytes/1GB), ($disk.FreeSpace/1GB))
    }

    $stageParent = Split-Path -Parent $stage
    if (-not (Test-Path -LiteralPath $stageParent -PathType Container)) {
        New-Item -ItemType Directory -Path $stageParent -Force | Out-Null
    }
    Assert-NoReparsePath -Root $stageDriveRoot -Candidate $stageParent
    New-Item -ItemType Directory -Path $stage -Force:$false | Out-Null
    $stagedSourceRoot = Join-Path $stage 'source'
    $stagedOutputRoot = Join-Path $stage 'output'
    $evidenceRoot = Join-Path $stage 'evidence'
    New-Item -ItemType Directory -Path $stagedSourceRoot, $stagedOutputRoot, $evidenceRoot -Force | Out-Null
    $entries = @()
    foreach ($file in $selected) {
        $before = Get-Sha256 $file.FullPath
        $destination = Join-Path $stagedSourceRoot $file.Relative
        $destinationParent = Split-Path -Parent $destination
        if (-not (Test-Path -LiteralPath $destinationParent)) {
            New-Item -ItemType Directory -Path $destinationParent -Force | Out-Null
        }
        Copy-Item -LiteralPath $file.FullPath -Destination $destination -ErrorAction Stop
        $copied = Get-Sha256 $destination
        $after = Get-Sha256 $file.FullPath
        if ($before -ne $copied -or $before -ne $after) {
            throw "SHA-256 mismatch or source changed while copying: $($file.Relative). Staged files are retained for investigation."
        }
        $entries += [pscustomobject]@{
            relative_path = $file.Relative
            original_path = $file.FullPath
            staged_path = $destination
            bytes = $file.Length
            sha256 = $before
        }
        Write-Host ("COPIED + VERIFIED  {0}" -f $file.Relative) -ForegroundColor Green
    }

    $manifest = [pscustomobject]@{
        schema = 'studio-ai-real-test-media-v1'
        created_utc = [DateTime]::UtcNow.ToString('o')
        original_source_root = $source
        staged_source_root = $stagedSourceRoot
        output_root = $stagedOutputRoot
        evidence_root = $evidenceRoot
        stage_root = $stage
        original_media_policy = 'read-only; never modify originals'
        protected_project = $protectedProjectRecord
        files = $entries
    }
    $manifestFile = Join-Path $stage 'media-manifest.json'
    $manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $manifestFile -Encoding UTF8
    Write-Host ''
    Write-Host ("STAGING COMPLETE: {0} files, {1:N2} GB" -f $entries.Count, ($totalBytes/1GB)) -ForegroundColor Green
    Write-Host ("Manifest: {0}" -f $manifestFile)
}

function Invoke-Verify {
    if ([string]::IsNullOrWhiteSpace($ManifestPath)) { throw 'Verify requires -ManifestPath.' }
    if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) { throw "Manifest not found: $ManifestPath" }
    $manifest = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json
    if ($manifest.schema -ne 'studio-ai-real-test-media-v1') { throw 'Unknown media manifest schema.' }

    $failures = @()
    $protectedProjectResult = $null
    if ($null -ne $manifest.protected_project) {
        $protectedPath = [string]$manifest.protected_project.path
        $exists = Test-Path -LiteralPath $protectedPath -PathType Leaf
        $protectedItem = if ($exists) { Get-Item -LiteralPath $protectedPath -Force } else { $null }
        $isReparse = $exists -and (($protectedItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
        $currentHash = if ($exists -and -not $isReparse) { Get-Sha256 $protectedPath } elseif ($isReparse) { 'REPARSE_POINT' } else { 'MISSING' }
        $projectOk = $currentHash -eq [string]$manifest.protected_project.sha256_before
        Write-Check 'Protected original Premiere project' $projectOk ("current={0}; baseline={1}" -f $currentHash, $manifest.protected_project.sha256_before)
        $protectedProjectResult = [pscustomobject]@{
            path = $protectedPath
            sha256_before = [string]$manifest.protected_project.sha256_before
            sha256_after = $currentHash
            unchanged = $projectOk
        }
        if (-not $projectOk) { $failures += 'PROTECTED_PREMIERE_PROJECT' }
    }

    foreach ($entry in $manifest.files) {
        $originalExists = Test-Path -LiteralPath $entry.original_path -PathType Leaf
        $stagedExists = Test-Path -LiteralPath $entry.staged_path -PathType Leaf
        $originalHash = 'MISSING'
        $stagedHash = 'MISSING'
        if ($originalExists) {
            try {
                Assert-NoReparsePath -Root $manifest.original_source_root -Candidate $entry.original_path
                $originalHash = Get-Sha256 $entry.original_path
            } catch {
                $originalHash = 'REPARSE_OR_INVALID_PATH'
            }
        }
        if ($stagedExists) {
            try {
                Assert-NoReparsePath -Root $manifest.staged_source_root -Candidate $entry.staged_path
                $stagedHash = Get-Sha256 $entry.staged_path
            } catch {
                $stagedHash = 'REPARSE_OR_INVALID_PATH'
            }
        }
        $ok = $originalHash -eq $entry.sha256 -and $stagedHash -eq $entry.sha256
        Write-Check $entry.relative_path $ok ("original={0}; staged={1}; expected={2}" -f $originalHash, $stagedHash, $entry.sha256)
        if (-not $ok) { $failures += $entry.relative_path }
    }

    $report = [pscustomobject]@{
        schema = 'studio-ai-real-test-verification-v1'
        verified_utc = [DateTime]::UtcNow.ToString('o')
        manifest_path = (Get-FullPath $ManifestPath)
        file_count = @($manifest.files).Count
        passed = @($manifest.files).Count - ($failures | Where-Object { $_ -ne 'PROTECTED_PREMIERE_PROJECT' }).Count
        failed = $failures
        protected_project = $protectedProjectResult
        result = if ($failures.Count -eq 0) { 'PASS' } else { 'FAIL' }
    }
    $evidenceRoot = if ($manifest.evidence_root) { [string]$manifest.evidence_root } else { [string]$manifest.stage_root }
    $reportPath = Join-Path $evidenceRoot 'media-integrity-verification.json'
    $report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $reportPath -Encoding UTF8
    Write-Host ("Integrity result: {0}; report: {1}" -f $report.result, $reportPath)
    if ($failures.Count -gt 0) { throw 'Media integrity verification failed. Do not continue with the real test.' }
}

switch ($Action) {
    'Preflight' { $exitCode = Invoke-Preflight; exit $exitCode }
    'Stage' { Invoke-Stage }
    'Verify' { Invoke-Verify }
}
