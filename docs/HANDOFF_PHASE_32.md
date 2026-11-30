# Phase 32 handoff

Run this command after pushing the phase branch to `jej2k5/wyrit`.

```sh
npx github:jej2k5/wyrit#<branch> --ref <branch> --print --no-open
```

Replace both `<branch>` placeholders with the pushed branch name. Check that the command exits successfully and previews registration for each detected MCP client. On macOS with uv's default tool bin directory, each registration should name the absolute path to `~/.local/bin/wyrit`.

Setup checks the launcher and its resolved target against the npm `_npx` directory and the uv cache. It accepts the uv tool environment even when that environment contains `CACHEDIR.TAG`. A refusal names the cache and gives the two commands to install Wyrit and retry setup. [npm cache configuration](https://docs.npmjs.com/cli/v11/using-npm/config/#cache) · [uv cache directory](https://docs.astral.sh/uv/concepts/cache/#cache-directory)

Run `python -m unittest discover -s tests` for the offline checks. The fake uv install creates a tagged tool environment. The shim test runs the installed launcher and checks the Cursor registration preview. The setup tests also check Claude Code and Claude Desktop previews and both cache refusals.
