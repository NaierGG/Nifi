# Contributing

## Start with the contracts

Read `AGENTS.md` and `PROJECT_STATE.md`, followed by the specification, architecture, command, data, security, and test documents. Work only within the phase explicitly authorized by the project owner.

Do not add behavior from a later phase without explicit authorization. At the completed Phase 11A
plus command-palette boundary, preserve the guided/advanced UX, implemented
result/persistence/cache schemas, hardening controls, and packaging entry paths; do not begin
additional providers/strategies, installer/update work, or any trading functionality without new
authorization.

## Environment

Use 64-bit Python 3.12 or newer on Windows and a local virtual environment:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Do not commit `.env`, credentials, local databases, logs, exports, virtual environments, or provider payloads. `.env.example` documents only non-secret variable names; the application does not load secrets from it.

## Architecture and code style

- Preserve the `src` layout and inward dependency direction.
- Keep application state injected and replace immutable session values instead of adding mutable globals.
- Use type hints and validated Pydantic models at configuration and command boundaries.
- Resolve filter fields through the authoritative metric registry; never add provider-specific field names to domain or screening code.
- Preserve explicit missing observations and canonical ratio/financial units; never coerce missing data to zero.
- Keep provider registration explicit, provider DTO fields inside adapters, credentials behind the credential-store port, and HTTP tests transport-injected with no live network.
- Keep user-safe structured errors separate from tracebacks and infrastructure exceptions.
- Treat terminal input and future provider data as untrusted.
- Add behavior only to a package that owns that responsibility; avoid circular imports and import-time registration.
- Keep result snapshots immutable, mark loaded history as not refreshed, and keep filesystem/
  SQLite operations behind injected ports/adapters.

## Required checks

Run these from the repository root before submitting a change:

```powershell
python -m ruff format .
python -m ruff check .
python -m mypy src tests
python -m pytest
python -m bandit -q -r src -f txt
python -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache)([\\/]|$)' .
python -m pip_audit --local --cache-dir .pytest_cache\pip-audit --progress-spinner off
```

Optional standalone verification is isolated from runtime dependencies:

```powershell
python -m pip install -e ".[standalone]"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Python python
```

Do not commit `build/`, `dist/`, wheels, virtual environments, or generated executable bundles.

Update tests and user-facing documentation with behavior changes. Update `PROJECT_STATE.md` only with verified results and do not mark a later phase started without authorization.
