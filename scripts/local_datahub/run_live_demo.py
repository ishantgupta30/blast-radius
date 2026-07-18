from agent.config import get_settings
from agent.datahub_client import DataHubClient
from agent.models import ChangedModel, ChangedColumn, ColumnChangeType
from agent.graph import run
from agent.writeback import render_pr_comment_markdown

settings = get_settings()
client = DataHubClient(gms_url=settings.datahub_gms_url, token=settings.datahub_token)

changed_model = ChangedModel(
    model_name="customers",
    dataset_urn="urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.order_entry_db.order_entry.customers,PROD)",
    changed_columns=[
        ChangedColumn(name="cust_email", change_type=ColumnChangeType.REMOVED, old_type="varchar"),
    ],
)

result = run(
    changed_model=changed_model,
    datahub_client=client,
    pr_url="https://github.com/ishantgupta30/blast-radius/pull/1",
    repo="ishantgupta30/blast-radius",
    write_back=True,
)

print(render_pr_comment_markdown(result["impact_report"]))
