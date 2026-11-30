# Phase 40: Linux, verified in Docker

On 2026-11-30 the operator ran `scripts/verify-linux-container.sh` on Docker Desktop (Linux kernel 6.12, arm64). Here is what happened, in order:

1. **Docker defaults:** refused. Bubblewrap could not create a user namespace. The kernel allows them (`/proc/sys/user/max_user_namespaces = 31319`), there is no AppArmor, and `unshare --user` fails with EPERM, so Docker's default seccomp filter is the cause.
2. **With `--security-opt seccomp=unconfined`:** refused again, this time with "bwrap: cannot open /proc/sys/user/max_user_namespaces: Read-only file system". Wyrit's sandbox stops nested user namespaces by writing that setting inside the new namespace, and Docker mounts `/proc/sys` read-only.
3. **With `seccomp=unconfined` and `systempaths=unconfined`:** readiness passed, and so did all six containment probes (host file read and write, environment, process spawn, TCP, Unix IPC). The memory limits applied.
4. **The tests in that run:** 9 failed, only because the image lacks files that later phases' tests read: `README.md`, `docs/`, `package.json`, `bin/`, `scripts/demo.py`, `wyrit.example.toml`, `examples/`, `.github/`, `prompts/`. With those copied in, all 216 tests passed, with 2 skipped for want of a browser.

Make that result repeatable and documented. Keep the security model as it is.

- **The image** (`examples/container/Dockerfile`, `Dockerfile.dockerignore`): copy what the test suite reads, so `scripts/verify-linux.sh` passes in the stock image. Keep the runtime user, packages and layout. Keep secrets, `.git`, local state and virtual environments out of the image through the ignore file.
- **The narrow seccomp profile:** add `scripts/docker-seccomp-profile.py`. It takes Docker's default seccomp profile (a path the operator supplies) and writes a profile with only `examples/container/seccomp-readiness-rules.json` added.
  - It refuses a baseline that isn't default-deny, and refuses to add any rule beyond that file.
  - `verify-linux-container.sh` already builds this profile inline for its diagnostic. Have it use the script instead.
  - Add a mode that runs the full verification with `--security-opt seccomp=<narrow profile> --security-opt systempaths=unconfined`, and prints which settings it used.
  - Never use `--privileged`. Never use `seccomp=unconfined` except as a labelled diagnostic.
- **`docs/LINUX.md`** (new): where Linux stands, in plain words.
  - **Verified:** inside Docker on Docker Desktop's Linux kernel, with the date, kernel and architecture above. It needs exactly two Docker settings, and the doc says why each one is needed and what it relaxes.
  - **Not verified:** a plain Linux host, such as Ubuntu 24.04 with its AppArmor limits on unprivileged user namespaces, and Kubernetes. Say what to run on each, and what a pass and a fail look like.
  - **Enabling:** `WYRIT_ENABLE_LINUX_SANDBOX=1` stays required, and the doc says when to set it.
  - **The settings to run with:** the exact `docker run` settings, with the narrow profile as the recommendation and `seccomp=unconfined` named only as a diagnostic.
  - Point the README and `docs/QUICKSTART.md`'s Linux note to it. Leave the phase 19 handoff as history.
  - `docs/SECURITY_MODEL.md` is a pinned document, so don't edit it. The operator has already added a link from it to `docs/LINUX.md`, so `LINUX.md` must exist for the link test to pass.
- **Receipts note:** in `docs/RELEASING.md`, add how to fetch buildctl's receipts from GitHub: `git fetch origin refs/buildctl/evidence:refs/heads/buildctl/evidence`, then `buildctl evidence verify <commit>`.

Every message is plain words.

Tests (offline):
- `docker-seccomp-profile.py` adds exactly the readiness rules to a default-deny baseline. It refuses an allow-by-default baseline, a missing file and extra rules.
- `verify-linux-container.sh` passes the narrow-profile settings in the new mode, and never passes `--privileged`. Check this with a fake `docker` on PATH that records its arguments.
- The Dockerfile copies every top-level path the test suite opens, so a test lists the files the tests read and checks the Dockerfile covers them.
- The link test passes with `docs/LINUX.md` added.

Produce the phase handoff, with the operator's commands to fetch Docker's default profile, build the narrow profile and run the narrow verification.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
