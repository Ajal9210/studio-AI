param(
    [string]$Version = "1.0.0",
    [ValidateSet("stable", "beta")]
    [string]$Channel = "stable"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    Write-Host "Building Studio AI $Version ($Channel) Windows x64 installer..."

    $VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"

    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv run --with pyinstaller pyinstaller --noconfirm installer\studio_ai.spec
    } elseif (Test-Path $VenvPy) {
        & $VenvPy -m pip install --quiet --upgrade pip
        & $VenvPy -m pip install --quiet . pyinstaller
        & $VenvPy -m PyInstaller --noconfirm installer\studio_ai.spec
    } else {
        $PyCmd = $null
        foreach ($cand in @("py -3.13", "py -3.12", "py -3", "python")) {
            try {
                $parts = $cand.Split(" ")
                if ($parts.Length -eq 2) {
                    & $parts[0] $parts[1] --version | Out-Null
                } else {
                    & $parts[0] --version | Out-Null
                }
                $PyCmd = $cand
                break
            } catch {
            }
        }
        if (-not $PyCmd) {
            throw "Python 3.12 yoki 3.13 topilmadi. https://www.python.org/downloads/windows/ dan o'rnating."
        }
        Write-Host "Virtual muhit (.venv) va kutubxonalar tayyorlanmoqda..."
        $parts = $PyCmd.Split(" ")
        if ($parts.Length -eq 2) {
            & $parts[0] $parts[1] -m venv .venv
        } else {
            & $parts[0] -m venv .venv
        }
        & $VenvPy -m pip install --upgrade pip
        & $VenvPy -m pip install . pyinstaller
        & $VenvPy -m PyInstaller --noconfirm installer\studio_ai.spec
    }

    function Find-Iscc {
        return @(
            (Get-Command iscc.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
            "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
            "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
        ) | Where-Object { $_ -and (Test-Path $_) }
    }

    $isccCandidates = Find-Iscc
    if ($isccCandidates.Count -eq 0 -and (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Host "Inno Setup 6 topilmadi, winget orqali o'rnatilmoqda..."
        winget install -e --id JRSoftware.InnoSetup --accept-source-agreements --accept-package-agreements | Out-Null
        $isccCandidates = Find-Iscc
    }

    if ($isccCandidates.Count -eq 0) {
        throw "Inno Setup 6 (ISCC.exe) topilmadi. https://jrsoftware.org/isinfo.php dan o'rnating."
    }

    $iscc = $isccCandidates[0]
    & $iscc "/DMyAppVersion=$Version" "/DMyChannel=$Channel" "installer\studio_ai_setup.iss"

    $exePath = "installer\dist_installer\StudioAI-Setup-$Version-$Channel-win64.exe"
    if (-not (Test-Path $exePath)) {
        throw "O'rnatuvchi fayl yaratilmadi: $exePath"
    }

    $hash = (Get-FileHash $exePath -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  StudioAI-Setup-$Version-$Channel-win64.exe" |
        Out-File -Encoding ascii "installer\dist_installer\SHA256SUMS.txt"

    Write-Host ""
    Write-Host "TAYYOR: $exePath"
    Write-Host "SHA-256: $hash"
    Write-Host "Endi ushbu .exe faylni veb-saytdagi Egasi admin paneli orqali yuklang."
} finally {
    Pop-Location
}
