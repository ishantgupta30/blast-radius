"""Shared data models for Blast Radius.

Every other module imports its data structures from here. Nothing in this
codebase should redefine `ChangedColumn`, `ChangedModel`, `DownstreamAsset`,
`RiskLevel`, `AssetRisk`, or `ImpactReport` locally — import them from this
module so there is exactly one definition of each shape.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ColumnChangeType(str, Enum):
    """The kind of change detected on a single column between two schema
    snapshots (a dbt manifest or a raw SQL SELECT list)."""

    ADDED = "added"
    REMOVED = "removed"
    RENAMED = "renamed"
    TYPE_CHANGED = "type_changed"


class ChangedColumn(BaseModel):
    """A single column-level change detected in a diff."""

    name: str = Field(..., description="Column name in the 'after' state (or the old name for REMOVED).")
    change_type: ColumnChangeType
    old_name: Optional[str] = Field(None, description="Set only for RENAMED changes.")
    old_type: Optional[str] = Field(None, description="Set for TYPE_CHANGED / REMOVED changes, if known.")
    new_type: Optional[str] = Field(None, description="Set for TYPE_CHANGED / ADDED changes, if known.")


class ChangedModel(BaseModel):
    """A dbt model / table whose schema changed in a PR, plus its DataHub URN."""

    model_name: str = Field(..., description="dbt model name, e.g. 'trip_duration_model'.")
    dataset_urn: Optional[str] = Field(
        None, description="Resolved DataHub dataset URN; may be None until DataHubClient.resolve_urn runs."
    )
    changed_columns: list[ChangedColumn] = Field(default_factory=list)


class ColumnDiff(BaseModel):
    """Result of diffing two raw SQL SELECT statements (non-dbt path)."""

    changed_columns: list[ChangedColumn] = Field(default_factory=list)


class AssetType(str, Enum):
    TABLE = "table"
    DASHBOARD = "dashboard"
    ML_FEATURE = "ml_feature"
    ML_MODEL = "ml_model"


class DownstreamAsset(BaseModel):
    """A single node discovered downstream of a changed dataset in DataHub's lineage graph."""

    urn: str
    name: str
    asset_type: AssetType
    owners: list[str] = Field(default_factory=list)
    distance: int = Field(..., description="Number of lineage hops from the changed dataset (1 = direct consumer).")
    consumes_columns: list[str] = Field(
        default_factory=list, description="Which of the changed columns this asset actually selects/depends on."
    )


class RiskLevel(str, Enum):
    BREAKING = "BREAKING"
    RISKY = "RISKY"
    SAFE = "SAFE"


class AssetRisk(BaseModel):
    """The classification outcome for a single downstream asset."""

    asset: DownstreamAsset
    level: RiskLevel
    reason: str = Field(..., description="Human-readable explanation, may be LLM-drafted but never LLM-decided.")


class ImpactReport(BaseModel):
    """The full output of one Blast Radius run: everything needed to post a
    PR comment and drive DataHub write-back."""

    changed_model: ChangedModel
    asset_risks: list[AssetRisk] = Field(default_factory=list)
    summary: str
    generated_at: datetime

    @property
    def highest_risk(self) -> RiskLevel:
        """The most severe risk level found across all downstream assets, used to
        decide the GitHub Check status (fail the check on BREAKING)."""
        levels = [r.level for r in self.asset_risks]
        if RiskLevel.BREAKING in levels:
            return RiskLevel.BREAKING
        if RiskLevel.RISKY in levels:
            return RiskLevel.RISKY
        return RiskLevel.SAFE
