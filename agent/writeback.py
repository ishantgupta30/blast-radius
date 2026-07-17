"""Write-back to DataHub, and rendering of the PR comment markdown.

`render_pr_comment_markdown` is deliberately side-effect-free (pure function
of an `ImpactReport`) so it can be exercised in tests and used to generate
`examples/impact_report_*.md` directly from fixture data, guaranteeing the
checked-in examples are real program output rather than hand-written prose.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from agent.datahub_client import DataHubClient
from agent.models import ImpactReport, RiskLevel

_RISK_EMOJI = {RiskLevel.BREAKING: "🔴", RiskLevel.RISKY: "🟡", RiskLevel.SAFE: "🟢"}


def render_pr_comment_markdown(impact_report: ImpactReport) -> str:
    """Render the full Impact Report as GitHub-flavored markdown, suitable
    for posting directly as a PR comment."""
    lines: list[str] = []
    lines.append(f"## 💥 Blast Radius Impact Report — `{impact_report.changed_model.model_name}`")
    lines.append("")
    lines.append(f"_Generated {impact_report.generated_at.isoformat()}_")
    lines.append("")
    lines.append(f"**{impact_report.summary}**")
    lines.append("")

    if not impact_report.asset_risks:
        lines.append("No downstream assets were found in DataHub's lineage graph for this model.")
        return "\n".join(lines)

    lines.append("| Asset | Type | Owner(s) | Risk | Reason |")
    lines.append("|---|---|---|---|---|")
    # BREAKING first, then RISKY, then SAFE, for readability.
    order = {RiskLevel.BREAKING: 0, RiskLevel.RISKY: 1, RiskLevel.SAFE: 2}
    for risk in sorted(impact_report.asset_risks, key=lambda r: order[r.level]):
        owners = ", ".join(risk.asset.owners) if risk.asset.owners else "_unowned_"
        emoji = _RISK_EMOJI[risk.level]
        lines.append(
            f"| `{risk.asset.name}` | {risk.asset.asset_type.value} | {owners} | "
            f"{emoji} {risk.level.value} | {risk.reason} |"
        )

    lines.append("")
    if impact_report.highest_risk == RiskLevel.BREAKING:
        lines.append(
            "🚫 **This PR will break at least one downstream asset.** "
            "Merging is blocked until the breaking change is resolved or explicitly acknowledged."
        )
    elif impact_report.highest_risk == RiskLevel.RISKY:
        lines.append("⚠️ This PR touches assets with elevated risk — review before merging.")
    else:
        lines.append("✅ No breaking or risky downstream impact detected.")

    lines.append("")
    lines.append(
        "_This finding has been written back to DataHub as a tag and structured property "
        "on each affected asset, so it stays visible in the catalog even after this PR comment scrolls away._"
    )
    return "\n".join(lines)


def apply_risk_tags(impact_report: ImpactReport, pr_url: str, repo: str, client: DataHubClient) -> list[dict[str, Any]]:
    """Write the risk finding back into DataHub for every non-SAFE asset.

    Returns the list of write confirmations (one per asset), each containing
    the entity URN DataHub echoed back, so callers/tests can assert the
    write actually targeted the right entity.
    """
    results = []
    for risk in impact_report.asset_risks:
        if risk.level == RiskLevel.SAFE:
            continue
        tag_result = client.apply_tag(
            urn=risk.asset.urn,
            risk_level=risk.level.value,
            pr_url=pr_url,
            source_repo=repo,
        )
        memory_result = client.add_institutional_memory(
            urn=risk.asset.urn,
            url=pr_url,
            description=f"Blast Radius flagged this asset as {risk.level.value} due to changes in "
            f"{impact_report.changed_model.model_name}: {risk.reason}",
        )
        results.append({"urn": risk.asset.urn, "tag": tag_result, "institutional_memory": memory_result})
    return results


def resolve_risk(impact_report: ImpactReport, client: DataHubClient) -> list[dict[str, Any]]:
    """Clear previously-applied risk tags for every non-SAFE asset in a
    (typically re-computed, now-clean) impact report. Called by the
    `--resolve` entrypoint path on PR merge."""
    results = []
    for risk in impact_report.asset_risks:
        if risk.level == RiskLevel.SAFE:
            continue
        result = client.remove_tag(urn=risk.asset.urn, risk_level=risk.level.value)
        results.append({"urn": risk.asset.urn, "remove_tag": result, "resolved_at": datetime.now(timezone.utc).isoformat()})
    return results
