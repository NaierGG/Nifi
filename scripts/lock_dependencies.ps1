[CmdletBinding()]
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"

& $Python -m piptools compile `
    --resolver=backtracking `
    --strip-extras `
    --extra dev `
    --extra standalone `
    --extra release `
    --output-file requirements\constraints-py312.txt `
    pyproject.toml
exit $LASTEXITCODE

