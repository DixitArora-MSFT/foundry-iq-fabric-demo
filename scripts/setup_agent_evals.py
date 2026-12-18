"""Plan, inspect, or run the approved one-time hosted-agent HR smoke evaluation."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
from datetime import datetime, timezone

from azure.ai.projects import AIProjectClient
from azure.core.exceptions import ResourceNotFoundError
from azure.identity import AzureCliCredential


ROOT = Path(__file__).resolve().parents[1]
AGENT_ROOT = ROOT / "src" / "agent-framework-agent-with-foundry-toolbox-responses"
SEED = ROOT / "data" / "evaluation" / "hr-smoke-v1.jsonl"
CACHE = AGENT_ROOT / ".foundry"
METADATA = CACHE / "agent-metadata.yaml"
SUITE_ID = "hr-smoke-v1"
DATASET_NAME = "foundry-iq-hr-smoke"
JUDGE = os.getenv("CHAT_DEPLOYMENT", "gpt-5.4-mini")
METRICS = ("relevance", "task_adherence", "intent_resolution")
AGENT_KEY = "AGENT_AGENT_FRAMEWORK_AGENT_WITH_FOUNDRY_TOOLBOX_RESPONSES"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_rows(path=SEED):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) != 6 or len({row["id"] for row in rows}) != 6:
        raise ValueError("The approved smoke dataset must contain six uniquely identified items.")
    if any(not row.get("query") or not row.get("expected_behavior") for row in rows):
        raise ValueError("Every smoke item must include query and expected_behavior.")
    return rows


def resolve_context(version):
    environment = {**os.environ, "AZURE_DEV_USER_AGENT": "microsoft_foundry_skill"}
    result = subprocess.run(
        ["azd", "env", "get-values", "--output", "json"], cwd=ROOT,
        env=environment, capture_output=True, text=True, check=True,
    )
    values = json.loads(result.stdout)
    context = {
        "environment": values["AZURE_ENV_NAME"],
        "endpoint": values["AZURE_AI_PROJECT_ENDPOINT"],
        "agent_name": values[f"{AGENT_KEY}_NAME"],
        "agent_version": version,
        "azd_agent_version": values[f"{AGENT_KEY}_VERSION"],
    }
    endpoint = urlsplit(context["endpoint"])
    if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.password
            or not endpoint.path.startswith("/api/projects/") or endpoint.query or endpoint.fragment
            or not context["environment"] or not context["agent_name"] or not str(version).isdecimal()):
        raise RuntimeError("The selected azd environment must identify a valid Foundry project, deployed agent and explicit numeric version.")
    for name in ("AZURE_SUBSCRIPTION_ID", "AZURE_TENANT_ID", "AZURE_AI_PROJECT_ENDPOINT"):
        if os.getenv(name) and os.environ[name] != values.get(name):
            raise RuntimeError(f"{name} in the shell differs from the selected azd environment; reload the intended environment.")
    return context


def inspect_project(project, client, context):
    agent = project.agents.get_version(context["agent_name"], context["agent_version"])
    if agent.definition.as_dict().get("kind") != "hosted":
        raise RuntimeError("The selected evaluation target must be the existing hosted agent.")
    deployments = {deployment.name for deployment in project.deployments.list()}
    if JUDGE not in deployments:
        raise RuntimeError(f"The approved judge deployment {JUDGE} does not exist.")
    catalog = {entry.name: entry for entry in project.beta.evaluators.list(type="all", limit=100)}
    selected = {}
    for metric in METRICS:
        name = f"builtin.{metric}"
        if name not in catalog:
            raise RuntimeError(f"Required evaluator {name} is absent from the project catalog.")
        selected[metric] = catalog[name].as_dict()
    existing = [
        {"id": entry.id, "name": entry.name}
        for entry in client.evals.list(limit=100)
        if entry.name and "hr-smoke" in entry.name
    ]
    print(json.dumps({
        "target": context, "judge": JUDGE, "existing_evaluations": existing,
        "evaluators": {name: value["version"] for name, value in selected.items()},
        "custom_evaluators": sorted(name for name in catalog if not name.startswith("builtin.")),
    }, indent=2, default=str), flush=True)
    return selected


def evaluation_config(catalog):
    criteria = []
    for metric in METRICS:
        criteria.append({
            "type": "azure_ai_evaluator",
            "name": metric,
            "evaluator_name": f"builtin.{metric}",
            "evaluator_version": catalog[metric]["version"],
            "initialization_parameters": {
                "deployment_name": JUDGE,
                **({"threshold": 3} if metric != "task_adherence" else {}),
            },
            "data_mapping": {
                "query": "{{item.query}}",
                "response": (
                    "{{sample.output_items}}" if metric == "task_adherence"
                    else "{{sample.output_text}}"
                ),
            },
        })
    return {
        "data_source_config": {
            "type": "custom",
            "item_schema": {
                "type": "object",
                "properties": {
                    key: {"type": "string"} for key in ("id", "query", "expected_behavior")
                },
                "required": ["id", "query", "expected_behavior"],
            },
            "include_sample_schema": True,
        },
        "testing_criteria": criteria,
    }


def run_data_source(context, dataset_id):
    return {
        "type": "azure_ai_target_completions",
        "source": {"type": "file_id", "id": dataset_id},
        "target": {
            "type": "azure_ai_agent",
            "name": context["agent_name"],
            "version": context["agent_version"],
        },
        "input_messages": {
            "type": "template",
            "template": [{
                "type": "message",
                "role": "user",
                "content": {"type": "input_text", "text": "{{item.query}}"},
            }],
        },
    }


def summarize(items, expected_count):
    summary = {name: {"passed": 0, "failed": 0, "unscored": 0} for name in METRICS}
    failures = []
    for item in items:
        results = item.get("results", [])
        for name in METRICS:
            matches = [result for result in results if result.get("name") == name]
            detail = next((result for result in matches if result.get("passed") is not None), None)
            outcome = (
                "unscored" if detail is None
                else "passed" if detail["passed"] is True else "failed"
            )
            summary[name][outcome] += 1
            if outcome != "passed" or not detail.get("reason"):
                failures.append({
                    "item_id": item.get("id"), "metric": name, "outcome": outcome,
                    "reason": detail.get("reason") if detail else None,
                    "status": item.get("status"), "results": matches,
                })
    return {
        "expected_items": expected_count, "received_items": len(items),
        "metrics": summary, "failures_or_unscored": failures,
    }


def apply_and_collect(project, client, context, catalog, rows, *, timeout):
    config = evaluation_config(catalog)
    fingerprint = hashlib.sha256(json.dumps({
        "config": config, "rows": rows, "target": {
            "name": context["agent_name"], "version": context["agent_version"],
        },
    }, sort_keys=True).encode()).hexdigest()
    metadata = json.loads(METADATA.read_text(encoding="utf-8")) if METADATA.exists() else {}
    environment = metadata.setdefault("environments", {}).setdefault(context["environment"], {})
    state = environment.setdefault("lastEval", {})
    if state and state.get("configurationHash") != fingerprint:
        raise RuntimeError("Existing evaluation state differs; refusing to replace it or start another paid run.")

    cached_seed = CACHE / "datasets" / f"{SUITE_ID}.jsonl"
    if cached_seed.exists() and cached_seed.read_bytes() != SEED.read_bytes():
        raise RuntimeError("The cached dataset was edited; refusing to overwrite it.")
    cached_seed.parent.mkdir(parents=True, exist_ok=True)
    cached_seed.write_bytes(SEED.read_bytes())
    for metric, entry in catalog.items():
        write_json(CACHE / "evaluators" / f"{metric}-v{entry['version']}.json", entry)
    state.update({
        "configurationHash": fingerprint, "agentVersion": context["agent_version"],
        "runName": f"{SUITE_ID}-agent-v{context['agent_version']}",
    })
    suite_entry = {
        "id": SUITE_ID, "tags": {"tier": "smoke", "purpose": "baseline"},
        "generationSource": "manual-fallback", "dataset": DATASET_NAME,
        "datasetVersion": "1", "datasetFile": str(cached_seed.relative_to(AGENT_ROOT)),
        "evaluators": [
            {"name": f"builtin.{metric}", "version": entry["version"],
             "definitionFile": str((CACHE / "evaluators" / f"{metric}-v{entry['version']}.json").relative_to(AGENT_ROOT))}
            for metric, entry in catalog.items()
        ],
    }
    environment["evaluationSuites"] = [
        entry for entry in environment.get("evaluationSuites", []) if entry["id"] != SUITE_ID
    ] + [suite_entry]
    write_json(METADATA, metadata)

    if not state.get("datasetId"):
        try:
            project.datasets.get(DATASET_NAME, "1")
        except ResourceNotFoundError:
            dataset = project.datasets.upload_file(
                name=DATASET_NAME, version="1", file_path=str(cached_seed),
            )
        else:
            raise RuntimeError("Dataset version already exists without local lineage; refusing to overwrite it.")
        state["datasetId"] = dataset.id
        write_json(METADATA, metadata)
        write_json(CACHE / "datasets" / f"{SUITE_ID}.ref.json", {
            "id": dataset.id, "name": DATASET_NAME, "version": "1",
            "contentDownloaded": True, "contentFiles": [str(cached_seed.relative_to(AGENT_ROOT))],
        })
    if not state.get("evalId"):
        existing = [
            entry for entry in client.evals.list(limit=100)
            if (entry.metadata or {}).get("configuration_hash") == fingerprint
        ]
        if len(existing) > 1:
            raise RuntimeError("Multiple matching evaluation groups exist; refusing to choose one.")
        evaluation = existing[0] if existing else client.evals.create(
            name=f"{context['agent_name']}-{SUITE_ID}", **config,
            metadata={"agent_name": context["agent_name"], "agent_version": context["agent_version"],
                      "suite_id": SUITE_ID, "configuration_hash": fingerprint},
        )
        state["evalId"] = evaluation.id
        write_json(METADATA, metadata)
    else:
        evaluation = client.evals.retrieve(state["evalId"])
        if evaluation.metadata.get("configuration_hash") != fingerprint:
            raise RuntimeError("Remote evaluation lineage differs from the local configuration.")
    write_json(CACHE / "suites" / f"{SUITE_ID}.json", evaluation.model_dump())
    if not state.get("evalRunId"):
        existing_runs = [
            entry for entry in client.evals.runs.list(eval_id=state["evalId"], limit=100)
            if (entry.metadata or {}).get("configuration_hash") == fingerprint
        ]
        if len(existing_runs) > 1:
            raise RuntimeError("Multiple matching evaluation runs exist; refusing to start another.")
        run = existing_runs[0] if existing_runs else client.evals.runs.create(
            eval_id=state["evalId"], name=state["runName"],
            data_source=run_data_source(context, state["datasetId"]),
            metadata={"configuration_hash": fingerprint},
        )
        state.update({
            "evalRunId": run.id, "startedAt": datetime.now(timezone.utc).isoformat(),
        })
        write_json(METADATA, metadata)
        print(f"Evaluation started: {state['evalId']} / {run.id}", flush=True)

    deadline = time.monotonic() + timeout
    while True:
        run = client.evals.runs.retrieve(eval_id=state["evalId"], run_id=state["evalRunId"])
        state.update({"status": run.status, "lastPolledAt": datetime.now(timezone.utc).isoformat()})
        write_json(METADATA, metadata)
        if run.status in ("completed", "failed", "canceled", "cancelled"):
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("Evaluation is still running; IDs were saved. Rerun --apply to resume.")
        time.sleep(30)
    items = [
        item.model_dump() for item in client.evals.runs.output_items.list(
            eval_id=state["evalId"], run_id=state["evalRunId"], limit=100,
        )
    ]
    summary = summarize(items, len(rows))
    result = {"run": run.model_dump(), "output_items": items, "summary": summary}
    result_path = CACHE / "results" / context["environment"] / state["evalId"] / f"{run.id}.json"
    write_json(result_path, result)
    state["resultFile"] = str(result_path.relative_to(AGENT_ROOT))
    write_json(METADATA, metadata)
    print(json.dumps({
        "status": run.status, "eval_id": state["evalId"], "run_id": run.id,
        "report_url": run.report_url, "result_file": str(result_path), "summary": summary,
    }, indent=2, default=str), flush=True)
    if run.status != "completed" or len(items) != len(rows):
        raise RuntimeError("Evaluation did not complete every test item; inspect the persisted results.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", action="store_true", help="Read deployed target and evaluator catalog only.")
    parser.add_argument("--apply", action="store_true", help="Create or resume one billed cloud run.")
    parser.add_argument("--agent-version", required=True, help="Explicit cloud version approved for evaluation.")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if args.inspect and args.apply:
        parser.error("Choose --inspect or --apply, not both.")
    rows = load_rows()
    context = resolve_context(args.agent_version)
    print(json.dumps({"context": context, "judge": JUDGE, "metrics": METRICS,
                      "questions": len(rows), "automatic_evaluation": False}, indent=2), flush=True)
    if not args.inspect and not args.apply:
        print("Plan only. --inspect reads the catalog; --apply starts or resumes one billed run.")
        return
    with AzureCliCredential() as credential, AIProjectClient(
        endpoint=context["endpoint"], credential=credential,
    ) as project, project.get_openai_client() as client:
        catalog = inspect_project(project, client, context)
        if args.apply:
            apply_and_collect(project, client, context, catalog, rows, timeout=args.timeout)


if __name__ == "__main__":
    main()
