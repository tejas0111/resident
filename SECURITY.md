# Security

## What this project does

`resident.py` reads local files and builds prompts. It does not execute repository code
by default. The `run` command executes exactly the command you pass to `--cmd`, through
the shell, so only run commands you would run yourself. It does not install dependencies,
and sends nothing anywhere unless you run `call` with an endpoint you configure.

`pack` excludes likely credential files by default (`.env`, private keys, keystores,
credential files). That is a safety default, not a security boundary: review a packed
prompt before sending it anywhere, and use `--include-secrets` only deliberately.

## Reporting

Do not open a public issue for a vulnerability. Report privately to the maintainers
(email in the repository profile) with:

- what you found,
- a minimal reproduction,
- affected version or commit.

You can expect an acknowledgement within a few days and a fix or mitigation plan for
confirmed issues.

## Supported versions

The latest release on `main`. This is a small project; fixes land on `main`.

## Out of scope

- Prompt injection from repository content. A whole-repo prompt can contain hostile text;
  treat model output as untrusted and review diffs before applying them.
- Third-party endpoints you configure in `call`. Their security is theirs.
