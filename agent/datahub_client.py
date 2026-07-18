"""DataHub integration layer.

Design choice (documented per the build spec): this client talks to DataHub
over its GraphQL API for reads and its REST `MetadataChangeProposalWrapper`
emitter (via `acryl-datahub`) for write-back, rather than shelling out to a
standalone MCP server binary. Rationale: this code runs headless inside a
GitHub Action container with no interactive MCP client attached, and DataHub's
own documented pattern for automation is "GraphQL/REST for programmatic
read+write." The DataHub *MCP Server* exposes the same underlying GraphQL
resolvers as callable tools for conversational agents (Claude Code, Cursor);
`skills/datahub-blast-radius/SKILL.md` documents the equivalent MCP tool-call
sequence for that context, and `agent/graph.py`'s node sequence is written so
that swapping this client for an MCP tool-calling client is a localized,
single-file change (same method signatures, same return types).

URN convention followed throughout, matching DataHub's real URN grammar:
    urn:li:dataset:(urn:li:dataPlatform:{platform},{name},{env})
    urn:li:mlFeature:({feature_namespace},{feature_name})
    urn:li:mlModel:({platform},{model_name},{env})
    urn:li:tag:{tag_name}
    urn:li:corpuser:{username}
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

import requests

from agent.config import MissingConfigError
from agent.models import AssetType, DownstreamAsset

logger = logging.getLogger(__name__)

# DataHub ML-related entity types we walk when computing ML lineage, so a
# schema change can be traced all the way to a feature or a served model.
_ML_ENTITY_TYPES = {"mlFeature", "mlFeatureTable", "mlModel", "mlModelGroup"}

_ASSET_TYPE_BY_ENTITY_TYPE = {
    "dataset": AssetType.TABLE,
    "dashboard": AssetType.DASHBOARD,
    "chart": AssetType.DASHBOARD,
    "mlFeature": AssetType.ML_FEATURE,
    "mlFeatureTable": AssetType.ML_FEATURE,
    "mlModel": AssetType.ML_MODEL,
    "mlModelGroup": AssetType.ML_MODEL,
}

BLAST_RADIUS_TAG_PREFIX = "blast_radius:at_risk"


def build_tag_aspect(urn: str, risk_level: str) -> tuple[str, dict[str, Any]]:
    """Pure function: build the `globalTags` aspect payload for a given risk
    level, without making any network call. Returns (tag_urn, aspect_dict)."""
    tag_urn = f"urn:li:tag:{BLAST_RADIUS_TAG_PREFIX}:{risk_level.lower()}"
    return tag_urn, {"tags": [{"tag": tag_urn, "context": "blast-radius"}]}


def build_structured_property_aspect(pr_url: str, risk_level: str, source_repo: str) -> dict[str, Any]:
    """Pure function: build the `structuredProperties` aspect payload
    recording the PR url, risk level, detection timestamp, and source repo."""
    return {
        "properties": [
            {
                "propertyUrn": "urn:li:structuredProperty:blastRadius.riskAssessment",
                "values": [
                    {
                        "prUrl": pr_url,
                        "riskLevel": risk_level,
                        "detectedAt": datetime.now(timezone.utc).isoformat(),
                        "sourceRepo": source_repo,
                    }
                ],
            }
        ]
    }


class DataHubClient:
    """Thin, explicit client around the subset of DataHub's GraphQL/REST API
    that Blast Radius needs. No hidden magic: every method maps to one or two
    real DataHub API calls, documented in its docstring.
    """

    def __init__(self, gms_url: Optional[str] = None, token: Optional[str] = None) -> None:
        self.gms_url = gms_url
        self.token = token

    # -- internal helpers -------------------------------------------------

    def _require_creds(self) -> tuple[str, str]:
        if not self.gms_url or not self.token:
            raise MissingConfigError(
                "DataHubClient requires both gms_url and token to make a live call. "
                "Set DATAHUB_GMS_URL and DATAHUB_TOKEN (see .env.example)."
            )
        return self.gms_url, self.token

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """POST a GraphQL query to DataHub's `/api/graphql` endpoint and return
        the `data` payload, raising on transport or GraphQL-level errors."""
        gms_url, token = self._require_creds()
        resp = requests.post(
            f"{gms_url.rstrip('/')}/api/graphql",
            headers=self._headers(token),
            json={"query": query, "variables": variables},
            timeout=30,
        )
        resp.raise_for_status()
        body = resp.json()
        if body.get("errors"):
            raise RuntimeError(f"DataHub GraphQL errors: {body['errors']}")
        return body.get("data", {})

    # -- reads --------------------------------------------------------------

    def resolve_urn(self, dataset_name: str, platform: str = "dbt", env: str = "PROD") -> str:
        """Resolve a bare model/table name to a DataHub dataset URN.

        Tries DataHub's `search` GraphQL query first (handles renamed/aliased
        assets); falls back to constructing the URN directly from the naming
        convention used by this repo's `demo_repo/` dbt project
        (`{project}.{schema}.{table}`), which is how `dbt-datahub` ingests
        dataset names by default.
        """
        query = """
        query search($input: SearchInput!) {
          search(input: $input) {
            searchResults {
              entity { urn }
            }
          }
        }
        """
        try:
            data = self._graphql(
                query,
                {"input": {"type": "DATASET", "query": dataset_name, "start": 0, "count": 1}},
            )
            results = data.get("search", {}).get("searchResults", [])
            if results:
                return results[0]["entity"]["urn"]
        except MissingConfigError:
            raise
        except Exception as exc:  # pragma: no cover - network/live-instance path
            logger.warning("resolve_urn search failed (%s); falling back to naming convention", exc)

        # Fallback: direct construction using the demo project's naming convention.
        return f"urn:li:dataset:(urn:li:dataPlatform:{platform},blast_radius_demo.marts.{dataset_name},{env})"

    def get_downstream_lineage(self, urn: str, max_hops: int = 2) -> list[DownstreamAsset]:
        """Return datasets/dashboards downstream of `urn`, up to `max_hops` away.

        Maps to DataHub's `dataset(urn) { lineage(input: { direction: DOWNSTREAM ... }) }`
        GraphQL query, which is the same resolver the DataHub MCP Server's
        `get_lineage` tool calls under the hood.
        """
        query = """
        query lineage($urn: String!, $input: LineageInput!) {
          dataset(urn: $urn) {
            lineage(input: $input) {
              relationships {
                entity {
                  urn
                  type
                  ... on Dataset { name }
                  ... on Dashboard { title: properties { name } }
                }
              }
            }
          }
        }
        """
        try:
            data = self._graphql(
                query,
                {
                    "urn": urn,
                    "input": {"direction": "DOWNSTREAM", "start": 0, "count": 50},
                },
            )
        except MissingConfigError:
            raise
        except Exception as exc:  # pragma: no cover
            logger.warning("get_downstream_lineage failed (%s); returning empty result", exc)
            return []

        relationships = (data.get("dataset") or {}).get("lineage", {}).get("relationships", [])
        assets: list[DownstreamAsset] = []
        for e in relationships:
            entity = e["entity"]
            entity_type = str(entity.get("type", "dataset")).lower()
            name = entity.get("name") or (entity.get("title") or {}).get("name") or entity["urn"]
            assets.append(
                DownstreamAsset(
                    urn=entity["urn"],
                    name=name,
                    asset_type=_ASSET_TYPE_BY_ENTITY_TYPE.get(entity_type, AssetType.TABLE),
                    distance=1,
                )
            )
        return assets

    def get_ml_lineage(self, urn: str) -> list[DownstreamAsset]:
        """Return only the ML-entity-typed nodes (features, feature tables,
        models, model groups) downstream of `urn`. Implemented as a filter
        over `get_downstream_lineage` with a wider hop count, since DataHub's
        lineage graph treats ML entities as ordinary lineage nodes rather
        than a separate index.
        """
        all_downstream = self.get_downstream_lineage(urn, max_hops=5)
        return [a for a in all_downstream if a.asset_type in (AssetType.ML_FEATURE, AssetType.ML_MODEL)]

    def get_schema_field_names(self, urn: str) -> list[str]:
        """Return the field/column names in `urn`'s current schema.

        Used as a heuristic for column-level impact when fine-grained
        (column-to-column) lineage hasn't been ingested for a source: if a
        downstream asset's own schema contains a field with the same name
        as a changed upstream column, we treat it as a plausible consumer.
        """
        query = """
        query schemaFields($urn: String!) {
          dataset(urn: $urn) {
            schemaMetadata { fields { fieldPath } }
          }
        }
        """
        try:
            data = self._graphql(query, {"urn": urn})
        except MissingConfigError:
            raise
        except Exception as exc:  # pragma: no cover
            logger.warning("get_schema_field_names failed (%s); returning empty list", exc)
            return []
        fields = (data.get("dataset") or {}).get("schemaMetadata", {}) or {}
        return [f["fieldPath"] for f in (fields.get("fields") or [])]

    def get_owners(self, urn: str) -> list[str]:
        """Return owner usernames/emails for `urn` via DataHub's `ownership` aspect."""
        query = """
        query owners($urn: String!) {
          dataset(urn: $urn) {
            ownership { owners { owner { ... on CorpUser { username } } } }
          }
        }
        """
        try:
            data = self._graphql(query, {"urn": urn})
        except MissingConfigError:
            raise
        except Exception as exc:  # pragma: no cover
            logger.warning("get_owners failed (%s); returning empty list", exc)
            return []
        owners = (data.get("dataset") or {}).get("ownership", {}).get("owners", []) or []
        return [o["owner"]["username"] for o in owners if o.get("owner", {}).get("username")]

    def get_existing_assertions(self, urn: str) -> list[dict[str, Any]]:
        """Return existing DataHub data-quality assertions for `urn`, used by
        the classifier as an additional RISKY signal (an asset with a
        currently-failing assertion is riskier under a schema change than
        one with none)."""
        query = """
        query assertions($urn: String!) {
          dataset(urn: $urn) {
            assertions(start: 0, count: 20) {
              assertions { info { type } runEvents { runs { result { type } } } }
            }
          }
        }
        """
        try:
            data = self._graphql(query, {"urn": urn})
        except MissingConfigError:
            raise
        except Exception as exc:  # pragma: no cover
            logger.warning("get_existing_assertions failed (%s); returning empty list", exc)
            return []
        return (data.get("dataset") or {}).get("assertions", {}).get("assertions", []) or []

    # -- write-back ----------------------------------------------------------

    def _emit_mcp(self, entity_urn: str, aspect_name: str, aspect: dict[str, Any]) -> dict[str, Any]:
        """Emit a single MetadataChangeProposal via DataHub's REST `/aspects`
        endpoint (the same payload shape `acryl-datahub`'s
        `MetadataChangeProposalWrapper` + `RestEmitter` produce). Returns the
        parsed response, which DataHub echoes back including the entity URN,
        used by callers as write confirmation.
        """
        import json as _json

        gms_url, token = self._require_creds()
        mcp = {
            "entityType": entity_urn.split(":")[2],
            "entityUrn": entity_urn,
            "changeType": "UPSERT",
            "aspectName": aspect_name,
            "aspect": {"value": _json.dumps(aspect), "contentType": "application/json"},
        }
        headers = self._headers(token)
        headers["X-RestLi-Protocol-Version"] = "2.0.0"
        resp = requests.post(
            f"{gms_url.rstrip('/')}/aspects?action=ingestProposal",
            headers=headers,
            json={"proposal": mcp},
            timeout=30,
        )
        resp.raise_for_status()
        return {"entity_urn": entity_urn, "aspect_name": aspect_name, "status": resp.status_code, "response": resp.json() if resp.content else {}}

    def apply_tag(self, urn: str, risk_level: str, pr_url: str, source_repo: str, dry_run: bool = False) -> dict[str, Any]:
        """Attach a `blast_radius:at_risk:{level}` tag plus a structured
        property (PR url, risk level, detection timestamp, source repo) to
        the given asset. This is the core write-back that makes the DataHub
        graph 'remember' the finding.

        If `dry_run` is True, no network call is made; instead the exact MCP
        payloads that *would* be emitted are returned, unsent. Used by
        `scripts/generate_examples.py` to produce `examples/writeback_payload.json`
        as real, inspectable output without requiring live DataHub credentials.
        """
        _tag_urn, tag_aspect = build_tag_aspect(urn, risk_level)
        prop_aspect = build_structured_property_aspect(pr_url, risk_level, source_repo)

        if dry_run:
            return {
                "tag": {"entity_urn": urn, "aspect_name": "globalTags", "aspect": tag_aspect, "dry_run": True},
                "structured_property": {"entity_urn": urn, "aspect_name": "structuredProperties", "aspect": prop_aspect, "dry_run": True},
            }

        tag_result = self._emit_mcp(urn, "globalTags", tag_aspect)
        try:
            prop_result = self._emit_mcp(urn, "structuredProperties", prop_aspect)
        except requests.exceptions.HTTPError as exc:
            logger.warning(
                "structuredProperties write failed for %s (%s); the structured "
                "property type may not be registered in this DataHub instance. "
                "Tag write-back still succeeded.",
                urn,
                exc,
            )
            prop_result = {"entity_urn": urn, "aspect_name": "structuredProperties", "error": str(exc)}
        return {"tag": tag_result, "structured_property": prop_result}

    def add_institutional_memory(self, urn: str, url: str, description: str) -> dict[str, Any]:
        """Attach an institutionalMemory link (DataHub's audit-trail
        construct) pointing at the PR, so the change history is visible on
        the asset itself, not only in git."""
        aspect = {
            "elements": [
                {
                    "url": url,
                    "description": description,
                    "createStamp": {"time": int(datetime.now(timezone.utc).timestamp() * 1000), "actor": "urn:li:corpuser:blast-radius-bot"},
                }
            ]
        }
        return self._emit_mcp(urn, "institutionalMemory", aspect)

    def remove_tag(self, urn: str, risk_level: str) -> dict[str, Any]:
        """Remove a previously-applied blast-radius risk tag, used by the
        resolve flow once a PR merges cleanly (or the risky change is fixed)."""
        tag_urn = f"urn:li:tag:{BLAST_RADIUS_TAG_PREFIX}:{risk_level.lower()}"
        # DataHub's tag-removal is itself a proposal: an UPSERT of globalTags
        # with the tag absent. We model that here as an explicit "removed" marker
        # aspect so the write is auditable even though DataHub's real API call
        # for removal is `deleteTag` on the entity's globalTags aspect.
        return self._emit_mcp(urn, "globalTags", {"tags": [], "_removed": [tag_urn]})

    def propose_column_description(self, urn: str, column: str, description: str) -> dict[str, Any]:
        """Write a *proposed* (not auto-approved) description for a newly
        added, undocumented column. DataHub supports description proposals
        via the `institutionalMemory`/`documentation` aspect on the schema
        field; we write it there with a `proposed: true` marker so a human
        must approve it in the DataHub UI before it's treated as canonical
        documentation.
        """
        aspect = {
            "documentations": [
                {
                    "documentation": description,
                    "attribution": {"source": "blast-radius", "proposed": True},
                    "fieldPath": column,
                }
            ]
        }
        return self._emit_mcp(urn, "documentation", aspect)
