# MVP Release Checklist

> Historical record: this checklist captures the Phase 10 `1.0.0` acceptance run. The current
> application is `1.4.0`; current verification evidence and limitations are recorded in
> `PROJECT_STATE.md` and `docs/RELEASE_PLAN.md`. Historical commands and hashes below are
> intentionally not rewritten.

## Release candidate

- Application/distribution version: `1.0.0`
- Audit date: 2026-07-22
- Host: Windows 11 (`10.0.26200`), 64-bit CPython 3.12.13
- Status: Phase 10 acceptance complete; Windows-friendly unsigned MVP candidate
- Product boundary: read-only informational screening; no trade, order, brokerage, simulation, or
  recommendation path

This checklist records commands actually executed in the Phase 10 workspace. No live provider key
or endpoint was used. Provider failures used HTTPX mock transports, and all FMP fixtures remained
synthetic and sanitized.

## Packaging acceptance

- [x] `pyproject.toml` installs with standard Python tooling and a `src` layout.
- [x] The `stockscreener` console entry point reports `1.0.0` and launches interactively.
- [x] `python -m stock_screener` reports `1.0.0` and launches interactively.
- [x] A clean Python 3.12 virtual environment upgraded pip and installed `-e .` with only declared
  runtime dependencies.
- [x] PowerShell and `cmd.exe` console-entry launches exited cleanly through `/exit`.
- [x] The clean-environment offline demo completed with no key or network request.
- [x] A standard wheel built, contained package/module entry points and `resources/terms.txt`, and
  excluded tests.
- [x] The wheel installed into the isolated environment and its module demo completed.
- [x] The optional PyInstaller 6.21.0 one-folder bundle built from
  `packaging/stockscreener.spec`, included Terms/keyring support, reported `1.0.0`, and completed the
  deterministic demo.
- [x] UPX is disabled and PyInstaller remains outside runtime dependencies in the optional
  `standalone` extra.
- [x] Generated `build/`, `dist/`, `.phase10-artifacts/`, and `.venv-phase10/` directories were
  verified as workspace-local and removed after testing.
- [x] `.gitignore` excludes virtual environments, wheels, build trees, standalone output, local
  databases, logs, and exports.

The existing development `.venv` was intentionally preserved. The clean install used the ignored
name `.venv-phase10` so the required virtual-environment sequence could be tested independently
without destroying developer state. It was deleted after verification.

Generated-artifact evidence before deletion:

- wheel: `stock_screener_cli-1.0.0-py3-none-any.whl`, 157,979 bytes, SHA-256
  `BBCCD3B47FF9E3BB40C60725548C12DCDBA6D1A739B465ED127E143F9B0F5A97`;
- standalone executable: 8,594,993 bytes, SHA-256
  `ACFBA10549738970F007EE571856DCF0CDCA280AB1F20DF78D732B29F1F19998`;
- complete one-folder bundle: 127 files, 37,293,940 bytes;
- Authenticode status: `NotSigned`, explicitly retained as a residual release risk.

This directory is not a Git working tree, so a Git commit/index audit was not possible. Filesystem
inspection after cleanup confirmed that no generated wheel, executable, `build/`, or `dist/`
artifact remained in the workspace.

## Acceptance scenarios

The consolidated suite was executed with:

```powershell
.venv\Scripts\python.exe -m pytest -vv --no-cov tests\test_phase10_acceptance.py
```

Result: 7 passed in 0.51 seconds.

| Flow | Evidence | Result |
|---|---|---|
| 1. First launch rejected | Production composition with isolated directories; input `No`; asserted normal exit and no consent file. | Passed |
| 2. First launch accepted | Input `Yes`, then `/exit`; reopened with the same Terms/config and asserted the next input was the slash-command prompt, not consent. | Passed |
| 3. Demo rapid movers | `/provider select demo`, `/scan rapid`, `/filters`, `/run`, `/results`, `/detail MOVE`. | Passed; deterministic `MOVE` match, Momentum Score and detail reasons/warnings rendered |
| 4. Custom undervalued | Exact requested price, trailing-P/E, ROE, and positive-FCF filters followed by `/run`. | Passed; completed safely with zero demo matches because no synthetic record meets all four predicates |
| 5. Preset/export/history | `/preset save test_value`, `/save csv test_value_results`, `/history`. | Passed; preset saved, schema-v1 CSV created atomically, one immutable history record stored |
| 6. Invalid input | Non-slash input, unknown field, invalid operator, invalid unit, and traversal filename. | Passed; typed errors rendered and session continued to `/exit` |
| 7. Provider failure | Mocked 401, `ReadTimeout`, and 429 with bounded attempts. | Passed; sanitized `ProviderAuthenticationError`, `ProviderTimeoutError`, and `ProviderRateLimitError` |

The complete deterministic `stockscreener --demo` workflow was also executed from the development
install, clean install, installed wheel, and PyInstaller bundle.

## Exact verification commands

### Standard and wheel installation

