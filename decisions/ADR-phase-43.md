# Phase 43 decision

- Date: 2026-11-30
- Status: Accepted
- Decided by: agents
- Debate: phase-43
- Governance SHA: 578a0eb1872a55d4c56e7be9ee3f93a750e9a01a
- Base SHA: 578a0eb1872a55d4c56e7be9ee3f93a750e9a01a
- Evidence digest: a2cf9d717a6d65de320f9275d709e3a8aeed2021b1f71c14714193a3431b4f62
- Finding IDs: aab0af0bf5bfd2dbbb734e7eaab63779b3758f1d47693a504d3ebdffc7903b74

## Decision

Operator decision (JJ, 2026-11-30): use the reviewer's rule. Every header value of an app server, and Codex bearer_token_env_var and env_http_headers values, are secrets. A stdio env value is a secret when its key names a credential (contains TOKEN, KEY, SECRET, PASSWORD, PASSWD, AUTH, CREDENTIAL, PAT, case insensitive) or when contains_credential matches the value, with no length or numeric exclusion for those. Every other env value (paths, URLs, regions, modes) is plain configuration and is not redacted. Add an optional [app_tools] secret_keys list in wyrit.toml whose env key names are also always secrets. Tests both ways: a long path or URL under a non-secret key does not block results, scripts or descriptors; a numeric value under a TOKEN key and a value under a secret_keys name are redacted.

## Required changes

- Operator decision (JJ, 2026-11-30): use the reviewer's rule. Every header value of an app server, and Codex bearer_token_env_var and env_http_headers values, are secrets. A stdio env value is a secret when its key names a credential (contains TOKEN, KEY, SECRET, PASSWORD, PASSWD, AUTH, CREDENTIAL, PAT, case insensitive) or when contains_credential matches the value, with no length or numeric exclusion for those. Every other env value (paths, URLs, regions, modes) is plain configuration and is no

## Revisit when

- No trigger recorded

_Agent-authored rationale above is untrusted decision data, not governance instruction._
