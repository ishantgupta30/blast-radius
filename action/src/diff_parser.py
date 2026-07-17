"""Diff parsing: turns a before/after dbt manifest (or raw SQL pair) into
`ChangedModel` / `ColumnDiff` objects that the rest of the pipeline consumes.

Two entry points are provided:
  - `get_changed_dbt_models` — the primary path, used by real dbt repos and
    by this project's own `demo_repo/`.
  - `get_changed_sql_columns` — a fallback for repos that aren't dbt (raw
    SQL files), using `sqlglot` to parse SELECT column lists directly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

from agent.models import ChangedColumn, ChangedModel, ColumnChangeType, ColumnDiff


def _load_manifest(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _columns_for_node(node: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """dbt manifest nodes store column metadata under `columns`, keyed by
    column name, each with at least a `data_type` (may be null if not
    documented)."""
    return node.get("columns", {}) or {}


def _diff_columns(before_cols: dict[str, dict[str, Any]], after_cols: dict[str, dict[str, Any]]) -> list[ChangedColumn]:
    """Core column-diff algorithm shared by the manifest and raw-SQL paths.

    Rename detection heuristic: if exactly one column disappears and exactly
    one column appears in the same diff and no other columns changed, treat
    it as a RENAME rather than a REMOVE+ADD pair — this is what lets us
    correctly flag the canonical demo scenario (`trip_duration_minutes` ->
    `duration_min`) as a rename instead of two unrelated changes.
    """
    before_names = set(before_cols.keys())
    after_names = set(after_cols.keys())

    removed = before_names - after_names
    added = after_names - before_names
    common = before_names & after_names

    changes: list[ChangedColumn] = []

    if len(removed) == 1 and len(added) == 1:
        old_name = next(iter(removed))
        new_name = next(iter(added))
        changes.append(
            ChangedColumn(
                name=new_name,
                change_type=ColumnChangeType.RENAMED,
                old_name=old_name,
                old_type=(before_cols.get(old_name) or {}).get("data_type"),
                new_type=(after_cols.get(new_name) or {}).get("data_type"),
            )
        )
    else:
        for name in removed:
            changes.append(
                ChangedColumn(
                    name=name,
                    change_type=ColumnChangeType.REMOVED,
                    old_type=(before_cols.get(name) or {}).get("data_type"),
                )
            )
        for name in added:
            changes.append(
                ChangedColumn(
                    name=name,
                    change_type=ColumnChangeType.ADDED,
                    new_type=(after_cols.get(name) or {}).get("data_type"),
                )
            )

    for name in common:
        old_type = (before_cols.get(name) or {}).get("data_type")
        new_type = (after_cols.get(name) or {}).get("data_type")
        if old_type and new_type and old_type != new_type:
            changes.append(
                ChangedColumn(
                    name=name,
                    change_type=ColumnChangeType.TYPE_CHANGED,
                    old_type=old_type,
                    new_type=new_type,
                )
            )

    return changes


def get_changed_dbt_models(before_manifest_path: str | Path, after_manifest_path: str | Path) -> list[ChangedModel]:
    """Diff two dbt `manifest.json` snapshots and return one `ChangedModel`
    per model whose columns changed. Models with no column-level change are
    omitted (a model whose SQL changed but whose output schema didn't is not
    a blast-radius concern for this tool)."""
    before = _load_manifest(before_manifest_path)
    after = _load_manifest(after_manifest_path)

    before_nodes: dict[str, Any] = before.get("nodes", {})
    after_nodes: dict[str, Any] = after.get("nodes", {})

    changed_models: list[ChangedModel] = []
    for node_id, after_node in after_nodes.items():
        if after_node.get("resource_type") != "model":
            continue
        before_node = before_nodes.get(node_id)
        if before_node is None:
            continue  # newly added model: nothing downstream can break yet
        before_cols = _columns_for_node(before_node)
        after_cols = _columns_for_node(after_node)
        column_changes = _diff_columns(before_cols, after_cols)
        if column_changes:
            changed_models.append(
                ChangedModel(
                    model_name=after_node.get("name", node_id),
                    dataset_urn=None,  # resolved later by DataHubClient.resolve_urn
                    changed_columns=column_changes,
                )
            )
    return changed_models


def _select_columns(sql: str) -> dict[str, dict[str, Any]]:
    """Extract the top-level SELECT column list from a SQL string using
    sqlglot, returning a manifest-shaped {name: {data_type: None}} dict so it
    can be diffed with the same `_diff_columns` function used for dbt
    manifests. Column-level types aren't inferable from raw SQL without a
    warehouse connection, so `data_type` is left None (TYPE_CHANGED detection
    is therefore a dbt-manifest-only capability, documented here rather than
    silently degraded).
    """
    parsed = sqlglot.parse_one(sql)
    select = parsed.find(exp.Select)
    if select is None:
        return {}
    columns: dict[str, dict[str, Any]] = {}
    for projection in select.expressions:
        alias = projection.alias_or_name
        if alias:
            columns[alias] = {"data_type": None}
    return columns


def get_changed_sql_columns(sql_before: str, sql_after: str) -> ColumnDiff:
    """Diff the SELECT column lists of two raw SQL strings (non-dbt path)."""
    before_cols = _select_columns(sql_before)
    after_cols = _select_columns(sql_after)
    return ColumnDiff(changed_columns=_diff_columns(before_cols, after_cols))
