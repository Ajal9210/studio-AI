param(
    [switch]$EnableDebugMode = $true,
    [switch]$Uninstall = $false
)

$ErrorActionPreference = "Stop"

$BundleId = "com.karimovproduction.aieditor.bridge"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SourceDir = Join-Path $RepoRoot "premiere-extension"
$CepRoot = Join-Path $env:APPDATA "Adobe\CEP\extensions"
$TargetDir = Join-Path $CepRoot $BundleId

if ($Uninstall) {
    if (Test-Path $TargetDir) {
        Remove-Item -Path $TargetDir -Recurse -Force
        Write-Host "Studio AI CEP paneli o'chirildi: $TargetDir"
    } else {
        Write-Host "O'rnatilgan panel topilmadi: $TargetDir"
    }
    exit 0
}

if (-not (Test-Path $SourceDir)) {
    throw "premiere-extension papkasi topilmadi: $SourceDir"
}

New-Item -ItemType Directory -Force -Path $CepRoot | Out-Null
if (Test-Path $TargetDir) {
    Remove-Item -Path $TargetDir -Recurse -Force
}
Copy-Item -Path $SourceDir -Destination $TargetDir -Recurse -Force
Write-Host "Studio AI Premiere CEP paneli o'rnatildi: $TargetDir"

if ($EnableDebugMode) {
    foreach ($ver in @("10", "11", "12")) {
        $regPath = "HKCU:\Software\Adobe\CSXS.$ver"
        New-Item -Path $regPath -Force | Out-Null
        Set-ItemProperty -Path $regPath -Name "PlayerDebugMode" -Value "1" -Type String
    }
    Write-Host "Adobe CSXS.10-12 PlayerDebugMode yoqildi."
}

Write-Host "Adobe Premiere Pro'ni qayta ishga tushiring: Window -> Extensions -> Studio AI"
