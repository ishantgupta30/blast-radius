# Security Policy

## Supported versions

Blast Radius is a hackathon-originated project under active development.
Only the `main` branch is currently supported.

## Reporting a vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.
Instead, email the maintainers (see repository "About" section for current
contact) with:

- A description of the vulnerability and its potential impact
- Steps to reproduce, or a proof of concept
- Any suggested remediation, if you have one

We aim to acknowledge reports within 5 business days.

## Scope notes specific to this project

Blast Radius handles two categories of sensitive material that reviewers
and contributors should be aware of:

1. **DataHub credentials** (`DATAHUB_TOKEN`, `DATAHUB_GMS_URL`) — these grant
   read and, for write-back, write access to an organization's metadata
   graph. Never commit real values; `.env.example` contains placeholders
   only, and `.gitignore` excludes `.env`.
2. **LLM API keys** (`ANTHROPIC_API_KEY`) and **GitHub tokens**
   (`GITHUB_TOKEN`) — used only for classification-explanation text and for
   posting PR comments / check statuses, respectively. The rule-based risk
   decision in `agent/classify.py` never depends on the LLM, by design, so a
   compromised or misbehaving LLM call cannot silently downgrade a real
   BREAKING classification to SAFE.

All write-back operations in `agent/datahub_client.py` are additive
(tag/property/note attachment) and reversible via `resolve_risk()`; none of
them delete or mutate existing DataHub entities or lineage edges.
