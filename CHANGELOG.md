# Changelog

Nifi follows Semantic Versioning. Changes are grouped by release and derived from Conventional
Commit and pull-request metadata.

## [Unreleased]

### Fixed

- Guided live-provider credential recovery no longer nests the initial key-entry menu after a
  rejection. Users can immediately replace or retest the key, choose another registered provider,
  use Demo, or cancel.
- Hidden key input removes accidental clipboard whitespace before secure storage and validation,
  while rejected credentials remain isolated per provider and never appear in terminal output.

## [1.4.0] - 2026-07-29

### Added

- Guided numbered editing for Custom screens.
- English-default localization boundary with an initial Korean application-string catalog.
- Run-scoped normalized provider fetch reuse and a bounded total scan deadline.
- Linux/Windows CI, draft release automation, dependency updates, SBOM generation, and templates.

### Changed

- Decomposed command, shell, provider responsibility, and mapping entry-point modules.
- Normalized the supported runtime to 64-bit CPython 3.12.x.

### Security

- Removed tracked audit caches and made Windows security scans UTF-8 reproducible.
- Kept the public-license decision explicit and pending.
