# Phase 41: The narrow seccomp profile that works

Phase 40 added `scripts/docker-seccomp-profile.py` and a `--narrow` mode to `scripts/verify-linux-container.sh`. The profile adds only the rules in `examples/container/seccomp-readiness-rules.json` to Docker's default, and that file has just two rules: `clone` with the user-namespace flags and `unshare` with `CLONE_NEWUSER`. That isn't enough.

On 2026-11-30 the operator tested it on Docker Desktop (Docker 29.1.2, Linux 6.12, arm64). The baseline was Docker's default profile for that exact engine, from `moby/moby` tag `docker-v29.1.2`, `vendor/github.com/moby/profiles/seccomp/default.json`.

- **With only the two rules:** readiness fails with "bwrap: Failed to make / slave: Operation not permitted".
- **With `mount`, `umount2`, `pivot_root` and `sethostname` also allowed:** readiness passes, all six containment probes pass, the memory limits apply, and the full suite passes (222 tests, 2 browser skips). The run also used `--security-opt systempaths=unconfined`, and no `seccomp=unconfined` or `--privileged`.
- **Dropping any one of the four** fails at a named step:
  - without `mount`: "Failed to make / slave"
  - without `umount2`: "unmount old root"
  - without `pivot_root`: "pivot_root"
  - without `sethostname`: "Can't set hostname to wyrit"

Make the shipped profile the one that passed:

- **Rules:** add one rule to `examples/container/seccomp-readiness-rules.json` allowing `mount`, `umount2`, `pivot_root` and `sethostname` (action `SCMP_ACT_ALLOW`, no argument filters). Keep the existing two rules exactly as they are. Add nothing else.
- **The script:** `docker-seccomp-profile.py` still adds only what that file lists, and still refuses an allow-by-default baseline.
- **`docs/LINUX.md`:**
  - Say that the narrow profile is verified, with the date, Docker version, kernel, architecture, baseline source and the 222-test result.
  - List the six rules with one plain line each on why bubblewrap needs it.
  - Explain why allowing these four calls in seccomp is still narrow. Docker's default refuses them only to containers without `CAP_SYS_ADMIN`. A seccomp allow grants no capability: the kernel still checks capabilities, which inside the sandbox's own user namespace cover only that namespace's mounts and hostname.
  - Make the narrow profile the recommended setting, and keep `seccomp=unconfined` described only as a diagnostic.
  - A plain Linux host and Kubernetes stay unverified.
- **The handoff fetch command:** correct where to find the baseline. For Docker 29 and later, the tag is `docker-v<version>` and the file is `vendor/github.com/moby/profiles/seccomp/default.json`. Keep the older locations as fallbacks.

Every message is plain words.

Tests (offline):
- The rules file holds exactly the six allowances: `clone` and `unshare` with their existing argument filters, and the four calls with none.
- A profile built from a default-deny baseline includes all six and nothing more.
- `verify-linux-container.sh --narrow` still never passes `--privileged` or `seccomp=unconfined`. Check this with the fake `docker`.
- Every existing test still passes.

Produce the phase handoff, with the commands the operator runs to confirm `scripts/verify-linux-container.sh --narrow <baseline>` passes unchanged.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
