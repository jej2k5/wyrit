# Phase 24 handoff

Configure a read-only cloud store under `[credentials.stores.NAME]` and select it with `credentials.default` or a header reference’s `store` field. See `wyrit.example.toml` for examples. Keep the host identity scoped to reading the configured secrets.

| Store | Install | Settings | Host identity |
| --- | --- | --- | --- |
| AWS Secrets Manager | `pip install 'wyrit[aws]'` | `region` and optional `prefix`. The secret ID is the prefix followed by the credential name. A header reference may specify `field` to select a string from a JSON object. | Standard AWS credential chain |
| Google Secret Manager | `pip install 'wyrit[gcp]'` | `project` and optional `version`, which defaults to `latest`. | Application Default Credentials |
| Azure Key Vault | `pip install 'wyrit[azure]'` | `vault_url` as an HTTPS vault origin. | DefaultAzureCredential |

The trusted host resolves the credential when connecting to a configured HTTPS server. Each cloud lookup has a five-second deadline. Successful values are cached in memory per store for up to `cache_seconds`, which defaults to 300. Set it to 0 to disable caching. Reload clears the cache and reconnects cloud-backed servers so they pick up rotated values. A failed lookup names the credential and store and blocks the connection without trying a fallback. The console and connection test report safe reasons such as `not found`, `access denied`, and `unreachable`.

For a live check, configure servers named `aws-check`, `gcp-check`, and `azure-check` with headers referencing the respective stores. Run the applicable command as the trusted host identity. A successful check prints only the connection result.

- AWS: `python -m wyrit.credentials --config wyrit.toml test aws-check`
- GCP: `python -m wyrit.credentials --config wyrit.toml test gcp-check`
- Azure: `python -m wyrit.credentials --config wyrit.toml test azure-check`

Run `python -m unittest discover -s tests` for offline verification. The cloud tests inject fake SDK clients. Live cloud identities and endpoints were not exercised.
