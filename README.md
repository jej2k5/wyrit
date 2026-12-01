# Wyrit

![Wyrit: programmatic tool calling for MCP. Agents combine MCP tool calls in one JavaScript script; Wyrit runs it in a sandbox with no network and no credentials, and the host keeps keys, write policy and run records.](.github/banner.png)

Wyrit lets agents find tools on MCP servers and combine calls in JavaScript. Wyrit runs the scripts in a restricted runtime and keeps credentials, policy, and run records in the host.

Install with Node.js, npm, and Git on your path.

```sh
npx github:jej2k5/wyrit
```

Setup can register Wyrit with Claude Code, Claude Desktop, Cursor, or Codex. If you skipped setup, use the installed launcher and your Wyrit config path to register with Codex.

```sh
codex mcp add wyrit -- /absolute/path/to/wyrit mcp --config /absolute/path/to/wyrit.toml --tools-from codex
```

Wyrit uses supported MCP servers already configured in the app that launches it. Restart the app after setup. Use Wyrit for multi-step work, lists, cross-server jobs, and changes. Use the app’s direct tools for a quick lookup.

Open `wyrit console` to check server health, review worklets, and inspect runs. Use **Change** on a server's write block to review and confirm write access. Try the same pages with fictional data and no setup.

```sh
wyrit demo
```

- [Quickstart](docs/QUICKSTART.md)
- [How-to guides](docs/how-to/README.md)
- [Linux sandbox verification](docs/LINUX.md)
- [Console](docs/CONSOLE.md)
- [Worklets](docs/WORKLETS.md)
- [Credentials](docs/CREDENTIALS.md)
- [Reference](docs/REFERENCE.md)
- [Changelog](CHANGELOG.md)

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
