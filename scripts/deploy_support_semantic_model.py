"""Local preparation by default; paid deployment requires an explicit --apply."""

import argparse
import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import build_support_semantic_model as support


SUBSCRIPTION = os.getenv("AZURE_SUBSCRIPTION_ID", "")
TENANT = os.getenv("AZURE_TENANT_ID", "")
RESOURCE_GROUP = os.getenv("AZURE_RESOURCE_GROUP", "")
CAPACITY_NAME = os.getenv("FABRIC_CAPACITY_NAME", "")
FABRIC_LOCATION = os.getenv("FABRIC_LOCATION", "westus2").lower().replace(" ", "")
WORKSPACE_NAME = "Foundry IQ Support Semantic POC"
LAKEHOUSE_NAME = "EnterpriseSupportSemanticLakehouse"
NOTEBOOK_NAME = "CreateSupportSemanticTables"
AGENT_NAME = "Enterprise Support Semantic Data Agent"
MARKER = f"Foundry IQ fictional support POC: {support.VERSION}"
ARM = "https://management.azure.com"
FABRIC = "https://api.fabric.microsoft.com/v1"
GRAPH = "https://graph.microsoft.com/v1.0"
POWERBI = "https://api.powerbi.com/v1.0/myorg"
SEARCH = os.getenv("SEARCH_ENDPOINT", "").rstrip("/")
ARM_VERSION = "2023-11-01"
SEARCH_VERSION = "2026-05-01-preview"
RG_PATH = f"/subscriptions/{SUBSCRIPTION}/resourceGroups/{RESOURCE_GROUP}"
CAPACITY_URL = f"{ARM}{RG_PATH}/providers/Microsoft.Fabric/capacities/{CAPACITY_NAME}"
STATE_PATH = support.ROOT / os.getenv("FABRIC_STATE_PATH", ".foundry/support-semantic-state.json")
QUESTION = (
    "Use only the support semantic model at the 14 October 2026 snapshot. "
    "Return the exact Open Tickets, Resolved Tickets, and CSAT measures, with their names."
)


def require_configuration(*, search=False):
    for name, value in (("AZURE_SUBSCRIPTION_ID", SUBSCRIPTION), ("AZURE_TENANT_ID", TENANT)):
        try:
            uuid.UUID(value)
        except (ValueError, AttributeError):
            raise RuntimeError(f"Set a valid {name}; load the intended deployment environment first.") from None
    if not RESOURCE_GROUP or not re.fullmatch(r"[a-z][a-z0-9]{2,62}", CAPACITY_NAME):
        raise RuntimeError("Set AZURE_RESOURCE_GROUP and a valid unique FABRIC_CAPACITY_NAME.")
    if not re.fullmatch(r"[a-z0-9]+", FABRIC_LOCATION):
        raise RuntimeError("FABRIC_LOCATION must be an Azure region name.")
    if search:
        parsed = urlsplit(SEARCH)
        if (parsed.scheme != "https" or not parsed.hostname
                or not parsed.hostname.endswith(".search.windows.net")
                or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password
                or parsed.port is not None):
            raise RuntimeError("Set SEARCH_ENDPOINT to the intended Azure AI Search HTTPS service endpoint.")


def deployment_scope():
    return {"subscriptionId": SUBSCRIPTION, "tenantId": TENANT,
            "resourceGroup": RESOURCE_GROUP, "capacityName": CAPACITY_NAME,
            "fabricLocation": FABRIC_LOCATION, "searchEndpoint": SEARCH}


def require_matching_state():
    if STATE_PATH.exists():
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if any(state.get(name) != value for name, value in deployment_scope().items()):
            raise RuntimeError("Fabric state belongs to another or legacy deployment scope. Use a separate FABRIC_STATE_PATH; do not overwrite or copy another environment's state.")


