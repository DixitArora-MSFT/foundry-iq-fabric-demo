import base64
import json
import os
import re
import subprocess
import time
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from telemetry import (
    SpanKind, configure, dependency_headers, request_context, response_status,
    safe_span, trace_id,
)

DEFAULT_AGENT_ENDPOINT = os.getenv("FOUNDRY_AGENT_ENDPOINT", "")
STATIC_DIR = Path(__file__).with_name("static")
MAX_MESSAGE_LENGTH = 20_000
APP_VERSION = "2026-10-15.2"
SEARCH_ENDPOINT = os.getenv("SEARCH_ENDPOINT", "").rstrip("/")
HR_WORKSPACE = os.getenv("FABRIC_WORKSPACE_ID", "")
HR_AGENT = os.getenv("FABRIC_DATA_AGENT_ID", "")
TENANT = os.getenv("AZURE_TENANT_ID", "")


def configured_endpoint(name: str, value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise RuntimeError(f"Set {name} to the intended deployment's HTTPS endpoint.")
    return value


def require_hr_configuration() -> None:
    configured_endpoint("SEARCH_ENDPOINT", SEARCH_ENDPOINT)
    for name, value in (("AZURE_TENANT_ID", TENANT), ("FABRIC_WORKSPACE_ID", HR_WORKSPACE),
                        ("FABRIC_DATA_AGENT_ID", HR_AGENT)):
        try:
            uuid.UUID(value)
        except (ValueError, AttributeError):
            raise RuntimeError(f"Set {name} from the intended deployment environment and Fabric state.") from None


def get_resource_token(resource: str) -> str:
    identity_endpoint = os.getenv("IDENTITY_ENDPOINT")
    identity_header = os.getenv("IDENTITY_HEADER")
    if identity_endpoint and identity_header:
        separator = "&" if "?" in identity_endpoint else "?"
        token_request = Request(
            (
                f"{identity_endpoint}{separator}"
                f"resource={resource}&api-version=2019-08-01"
            ),
            headers={"X-IDENTITY-HEADER": identity_header},
        )
        with urlopen(token_request, timeout=30) as response:
            return json.load(response)["access_token"]

    result = subprocess.run(
        [
            "az.cmd" if os.name == "nt" else "az",
            "account",
            "get-access-token",
            "--resource",
            resource,
            "--query",
            "accessToken",
            "--output",
            "tsv",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.stdout.strip()


def get_ai_token() -> str:
    return get_resource_token("https://ai.azure.com")


class SignInRequired(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def hr_user_token(headers) -> str:
    if not TENANT:
        raise RuntimeError("Set AZURE_TENANT_ID before using Live HR.")
    token = headers.get("X-MS-TOKEN-AAD-ACCESS-TOKEN")
    principal = headers.get("X-MS-CLIENT-PRINCIPAL-ID")
    if not os.getenv("WEBSITE_HOSTNAME") or not token or not principal:
        raise SignInRequired("Live HR requires a new Microsoft Entra sign-in with Search permission.")
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (ValueError, IndexError, UnicodeError):
        raise SignInRequired("The sign-in token is invalid; sign out and sign in again.") from None
    if (not isinstance(claims, dict)
            or not isinstance(claims.get("aud"), str)
            or claims.get("aud", "").rstrip("/") != "https://search.azure.com"
            or claims.get("tid") != TENANT or claims.get("oid") != principal
            or "user_impersonation" not in str(claims.get("scp", "")).split()
            or type(claims.get("exp")) not in (int, float)
            or claims["exp"] <= time.time() + 60):
        raise SignInRequired("Search permission is missing or expired; sign out and sign in again.")
    return token


def retrieve_hr(message: str, user_token: str) -> tuple[str, list[dict]]:
    require_hr_configuration()
    with safe_span("Foundry IQ / Fabric HR retrieval", kind=SpanKind.CLIENT, attributes={
        "server.address": urlsplit(SEARCH_ENDPOINT).hostname,
        "http.request.method": "POST", "chat.mode": "hr",
    }):
        return _retrieve_hr(message, user_token)


def _retrieve_hr(message: str, user_token: str) -> tuple[str, list[dict]]:
    payload = {
        "messages": [{"role": "user", "content": [{"type": "text", "text": message}]}],
        "knowledgeSourceParams": [{
            "kind": "fabricDataAgent", "knowledgeSourceName": "fabric-support-analytics",
            "includeReferences": True, "includeReferenceSourceData": True,
        }],
        "includeActivity": True, "maxRuntimeInSeconds": 120,
    }
    request = Request(
        f"{SEARCH_ENDPOINT}/knowledgebases/enterprise-knowledge/retrieve?api-version=2026-05-01-preview",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {get_resource_token('https://search.azure.com')}",
            "x-ms-query-source-authorization": user_token,
            "Content-Type": "application/json",
            **dependency_headers(),
        },
        method="POST",
    )
    with build_opener(NoRedirect()).open(request, timeout=180) as response:
        result = json.load(response)
    activity = result.get("activity", [])
    errors = [item["error"] for item in activity if item.get("error")]
    if errors:
        detail = "; ".join(
            f"{error.get('code', 'UpstreamError')}: {error.get('message', 'No upstream detail')}"
            if isinstance(error, dict) else str(error) for error in errors
        )
        detail = re.sub(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+\b", "[token removed]", detail)
        raise RuntimeError(f"Live HR retrieval failed: {detail[:1500]}")
    references = [
        item for item in result.get("references", [])
        if item.get("type") == "fabricDataAgent" and item.get("workspaceId") == HR_WORKSPACE
        and item.get("dataAgentId") == HR_AGENT
        and item.get("sourceData", {}).get("fabricAnswer")
    ]
    if not references or not any(
        item.get("type") == "fabricDataAgent"
        and item.get("knowledgeSourceName") == "fabric-support-analytics" for item in activity
    ):
        raise RuntimeError("Live HR returned no verified Fabric evidence; no model-only answer is shown.")
    text = "\n\n".join(item["sourceData"]["fabricAnswer"] for item in references)
    return text, [{
        "title": "Live HR Data Agent - verified Lakehouse query",
        "url": f"https://app.fabric.microsoft.com/groups/{HR_WORKSPACE}/list?experience=fabric",
    }]


def extract_response(payload: dict) -> tuple[str, list[dict]]:
    text_parts: list[str] = []
    citations: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def visit(node: object, in_message: bool = False) -> None:
        if isinstance(node, list):
            for value in node:
                visit(value, in_message)
            return
        if not isinstance(node, dict):
            return

        node_type = node.get("type")
        is_message = in_message or node_type == "message"
        text = node.get("text")
        if isinstance(text, str) and (
            is_message or node_type in {"output_text", "text"}
        ):
            text_parts.append(text)
        content = node.get("content")
        if isinstance(content, str) and is_message:
            text_parts.append(content)

        for annotation in node.get("annotations", []) or []:
            citation = annotation.get("url_citation", annotation)
            url = citation.get("url")
            title = citation.get("title") or url
            if url and (title, url) not in seen:
                seen.add((title, url))
                citations.append({"title": title, "url": url})

        for key in ("output", "content", "response", "message", "choices", "data", "result"):
            child = node.get(key)
            if isinstance(child, (dict, list)):
                visit(child, is_message)

    output_text = payload.get("output_text")
    if isinstance(output_text, str):
        text_parts.append(output_text)
    answer = payload.get("answer")
    if isinstance(answer, str):
        text_parts.append(answer)
    visit(payload)

    text_parts = list(dict.fromkeys(part for part in text_parts if part.strip()))
    return "\n\n".join(text_parts).strip(), citations


def extract_failure(payload: dict) -> str | None:
    for key in ("error", "last_error", "incomplete_details"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, dict):
            message = value.get("message") or value.get("detail") or value.get("reason")
            code = value.get("code") or value.get("type")
            if message:
                return f"{code}: {message}" if code else str(message)

    for item in payload.get("output", []) or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") in {"error", "failure"}:
            message = item.get("message") or item.get("detail")
            code = item.get("code")
            if message:
                return f"{code}: {message}" if code else str(message)
    return None


class ChatHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def send_json(self, status: int, payload: dict) -> None:
        response_status(status)
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self) -> None:
        correlation = trace_id()
        if correlation:
            self.send_header("X-Trace-ID", correlation)
        self.send_header("X-App-Version", APP_VERSION)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def do_GET(self) -> None:
        if self.path == "/healthz":
            self.send_json(200, {"status": "ok", "version": APP_VERSION})
            return
        super().do_GET()

    def do_POST(self) -> None:
        with safe_span(
            "POST /api/chat" if self.path == "/api/chat" else "POST unmatched",
            kind=SpanKind.SERVER, context=request_context(self.headers),
            attributes={"http.request.method": "POST"},
        ):
            self.handle_chat()

    def handle_chat(self) -> None:
        if self.path != "/api/chat":
            self.send_json(404, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_MESSAGE_LENGTH + 2_000:
                raise ValueError("Invalid request size")
            request_payload = json.loads(self.rfile.read(length))
            message = request_payload.get("message", "").strip()
            if not message or len(message) > MAX_MESSAGE_LENGTH:
                raise ValueError(
                    f"Message must contain 1 to {MAX_MESSAGE_LENGTH:,} characters"
                )

            session_id = request_payload.get("session_id")
            if session_id:
                session_id = str(uuid.UUID(session_id))
            else:
                session_id = str(uuid.uuid4())

            agent_payload = {"input": message, "stream": False}
            mode = request_payload.get("mode", "agent")
            if mode not in {"agent", "hr"}:
                raise ValueError("Unknown chat mode")
            if mode == "hr":
                text, citations = retrieve_hr(message, hr_user_token(self.headers))
                self.send_json(200, {
                    "text": text, "citations": citations, "response_id": None,
                    "session_id": session_id,
                    "source": "fabricDataAgent",
                })
                return
            previous_response_id = request_payload.get("previous_response_id")
            if previous_response_id:
                agent_payload["previous_response_id"] = previous_response_id

            endpoint = configured_endpoint("FOUNDRY_AGENT_ENDPOINT", os.getenv("FOUNDRY_AGENT_ENDPOINT", DEFAULT_AGENT_ENDPOINT))
            token = get_ai_token()
            upstream_request = Request(
                endpoint,
                data=json.dumps(agent_payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "x-ms-agent-session-id": session_id,
                },
                method="POST",
            )
            with safe_span("Foundry hosted agent", kind=SpanKind.CLIENT, attributes={
                "server.address": urlsplit(endpoint).hostname,
                "http.request.method": "POST", "chat.mode": "agent",
            }):
                for name, value in dependency_headers().items():
                    upstream_request.add_header(name, value)
                with urlopen(upstream_request, timeout=300) as response:
                    upstream_payload = json.load(response)

            text, citations = extract_response(upstream_payload)
            if not text:
                response_status = upstream_payload.get("status", "unknown")
                failure = extract_failure(upstream_payload)
                if failure:
                    raise RuntimeError(f"Foundry agent failed: {failure}")
                raise RuntimeError(
                    "The agent response did not contain answer text "
                    f"(status: {response_status})"
                )
            self.send_json(
                200,
                {
                    "text": text,
                    "citations": citations,
                    "response_id": upstream_payload.get("id"),
                    "session_id": session_id,
                },
            )
        except SignInRequired as exc:
            self.send_json(401, {"error": str(exc), "reauthenticate": True})
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            self.send_json(exc.code, {"error": f"Foundry request failed: {detail}"})
        except URLError as exc:
            self.send_json(502, {"error": f"Could not reach Foundry: {exc.reason}"})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")


def main() -> None:
    configured_endpoint("FOUNDRY_AGENT_ENDPOINT", os.getenv("FOUNDRY_AGENT_ENDPOINT", DEFAULT_AGENT_ENDPOINT))
    configure()
    default_host = "0.0.0.0" if os.getenv("WEBSITE_HOSTNAME") else "127.0.0.1"
    host = os.getenv("CHAT_HOST", default_host)
    port = int(
        os.getenv("CHAT_PORT")
        or os.getenv("SERVER_PORT")
        or os.getenv("PORT")
        or "8090"
    )
    server = ThreadingHTTPServer((host, port), ChatHandler)
    print(f"Foundry IQ chat: http://{host}:{port}")
    print("The agent is called only when a message is submitted.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
