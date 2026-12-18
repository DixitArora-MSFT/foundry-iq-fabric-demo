import argparse
import os
import time
from pathlib import Path

from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import HttpResponseError
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    AzureOpenAIVectorizerParameters,
    FileKnowledgeSource,
    FileKnowledgeSourceParameters,
    KnowledgeBase,
    KnowledgeBaseAzureOpenAIModel,
    KnowledgeSourceFile,
    KnowledgeSourceReference,
    McpServerKnowledgeSource,
    McpServerKnowledgeSourceParameters,
    WebKnowledgeSource,
    WebKnowledgeSourceParameters,
)
from azure.search.documents.knowledgebases import KnowledgeBaseRetrievalClient
from azure.search.documents.knowledgebases.models import (
    FileKnowledgeSourceParams,
    KnowledgeBaseMessage,
    KnowledgeBaseMessageTextContent,
    KnowledgeBaseRetrievalRequest,
    KnowledgeRetrievalLowReasoningEffort,
    KnowledgeRetrievalOutputMode,
    KnowledgeSourceAzureOpenAIVectorizer,
    KnowledgeSourceIngestionParameters,
    McpServerKnowledgeSourceParams,
    WebKnowledgeSourceParams,
)

API_VERSION = "2026-05-01-preview"
FILE_SOURCE = "enterprise-documents"
MCP_SOURCE = "microsoft-learn"
WEB_SOURCE = "live-web"
KNOWLEDGE_BASE = "enterprise-knowledge"


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def wait_for_source(client: SearchIndexClient, name: str, timeout: int = 600) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = client.get_knowledge_source_status(name)
        state = (getattr(status, "synchronization_status", "") or "").lower()
        if state == "active":
            return
        if state in {"failed", "error"}:
            raise RuntimeError(f"Knowledge source {name!r} entered state {state!r}")
        time.sleep(10)
    raise TimeoutError(f"Knowledge source {name!r} did not become active in {timeout}s")


def upload_file(client: SearchIndexClient, path: Path) -> KnowledgeSourceFile:
    for attempt in range(1, 6):
        try:
            return client.upload_knowledge_source_file(
                FILE_SOURCE,
                path.read_bytes(),
                filename=path.name,
            )
        except Exception as exc:
            if "429" not in str(exc) or attempt == 5:
                raise
            time.sleep(2**attempt)


def upload_documents(client: SearchIndexClient, documents: list[Path]) -> None:
    existing_files = list(client.list_knowledge_source_files(FILE_SOURCE))
    for document in documents:
        uploaded = upload_file(client, document)
        if uploaded.error_message or not uploaded.file_id:
            raise RuntimeError(
                f"Upload of {document.name!r} failed: "
                f"{uploaded.error_message or 'no uploaded file ID returned'}"
            )
        for existing in existing_files:
            if existing.file_name != document.name:
                continue
            if not existing.file_id:
                raise RuntimeError(f"Existing file {document.name!r} has no file ID")
            if existing.file_id != uploaded.file_id:
                client.delete_knowledge_source_file(FILE_SOURCE, existing.file_id)
        print(f"Refreshed {document.name}")
    wait_for_source(client, FILE_SOURCE)


