# Contributing

- **Offline and read-only by default.** No network calls (except `veil update`, which runs Homebrew, `mas` and
  `softwareupdate`), no telemetry. Anything that changes the Mac goes through `veil fix` or `--apply`: a dry run with
  the exact command and its undo, an approval, then a check.
- **Never print secrets or personal data.** Checks report setting values and counts, never passwords, history, URLs
  or file contents.
- **Don't guess a format.** When a check reads an app's settings, say where the format comes from (the app's source,
  its docs, or `veil … discover` output) in a comment.
- **macOS's own bash 3.2.** No bash 4 features in `veil`; Python helpers use the standard library only.
- **README in the same change.** Every change that alters what a command does updates its row in README.md.
- **No personal data in code, tests or docs:** use placeholders (`<user>`, `example.com`).
- **Publishing** (maintainers): `tools/publish.sh` pushes the committed files minus the private ones as one new
  commit on the public repo, dated in UTC (+0000); the private history stays local. Set the target once:
  `git config veil.publicRemote <url>`. `--fresh` makes that commit a root commit and replaces the public history
  (`--force-with-lease`).
