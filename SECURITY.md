# Security Policy

## Supported state

The project has a verified Windows-friendly MVP (`1.4.0`) with Guided/Advanced interaction and a
context-aware command palette, but has not released a signed, supported production artifact.
Implementation remains read-only: provider acquisition, local screening/analytics, result/detail
views, secret-free presets/history, hardened atomic local exports, normalized provider caching,
bounded untrusted inputs, a total run budget, and redacted rotating local diagnostics. It has no
trade, brokerage, order, or recommendation path.

Standard Python and optional PyInstaller one-folder builds are verified locally. The standalone
bundle is unsigned; signing, installer/update verification, and reproducible hash-locked releases
remain deployment requirements.

## Reporting a vulnerability

Do not open a public issue containing a vulnerability, API key, token, provider response, private screening result, machine username, or local path. Contact the repository owner through a private channel and include only the minimum reproduction information. If no private channel is available, report that a private security contact is needed without publishing exploit details.

Never use a real provider credential in a reproduction. Use a clearly synthetic canary value and revoke any real credential that may have been exposed.

## Security invariants

- The application never executes trades and has no brokerage or order interface.
- API keys must not be accepted through command arguments, `.env` files, configuration, presets, logs, or exports.
- Production credential storage uses the credential-store boundary and OS keyring/Windows Credential Manager. If unavailable, only explicitly labeled ephemeral session memory is permitted; plaintext-file fallback is prohibited.
- Provider traffic requires HTTPS certificate and hostname verification.
- Provider traffic ignores ambient proxy environment variables until an explicit enterprise
  proxy/custom-CA policy is reviewed; there is no TLS-disable fallback.
- FMP and Massive send provider-specific keys only in documented HTTPS headers, bound
  requests/responses/concurrency, and never persist raw provider payloads.
- Raw authorization headers, provider payloads, signed URLs, and secret input must never be logged.
- Presets/history/exports use explicit allow-listed schemas, and cache storage accepts only
  validated canonical models. Corrupt cache data is preserved and safely rebuilt.
- Run-scoped fetch reuse stores canonical observations only and is discarded after the run; it
  never stores credentials, headers, URLs, or raw provider payloads.
- Preset/export names cannot select a directory; exports are atomic and restricted to the per-user
  application export directory.
- Slash commands are parsed in-process and are never passed to a system shell.
- Provider and result text has terminal-control and invisible-format characters removed before a
  user-visible or diagnostic sink; CSV formula triggers are neutralized after leading whitespace.
- Logs are bounded JSON-lines events with allow-listed fields, opaque correlation IDs, central
  redaction, 1 MB rotation, and five backups; command text, provider bodies, and raw exception
  messages are excluded.

The complete threat model and credential policy are in `SECURITY_MODEL.md`.
