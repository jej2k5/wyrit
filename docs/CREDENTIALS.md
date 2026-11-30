# Credentials

Wyrit resolves credential references in the trusted host when it opens an HTTPS session. Choose a store that the host can read. Grant access to the specific values that the downstream servers need.

## Choose a store

| Host | Store | Setup |
| --- | --- | --- |
| macOS desktop | `keychain` | Set `credentials.default = "auto"` to use Keychain. |
| Linux desktop | `libsecret` | Use `auto` with `secret-tool` and an active Secret Service session. |
| Windows desktop | `wincred` | Use `auto` with Windows Credential Manager. |
| Container | `file` | Mount one UTF-8 file per credential under `path`, which defaults to `/run/secrets`. |
| systemd service | `systemd` | Use the service's `CREDENTIALS_DIRECTORY`. |
| Host environment | `env` | Wyrit reads the optional `prefix` followed by the uppercased credential name. |
| AWS Secrets Manager | `aws` | Install the `aws` extra. Set `region` and optionally `prefix`. Use the host's AWS identity. |
| Google Secret Manager | `gcp` | Install the `gcp` extra. Set `project` and optionally `version`. Use Application Default Credentials. |
| Azure Key Vault | `azure` | Install the `azure` extra. Set `vault_url` and use the host's Azure identity. |
| HashiCorp Vault | `vault` | Set the HTTPS `address`, KV v2 `mount`, and `field`. Use `token_file` or both `role_id` and `secret_id_file`. |
| 1Password | `1password` | Set `vault` and optionally `field` and `items`. Enable desktop integration for `op`, or install the `1password` extra and set `service_account_token_file`. |

The [sample configuration](../wyrit.example.toml) includes store examples. Define named stores under `[credentials.stores.NAME]`. Select one with `credentials.default` or the header's `store` field. For example, use the following in an HTTPS server's headers table.

```toml
Authorization = { secret = "mcp-api", prefix = "Bearer " }
```

Protect authentication files with owner-only permissions. File stores refuse group- or world-writable files and directories. For Vault, grant read access to the KV data paths. File tokens also need `auth/token/lookup-self` and, if renewable, `auth/token/renew-self`.

## Add, rotate, and test

On **Credentials**, select **Add credential** for a writable store and enter the name and value. To replace an existing value, use **Rotate**. Rotation refreshes console-host connections that use the value. For a read-only store, update the value at its source. Use **Reload** for remote stores to clear the cache and refresh those sessions. Restart any separate MCP host to refresh its connections.

Select **Test** on the credential row. The console checks discovery on referencing servers or checks presence for an unused credential. Fingerprints help confirm which value is active. Test history resets when the console restarts or the store configuration changes.

The CLI also accepts a value through a hidden prompt or standard input. This example lists stores and adds or updates a value in the default writable store.

```sh
wyrit credentials stores
wyrit credentials set mcp-api
wyrit credentials list
```

Use `wyrit credentials test SERVER` with your configured server name to test discovery. Add `--config PATH` if you use a separate configuration.

## Move a header off an environment variable

1. Start the console with the environment variable available to its process.
2. Open **Credentials**, find the legacy environment reference, and choose **Move**.
3. Select a writable store and a credential name. Wyrit copies the value, preserves the header prefix, and tests the server with the new reference.
4. After a successful test, restart any separate MCP host with the updated config. Remove the old variable from its launch environment.

For a read-only destination, provision the value at its source. Edit the header in **Servers** to use the store reference, then test it before removing the variable.
