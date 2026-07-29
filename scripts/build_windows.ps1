[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$ArtifactDirectory = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$specPath = Join-Path $projectRoot "packaging\nifi.spec"
if (-not $ArtifactDirectory) {
    $ArtifactDirectory = Join-Path $projectRoot "artifacts\windows"
}

$pythonCommand = $Python
if (-not (Get-Command $pythonCommand -ErrorAction SilentlyContinue)) {
    $localPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
    if ($Python -eq "python" -and (Test-Path -LiteralPath $localPython -PathType Leaf)) {
        $pythonCommand = $localPython
    }
    else {
        throw "Python executable was not found: $Python"
    }
}

$temporaryRoot = Join-Path ([IO.Path]::GetTempPath()) (
    "nifi-pyinstaller-" + [Guid]::NewGuid().ToString("N")
)
$workPath = Join-Path $temporaryRoot "work"
$distPath = Join-Path $temporaryRoot "dist"
$bundlePath = Join-Path $distPath "nifi"
$executablePath = Join-Path $bundlePath "nifi.exe"

New-Item -ItemType Directory -Path $temporaryRoot -Force | Out-Null
Push-Location $projectRoot
try {
    & $pythonCommand -m PyInstaller `
        --clean `
        --noconfirm `
        --workpath $workPath `
        --distpath $distPath `
        $specPath
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }
    if (-not (Test-Path -LiteralPath $executablePath -PathType Leaf)) {
        throw "PyInstaller completed without producing the expected executable."
    }
    & $executablePath --version
    if ($LASTEXITCODE -ne 0) {
        throw "The packaged executable version smoke test failed."
    }
    & $executablePath --demo | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "The packaged executable deterministic demo smoke test failed."
    }

    New-Item -ItemType Directory -Path $ArtifactDirectory -Force | Out-Null
    $archivePath = Join-Path $ArtifactDirectory "nifi-windows-onefolder.zip"
    if (Test-Path -LiteralPath $archivePath) {
        $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $archivePath = Join-Path $ArtifactDirectory "nifi-windows-onefolder-$timestamp.zip"
    }
    Compress-Archive -LiteralPath $bundlePath -DestinationPath $archivePath
    Write-Output "Standalone bundle archive: $archivePath"
}
finally {
    Pop-Location
    $resolvedTempRoot = [IO.Path]::GetFullPath($temporaryRoot)
    $systemTempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
    if ($resolvedTempRoot.StartsWith($systemTempRoot, [StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $resolvedTempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
