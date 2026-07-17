"""CLI entrypoint for the Blast Radius GitHub Action.

Two modes:
  1. Default (PR opened/synchronized): compute impact, post a PR comment,
     set a check status, and write risk tags back to DataHub.
  2. `--resolve` (PR merged/closed): recompute the (now presumably clean)
     impact and clear any previously-applied risk tags.

Runnable standalone for local testing:
    python -m action.src.entrypoint --help
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from action.src.diff_parser import get_changed_dbt_models
from action.src.github_client import post_pr_comment, set_check_status, get_pr_head_sha
from agent.config import MissingConfigError, get_settings
from agent.datahub_client import DataHubClient
from agent.graph import run as run_graph
from agent.models import RiskLevel
from agent.writeback import resolve_risk

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("blast_radius.entrypoint")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="blast-radius",
        description="Compute and report the downstream blast radius of a dbt/SQL schema change, "
        "writing the finding back to DataHub.",
    )
    parser.add_argument("--before-manifest", type=Path, required=True, help="Path to the pre-change dbt manifest.json")
    parser.add_argument("--after-manifest", type=Path, required=True, help="Path to the post-change dbt manifest.json")
    parser.add_argument("--repo", type=str, required=True, help="owner/repo, e.g. acme/analytics")
    parser.add_argument("--pr-number", type=int, required=True)
    parser.add_argument("--resolve", action="store_true", help="Clear previously-applied risk tags instead of applying new ones (run on PR merge/close).")
    parser.add_argument("--no-writeback", action="store_true", help="Skip writing to DataHub (dry run); still posts the PR comment/check.")
    parser.add_argument("--no-github", action="store_true", help="Skip posting to GitHub (used for local/offline runs against fixtures).")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    settings = get_settings()
    client = DataHubClient(gms_url=settings.datahub_gms_url, token=settings.datahub_token)

    changed_models = get_changed_dbt_models(args.before_manifest, args.after_manifest)
    if not changed_models:
        logger.info("No column-level changes detected across %s -> %s; nothing to do.", args.before_manifest, args.after_manifest)
        return 0

    pr_url = f"https://github.com/{args.repo}/pull/{args.pr_number}"
    overall_worst = RiskLevel.SAFE

    for changed_model in changed_models:
        try:
            state = run_graph(
                changed_model=changed_model,
                datahub_client=client,
                pr_url=pr_url,
                repo=args.repo,
                write_back=not (args.no_writeback or args.resolve),
            )
        except MissingConfigError as exc:
            logger.error(
                "Cannot compute lineage for '%s' without a live DataHub instance: %s",
                changed_model.model_name,
                exc,
            )
            logger.error(
                "Set DATAHUB_GMS_URL and DATAHUB_TOKEN (see .env.example), or run "
                "`python -c \"from scripts.scenarios import breaking_scenario; ...\"` "
                "to exercise the pipeline against fixtures without a live instance."
            )
            return 2
        report = state["impact_report"]
        logger.info("Impact report for %s: %s", changed_model.model_name, report.summary)

        if args.resolve:
            try:
                resolve_risk(report, client)
            except MissingConfigError as exc:
                logger.warning("Skipping DataHub resolve (no credentials configured): %s", exc)
            continue

        if report.highest_risk.value == RiskLevel.BREAKING.value:
            overall_worst = RiskLevel.BREAKING
        elif report.highest_risk.value == RiskLevel.RISKY.value and overall_worst != RiskLevel.BREAKING:
            overall_worst = RiskLevel.RISKY

        if not args.no_github:
            try:
                post_pr_comment(args.repo, args.pr_number, state["pr_comment_markdown"], settings.require("github_token"))
                sha = get_pr_head_sha(args.repo, args.pr_number, settings.require("github_token"))
                check_state = "failure" if report.highest_risk == RiskLevel.BREAKING else "success"
                set_check_status(args.repo, sha, check_state, report.summary, settings.require("github_token"))
            except MissingConfigError as exc:
                logger.warning("Skipping GitHub posting (no credentials configured): %s", exc)
        else:
            print(state["pr_comment_markdown"])

    if overall_worst == RiskLevel.BREAKING:
        logger.error("Blast Radius found BREAKING downstream impact. Failing the check.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
