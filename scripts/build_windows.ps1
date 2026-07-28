[CmdletBinding()]
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$specPath = Join-Path $projectRoot "packaging\nifi.spec"
$executablePath = Join-Path $projectRoot "dist\nifi\nifi.exe"

Push-Location $projectRoot
try {
    & $Python -m PyInstaller --clean --noconfirm $specPath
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
    Write-Output "Standalone bundle: $executablePath"
}
finally {
    Pop-Location
}