def az_json(*args) -> dict:
    executable = shutil.which("az")
    if not executable:
        raise RuntimeError("Azure CLI is required for --apply/--pause. Run az login first.")
    result = subprocess.run(
        [executable, *args, "--only-show-errors", "-o", "json"],
        capture_output=True, text=True, timeout=90, check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Azure CLI {args[0]} failed; check sign-in and delegated permissions.")
    return json.loads(result.stdout)


class ServiceError(RuntimeError):
    def __init__(self, status, code, host):
        self.status = status
        self.code = code
        super().__init__(f"{host}: HTTP {status} ({code})")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Api:
    def __init__(self, base, resource, *, deadline=None, headers=None):
        self.base = base.rstrip("/")
        self.resource = resource
        self.deadline = deadline or time.monotonic() + 1800
        self.headers = headers or {}
        self.token = None
        self.opener = build_opener(NoRedirect())

    def authenticate(self):
        if self.resource and not self.token:
            self.token = az_json(
                "account", "get-access-token", "--tenant", TENANT,
                "--resource", self.resource,
            )["accessToken"]

    def check_url(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.netloc != urlsplit(self.base).netloc
                or parsed.username or parsed.password):
            raise RuntimeError(
                "Refusing to send credentials to an unexpected API URL "
                f"(scheme={parsed.scheme!r}, host={parsed.hostname!r})."
            )

    def pause(self, seconds):
        if time.monotonic() + seconds >= self.deadline:
            raise TimeoutError("Deployment deadline reached.")
        time.sleep(seconds)

    def request(self, method, url, body=None, *, headers=None, raw_response=False):
        self.check_url(url)
        self.authenticate()
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Deployment deadline reached.")
        request_headers = {"Accept": "application/json", "Content-Type": "application/json"}
        request_headers.update(self.headers)
        if self.token:
            request_headers["Authorization"] = f"Bearer {self.token}"
        request_headers.update(headers or {})
        data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
        for attempt in range(4):
            try:
                request = Request(url, data=data, headers=request_headers, method=method)
                with self.opener.open(request, timeout=min(240, remaining)) as response:
                    raw_bytes = response.read()
                    if raw_response:
                        return response.status, {name.lower(): content for name, content in response.headers.items()}, raw_bytes
                    raw = raw_bytes.decode("utf-8")
                    if "text/event-stream" in response.headers.get("Content-Type", ""):
                        events = [
                            json.loads("\n".join(
                                line[5:].strip() for line in event.splitlines()
                                if line.startswith("data:")
                            ))
                            for event in raw.replace("\r\n", "\n").split("\n\n")
                            if any(line.startswith("data:") for line in event.splitlines())
                        ]
                        matching = [event for event in events if event.get("id") == (body or {}).get("id")]
                        if len(matching) != 1:
                            raise RuntimeError("MCP did not return a matching JSON-RPC result.")
                        value = matching[0]
                    else:
                        try:
                            value = json.loads(raw) if raw.strip() else {}
                        except json.JSONDecodeError as error:
                            rpc_method = body.get("method") if isinstance(body, dict) else None
                            raise RuntimeError(
                                f"{urlsplit(url).hostname}: invalid JSON response "
                                f"(HTTP {response.status}, content-type={response.headers.get('Content-Type')!r}, "
                                f"RPC={rpc_method!r})."
                            ) from error
                    return response.status, {name.lower(): content for name, content in response.headers.items()}, value
            except HTTPError as error:
                if error.code == 429 and attempt < 3:
                    self.pause(int(error.headers.get("Retry-After", "15")))
                    remaining = self.deadline - time.monotonic()
                    continue
                raw = error.read().decode("utf-8", errors="replace")
                try:
                    value = json.loads(raw)
                    detail = value.get("error", value)
                    code = detail.get("code", detail.get("errorCode", "Unknown"))
                except (ValueError, AttributeError):
                    code = error.headers.get("x-ms-error-code", "NonJsonError")
                raise ServiceError(error.code, code, urlsplit(url).hostname) from None
        raise RuntimeError("Rate-limit retry limit reached.")

    def get(self, url):
        return self.request("GET", url)[2]

    def values(self, url, *, field="value"):
        items = []
        while url:
            page = self.get(url)
            items.extend(page[field])
            url = page.get("continuationUri") or page.get("nextLink") or page.get("@odata.nextLink")
        return items

    def wait(self, url, headers, *, successes=("Succeeded", "Completed")):
        while True:
            self.pause(int(headers.get("retry-after", "10")))
            _, headers, value = self.request("GET", url)
            status = value.get("status") or value.get("properties", {}).get("provisioningState")
            if status in successes:
                return value
            if status in {"Failed", "Cancelled", "Canceled", "Disabled"}:
                detail = value.get("failureReason") or value.get("error") or {}
                code = detail.get("errorCode", detail.get("code", status)) if isinstance(detail, dict) else status
                raise RuntimeError(f"Operation failed: {code}")

    def operation(self, method, url, body=None, *, result=False):
        status, headers, value = self.request(method, url, body)
        poll = headers.get("azure-asyncoperation") or headers.get("location")
        if self.base == FABRIC and status == 202 and headers.get("x-ms-operation-id"):
            operation_id = quote(headers["x-ms-operation-id"], safe="")
            poll = f"{FABRIC}/operations/{operation_id}"
        elif poll:
            poll = urljoin(self.base + "/", poll)
        if poll and (status == 202 or "azure-asyncoperation" in headers):
            value = self.wait(poll, headers)
            if result:
                if "/operations/" not in urlsplit(poll).path:
                    raise RuntimeError("Expected a Fabric operation result URL.")
                value = self.get(poll.rstrip("/") + "/result")
        elif status == 202:
            raise RuntimeError("Long-running API response is missing a polling URL.")
        return value


def one_named(items, name, item_type=None):
    matches = [item for item in items if item.get("displayName") == name]
    if matches and item_type:
        typed_matches = [item for item in matches if item.get("type") == item_type]
        if not typed_matches:
            raise RuntimeError(f"Existing {name} has an unexpected item type.")
        matches = typed_matches
    if len(matches) > 1:
        raise RuntimeError(f"Ambiguous existing item: {name}")
    return matches[0] if matches else None


def require_publishing_license(licenses):
    enabled_plans = {
        plan["servicePlanName"]
        for license in licenses for plan in license.get("servicePlans", [])
        if plan.get("provisioningStatus") == "Success"
    }
    if not enabled_plans.intersection({"BI_AZURE_P2", "BI_AZURE_P3"}):
        raise RuntimeError(
            "An enabled Power BI Pro/PPU publishing entitlement is required. "
            "Fabric Free is insufficient. No paid capacity has been started."
        )


def preflight(arm, fabric, graph, powerbi, *, publishing=True):
    require_configuration()
    account = az_json("account", "show")
    if account["id"] != SUBSCRIPTION or account["tenantId"] != TENANT:
        raise RuntimeError("The signed-in Azure subscription/tenant differs from the loaded deployment environment.")
    me = graph.get(f"{GRAPH}/me?$select=userPrincipalName")
    if publishing:
        require_publishing_license(graph.values(f"{GRAPH}/me/licenseDetails"))
    quota_url = f"{ARM}/subscriptions/{SUBSCRIPTION}/providers/Microsoft.Fabric/locations/{FABRIC_LOCATION}/usages?api-version={ARM_VERSION}"
    quota = arm.values(quota_url)
    entries = [item for item in quota if item["name"]["value"] == "CapacityQuota"]
    existing_capacity = get_capacity(arm)
    if len(entries) != 1 or (
        existing_capacity is None and entries[0]["limit"] - entries[0]["currentValue"] < 2
    ):
        raise RuntimeError(f"{FABRIC_LOCATION} requires at least 2 available Fabric capacity units.")
    fabric.values(f"{FABRIC}/workspaces")
    if publishing:
        powerbi.values(f"{POWERBI}/groups")
    return me["userPrincipalName"]


def validate_capacity(capacity):
    if (capacity["location"].lower().replace(" ", "") != FABRIC_LOCATION
            or capacity["sku"]["name"] != "F2"
            or capacity["id"].lower() != CAPACITY_URL.removeprefix(ARM).lower()
            or capacity.get("tags", {}).get("purpose") != "foundry-iq-support-semantic"):
        raise RuntimeError("Existing capacity does not match the configured dedicated F2 demo scope.")


def get_capacity(arm):
    try:
        return arm.get(f"{CAPACITY_URL}?api-version={ARM_VERSION}")
    except ServiceError as error:
        if error.status != 404:
            raise
        return None


def capacity_state(arm, expected):
    while True:
        capacity = get_capacity(arm)
        if capacity and capacity["properties"]["state"] in expected:
            return capacity
        if capacity and capacity["properties"].get("provisioningState") in {"Failed", "Canceled"}:
            raise RuntimeError("Fabric capacity provisioning failed.")
        arm.pause(10)


def pause_capacity(*, missing_ok=False):
    require_configuration()
    arm = Api(ARM, ARM + "/", deadline=time.monotonic() + 600)
    capacity = get_capacity(arm)
    if capacity is None:
        if missing_ok:
            print("No configured dedicated capacity was created; nothing to pause.")
            return False
        raise RuntimeError("The configured dedicated capacity does not exist.")
    validate_capacity(capacity)
    if capacity["properties"]["state"] not in {"Active", "Paused", "Suspended"}:
        capacity = capacity_state(arm, {"Active", "Paused", "Suspended"})
    if capacity["properties"]["state"] not in {"Paused", "Suspended"}:
        arm.operation("POST", f"{CAPACITY_URL}/suspend?api-version={ARM_VERSION}")
        capacity_state(arm, {"Paused", "Suspended"})
    print("Configured dedicated F2 capacity is paused. Stored data can still incur charges.")
    return True


def save_state(state, **changes):
    state.update(changes)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    temporary.replace(STATE_PATH)


def ensure_item(fabric, workspace, item_type, name, payload, *, marker=MARKER):
    base = f"{FABRIC}/workspaces/{workspace}"
    existing = one_named(fabric.values(f"{base}/items"), name, item_type)
    if existing:
        if existing.get("description") != marker:
            raise RuntimeError(f"Refusing to overwrite an unrecognized existing item: {name}")
        if "definition" in payload:
            fabric.operation(
                "POST", f"{base}/items/{existing['id']}/updateDefinition",
                {"definition": payload["definition"]},
            )
        return existing["id"]
    value = fabric.operation(
        "POST", f"{base}/items",
        {**payload, "displayName": name, "description": marker, "type": item_type},
        result=True,
    )
    return value["id"]


def verify_measures(value, expected):
    if value.get("error"):
        raise RuntimeError("Power BI ExecuteQueries returned an error.")
    results = value["results"]
    if len(results) != 1 or results[0].get("error"):
        raise RuntimeError("Expected one successful DAX query result.")
    tables = results[0]["tables"]
    if len(tables) != 1 or len(tables[0]["rows"]) != 1 or tables[0].get("error"):
        raise RuntimeError("Expected exactly one DAX measure-validation row.")
    row = tables[0]["rows"][0]
    normalized = {key.strip("[]"): number for key, number in row.items()}
    if set(normalized) != set(expected):
        raise RuntimeError("DAX returned unexpected measure columns.")
    for name, number in expected.items():
        actual = normalized[name]
        if (type(actual) not in (int, float) or not math.isfinite(actual)
                or abs(actual - number) > 1e-7):
            raise RuntimeError(f"Semantic measure mismatch: {name}")


def require_answer(text):
    if not text.strip():
        raise RuntimeError("The Data Agent returned no answer.")
    checks = [
        r"\b12\b", r"\b108\b", r"\b4\.4\b",
        r"\bopen\b", r"\bresolved\b", r"\bCSAT\b",
    ]
    if not all(re.search(pattern, text, re.IGNORECASE) for pattern in checks):
        raise RuntimeError("The answer did not include the requested, expected support KPIs.")


def require_search_user_token(token):
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (ValueError, IndexError, UnicodeError):
        raise RuntimeError("SEARCH_QUERY_SOURCE_TOKEN must be an end-user Search access token.") from None
    if (not isinstance(claims, dict) or not isinstance(claims.get("aud"), str)
            or type(claims.get("exp")) not in (int, float)
            or claims.get("aud", "").rstrip("/") != "https://search.azure.com"
            or claims.get("tid") != TENANT or not claims.get("scp")
            or claims.get("exp", 0) <= time.time() + 1800):
        raise RuntimeError("The query-source token requires the demo tenant, Search audience, delegated scope and 30 minutes remaining.")


def mcp_answer(fabric, workspace, agent, *, question=QUESTION, validator=require_answer):
    endpoint = f"{FABRIC}/mcp/workspaces/{workspace}/dataagents/{agent}/agent"
    headers = {"Accept": "application/json, text/event-stream"}
    sequence = 0

    def rpc(method, params):
        nonlocal sequence
        sequence += 1
        _, response_headers, value = fabric.request(
            "POST", endpoint,
            {"jsonrpc": "2.0", "id": sequence, "method": method, "params": params},
            headers=headers,
        )
        if response_headers.get("mcp-session-id"):
            headers["Mcp-Session-Id"] = response_headers["mcp-session-id"]
        if value.get("error"):
            raise RuntimeError(f"Fabric MCP {method} failed with JSON-RPC error {value['error']['code']}.")
        return value["result"]

    initialized = rpc("initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "foundry-iq-support-validation", "version": "1.0"},
    })
    headers["MCP-Protocol-Version"] = initialized["protocolVersion"]
    notification_status, _, _ = fabric.request("POST", endpoint, {
        "jsonrpc": "2.0", "method": "notifications/initialized",
    }, headers=headers, raw_response=True)
    if notification_status not in {202, 204}:
        raise RuntimeError(f"Fabric MCP notification returned unexpected HTTP {notification_status}.")
    tools = rpc("tools/list", {})["tools"]
    if len(tools) != 1:
        raise RuntimeError("Expected a single published Fabric Data Agent tool.")
    tool = tools[0]
    properties = tool["inputSchema"]["properties"]
    if len(properties) != 1 or next(iter(properties.values())).get("type") != "string":
        raise RuntimeError("Unexpected Data Agent tool schema; inspect it before calling.")
    result = rpc("tools/call", {
        "name": tool["name"], "arguments": {next(iter(properties)): question},
    })
    if result.get("isError"):
        raise RuntimeError("Fabric MCP tools/call returned an error; tenant policy or access may be blocking execution.")
    text = "\n".join(block["text"] for block in result["content"] if block["type"] == "text")
    validator(text)
    return text


