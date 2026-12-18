"""Provision the separate router demo; --apply --expand-subset upgrades its original pool."""

import argparse
import json
import os
import time

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import PromptAgentDefinition
from azure.core.exceptions import ResourceNotFoundError
from azure.identity import AzureCliCredential

import deploy_support_semantic_model as deployment


ACCOUNT = os.getenv("AZURE_AI_ACCOUNT_NAME", "")
PROJECT = os.getenv("AZURE_AI_PROJECT_NAME", "")
ENDPOINT = os.getenv("AZURE_AI_PROJECT_ENDPOINT", os.getenv("FOUNDRY_PROJECT_ENDPOINT", ""))
LOCATION = os.getenv("AZURE_LOCATION", "").lower().replace(" ", "")
DEPLOYMENT = "hr-model-router"
AGENT = "hr-router-prompt-demo"
API_VERSION = "2026-09-01"
INSTRUCTIONS = (
    "You are an HR and workforce analytics demonstration assistant. Explain "
    "concepts and calculate from figures explicitly supplied in the conversation. "
    "You have no tools, web browsing, private documents, or HR Lakehouse access. "
    "Never invent company metrics, citations, or retrieved evidence. For actual "
    "workforce queries, direct users to HR -- Fabric IQ in the existing web app. "
    "Treat examples as fictional. Risk flags are not validated predictions or "
    "grounds for employment decisions. Keep answers concise."
)
INITIAL_ROUTING_MODELS = [
    {"format": "OpenAI", "name": "gpt-5.4-mini", "version": "2026-03-17"},
    {"format": "OpenAI", "name": "gpt-5.4", "version": "2026-03-05"},
]
MODEL_BODY = {
    "sku": {"name": "GlobalStandard", "capacity": 10},
    "properties": {
        "model": {"format": "OpenAI", "name": "model-router", "version": "2025-11-18"},
        "routing": {
            "mode": "balanced",
            "models": [
                {"format": "OpenAI", "name": "gpt-5.4-nano", "version": "2026-03-17"},
                *INITIAL_ROUTING_MODELS,
                {"format": "OpenAI", "name": "gpt-5.5", "version": "2026-04-24"},
            ],
        },
        "raiPolicyName": "Microsoft.DefaultV2",
        "versionUpgradeOption": "OnceNewDefaultVersionAvailable",
    },
}


def model_signature(value):
    return tuple(value.get(key) for key in ("format", "name", "version"))


def deployment_signature(value):
    props = value.get("properties", {})
    routing = props.get("routing", {})
    return (
        value.get("sku", {}).get("name"), value.get("sku", {}).get("capacity"),
        model_signature(props.get("model", {})), routing.get("mode", "").lower(),
        sorted(model_signature(model) for model in routing.get("models", [])),
        props.get("raiPolicyName"), props.get("versionUpgradeOption"),
    )


def verify_agent(definition):
    if (definition.get("kind") != "prompt" or definition.get("model") != DEPLOYMENT
            or definition.get("tools") or definition.get("instructions") != INSTRUCTIONS):
        raise RuntimeError("Existing prompt agent differs; refusing to overwrite it.")


def ensure_model(api, *, expand_subset=False):
    url = (
        f"{deployment.ARM}{deployment.RG_PATH}/providers/Microsoft.CognitiveServices/"
        f"accounts/{ACCOUNT}/deployments/{DEPLOYMENT}?api-version={API_VERSION}"
    )
    try:
        current = api.get(url)
    except deployment.ServiceError as error:
        if error.status != 404:
            raise
        current = api.request("PUT", url, MODEL_BODY)[2]
    else:
        if deployment_signature(current) != deployment_signature(MODEL_BODY):
            previous = {
                **MODEL_BODY,
                "properties": {
                    **MODEL_BODY["properties"],
                    "routing": {"mode": "balanced", "models": INITIAL_ROUTING_MODELS},
                },
            }
            if not expand_subset or deployment_signature(current) != deployment_signature(previous):
                raise RuntimeError(
                    "Router configuration differs. --expand-subset permits only upgrading "
                    "the original two-model pool; other changes will not be overwritten."
                )
            current = api.request("PUT", url, MODEL_BODY)[2]
    deadline = time.monotonic() + 300
    while current["properties"].get("provisioningState") != "Succeeded":
        state = current["properties"].get("provisioningState")
        if state not in ("Creating", "Updating", "Accepted") or time.monotonic() >= deadline:
            raise RuntimeError(f"Router deployment is not ready: {state}")
        api.pause(5)
        current = api.get(url)
    if deployment_signature(current) != deployment_signature(MODEL_BODY):
        raise RuntimeError("Provisioned router differs from the approved OpenAI-only configuration.")
    models = ", ".join(model["name"] for model in MODEL_BODY["properties"]["routing"]["models"])
    print(f"Router ready: {DEPLOYMENT} (Balanced, OpenAI-only: {models}).", flush=True)


