# Phase 40 Linux verification handoff

The operator verified Docker Desktop on 2026-11-30 with Linux 6.12 on arm64. The run used `systempaths=unconfined` and the `seccomp=unconfined` diagnostic. Readiness, all six containment probes, and the memory limit check passed. With the suite files present, 216 tests ran with 2 browser skips.

The image now copies the suite files. The verifier can produce and use a narrow seccomp profile. The offline tests check the generated rules and Docker arguments. A live run with the narrow profile is still pending. Run the following against the deployment daemon to confirm the narrow settings.

Check the daemon version. For a daemon using the built-in default, set `MOBY_REF` to its matching Moby source tag or commit before running the download. For a daemon with a configured profile, use the effective profile JSON from the daemon operator as `docker-seccomp-default.json`. Some older Moby trees keep the file under `profiles/seccomp`.

```sh
docker version --format '{{.Server.Version}}'
moby_source="https://raw.githubusercontent.com/moby/moby/${MOBY_REF:?Set MOBY_REF to the matching Moby tag or commit}"
curl -fsSLo docker-seccomp-default.json \
  "$moby_source/vendor/github.com/moby/profiles/seccomp/default.json" ||
  curl -fsSLo docker-seccomp-default.json "$moby_source/profiles/seccomp/default.json"
```

Build a profile for inspection or for the direct `docker run` command in the [Linux guide](LINUX.md). The narrow verification command builds the same profile in a temporary file and prints the settings it uses.

```sh
python3 scripts/docker-seccomp-profile.py docker-seccomp-default.json > docker-seccomp-narrow.json
scripts/verify-linux-container.sh --narrow docker-seccomp-default.json
```

Save the verifier output with the daemon version, kernel version, architecture, and baseline source revision. Enable Linux only after the verifier passes with the settings you plan to deploy.
