"""Automated verification suite for the Blast Radius submission.

This script exists so a judge (or anyone else) can run one command and get a
pass/fail answer on every checkable claim made in the README and Devpost
submission, rather than taking them on faith. It does not replace `pytest`;
it complements it by checking things pytest doesn't (file presence, license
detectability, and parity between the checked-in canonical examples and what
the code actually produces right now).

Usage:
    python scripts/verify.py

Exit code is 0 if every check passes, 1 otherwise. Each check prints
PASS/FAIL with a short reason.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from agent.writeback import render_pr_comment_markdown  # noqa: E402
from scripts.scenarios import breaking_scenario, safe_scenario  # noqa: E402

_failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        _failures.append(name)


def check_required_files_exist() -> None:
    required = [
        "LICENSE",
        "NOTICE",
        "README.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "requirements.txt",
        "pyproject.toml",
        ".github/workflows/blast-radius.yml",
        "action/action.yml",
        "agent/graph.py",
        "agent/datahub_client.py",
        "agent/classify.py",
        "agent/writeback.py",
        "action/src/diff_parser.py",
        "action/src/entrypoint.py",
        "skills/datahub-blast-radius/SKILL.md",
        "skills/datahub-blast-radius/skill.json",
        "docs/architecture.md",
        "examples/impact_report_breaking.md",
        "examples/impact_report_safe.md",
        "examples/writeback_payload.json",
        "examples/evidence_manifest.json",
    ]
    for rel_path in required:
        path = REPO_ROOT / rel_path
        check(f"file exists: {rel_path}", path.exists() and path.stat().st_size > 0)


def check_license_is_apache2() -> None:
    text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    check(
        "LICENSE is Apache License 2.0 (verbatim boilerplate present)",
        "Apache License" in text and "Version 2.0, January 2004" in text,
    )


def check_example_parity() -> None:
    """The core rigor check: regenerate both scenarios right now, from the
    same fixtures and same code, and confirm the output is byte-identical to
    the canonical examples checked into `examples/`. If someone edits
    `agent/classify.py` or `agent/writeback.py` and forgets to re-run
    `scripts/generate_examples.py`, this check fails loudly instead of
    silently letting the repo's examples drift from reality.
    """
    breaking_actual = render_pr_comment_markdown(breaking_scenario()) + "\n"
    safe_actual = render_pr_comment_markdown(safe_scenario()) + "\n"

    breaking_checked_in = (REPO_ROOT / "examples" / "impact_report_breaking.md").read_text(encoding="utf-8")
    safe_checked_in = (REPO_ROOT / "examples" / "impact_report_safe.md").read_text(encoding="utf-8")

    check(
        "examples/impact_report_breaking.md matches live-regenerated output byte-for-byte",
        breaking_actual == breaking_checked_in,
    )
    check(
        "examples/impact_report_safe.md matches live-regenerated output byte-for-byte",
        safe_actual == safe_checked_in,
    )


def check_breaking_scenario_actually_breaking() -> None:
    """Sanity-check the semantic claim, not just file presence: the
    'breaking' example must actually classify at least one asset as
    BREAKING, and the 'safe' example must classify zero assets above SAFE."""
    from agent.models import RiskLevel

    breaking_report = breaking_scenario()
    safe_report = safe_scenario()
    check(
        "breaking scenario contains at least one BREAKING asset",
        any(r.level == RiskLevel.BREAKING for r in breaking_report.asset_risks),
    )
    check(
        "safe scenario contains zero BREAKING or RISKY assets",
        all(r.level == RiskLevel.SAFE for r in safe_report.asset_risks),
    )


def check_writeback_payload_shape() -> None:
    payload = json.loads((REPO_ROOT / "examples" / "writeback_payload.json").read_text(encoding="utf-8"))
    check("writeback_payload.json has a 'tag' key with an aspect", "aspect" in payload.get("tag", {}))
    check(
        "writeback_payload.json has a 'structured_property' key with an aspect",
        "aspect" in payload.get("structured_property", {}),
    )


def check_evidence_manifest() -> None:
    manifest = json.loads((REPO_ROOT / "examples" / "evidence_manifest.json").read_text(encoding="utf-8"))
    check(
        "evidence_manifest.json is explicitly labeled as a replay/sanitized recording",
        manifest.get("label") == "replay" and "sanitized" in manifest.get("notes", "").lower(),
    )
    check("evidence_manifest.json contains at least one recorded tool call", len(manifest.get("tool_calls", [])) > 0)


def check_pytest_passes() -> None:
    result = subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q"], cwd=REPO_ROOT, capture_output=True, text=True)
    check("pytest tests/ passes", result.returncode == 0, detail=result.stdout[-2000:] + result.stderr[-2000:])


def main() -> int:
    check_required_files_exist()
    check_license_is_apache2()
    check_example_parity()
    check_breaking_scenario_actually_breaking()
    check_writeback_payload_shape()
    check_evidence_manifest()
    check_pytest_passes()

    print()
    if _failures:
        print(f"{len(_failures)} check(s) FAILED: {_failures}")
        return 1
    print("All checks PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
