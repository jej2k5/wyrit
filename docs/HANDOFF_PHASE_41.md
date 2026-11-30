# Phase 41 Linux verification handoff

The shipped narrow profile matches the rules the operator verified on Docker Desktop on 2026-11-30. With Docker 29.1.2, Linux 6.12, arm64, and `systempaths=unconfined`, readiness, all six containment probes, and the memory limit check passed. The suite ran 222 tests with 2 browser skips. [Linux verification guide](LINUX.md)

From the repository root, check the daemon version and fetch its matching default profile. Docker 29 and later use the `docker-v<version>` tag and the vendored profile path. The commands also try the older tag and profile path. Set `MOBY_REF` if your daemon build uses a different source tag or commit.

```sh
(
  set -e
  version=$(docker version --format '{{.Server.Version}}')
  printf 'Docker server %s\n' "$version"
  docker info --format '{{.KernelVersion}} {{.Architecture}}'

  fetch_profile() {
    moby_source="https://raw.githubusercontent.com/moby/moby/$1"
    curl -fsSLo docker-seccomp-default.json \
      "$moby_source/vendor/github.com/moby/profiles/seccomp/default.json" ||
      curl -fsSLo docker-seccomp-default.json "$moby_source/profiles/seccomp/default.json"
  }

  if [ -n "${MOBY_REF:-}" ]; then
    fetch_profile "$MOBY_REF"
  else
    fetch_profile "docker-v$version" || fetch_profile "v$version"
  fi
)
```

For a daemon with a custom profile, use its effective profile JSON as `docker-seccomp-default.json` in place of the download.

Run the verifier with the baseline. It generates and uses the narrow profile for this run.

```sh
scripts/verify-linux-container.sh --narrow docker-seccomp-default.json
```

To save the same narrow profile for the direct run in the Linux guide, generate it with the same baseline.

```sh
python3 scripts/docker-seccomp-profile.py docker-seccomp-default.json > docker-seccomp-narrow.json
```

Confirm exit code 0, readiness, all six containment probes, the memory limit check, and the full suite result. Save the output with the daemon version, kernel, architecture, and baseline source. Plain Linux hosts and Kubernetes remain unverified.