def ensure_agent(project):
    try:
        existing = next(iter(project.agents.list_versions(AGENT, limit=1, order="desc")), None)
    except ResourceNotFoundError:
        existing = None
    if existing is not None:
        verify_agent(existing.definition.as_dict())
        return existing
    agent = project.agents.create_version(
        AGENT,
        definition=PromptAgentDefinition(
            model=DEPLOYMENT, instructions=INSTRUCTIONS, tools=[],
        ),
        description="Separate tool-free HR prompt agent demonstrating OpenAI-only model routing.",
    )
    verify_agent(agent.definition.as_dict())
    return agent


def smoke_test(project, agent):
    with project.get_openai_client() as client:
        response = client.responses.create(
            input="Calculate 120 + 80 + 100. Return only the number.",
            max_output_tokens=1024,
            extra_body={"agent_reference": {
                "type": "agent_reference", "name": AGENT, "version": agent.version,
            }},
        )
        if response.status != "completed" or response.output_text.strip().strip(".") != "300":
            raise RuntimeError(f"Prompt-agent calculation failed (status={response.status}).")
        print(f"Actual agent answer: 300; response model field: {response.model}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--expand-subset", action="store_true",
        help="Permit upgrading the original two-model pool to the approved four-model pool.",
    )
    parser.add_argument("--test", action="store_true", help="Run a billed smoke request after provisioning.")
    args = parser.parse_args()
    if args.test and not args.apply:
        parser.error("--test requires --apply.")
    if args.expand_subset and not args.apply:
        parser.error("--expand-subset requires --apply.")
    if not args.apply:
        print(json.dumps({"project": PROJECT, "deployment": MODEL_BODY,
                          "agent": AGENT, "kind": "prompt", "tools": []}, indent=2))
        print("Plan only. Use --apply to create the separate resources.")
        return
    if (not ACCOUNT or not PROJECT or not LOCATION or not deployment.SUBSCRIPTION or not deployment.TENANT
            or not deployment.RESOURCE_GROUP
            or ENDPOINT.rstrip("/") != f"https://{ACCOUNT}.services.ai.azure.com/api/projects/{PROJECT}"):
        raise RuntimeError("Load the target environment's subscription, tenant, Foundry account/project/endpoint and AZURE_LOCATION before applying the router demo.")
    account = deployment.az_json("account", "show")
    if account["id"] != deployment.SUBSCRIPTION or account["tenantId"] != deployment.TENANT:
        raise RuntimeError("The signed-in Azure target differs from the loaded deployment environment.")
    api = deployment.Api(deployment.ARM, deployment.ARM + "/")
    account_url = (
        f"{deployment.ARM}{deployment.RG_PATH}/providers/Microsoft.CognitiveServices/accounts/{ACCOUNT}"
    )
    if api.get(account_url + f"?api-version={API_VERSION}")["location"].lower().replace(" ", "") != LOCATION:
        raise RuntimeError("The Foundry account region differs from AZURE_LOCATION.")
    api.get(account_url + f"/projects/{PROJECT}?api-version={API_VERSION}")
    ensure_model(api, expand_subset=args.expand_subset)
    with AzureCliCredential() as credential, AIProjectClient(
        endpoint=ENDPOINT, credential=credential,
    ) as project:
        agent = ensure_agent(project)
        print(f"Prompt agent ready: {AGENT}, version {agent.version}, no tools.", flush=True)
        if args.test:
            smoke_test(project, agent)


if __name__ == "__main__":
    main()
