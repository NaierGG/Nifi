# Contributing

## Start with the contracts

Read `AGENTS.md` and `PROJECT_STATE.md`, then the specification, architecture, command, data,
security, and test documents. Preserve Nifi's read-only informational boundary: no trade,
brokerage, order-routing, simulation, or investment-advice behavior.

## Environment

The supported development baseline is 64-bit CPython 3.12.x. Python 3.13 is not yet a supported CI
target.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,standalone,release]" -c requirements\constraints-py312.txt
```

`pyproject.toml` remains authoritative. Regenerate the reviewed CPython 3.12 resolution after an
intentional dependency change:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\lock_dependencies.ps1 -Python python
```

Never commit credentials, `.env`, local databases, logs, exports, virtual environments, provider
payloads, audit caches, or generated build artifacts.

## Architecture and code style

- Preserve the `src` layout and inward dependency direction.
- Replace immutable session values; do not add mutable globals or service locators.
- Keep provider DTOs, authentication, endpoints, and field names inside their adapter packages.
- Use the canonical metric registry and explicit missing observations; never coerce missing data
  to zero.
- Keep credentials behind the credential-store port and network tests behind injected transports.
- Treat terminal/provider text as untrusted and preserve central redaction.
- Keep result/history snapshots immutable and historical results explicitly not refreshed.

## Commit and pull-request convention

Use Conventional Commits: `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `ci:`, `build:`, or
`chore:`. Mark an incompatible change as `type(scope)!: summary` and add a `BREAKING CHANGE:`
footer. A pull request must explain architecture and security impact, include exact test evidence
and Windows notes, and confirm that it adds no trading or brokerage behavior.

## Required checks

Format before running the full Windows CI-equivalent gate:

```powershell
python -m ruff format .
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify.ps1 -Python python
```

The script runs Ruff formatting/lint, strict mypy, branch-aware pytest with `ResourceWarning` as an
error, Bandit, detect-secrets with cache/build exclusions, pip-audit under UTF-8 mode, pip check,
and deterministic version/demo smoke tests. To inspect individual commands, read
`scripts/verify.ps1`; do not maintain a divergent command list here.

Optional packaging verification:

```powershell
python -m build
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Python python
```

The standalone command publishes an ignored, unsigned archive under `artifacts/windows/`. It does
not create a signed or supported installer.

Update tests and user-facing contracts with behavior changes. Update `PROJECT_STATE.md` only with
commands actually executed and results actually observed.
