## Summary

## Motivation / problem statement

## Major files changed

## Architecture impact

Describe dependency direction, state transitions, and schema compatibility.

## Security impact

Describe credential, network, persistence, logging, export, and untrusted-text effects.

## Test evidence

Paste exact commands and results. Do not claim checks that were not run.

## Windows-specific notes

Include CMD/PowerShell, non-ASCII path, code-page, keyring, and standalone-build effects.

## UX evidence

Add a screenshot or sanitized terminal transcript when behavior changed.

## Checklist

- [ ] Conventional Commit title is used.
- [ ] Ruff formatting/lint, mypy, full pytest, ResourceWarning pytest, and security gates pass.
- [ ] New or changed behavior has regression tests.
- [ ] Documentation and `PROJECT_STATE.md` match verified reality.
- [ ] No real API key, licensed provider payload, or sensitive local path was added.
- [ ] No trading, brokerage, order execution, simulation, or investment recommendation was added.
- [ ] Persistence/export changes are backward compatible or have a tested migration.