```powershell
.venv\Scripts\python.exe -m venv .venv-phase10
.venv-phase10\Scripts\python.exe -m pip install --upgrade pip
.venv-phase10\Scripts\python.exe -m pip install -e .
.venv-phase10\Scripts\stockscreener.exe --version
.venv-phase10\Scripts\python.exe -m stock_screener --version
'/exit' | .venv-phase10\Scripts\python.exe -m stock_screener
cmd.exe /d /c "(echo /exit)|.venv-phase10\Scripts\stockscreener.exe"
.venv-phase10\Scripts\stockscreener.exe --demo
.venv-phase10\Scripts\python.exe -m pip wheel --no-deps --wheel-dir .phase10-artifacts\wheel .
.venv-phase10\Scripts\python.exe -m pip install --force-reinstall --no-deps .phase10-artifacts\wheel\stock_screener_cli-1.0.0-py3-none-any.whl
.venv-phase10\Scripts\python.exe -m stock_screener --demo
```

The wheel entry list was inspected with `tar -tf`; five required package/metadata entries were
present and no `tests/` entry was present.

### Optional standalone bundle

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation -e ".[dev,standalone]"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1 -Python .venv\Scripts\python.exe
.\dist\stockscreener\stockscreener.exe --demo
Get-FileHash -Algorithm SHA256 .\dist\stockscreener\stockscreener.exe
Get-AuthenticodeSignature .\dist\stockscreener\stockscreener.exe
```

### Code quality, tests, and security

```powershell
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv(?:-phase10)?|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|\.phase10-artifacts|build|dist)([\\/]|$)' .
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --cache-dir .pytest_cache\pip-audit-cache --progress-spinner off --format columns
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --path .venv-phase10\Lib\site-packages --cache-dir .pytest_cache\pip-audit-wheel-cache --progress-spinner off --format columns
.venv\Scripts\python.exe -m pip check
.venv-phase10\Scripts\python.exe -m pip check
```

## Final verification results

- Ruff formatter: 119 files already formatted.
- Ruff lint: passed with no findings.
- mypy: no issues in 119 source/test files.
- pytest: 359 passed in 5.56 seconds.
- Branch-aware aggregate coverage: 90.77%, above the 90% gate.
- Bandit 1.9.4: no reported findings.
- detect-secrets 1.5.0: empty `results` object.
- pip-audit 2.10.1, development/standalone environment: no known vulnerabilities; unpublished
  local `stock-screener-cli 1.0.0` correctly skipped.
- pip-audit 2.10.1, exact isolated wheel environment: no known vulnerabilities; unpublished local
  package correctly skipped.
- `pip check`: no broken requirements in either environment.
- PyInstaller: 6.21.0; version and deterministic demo smokes passed.

Microsoft Defender cmdlets were present but status access was denied in this execution context, so
no Defender artifact-scan result is claimed. Source static analysis, secret scanning, dependency
auditing, wheel inspection, and executable smoke testing completed as recorded above.

## Documentation acceptance

- [x] README includes product description and terminal examples.
- [x] Installation, first launch, both entry paths, demo mode, and optional standalone build.
- [x] API-key/keyring/redaction model and provider-account availability/quota warning.
- [x] Slash-command reference, strategy descriptions, filter and export examples.
- [x] Troubleshooting, limitations, investment disclaimer, and development commands.
- [x] Provider extension instructions that preserve canonical/provider/security boundaries.
- [x] Packaging decision and residual risks reconciled across product, architecture, security,
  testing, contributor, repository-agent, release, and project-state documents.

## Known limitations and residual risks

1. The executable and wheel are unsigned; no installer, update verification channel, hash-locked
   dependency manifest, reproducible build, or SBOM is shipped.
2. The PyInstaller version and deterministic demo paths are covered, but bundled normal-mode
   startup and the Windows Credential Manager set/replace/delete path were not exercised against a
   disposable Windows user. Automated credential tests use mocks to avoid altering a real provider
   credential.
3. No live FMP account was used. Endpoints, entitlements, quotas, latency, schema drift, adjusted
   history, licensing, caching, and redistribution remain account/provider review items.
4. The packaged Terms and non-advice wording are not represented as legal counsel-approved text.
5. Research history/cache has no automatic retention/disk quota or optional at-rest encryption and
   can reveal research interests.
6. Best-effort modes do not prove Windows ACL inheritance. Same-user processes, administrators,
   synchronized folders, reparse points, malware, clipboard monitors, and a compromised OS/keyring
   remain outside the security boundary.
7. Requests/retries are bounded and scans are interruptible, but a complete scan has no separate
   wall-clock deadline. Large licensed universes may take a long time.
8. Exchange-calendar/fiscal taxonomy and enterprise proxy/custom CA policies remain unresolved.
9. Dedicated Windows 10, Windows PowerShell 5.1, non-UTF-8 console, redirected-output, locked-file,
   and isolated native keyring CI are not part of this single-host acceptance run.

## Release decision

The source tree is accepted as a Windows-friendly, read-only MVP candidate. Standard Python
installation is the primary supported launch path. The PyInstaller recipe is an optional unsigned
developer bundle, not a signed production release.

Before public or organizational production distribution, complete signing/update design, legal and
provider-license review, isolated native keyring and Windows compatibility CI, dependency locking/
SBOM, and retention/privacy policy.
