[CmdletBinding()]
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$exclude = '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|\.pip-audit-cache|dist|build|artifacts)([\\/]|$)'
$runToken = [Guid]::NewGuid().ToString("N")
$pytestBaseTemp = Join-Path ".pytest_cache" "verify-$runToken"
$auditCache = Join-Path ".pytest_cache" "pip-audit-$runToken"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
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

& $pythonCommand -m ruff format --check .
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m ruff check .
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m mypy src tests
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -W error::ResourceWarning -m pytest -q --basetemp $pytestBaseTemp
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m bandit -q -r src -f txt
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m detect_secrets scan --all-files --exclude-files $exclude .
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m pip_audit --local --cache-dir $auditCache --progress-spinner off
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m pip check
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m stock_screener --version
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $pythonCommand -m stock_screener --demo
exit $LASTEXITCODE
