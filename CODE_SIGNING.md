# Code signing policy

> **Status:** The SignPath Foundation has accepted Mouser, and signing is being set up. No release is signed with its certificate yet. The release notes will say when the first signed Windows version is out.

When setup is finished, Windows releases will be signed under this policy:

**Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).**

Windows will then show **SignPath Foundation** as the publisher of `Mouser.exe`.

## What is signed

- Only `Mouser.exe`, built from this repository by the [release workflow](.github/workflows/release.yml) on GitHub-hosted runners.
- Libraries that come with Mouser, such as Qt and Python, are not signed as ours. They keep the signature of their own publisher, if they have one.
- Every release needs a manual approval before it is signed.

macOS and Linux downloads are not covered by this certificate. Starting with the first release after v3.7.5, the macOS app is signed with Mouser's own certificate, which is not from Apple. It helps macOS recognise an update as the same app, but macOS still blocks the first launch.

## Check where a download was built

Starting with the first release after v3.7.5, GitHub keeps a signed record that each download, on every system, was built from this repository by the release workflow. To check a file, install the [GitHub CLI](https://cli.github.com), sign in with `gh auth login`, and run this in the folder with the zip:

```bash
gh attestation verify Mouser-Linux.zip -R TomBadash/Mouser
```

Use the name of your own zip file. The record shows where the file came from. It does not remove the warnings that Windows and macOS show.

## Team roles

| Role | Who |
|---|---|
| Committers and reviewers | [Tom Badash](https://github.com/TomBadash) |
| Approvers | [Tom Badash](https://github.com/TomBadash) |

Changes from everyone else arrive as pull requests, and a reviewer checks them before they are merged. Everyone in this table uses multi-factor authentication for GitHub and for SignPath.

## Privacy policy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it, with one exception:

- **Update check.** Mouser asks GitHub whether there is a newer version, by default about once a day. The request contains Mouser's version number, and GitHub sees your IP address, as with any visit to its site. It contains nothing about you, your mouse or your settings. To turn it off, go to **General → Check for updates**. GitHub handles the request under its [privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

Mouser has no account, analytics or ads. Its settings and logs stay on your computer.

## Uninstall

See [Uninstall Mouser](README.md#uninstall) in the README.

## Report a problem

If a signed file looks wrong or behaves like malware, please [report it privately](https://github.com/TomBadash/Mouser/security/advisories/new).
