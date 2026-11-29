# Phase 31 handoff

Run `npx github:jej2k5/wyrit` with Node.js, npm, and Git available. When uv is missing, the shim shows Astral's installer command and asks before running it. Pass `--yes` after the repository argument to approve the uv install and allow Wyrit setup to register with detected MCP clients.

For a branch pushed to `jej2k5/wyrit`, use:

```sh
npx github:jej2k5/wyrit#<branch> --ref <branch> --print --no-open
```

Replace both `<branch>` placeholders. The GitHub fragment picks the shim. The `--ref` argument picks the Python package revision. With no `--ref`, the shim checks for its version tag and falls back to `main` if GitHub has no matching tag.

Run `scripts/verify_install.sh` from the checkout for the network check. Pass `--ref <branch>` to install the Python package from a pushed branch. The script runs the local npm package with a temporary HOME, previews setup, and runs the installed `wyrit doctor`. It reports both exit results. The preview leaves the HOME without a Wyrit config or running console, so those doctor checks fail in the fresh HOME. Review the individual doctor lines, including the installation metadata and Node.js checks.

Run `python -m unittest discover -s tests` for the offline checks. The installer tests use fake commands and skip when Node.js is missing. The fake commands use POSIX executables.
