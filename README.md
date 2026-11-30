# Wyrit

[Record and review worklets](docs/WORKLETS.md).

```sh
npx github:jej2k5/wyrit
```

With Node.js, npm, and Git available, this installs Wyrit with uv, writes the config, offers to add Wyrit to the MCP clients it finds, and opens the console.

- `wyrit status` shows the install, config, console, and client state.
- `wyrit update` updates Wyrit from its install source.
- `wyrit doctor` checks the install and sandbox.
- `wyrit uninstall` removes Wyrit and its client registrations.

For a virtual environment and pip install, see the [manual quickstart](docs/QUICKSTART.md#manual-install).

Wyrit is an open-source, local-first capability execution layer for AI agents. Agents discover relevant capabilities, compose them in JavaScript, and execute that code inside a restricted disposable runtime. Credentials, authorization, upstream MCP/API/data connections, and execution accounting remain in the trusted Wyrit host.

## Architecture

```text
Agent <-> MCP: search / execute <-> Wyrit Host <-> MCP / API / data
                                  ^
                                  | bounded invocation protocol
                                  v
                         Disposable JS runtime
```

The runtime receives no ambient credentials, network, filesystem, shell/process, or package-loading authority. Platform-specific sandboxing reinforces this contract and must fail closed when a promised guarantee cannot be enforced.

The architecture and build roadmap are grounded in source inspection plus REA investigation of Cloudflare Code Mode. See `docs/research/` and `docs/REFERENCE_ARCHITECTURE.md`.

## Management console

After installing Wyrit, run `wyrit console` and open `http://127.0.0.1:4790`. Use **Overview** to spot issues and open the filtered **Runs** feed. **Credentials** shows which downstream servers use each reference. **Worklets** provides review and approval, and **MCPxy** provides pairing and a live check. Use **Servers** and **Capabilities and policy** to manage connections, tool exposure, and execution limits.

The quickstart covers the console and includes credential store examples for desktop, container, cloud, Vault, and 1Password. [Wyrit quickstart](docs/QUICKSTART.md)