def retrieve_iq_evidence(search, fabric_workspace, agent, question, validator):
    request = {
        "messages": [{"role": "user", "content": [{"type": "text", "text": question}]}],
        "knowledgeSourceParams": [{
            "kind": "fabricDataAgent", "knowledgeSourceName": "fabric-support-analytics",
            "includeReferences": True, "includeReferenceSourceData": True,
        }],
        "includeActivity": True, "maxRuntimeInSeconds": 180,
    }
    _, _, result = search.request(
        "POST", f"{SEARCH}/knowledgebases/enterprise-knowledge/retrieve?api-version={SEARCH_VERSION}",
        request, headers={"x-ms-query-source-authorization": os.environ["SEARCH_QUERY_SOURCE_TOKEN"]},
    )
    references = [
        item for item in result.get("references", [])
        if item.get("type") == "fabricDataAgent"
        and item.get("workspaceId") == fabric_workspace and item.get("dataAgentId") == agent
    ]
    text = "\n".join(item.get("sourceData", {}).get("fabricAnswer", "") for item in references)
    validator(text)
    activities = result.get("activity", [])
    if not any(item.get("type") == "fabricDataAgent" and item.get("knowledgeSourceName") == "fabric-support-analytics"
               for item in activities) or any(item.get("error") for item in activities):
        raise RuntimeError("Foundry IQ returned missing references or activity errors.")


