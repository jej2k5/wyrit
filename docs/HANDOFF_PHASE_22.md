# Phase 22 handoff

Wyrit resolves desktop credential references in the trusted host immediately before a downstream HTTPS session opens. The host repeats the lookup on reconnect and fails the affected server closed if the store cannot supply the credential. Legacy environment references retain their existing behavior. Desktop values have no lookup cache. The configuration accepts `cache_seconds` as a maximum cache lifetime, with a default of 300 seconds. An open HTTP session keeps its authentication headers and uses their values to filter downstream metadata and results.

`auto` selects Keychain on macOS, libsecret on Linux, or Windows Credential Manager on Windows. The backends use generic passwords under Keychain service `wyrit`, Secret Service attributes `service=wyrit` and `name=<credential>`, and generic Windows entries named `wyrit/<credential>`. Aliases of one desktop type share that platform's Wyrit credential namespace. The console server editor accepts both environment and store references.

## Operator commands

The CLI reads `wyrit.toml` by default. Use `--config PATH` to select a different file.

```sh
python3 -m wyrit.credentials --config wyrit.toml stores
python3 -m wyrit.credentials --config wyrit.toml set github
python3 -m wyrit.credentials --config wyrit.toml list
python3 -m wyrit.credentials --config wyrit.toml test remote
python3 -m wyrit.credentials --config wyrit.toml rm github
```

`set` uses a hidden terminal prompt or stdin. `set`, `list`, and `rm` accept `--store`. Listing reports fingerprints, UTC modification times when supplied by the backend, and the servers referencing each credential. Removal checks configured references, including disabled servers and aliases of the selected desktop backend. `--force` overrides this check.

## Verification

Run `python3 -m unittest discover -s tests`. The credential tests use an in-memory store, a fake `secret-tool` on PATH, and injected Keychain and Windows adapters. The offline HTTP and guest protocol tests verify default and named references, legacy headers, fail-closed behavior, and that echoed secret values stay out of the guest reply, logs, and ledgers. The helper test inspects its arguments and environment and verifies that the write value arrived on stdin.

At the macOS checkpoint, install Wyrit's Python dependencies and run `./scripts/verify_credentials.sh` as the desktop user. Run the same script on a Linux desktop when available, with `secret-tool` installed and an active Secret Service session. The script writes a randomly named throwaway credential, checks its fingerprint through the CLI, then removes it and checks that it is gone. It prints PASS or FAIL without printing the value. On failure it reports the stage and the throwaway entry name for cleanup.

Real Keychain and Secret Service round trips are pending those checkpoints. Windows Credential Manager remains unverified on a real Windows host.

## Platform API references

- [Apple Security framework Keychain queries](https://developer.apple.com/documentation/security/searching-for-keychain-items?changes=l__2&language=objc)
- [GNOME secret-tool implementation](https://github.com/GNOME/libsecret/blob/main/tool/secret-tool.c)
- [Microsoft Win32 generic credential structure](https://learn.microsoft.com/en-us/windows/win32/api/wincred/ns-wincred-credentialw)
