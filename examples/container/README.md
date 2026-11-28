# Container credentials

The example configuration reads the `github` credential from `/run/secrets/github` when the trusted host connects to the remote MCP server. Set the HTTPS URL and the exposed tool name in `wyrit.toml` to match your server.

Build the example image from the repository root. Provision a file named `github` outside the repository using your secret management tooling. Give the container user (UID 10001) read access to the file, for example by assigning it that owner and mode `0400`. Set `WYRIT_SECRET_FILE` to the absolute host path of the provisioned file.

```sh
docker build -f examples/container/Dockerfile -t wyrit-container .
docker run --rm \
  --mount "type=bind,src=$PWD/examples/container/wyrit.toml,dst=/opt/wyrit/wyrit.toml,readonly" \
  --mount "type=bind,src=$WYRIT_SECRET_FILE,dst=/run/secrets/github,readonly" \
  wyrit-container python3 -m wyrit.credentials test remote
```

Use the same mounts when starting a trusted host with this configuration. On Kubernetes, mount a Secret volume at `/run/secrets` with the key projected as `github`. Ensure the Wyrit user can read the file. Wyrit accepts projection links that stay inside the mount and refuses files or directories that are group- or world-writable. It strips one trailing LF from the file.

On a systemd service, provision the credential with `LoadCredential=` or `SetCredential=`, change the configured store type to `systemd`, and keep the same credential reference. Wyrit reads the file from the directory identified by `CREDENTIALS_DIRECTORY`.