def connect_new_iq_source(search, source_url, kb_url, kb, fabric_workspace, agent, question, validator, marker):
    original_sources = kb.get("knowledgeSources", [])
    if any(item.get("name") == "fabric-support-analytics" for item in original_sources):
        raise RuntimeError("The knowledge base already references a missing Fabric source; inspect the inconsistent configuration.")
    if not kb.get("@odata.etag"):
        raise RuntimeError("Knowledge-base response is missing its concurrency ETag; no source was created.")
    source = {"name": "fabric-support-analytics", "kind": "fabricDataAgent", "description": marker,
              "fabricDataAgentParameters": {"workspaceId": fabric_workspace, "dataAgentId": agent}}
    expected_sources = [*original_sources, {"name": "fabric-support-analytics"}]
    updated_kb = {key: value for key, value in kb.items() if not key.startswith("@odata.")}
    updated_kb["knowledgeSources"] = expected_sources
    search.request("PUT", source_url, source, headers={"If-None-Match": "*"})
    try:
        search.request("PUT", kb_url, updated_kb, headers={"If-Match": kb["@odata.etag"]})
        retrieve_iq_evidence(search, fabric_workspace, agent, question, validator)
        if search.get(kb_url)["knowledgeSources"] != expected_sources:
            raise RuntimeError("Knowledge-base sources changed during first-time Fabric validation.")
    except BaseException:
        search.deadline = time.monotonic() + 120
        current_kb = search.get(kb_url)
        if current_kb.get("knowledgeSources") == expected_sources and current_kb.get("@odata.etag"):
            restore = {key: value for key, value in current_kb.items() if not key.startswith("@odata.")}
            restore["knowledgeSources"] = original_sources
            search.request("PUT", kb_url, restore, headers={"If-Match": current_kb["@odata.etag"]})
        elif current_kb.get("knowledgeSources") != original_sources:
            raise RuntimeError("Fabric validation failed; concurrent KB changes prevent automatic cleanup. Inspect the newly created Fabric source.")
        restored_kb = search.get(kb_url)
        if restored_kb.get("knowledgeSources") != original_sources:
            raise RuntimeError("Fabric validation failed and the original KB source list could not be verified; the new source was retained.")
        current_source = search.get(source_url)
        if (current_source.get("fabricDataAgentParameters") != source["fabricDataAgentParameters"]
                or current_source.get("description") != marker or not current_source.get("@odata.etag")):
            raise RuntimeError("Fabric validation failed; the newly created source changed concurrently and was retained.")
        search.request("DELETE", source_url, headers={"If-Match": current_source["@odata.etag"]})
        print("First-time Fabric validation failed; restored the KB references and removed only the newly created source.", file=sys.stderr)
        raise


