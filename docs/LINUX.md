# Linux sandbox verification

## Docker Desktop

On 2026-11-30, the operator verified Wyrit inside Docker Desktop on its Linux 6.12 kernel on arm64. The readiness check, all six containment probes, and the memory limit check passed with two Docker settings. After adding the missing suite files to the image, 216 tests ran with 2 browser skips.

- `--security-opt seccomp=<narrow profile>` allows the two argument-matched namespace calls in `examples/container/seccomp-readiness-rules.json`. Docker's default syscall filter blocked namespace creation in the operator's run. The operator used `seccomp=unconfined` as a diagnostic. It removes Docker's outer syscall filter. The narrow profile still needs a live run. The baseline can still block mounts required by Bubblewrap. [Moby default seccomp profile](https://github.com/moby/profiles/blob/main/seccomp/default.json)
- `--security-opt systempaths=unconfined` removes Docker's default masked and read-only system path restrictions. Docker's read-only `/proc/sys` blocked Bubblewrap from writing `/proc/sys/user/max_user_namespaces` inside the new namespace. Bubblewrap uses that write to prevent nested user namespaces. [Moby system path defaults](https://github.com/moby/moby/blob/master/daemon/pkg/oci/defaults.go)

Use the narrow profile and run the full verifier on your daemon. The [Phase 40 handoff](HANDOFF_PHASE_40.md) shows how to get the matching baseline and generate the profile. From the repository root, with `docker-seccomp-narrow.json` in the current directory, run:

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
