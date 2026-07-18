from agent.config import get_settings
from agent.datahub_client import DataHubClient

settings = get_settings()
client = DataHubClient(gms_url=settings.datahub_gms_url, token=settings.datahub_token)

query = """
query search($input: SearchInput!) {
  search(input: $input) {
    searchResults {
      entity { urn }
    }
  }
}
"""
data = client._graphql(query, {"input": {"type": "DATASET", "query": "customer", "start": 0, "count": 5}})
for r in data["search"]["searchResults"]:
    print(r["entity"]["urn"])
