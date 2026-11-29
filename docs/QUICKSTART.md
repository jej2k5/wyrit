# Wyrit quickstart

## Run standalone

From the repository root, install Wyrit with Python 3.11 or later. Put Node.js on PATH for guest execution. On Linux, follow the [native sandbox verification handoff](HANDOFF_PHASE_19.md) before enabling guest execution.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
cp wyrit.example.toml wyrit.toml
```

For a first downstream server, save this as `hello_mcp.py` next to `wyrit.toml`. It uses the MCP SDK installed with Wyrit.

```python
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

server = FastMCP("hello")

@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
def greet(name: str) -> dict[str, str]:
    return {"greeting": f"Hello, {name}!"}

if __name__ == "__main__":
    server.run()
```

Append this to `wyrit.toml` and replace both paths with absolute paths in your checkout.

```toml
[servers.hello]
namespace = "hello"
transport = "stdio"
command = "/path/to/wyrit/.venv/bin/python"
args = ["/path/to/wyrit/hello_mcp.py"]
expose = ["greet"]
```

Start the console with `python -m wyrit.console --config wyrit.toml` and open `http://127.0.0.1:4790`. Check the server under **Servers** and look for `hello.greet` under **Capabilities and policy**.

Configure your MCP client to launch the virtual environment's Python as a stdio server with arguments `-m wyrit.mcp_server --config /path/to/wyrit/wyrit.toml`. Call Wyrit's `search` tool with `{"query":"greet"}`, then pass this JavaScript as the `source` argument to `execute`.

```javascript
return await tools.call("hello.greet", {name: "Ada"});
```

The run returns a greeting and records a `SUCCEEDED` action. The console and MCP process each load their own host. After editing the configuration, reload the console and restart the MCP process.

## Use the management console

| Page | What you can do |
|---|---|
| **Overview** | Check server health, today's activity, the last five runs, and items under **Needs you**. Select a total or an item under **Needs you** to open the corresponding filtered Runs feed. |
| **Servers** | Add, edit, test, enable, or remove a downstream server. Use credential references for HTTPS headers. |
| **Credentials** | See configured stores, credential status, and the servers that use each reference. Test references here, and add or rotate entries in writable stores. Manage read-only stores in their source systems. |
| **Capabilities and policy** | Search discovered tool IDs and schemas, control exposure and write allowances, and configure execution limits. |
| **Recipes** | Review pending, unapproved, or stale recipes and inspect their source, schema, and declared capabilities. Approve or reject proposals and manage recipes in the library. Set `recipes_path` in the TOML to enable recipes. |
| **MCPxy** | Pair an HTTPS upstream using a credential-store reference, inspect discovered tools, and open run IDs from the latest live check. |
| **Runs** | Filter the ledger by outcome, server name, capability ID, recipe name, or period. Search by full or partial run ID. Open a row for retained source, individual calls, failure reasons, and ledger evidence. From a successful run with retained source, choose **Save as recipe** to submit it for review. |

Select **Apply filters** to combine Runs filters. Server names, capability IDs, and recipe names match exactly. Run ID search ignores case. The unfiltered live feed starts with the latest 50 ledger entries, and filtered views search older entries too. **Pause feed** holds the visible feed while you inspect it. The **Activity window** controls the capability, policy, and server history views. If a call has an unknown outcome, check the downstream system before retrying.

## Choose a credential store

Choose the store where the trusted Wyrit host runs. Set `credentials.default` to the alias from one example below. An HTTPS header can select a different store with `store = "alias"` in its reference. For example, under `[servers.remote.headers]` use `Authorization = { secret = "mcp-api", prefix = "Bearer " }`.

**Desktop.** Select the platform store automatically. Wyrit uses Keychain on macOS, libsecret on Linux, and Windows Credential Manager on Windows.

```toml
[credentials]
default = "auto"
```

**Container.** Mount one file per secret in a read-only directory. For a reference named `mcp-api`, mount `/run/secrets/mcp-api`.

```toml
[credentials]
default = "mounted"

[credentials.stores.mounted]
type = "file"
path = "/run/secrets"
```