def connect_iq(fabric_workspace, agent, *, deadline, question=QUESTION, validator=require_answer, marker=MARKER):
    require_configuration(search=True)
    key = os.environ.get("SEARCH_API_KEY")
    query_token = os.environ.get("SEARCH_QUERY_SOURCE_TOKEN")
    if not key or not query_token:
        raise RuntimeError("Set transient SEARCH_API_KEY and end-user SEARCH_QUERY_SOURCE_TOKEN.")
    search = Api(SEARCH, None, deadline=deadline, headers={"api-key": key})
    source_url = f"{SEARCH}/knowledgesources/fabric-support-analytics?api-version={SEARCH_VERSION}"
    kb_url = f"{SEARCH}/knowledgebases/enterprise-knowledge?api-version={SEARCH_VERSION}"
    try:
        original = search.get(source_url)
    except ServiceError as error:
        if error.status != 404:
            raise
        original = None
    kb = search.get(kb_url)
    if original is None:
        connect_new_iq_source(search, source_url, kb_url, kb, fabric_workspace, agent, question, validator, marker)
        print("Created the Fabric knowledge source; delegated retrieval returned the expected KPIs and evidence.")
        return
    if original["kind"] != "fabricDataAgent" or "fabric-support-analytics" not in {
        item["name"] for item in kb["knowledgeSources"]
    }:
        raise RuntimeError("Expected the existing Fabric source/reference; refusing unrelated knowledge-base changes.")
    etag = original.pop("@odata.etag", None)
    if not etag:
        raise RuntimeError("Search source response is missing its concurrency ETag.")
    updated = {**original, "description": marker, "fabricDataAgentParameters": {
        "workspaceId": fabric_workspace, "dataAgentId": agent,
    }}
    changed = False
    try:
        search.request("PUT", source_url, updated, headers={"If-Match": etag})
        changed = True
        retrieve_iq_evidence(search, fabric_workspace, agent, question, validator)
        if search.get(kb_url)["knowledgeSources"] != kb["knowledgeSources"]:
            raise RuntimeError("The knowledge-base source list changed during validation.")
    except BaseException:
        # Rollback also needs its own deadline after a deployment timeout.
        if changed:
            search.deadline = time.monotonic() + 120
            current = search.get(source_url)
            if (current.get("fabricDataAgentParameters") != updated["fabricDataAgentParameters"]
                    or current.get("description") != updated["description"]):
                raise RuntimeError("Foundry IQ validation failed; a concurrent source change prevents safe rollback.")
            search.request("PUT", source_url, original, headers={"If-Match": current["@odata.etag"]})
            restored = search.get(source_url)
            if (restored.get("fabricDataAgentParameters") != original["fabricDataAgentParameters"]
                    or restored.get("description") != original.get("description")):
                raise RuntimeError("Foundry IQ rollback did not restore the previous source definition.")
            print("Foundry IQ validation failed; restored the previous Fabric source.", file=sys.stderr)
        raise
    print("Foundry IQ delegated retrieval returned the expected KPIs and Fabric references.")