def answer_text(result: object) -> str:
    parts: list[str] = []
    for message in getattr(result, "response", None) or []:
        for content in getattr(message, "content", None) or []:
            text = getattr(content, "text", None)
            if text:
                parts.append(text)
    return "\n\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create and test the Foundry IQ knowledge base.")
    parser.add_argument("--configure-only", action="store_true",
                        help="Configure the sources and knowledge base without the smoke retrieval request.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "knowledge",
    )
    file_sync = parser.add_mutually_exclusive_group()
    file_sync.add_argument(
        "--skip-file-sync",
        action="store_true",
        help="Keep the existing uploaded-file source unchanged.",
    )
    file_sync.add_argument(
        "--upload-files-only",
        action="store_true",
        help="Refresh files in the existing source without changing knowledge-base connections or running retrieval.",
    )
    args = parser.parse_args()

    search_endpoint = required_env("SEARCH_ENDPOINT").rstrip("/")
    search_key = required_env("SEARCH_API_KEY")

    if not args.data_dir.is_dir():
        raise FileNotFoundError(f"Knowledge directory not found: {args.data_dir}")
    documents = sorted(path for path in args.data_dir.iterdir() if path.is_file())
    if not documents:
        raise RuntimeError(f"No knowledge documents found in {args.data_dir}")

    credential = AzureKeyCredential(search_key)
    index_client = SearchIndexClient(
        endpoint=search_endpoint,
        credential=credential,
        api_version=API_VERSION,
    )
    if args.upload_files_only:
        source = index_client.get_knowledge_source(FILE_SOURCE)
        if not isinstance(source, FileKnowledgeSource):
            raise ValueError(f"Knowledge source {FILE_SOURCE!r} is not an uploaded-file source")
        upload_documents(index_client, documents)
        print("File refresh completed; knowledge-base connections were not changed.")
        return

    foundry_endpoint = required_env("FOUNDRY_OPENAI_ENDPOINT").rstrip("/")
    chat_deployment = os.getenv("CHAT_DEPLOYMENT", "gpt-5.4-mini")
    embedding_deployment = os.getenv("EMBEDDING_DEPLOYMENT", "text-embedding-3-small")
    model_parameters = AzureOpenAIVectorizerParameters(
        resource_url=foundry_endpoint,
        deployment_name=embedding_deployment,
        model_name=embedding_deployment,
    )
    ingestion = KnowledgeSourceIngestionParameters(
        content_extraction_mode="minimal",
        embedding_model=KnowledgeSourceAzureOpenAIVectorizer(
            azure_open_ai_parameters=model_parameters
        ),
    )

    if not args.skip_file_sync:
        file_source = FileKnowledgeSource(
            name=FILE_SOURCE,
            description="Curated architecture, governance, and use-case documents.",
            file_parameters=FileKnowledgeSourceParameters(ingestion_parameters=ingestion),
        )
        index_client.create_or_update_knowledge_source(file_source)
        upload_documents(index_client, documents)

    mcp_source = McpServerKnowledgeSource(
        name=MCP_SOURCE,
        description="Current Microsoft Learn documentation queried through MCP.",
        mcp_server_parameters=McpServerKnowledgeSourceParameters(
            server_url="https://learn.microsoft.com/api/mcp",
            tools=[
                {
                    "name": "microsoft_docs_search",
                    "outputParsing": {"kind": "auto"},
                    "inclusionMode": "reranked",
                    "maxOutputTokens": 4096,
                }
            ],
        ),
    )
    index_client.create_or_update_knowledge_source(mcp_source)

    web_source = WebKnowledgeSource(
        name=WEB_SOURCE,
        description="Current public web information for time-sensitive questions.",
        web_parameters=WebKnowledgeSourceParameters(
            language="en",
            market="en-IN",
            count=5,
        ),
    )
    index_client.create_or_update_knowledge_source(web_source)

    chat_parameters = AzureOpenAIVectorizerParameters(
        resource_url=foundry_endpoint,
        deployment_name=chat_deployment,
        model_name=chat_deployment,
    )
    knowledge_base = KnowledgeBase(
        name=KNOWLEDGE_BASE,
        description="Enterprise knowledge across curated documents and Microsoft Learn.",
        models=[
            KnowledgeBaseAzureOpenAIModel(azure_open_ai_parameters=chat_parameters)
        ],
        knowledge_sources=[
            KnowledgeSourceReference(name=FILE_SOURCE),
            KnowledgeSourceReference(name=MCP_SOURCE),
            KnowledgeSourceReference(name=WEB_SOURCE),
        ],
        retrieval_reasoning_effort=KnowledgeRetrievalLowReasoningEffort(),
        output_mode=KnowledgeRetrievalOutputMode.ANSWER_SYNTHESIS,
        answer_instructions=(
            "Answer only from retrieved evidence. Preserve [ref_id:N] citations, "
            "identify the source type, and state when evidence is insufficient."
        ),
    )
    index_client.create_or_update_knowledge_base(knowledge_base)

    if args.configure_only:
        print("Knowledge sources and knowledge base configured; no smoke retrieval was requested.")
        return

    retrieval_client = KnowledgeBaseRetrievalClient(
        endpoint=search_endpoint,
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
                        text=(
                            "Using private guidance and current web information, explain "
                            "how Foundry IQ combines enterprise data with live sources. "
                            "Identify which claims came from the web."
                        )
                    )
                ],
            )
        ],
        knowledge_source_params=[
            FileKnowledgeSourceParams(
                knowledge_source_name=FILE_SOURCE,
                include_references=True,
                include_reference_source_data=True,
                always_query_source=True,
            ),
            McpServerKnowledgeSourceParams(
                knowledge_source_name=MCP_SOURCE,
                include_references=True,
            ),
            WebKnowledgeSourceParams(
                knowledge_source_name=WEB_SOURCE,
                include_references=True,
                include_reference_source_data=True,
                always_query_source=True,
                count=5,
                language="en",
                market="en-IN",
            ),
        ],
        include_activity=True,
        max_runtime_in_seconds=180,
    )
    for attempt in range(1, 5):
        try:
            result = retrieval_client.retrieve(request)
            break
        except HttpResponseError as exc:
            if exc.status_code != 429 or attempt == 4:
                raise
            delay = 15 * attempt
            print(f"Model rate limit reached; retrying in {delay}s")
            time.sleep(delay)
    print("\nKnowledge base smoke test")
    print("-------------------------")
    print(answer_text(result))
    print(f"\nActivity records: {len(result.activity or [])}")
    print(f"References: {len(result.references or [])}")


if __name__ == "__main__":
    main()
