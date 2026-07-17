"""Thin wrapper around the GitHub REST API, used to post the Impact Report
as a PR comment and to set a commit status ("check") reflecting risk level.

Uses `requests` directly against `api.github.com` rather than `PyGithub`, to
keep the dependency footprint small for a component that only needs three
endpoints (issue comments, commit statuses, PR file diff listing).
"""

from __future__ import annotations

from typing import Any

import requests

_API_BASE = "https://api.github.com"


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def post_pr_comment(repo: str, pr_number: int, markdown_body: str, token: str) -> dict[str, Any]:
    """Post `markdown_body` as a new issue comment on the given PR.

    GitHub treats PRs as issues for the comments API, so this hits
    `POST /repos/{repo}/issues/{pr_number}/comments`.
    """
    url = f"{_API_BASE}/repos/{repo}/issues/{pr_number}/comments"
    resp = requests.post(url, headers=_headers(token), json={"body": markdown_body}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def set_check_status(repo: str, sha: str, state: str, description: str, token: str, context: str = "blast-radius") -> dict[str, Any]:
    """Set a commit status on `sha`.

    `state` must be one of GitHub's accepted values: 'error', 'failure',
    'pending', 'success'. Callers map RiskLevel.BREAKING -> 'failure',
    RiskLevel.RISKY -> 'success' (with a warning description; RISKY does not
    block merge by design), RiskLevel.SAFE -> 'success'.
    """
    valid_states = {"error", "failure", "pending", "success"}
    if state not in valid_states:
        raise ValueError(f"state must be one of {valid_states}, got {state!r}")
    url = f"{_API_BASE}/repos/{repo}/statuses/{sha}"
    payload = {"state": state, "description": description[:140], "context": context}
    resp = requests.post(url, headers=_headers(token), json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()


def get_pr_diff_files(repo: str, pr_number: int, token: str) -> list[dict[str, Any]]:
    """Return the list of changed files for a PR via
    `GET /repos/{repo}/pulls/{pr_number}/files`. Used by the raw-SQL
    (non-dbt-manifest) diff path to locate which `.sql` files changed."""
    url = f"{_API_BASE}/repos/{repo}/pulls/{pr_number}/files"
    resp = requests.get(url, headers=_headers(token), timeout=30, params={"per_page": 100})
    resp.raise_for_status()
    return resp.json()


def get_pr_head_sha(repo: str, pr_number: int, token: str) -> str:
    """Return the head commit SHA of a PR, needed to attach a check status to
    the exact commit under review."""
    url = f"{_API_BASE}/repos/{repo}/pulls/{pr_number}"
    resp = requests.get(url, headers=_headers(token), timeout=30)
    resp.raise_for_status()
    return resp.json()["head"]["sha"]