def apply(args, dataset, *, profile=support, stage_files=None):
    require_configuration(search=args.connect_iq)
    require_matching_state()
    lakehouse_only = getattr(args, "lakehouse_only", False)
    if lakehouse_only and not hasattr(profile, "lakehouse_agent_payload"):
        raise RuntimeError("Lakehouse-only deployment requires a profile with SQL definitions.")
    if profile is not support and stage_files is None:
        raise RuntimeError("The HR profile requires an explicit OneLake staging step.")
    marker = f"Foundry IQ fictional {'support' if profile is support else 'HR'} POC: {profile.VERSION}"
    workspace_name = getattr(profile, "WORKSPACE_NAME", WORKSPACE_NAME)
    lakehouse_name = getattr(profile, "LAKEHOUSE_NAME", LAKEHOUSE_NAME)
    notebook_name = getattr(profile, "NOTEBOOK_NAME", NOTEBOOK_NAME)
    agent_name = getattr(profile, "AGENT_NAME", AGENT_NAME)
    deadline = time.monotonic() + 1800
    arm = Api(ARM, ARM + "/", deadline=deadline)
    fabric = Api(FABRIC, "https://api.fabric.microsoft.com", deadline=deadline)
    graph = Api(GRAPH, "https://graph.microsoft.com/", deadline=deadline)
    powerbi = Api(POWERBI, "https://analysis.windows.net/powerbi/api", deadline=deadline)
    if args.connect_iq and not all(os.environ.get(name) for name in (
        "SEARCH_API_KEY", "SEARCH_QUERY_SOURCE_TOKEN",
    )):
        raise RuntimeError("--connect-iq requires transient Search credentials before paid provisioning.")
    if args.connect_iq:
        require_search_user_token(os.environ["SEARCH_QUERY_SOURCE_TOKEN"])
    upn = preflight(arm, fabric, graph, powerbi, publishing=not lakehouse_only)
    state = {**deployment_scope(), "datasetVersion": profile.VERSION,
             "sourceMode": "lakehouse" if lakehouse_only else "semantic-model",
             "autoPauseEnabled": False, "budgetGuardEnabled": False}
    capacity = get_capacity(arm)
    if capacity:
        validate_capacity(capacity)
        if capacity["properties"]["state"] not in {"Active", "Paused", "Suspended"}:
            raise RuntimeError("Existing capacity is transitioning. Wait before deploying again.")
    try:
        if capacity is None:
            arm.operation("PUT", f"{CAPACITY_URL}?api-version={ARM_VERSION}", {
                "location": FABRIC_LOCATION, "sku": {"name": "F2", "tier": "Fabric"},
                "properties": {"administration": {"members": [upn]}},
                "tags": {"purpose": "foundry-iq-support-semantic"},
            })
        elif capacity["properties"]["state"] != "Active":
            arm.operation("POST", f"{CAPACITY_URL}/resume?api-version={ARM_VERSION}")
        capacity_state(arm, {"Active"})
        save_state(state, capacityResourceId=CAPACITY_URL.removeprefix(ARM),
                   status="capacity-active", capacityPaused=False)
        while True:
            capacities = fabric.values(f"{FABRIC}/capacities")
            found = one_named(capacities, CAPACITY_NAME)
            if found and found.get("state") == "Active":
                if found["region"].lower().replace(" ", "") != FABRIC_LOCATION:
                    raise RuntimeError("Fabric capacity region does not match FABRIC_LOCATION.")
                break
            fabric.pause(10)
        capacity_id = found["id"]
        workspace = one_named(fabric.values(f"{FABRIC}/workspaces"), workspace_name)
        if workspace:
            workspace = fabric.get(f"{FABRIC}/workspaces/{workspace['id']}")
            if workspace.get("description") != marker or workspace.get("capacityId") != capacity_id:
                raise RuntimeError("Existing workspace does not belong to the dedicated demo capacity.")
        else:
            workspace = fabric.request("POST", f"{FABRIC}/workspaces", {
                "displayName": workspace_name, "description": marker, "capacityId": capacity_id,
            })[2]
        workspace_id = workspace["id"]
        save_state(state, workspaceId=workspace_id, capacityId=capacity_id)
        base = f"{FABRIC}/workspaces/{workspace_id}"
        lakehouse = ensure_item(fabric, workspace_id, "Lakehouse", lakehouse_name, {}, marker=marker)
        save_state(state, lakehouseId=lakehouse)
        properties = fabric.get(f"{base}/lakehouses/{lakehouse}")["properties"]
        if properties.get("defaultSchema"):
            raise RuntimeError("This notebook requires a non-schema-enabled Lakehouse.")
        if profile is not support:
            stage_files(workspace_id, lakehouse, deadline=deadline)
        print("Preparing the Fabric loading notebook.")
        notebook_options = {"validate_sql": True} if lakehouse_only else {}
        notebook = profile.notebook_definition(dataset, workspace_id, lakehouse, **notebook_options)
        notebook_id = ensure_item(fabric, workspace_id, "Notebook", notebook_name, {
            "definition": {"format": "ipynb", "parts": [support.definition_part("artifact.content.ipynb", notebook)]},
        }, marker=marker)
        save_state(state, notebookId=notebook_id)
        print("Running the Fabric notebook; persisted table and SQL checks must complete.")
        _, job_headers, _ = fabric.request(
            "POST", f"{base}/items/{notebook_id}/jobs/RunNotebook/instances", {},
        )
        if not job_headers.get("location"):
            raise RuntimeError("Notebook job did not return a job-instance URL.")
        fabric.wait(job_headers["location"], job_headers, successes=("Completed",))
        print("Fabric notebook completed. Checking Delta tables and SQL endpoint metadata.")
        while True:
            tables = fabric.values(f"{base}/lakehouses/{lakehouse}/tables", field="data")
            if set(dataset) <= {table["name"] for table in tables if table["format"].lower() == "delta"}:
                break
            fabric.pause(10)
        while True:
            endpoint = fabric.get(f"{base}/lakehouses/{lakehouse}")["properties"]["sqlEndpointProperties"]
            if endpoint["provisioningStatus"] == "Success":
                break
            if endpoint["provisioningStatus"] == "Failure":
                raise RuntimeError("Lakehouse SQL endpoint provisioning failed.")
            fabric.pause(10)
        sync = fabric.operation("POST", f"{base}/sqlEndpoints/{endpoint['id']}/refreshMetadata", {
            "tables": [{"schema": "dbo", "tableNames": list(profile.TABLES)}],
        }, result=True)
        sync_status = {table["tableName"]: table["status"] for table in sync["value"]}
        if any(sync_status.get(name) != "Success" for name in profile.TABLES):
            raise RuntimeError("SQL endpoint metadata synchronization did not verify all curated tables.")
        if lakehouse_only:
            agent_definition = profile.lakehouse_agent_payload(workspace_id, lakehouse)["definition"]
            save_state(state, status="lakehouse-sql-validated")
        else:
            model = ensure_item(fabric, workspace_id, "SemanticModel", profile.MODEL_NAME, {
                "definition": profile.semantic_payload(endpoint["connectionString"], endpoint["id"])["definition"],
            }, marker=marker)
            save_state(state, semanticModelId=model, status="model-created-not-validated")
            model_url = f"{POWERBI}/groups/{workspace_id}/datasets/{model}"
            powerbi.operation("POST", f"{model_url}/refreshes", {
                "type": "full", "commitMode": "transactional", "retryCount": 0, "timeout": "00:10:00",
            })
            result = powerbi.request("POST", f"{model_url}/executeQueries", {
                "queries": [{"query": profile.VALIDATION_DAX}],
                "serializerSettings": {"includeNulls": True},
            })[2]
            verify_measures(result, profile.expected_metrics(dataset))
            service_result = powerbi.request("POST", f"{model_url}/executeQueries", {
                "queries": [{"query": profile.VALIDATION_SERVICE_DAX}],
                "serializerSettings": {"includeNulls": True},
            })[2]
            if service_result.get("error") or any(row.get("error") for row in service_result.get("results", [])):
                raise RuntimeError("Power BI service-breakdown query returned an error.")
            rows = service_result["results"][0]["tables"][0]["rows"]
            expected_services = profile.expected_service_metrics(dataset)
            group_column = getattr(profile, "GROUP_COLUMN", "Services[ServiceName]")
            if len(rows) != len(expected_services):
                raise RuntimeError("Service-breakdown query returned the wrong row count.")
            seen = set()
            for row in rows:
                name = row[group_column]
                if name not in expected_services or name in seen:
                    raise RuntimeError("Service-breakdown query returned an unexpected service.")
                seen.add(name)
                verify_measures(
                    {"results": [{"tables": [{"rows": [{key: value for key, value in row.items()
                                                        if key != group_column}]}]}]},
                    expected_services[name],
                )
            agent_definition = profile.data_agent_payload(workspace_id, model)["definition"]
        agent = ensure_item(fabric, workspace_id, "DataAgent", agent_name, {
            "definition": agent_definition,
        }, marker=marker)
        save_state(state, dataAgentId=agent, status="agent-created-not-validated")
        print("Published the Data Agent definition. Testing an actual MCP question.")
        answer_options = {} if profile is support else {
            "question": profile.LAKEHOUSE_QUESTION if lakehouse_only else profile.QUESTION,
            "validator": lambda text: profile.require_answer(text, dataset),
        }
        mcp_answer(fabric, workspace_id, agent, **answer_options)
        save_state(state, status="fabric-mcp-validated")
        if args.connect_iq:
            iq_options = {} if profile is support else {"marker": marker}
            connect_iq(workspace_id, agent, deadline=deadline, **answer_options, **iq_options)
            save_state(state, status="fabric-and-iq-validated")
        print("Fabric analytics and Data Agent execution validated; browser delegated auth is unchanged.")
    finally:
        print(
            "Automatic pausing is disabled. F2 remains billable while active; use --pause to suspend it.",
            file=sys.stderr,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true", help="Create/resume the configured paid F2 and publish the POC.")
    action.add_argument("--pause", action="store_true", help="Suspend only the configured dedicated F2.")
    parser.add_argument("--connect-iq", action="store_true", help="After Fabric validation, update and test the existing IQ source.")
    parser.add_argument("--leave-active", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if (args.connect_iq or args.leave_active) and not args.apply:
        parser.error("--connect-iq and --leave-active require --apply.")
    if args.pause:
        pause_capacity()
        return
    dataset = support.write_artifacts()
    if args.apply:
        apply(args, dataset)
    else:
        print("Deployment is deferred. --apply requires Pro/PPU, delegated access and tenant approval.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1) from None
