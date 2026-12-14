# Security Policy

## Supported versions

Security fixes go into `main`. Update your copy of the skill (or the plugin) before reporting, since the issue may already be fixed.

## Reporting a vulnerability

Please don't open a public issue for a security problem.

Report it privately instead, using either of these:

- **GitHub private vulnerability reporting**: https://github.com/kevwillow/scaffold-claude-skill/security/advisories/new
- **Email**: kev@gurutechnology.services

Include the steps to reproduce it and what an attacker could do with it. A minimal schema or preset file that triggers the problem is ideal.

This skill is maintained by one person as a hobby, so I can't promise a response time, but security reports get looked at before anything else. Once it's fixed, I'm happy to credit you if you'd like.

## What counts as a security issue

The validators (`validate_schema.py`, `validate_preset.py`) use the Python standard library only, read the files you point them at, and never touch the network. In scope, for example:

- a schema or preset that passes validation here but that Scaffold itself would reject as unsafe (the validators mirror Scaffold's rules)
- a crafted file that makes a validator hang, crash in a way that hides a problem, or read or write anything other than the files it was given
- a password or secret in a preset that the validators should flag and don't

Out of scope: the CLI tool a schema describes, and what Scaffold does when you run it. Report those to the [Scaffold repo](https://github.com/kevwillow/scaffold/security).

## How the code is checked

Every pull request and push to `main` runs the validator test suite on the oldest and newest supported Python, CodeQL analysis of the Python code and the workflow files, and an OpenSSF Scorecard run on `main`. Every action is pinned to a full commit SHA, and Dependabot keeps those pins current. A weekly job checks the mirrored files still match Scaffold. Both validators have Atheris fuzz targets (`tests/fuzz/`) that ClusterFuzzLite runs on any pull request touching them and weekly.

## Not covered yet

Gaps the OpenSSF Scorecard still reports, and where each one stands:

- **Branch protection and code review**: repository settings the maintainer turns on; as a one-person project, PRs have no second approver.
- **Signed releases**: there are no releases yet; the skill ships from `main`. If tagged releases start, they'll carry signed provenance.
- **OpenSSF Best Practices badge**: not applied for yet.
