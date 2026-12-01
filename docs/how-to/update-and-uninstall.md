# Update or uninstall Wyrit

Use this to change the installed version or remove your install.

## Before you start

These commands apply to a Wyrit tool install managed by uv, including the npx install. Keep `uv` on PATH.

## Steps

### Update

1. Run `wyrit update` to reinstall from the recorded source. For a Git install, use `wyrit update --ref REF` and replace `REF` with the desired tag. A branch or commit also works.
2. Restart your app.

### Uninstall

1. Run `wyrit uninstall` to remove the tool, its app registrations, and its installed skills. The config and credentials stay in place. To also remove the config, install record, and listed desktop credentials, use `wyrit uninstall --purge`. External stores keep their entries.
2. If purging, review **Desktop credentials to remove** and answer `Continue with uninstall and purge`. Declining cancels the operation before it changes anything.
3. Answer the separate app registration and skill removal prompts when shown.

## Check it worked

After updating, look for `Wyrit updated.` and run `wyrit status`. After removal, look for `Wyrit uninstalled.` and read any app cleanup messages. Follow the command or file path shown if an app entry remains.

## Undo

To return to a previous Git version, update with its ref. To recover an uninstall, install and register Wyrit again. After a purge, restore the config and any credential entries you need from their sources.

## Related guides

- [Install Wyrit and connect your app](install-and-connect.md)
