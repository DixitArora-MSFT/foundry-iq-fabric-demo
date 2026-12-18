import argparse
import os

from azure.core.credentials import AzureKeyCredential
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    FabricDataAgentKnowledgeSource,
    FabricDataAgentKnowledgeSourceParameters,
    KnowledgeSourceReference,
)
from azure.search.documents.knowledgebases import KnowledgeBaseRetrievalClient
from azure.search.documents.knowledgebases.models import (
    FabricDataAgentKnowledgeSourceParams,
    KnowledgeBaseMessage,
    KnowledgeBaseMessageTextContent,
    KnowledgeBaseRetrievalRequest,
)

API_VERSION = "2026-05-01-preview"
KNOWLEDGE_BASE = "enterprise-knowledge"
FABRIC_SOURCE = "fabric-support-analytics"


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def response_text(result: object) -> str:
    parts: list[str] = []
    for message in getattr(result, "response", None) or []:
        for content in getattr(message, "content", None) or []:
            text = getattr(content, "text", None)
            if text:
                parts.append(text)
    return "\n\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Configure or validate the Fabric knowledge source.")
    parser.add_argument("--configure-only", action="store_true", help="Configure without making a retrieval/model call.")
    parser.add_argument("--question", default=(
        "Using only Fabric support analytics, compare the September "
        "2026 ticket resolution rate for Foundry IQ and Fabric Data "
        "Agent. Show the calculation."
    ))
    args = parser.parse_args()
    endpoint = required_env("SEARCH_ENDPOINT").rstrip("/")
    credential = AzureKeyCredential(required_env("SEARCH_API_KEY"))
    workspace_id = required_env("FABRIC_WORKSPACE_ID")
    data_agent_id = required_env("FABRIC_DATA_AGENT_ID")
    query_source_token = None if args.configure_only else required_env("SEARCH_QUERY_SOURCE_TOKEN")

    index_client = SearchIndexClient(
        endpoint=endpoint,
        credential=credential,
        api_version=API_VERSION,
    )
    source = FabricDataAgentKnowledgeSource(
        name=FABRIC_SOURCE,
        description="Live support analytics from a Microsoft Fabric Data Agent.",
        fabric_data_agent_parameters=FabricDataAgentKnowledgeSourceParameters(
            workspace_id=workspace_id,
            data_agent_id=data_agent_id,
        ),
    )
    index_client.create_or_update_knowledge_source(source)

    knowledge_base = index_client.get_knowledge_base(KNOWLEDGE_BASE)
    source_names = {reference.name for reference in knowledge_base.knowledge_sources}
    if FABRIC_SOURCE not in source_names:
        knowledge_base.knowledge_sources.append(
            KnowledgeSourceReference(name=FABRIC_SOURCE)
        )
        index_client.create_or_update_knowledge_base(knowledge_base)

    if args.configure_only:
        print("Fabric source configured; retrieval was not invoked.")
        return

    retrieval_client = KnowledgeBaseRetrievalClient(
        endpoint=endpoint,
        credential=credential,
        knowledge_base_name=KNOWLEDGE_BASE,
        api_version=API_VERSION,
    )
    request = KnowledgeBaseRetrievalRequest(
        messages=[
            KnowledgeBaseMessage(
                role="user",
                content=[
                    KnowledgeBaseMessageTextContent(
                        text=args.question
                    )
                ],
            )
        ],
        knowledge_source_params=[
            FabricDataAgentKnowledgeSourceParams(
                knowledge_source_name=FABRIC_SOURCE,
                include_references=True,
                include_reference_source_data=True,
            )
        ],
        include_activity=True,
        max_runtime_in_seconds=180,
    )
    result = retrieval_client.retrieve(
        request,
        query_source_authorization=query_source_token,
    )
    print(response_text(result))
    print(f"Activity records: {len(result.activity or [])}")
    print(f"References: {len(result.references or [])}")


if __name__ == "__main__":
    main()
