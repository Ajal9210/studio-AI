[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('Status','Check','Fetch','Pull','Push')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

function Invoke-Git {
    param([string[]]$GitArgs)
    & git -C $RepoRoot @GitArgs
    if ($LASTEXITCODE -ne 0) {
        throw "git $($GitArgs -join ' ') failed with exit code $LASTEXITCODE"
    }
}

function Assert-CleanTree {
    $status = & git -C $RepoRoot status --porcelain
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect Git status.' }
    if ($status) {
        throw 'Working tree is not clean. Commit or safely stash your changes before Pull/Push.'
    }
}

function Test-ProtectedPaths {
    $tracked = @(& git -C $RepoRoot ls-files)
    if ($LASTEXITCODE -ne 0) { throw 'Could not list tracked files.' }

    $forbidden = '(?i)(^|/)(configs/local\.yaml|\.env($|\.(?!example$))|backups/|source/|media/|user_media/|output/|outputs/|logs/|\.venv/)|\.(mp4|mov|mts|mxf|avi|mkv|wav|mp3|aac|flac|aiff|prproj|aep|aepx|pek|cfa|ims)$'
    $matches = @($tracked | Where-Object { $_ -match $forbidden })
    if ($matches.Count -gt 0) {
        Write-Host 'BLOCKED: protected paths are tracked:' -ForegroundColor Red
        $matches | ForEach-Object { Write-Host "  $_" }
        throw 'Remove protected paths from the Git index before synchronization.'
    }

    $secretPatterns = @(
        ('ghp_' + '[A-Za-z0-9]{20,}'),
        ('github_pat_' + '[A-Za-z0-9_]{20,}'),
        ('sk-' + '[A-Za-z0-9]{32,}'),
        ('-----BEGIN ' + '.*PRIVATE KEY-----')
    )
    foreach ($pattern in $secretPatterns) {
        $hits = @(& git -C $RepoRoot grep --cached -I -l -E -e $pattern -- . ':!tools/dual_pc_sync.ps1')
        if ($LASTEXITCODE -gt 1) { throw 'Secret scan could not complete.' }
        if ($hits.Count -gt 0) {
            Write-Host 'BLOCKED: possible credential literal in tracked files:' -ForegroundColor Red
            $hits | ForEach-Object { Write-Host "  $_" }
            throw 'Inspect and remove secret literals before synchronization.'
        }
    }
    Write-Host "Protected-path check passed. Tracked files: $($tracked.Count)" -ForegroundColor Green
}

switch ($Action) {
    'Status' {
        Invoke-Git @('status','--short','--branch')
        Invoke-Git @('remote','-v')
        Test-ProtectedPaths
    }
    'Check' {
        Test-ProtectedPaths
        Invoke-Git @('status','--short','--branch')
    }
    'Fetch' {
        Test-ProtectedPaths
        Invoke-Git @('fetch','--all','--prune')
        Invoke-Git @('status','--short','--branch')
    }
    'Pull' {
        Test-ProtectedPaths
        Assert-CleanTree
        Invoke-Git @('pull','--ff-only')
        Invoke-Git @('status','--short','--branch')
    }
    'Push' {
        Test-ProtectedPaths
        Assert-CleanTree
        $branch = (& git -C $RepoRoot branch --show-current).Trim()
        if (-not $branch) { throw 'Detached HEAD is not allowed for Push.' }
        Invoke-Git @('push','-u','origin','HEAD')
        Write-Host "Pushed branch: $branch" -ForegroundColor Green
    }
}
