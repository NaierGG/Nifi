# Dependency constraints

`pyproject.toml` is authoritative. `constraints-py312.txt` is generated for the supported CPython
3.12 release/CI environment:

```powershell
python -m pip install -e ".[dev]"
./scripts/lock_dependencies.ps1 -Python python
```

CI installs editable extras with `-c requirements/constraints-py312.txt`. Dependabot proposes
updates; a maintainer regenerates the constraints file, reviews the diff, runs the complete gate,
and records security-relevant changes in `CHANGELOG.md`.
