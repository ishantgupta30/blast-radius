"""LangGraph orchestration for the Blast Radius pipeline.

Node sequence:
    parse_diff -> resolve_urn -> fetch_lineage_and_owners -> fetch_ml_lineage
    -> fetch_assertions -> classify -> draft_report -> (write_back | skip_writeback)

Each node reads/writes a shared, typed state (`GraphState`). Kept intentionally
close to the DataHubClient/classify/writeback function signatures so this file
stays a thin orchestration layer rather than duplicating logic.
"""

from __future__ import annotations

import os
from typing import Any, Optional, TypedDict

from langgraph.graph import END, StateGraph

from agent.classify import classify_impact
from agent.datahub_client import DataHubClient
from agent.models import ChangedModel, ColumnChangeType, DownstreamAsset, ImpactReport
from agent.writeback import apply_risk_tags


class GraphState(TypedDict, total=False):
    changed_model: ChangedModel
    downstream_assets: list[DownstreamAsset]
    assertions_by_urn: dict[str, list[dict[str, Any]]]
    impact_report: ImpactReport
    pr_comment_markdown: str
    write_back: bool
    pr_url: str
    repo: str
    datahub_client: DataHubClient
    writeback_results: list[dict[str, Any]]


def _node_resolve_urn(state: GraphState) -> GraphState:
    client: DataHubClient = state["datahub_client"]
    changed_model = state["changed_model"]
    if not changed_model.dataset_urn:
        changed_model = changed_model.model_copy(update={"dataset_urn": client.resolve_urn(changed_model.model_name)})
    return {**state, "changed_model": changed_model}


def _node_fetch_lineage_and_owners(state: GraphState) -> GraphState:
    client: DataHubClient = state["datahub_client"]
    changed_model = state["changed_model"]
    assets = client.get_downstream_lineage(changed_model.dataset_urn)

    # Column names that matter for classification: the "old" name for
    # REMOVED/RENAMED columns (since that's what a consumer would still be
    # selecting), and the current name for TYPE_CHANGED columns.
    relevant_names = set()
    for c in changed_model.changed_columns:
        if c.change_type == ColumnChangeType.REMOVED:
            relevant_names.add(c.name)
        elif c.change_type == ColumnChangeType.RENAMED and c.old_name:
            relevant_names.add(c.old_name)
        elif c.change_type == ColumnChangeType.TYPE_CHANGED:
            relevant_names.add(c.name)

    for asset in assets:
        asset.owners = client.get_owners(asset.urn)
        if relevant_names:
            schema_fields = set(client.get_schema_field_names(asset.urn))
            asset.consumes_columns = sorted(relevant_names & schema_fields)
    return {**state, "downstream_assets": assets}


def _node_fetch_ml_lineage(state: GraphState) -> GraphState:
    client: DataHubClient = state["datahub_client"]
    changed_model = state["changed_model"]
    ml_assets = client.get_ml_lineage(changed_model.dataset_urn)
    existing_urns = {a.urn for a in state.get("downstream_assets", [])}
    merged = list(state.get("downstream_assets", [])) + [a for a in ml_assets if a.urn not in existing_urns]
    return {**state, "downstream_assets": merged}


def _node_fetch_assertions(state: GraphState) -> GraphState:
    client: DataHubClient = state["datahub_client"]
    assertions_by_urn = {asset.urn: client.get_existing_assertions(asset.urn) for asset in state.get("downstream_assets", [])}
    return {**state, "assertions_by_urn": assertions_by_urn}


def _node_classify(state: GraphState) -> GraphState:
    use_llm = bool(os.environ.get("ANTHROPIC_API_KEY"))
    report = classify_impact(
        changed_model=state["changed_model"],
        downstream=state.get("downstream_assets", []),
        assertions_by_urn=state.get("assertions_by_urn", {}),
        use_llm=use_llm,
    )
    return {**state, "impact_report": report}


def _node_draft_report(state: GraphState) -> GraphState:
    from agent.writeback import render_pr_comment_markdown

    markdown = render_pr_comment_markdown(state["impact_report"])
    return {**state, "pr_comment_markdown": markdown}


def _route_writeback(state: GraphState) -> str:
    return "write_back" if state.get("write_back", True) else "skip_writeback"


def _node_write_back(state: GraphState) -> GraphState:
    client: DataHubClient = state["datahub_client"]
    results = apply_risk_tags(
        impact_report=state["impact_report"],
        pr_url=state.get("pr_url", ""),
        repo=state.get("repo", ""),
        client=client,
    )
    return {**state, "writeback_results": results}


def _node_skip_writeback(state: GraphState) -> GraphState:
    return {**state, "writeback_results": []}


def build_graph():
    """Compile and return the Blast Radius LangGraph `StateGraph`."""
    graph = StateGraph(GraphState)
    graph.add_node("resolve_urn", _node_resolve_urn)
    graph.add_node("fetch_lineage_and_owners", _node_fetch_lineage_and_owners)
    graph.add_node("fetch_ml_lineage", _node_fetch_ml_lineage)
    graph.add_node("fetch_assertions", _node_fetch_assertions)
    graph.add_node("classify", _node_classify)
    graph.add_node("draft_report", _node_draft_report)
    graph.add_node("write_back", _node_write_back)
    graph.add_node("skip_writeback", _node_skip_writeback)

    graph.set_entry_point("resolve_urn")
    graph.add_edge("resolve_urn", "fetch_lineage_and_owners")
    graph.add_edge("fetch_lineage_and_owners", "fetch_ml_lineage")
    graph.add_edge("fetch_ml_lineage", "fetch_assertions")
    graph.add_edge("fetch_assertions", "classify")
    graph.add_edge("classify", "draft_report")
    graph.add_conditional_edges("draft_report", _route_writeback, {"write_back": "write_back", "skip_writeback": "skip_writeback"})
    graph.add_edge("write_back", END)
    graph.add_edge("skip_writeback", END)

    return graph.compile()


def run(
    changed_model: ChangedModel,
    datahub_client: DataHubClient,
    pr_url: str = "",
    repo: str = "",
    write_back: bool = True,
) -> GraphState:
    """Convenience entry point used by `action/src/entrypoint.py` and the
    `datahub-blast-radius` skill: run the full compiled graph for one
    changed model and return the final state."""
    compiled = build_graph()
    initial_state: GraphState = {
        "changed_model": changed_model,
        "datahub_client": datahub_client,
        "pr_url": pr_url,
        "repo": repo,
        "write_back": write_back,
    }
    return compiled.invoke(initial_state)
