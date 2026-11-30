# Linux sandbox verification

## Docker Desktop

On 2026-11-30, the operator verified the narrow profile on Docker Desktop with Docker 29.1.2, Linux 6.12, and arm64. Readiness, all six containment probes, and the memory limit check passed. The suite ran 222 tests with 2 browser skips. The baseline was `vendor/github.com/moby/profiles/seccomp/default.json` from the Moby tag `docker-v29.1.2`. [Baseline profile](https://raw.githubusercontent.com/moby/moby/docker-v29.1.2/vendor/github.com/moby/profiles/seccomp/default.json)

Use the narrow profile with `--security-opt systempaths=unconfined`. This setting removes Docker's default masked and read-only system path restrictions. Docker's read-only `/proc/sys` blocked Bubblewrap from writing `/proc/sys/user/max_user_namespaces` inside the new namespace. Bubblewrap uses that write to prevent nested user namespaces. [Moby system path defaults](https://github.com/moby/moby/blob/master/daemon/pkg/oci/defaults.go)

The narrow profile adds six syscall allowances from `examples/container/seccomp-readiness-rules.json`.

- `clone` starts the sandbox child with the required namespace flags.
- `unshare` with `CLONE_NEWUSER` creates a new user namespace.
- `mount` isolates mount propagation and sets up the sandbox filesystem.
- `umount2` detaches the old root filesystem.
- `pivot_root` switches to the sandbox root filesystem.
- `sethostname` sets the hostname to `wyrit` in the sandbox's UTS namespace.

In the Docker 29.1.2 baseline, `mount`, `umount2`, and `sethostname` are allowed only for containers with `CAP_SYS_ADMIN`. The baseline has no allow rule for `pivot_root`. The narrow profile lets all four calls reach the kernel without granting any capability. The kernel still checks capabilities in the user namespace that owns the relevant mount or UTS namespace. [Baseline capability rules](https://github.com/moby/moby/blob/docker-v29.1.2/vendor/github.com/moby/profiles/seccomp/default.json#L603-L637)

Use `seccomp=unconfined` only as a diagnostic. It removes Docker's outer syscall filter.

Follow the [Phase 41 handoff](HANDOFF_PHASE_41.md) to get the matching baseline and run the verifier on your daemon. For a direct run, place `docker-seccomp-narrow.json` in the repository root and run the following.

```sh
docker build -f examples/container/Dockerfile -t wyrit-linux-verification .
docker run --rm \
  --security-opt "seccomp=$PWD/docker-seccomp-narrow.json" \
  --security-opt systempaths=unconfined \
  wyrit-linux-verification scripts/verify-linux.sh
```

## Plain Linux host

Plain Linux hosts remain unverified. On Ubuntu 24.04, AppArmor can restrict unprivileged user namespaces. Install Bubblewrap, libseccomp, util-linux, Python with venv support, and a glibc build of Node.js 26. If AppArmor denies Bubblewrap user namespace creation, review and load the [Bubblewrap profile](../examples/apparmor/wyrit-bwrap) for `/usr/bin/bwrap`.

From the checkout, run as a regular user:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install .
scripts/verify-linux.sh
```

## Kubernetes

Kubernetes remains unverified. Build the same verification image and make it available to the cluster. Run it as a non-root verification Pod with the workload's runtime and security settings. Use `scripts/verify-linux.sh` as the container command and `restartPolicy: Never` so the exit status is available. For a Pod named `wyrit-linux-verification`, collect the logs and exit code:

```sh
kubectl logs wyrit-linux-verification
kubectl get pod wyrit-linux-verification -o jsonpath='{.status.containerStatuses[0].state.terminated.exitCode}'
```

## Reading the result and enabling Linux

A pass requires exit code 0, `Containment probe readiness: PASS`, all six containment probes passing, and an `ok` result for the Linux hard and soft data segment limits. The full suite must pass with the native sandbox required. A refusal, a failed or missing probe, or a nonzero exit means the environment has failed verification. If the verifier refuses at readiness, it prints `Containment probes: NOT RUN (prerequisites failed).`

After the full verifier passes in the deployment environment, set `WYRIT_ENABLE_LINUX_SANDBOX=1` in the trusted Wyrit host process environment. Linux execution stays refused by default. The verifier sets the opt-in for its own checks. Repeat verification after changes to the kernel, launcher, runtime, or container policy.
