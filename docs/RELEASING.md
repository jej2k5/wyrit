# Release Wyrit

1. Bump the version in `pyproject.toml` and `package.json` together. Run `python -m unittest discover -s tests` to check that they match.
2. In the [changelog](../CHANGELOG.md), replace the unreleased heading with the version and release date.
3. Commit and push the version bump and changelog. Tag that commit with `git tag v<version>`, using the exact version from both files.
4. Push the tag with `git push origin v<version>`.

`npx github:jej2k5/wyrit` runs the installer from the GitHub repository. The installer uses the tag that matches its package version when the tag exists. Wyrit releases do not require publishing to npm or PyPI.

Fetch buildctl's receipts from GitHub, then verify the commit you want to check.

```sh
git fetch origin refs/buildctl/evidence:refs/heads/buildctl/evidence
buildctl evidence verify <commit>
```