**Cloud.** Install the extra for the provider, such as `python -m pip install '.[aws]'` from this checkout. Grant the host identity read access to the chosen secret names. This example reads `production/mcp-api` from AWS Secrets Manager. The [sample config](../wyrit.example.toml) also shows Google Secret Manager and Azure Key Vault.

```toml
[credentials]
default = "cloud"

[credentials.stores.cloud]
type = "aws"
region = "us-east-1"
prefix = "production/"
```

**HashiCorp Vault.** Use a KV v2 mount. This example reads the `access` field under `production/services/mcp-api`. Supply the host's Vault login token through the mounted file. The sample config also documents AppRole.

```toml
[credentials]
default = "team"

[credentials.stores.team]
type = "vault"
address = "https://vault.example.com"
mount = "secret"
path = "production/services"
field = "access"
token_file = "/run/secrets/vault-token"
```

**1Password.** Install `op` and enable its desktop integration. This example resolves `mcp-api` to the `password` field on the **MCP API** item in the **Production** vault. For a headless host, install the `1password` extra and configure `service_account_token_file`.

```toml
[credentials]
default = "team"

[credentials.stores.team]
type = "1password"
vault = "Production"
field = "password"
items = { mcp-api = "MCP API" }
```

## Optionally pair with MCPxy

Open **MCPxy** in the console, enter the HTTPS base URL, upstream slug, credential store, and name of the secret for the proxy credential, then select **Save pairing**. Use a test upstream and follow the [live check handoff](HANDOFF_PHASE_28.md) to verify discovery and write denial.

You can also configure an MCPxy server directly in TOML. With MCPxy running and a GitHub upstream configured, uncomment the MCPxy block in `wyrit.example.toml` or add it to your existing Wyrit config.

```toml
[servers.mcpxy]
namespace = "github"
transport = "http"
url = "https://proxy.example.com/mcp/github"
expose = ["list_issues"]

[servers.mcpxy.headers]
Authorization = { env = "MCPXY_PROXY_TOKEN", prefix = "Bearer " }
```

Use your MCPxy HTTPS address and upstream slug in `/mcp/<upstream>`. Wyrit requires HTTPS for credential headers. Supply `MCPXY_PROXY_TOKEN` from your secret manager in the environment of each trusted Wyrit process before launch. MCPxy holds the upstream credentials and sees requests attributed to the proxy credential. Wyrit resolves the bearer header in the host and runs guest JavaScript with an empty process environment.

Check discovery in the console, then use `search` to get the tool ID and input schema before calling it with `execute`. Adjust `expose` to the tool names your upstream advertises. If the selected read tool lacks read-only annotations, verify its behavior and set `classification = "read"` in its per-tool configuration. Wyrit denies writes by default.

MCPxy refuses some calls before it forwards them upstream. Wyrit records these as `DENIED` actions, and the ledger's `reason` shows why:

| MCPxy error | Ledger reason |
|---|---|
| `policy_blocked:write_denied` | `WRITE_POLICY` |
| `policy_blocked:tool_denied` | `TOOL_POLICY` |
| `policy_blocked:method_denied` | `METHOD_POLICY` |
| `policy_blocked:size_exceeded` | `SIZE_LIMIT` |
| `policy_blocked:plan_cap_exceeded` | `PLAN_CAP` |
| `policy_blocked:redaction_not_configured` | `REDACTION_REQUIRED` |
| `policy_blocked:policy_resolver_error` | `POLICY_UNAVAILABLE` |
| `token_mapping_not_found` | `CREDENTIAL_MAPPING` |
| `upstream_not_authorized:<upstream>` | `UPSTREAM_NOT_AUTHORIZED` |

Guest scripts see `error.reason` as `WRITE_POLICY` for a write refusal and `NOT_AUTHORIZED` for the others. Wyrit matches each refusal on its exact code and message. Any other error, including `upstream_unavailable` and `proxy_overloaded`, stays `OUTCOME_UNKNOWN`, because the request may already have reached the upstream.

See the [phase handoff](HANDOFF_PHASE_20.md) for the live operator check.
