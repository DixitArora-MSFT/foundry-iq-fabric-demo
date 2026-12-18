from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import setup_agent_evals as evaluation


class AgentEvaluationTests(unittest.TestCase):
    def test_context_uses_selected_deployment_not_the_original_demo(self):
        values = {"AZURE_ENV_NAME": "customer-demo", "AZURE_AI_PROJECT_ENDPOINT":
                  "https://customer-account.services.ai.azure.com/api/projects/customer-project",
                  f"{evaluation.AGENT_KEY}_NAME": "customer-agent", f"{evaluation.AGENT_KEY}_VERSION": "1"}
        with patch.object(evaluation.subprocess, "run", return_value=Mock(stdout=json.dumps(values))), \
                patch.dict(os.environ, {}, clear=True):
            context = evaluation.resolve_context("1")
        self.assertEqual(context["agent_name"], "customer-agent")
        self.assertEqual(context["endpoint"], values["AZURE_AI_PROJECT_ENDPOINT"])

    def test_seed_contains_six_reviewable_fictional_cases(self):
        rows = evaluation.load_rows()
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(row["expected_behavior"] for row in rows))
        self.assertEqual(
            {row["id"] for row in rows},
            {"arithmetic", "turnover-rate", "supplied-context", "private-hr-catalogue",
             "missing-policy", "risk-flag-limits"},
        )

    def test_seed_rejects_missing_rubrics(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.jsonl"
            rows = [{"id": str(index), "query": "test"} for index in range(6)]
            path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "expected_behavior"):
                evaluation.load_rows(path)

    def test_judge_and_mappings_match_evaluator_contracts(self):
        config = evaluation.evaluation_config({
            metric: {"version": str(index)}
            for index, metric in enumerate(evaluation.METRICS, 1)
        })
        self.assertTrue(config["data_source_config"]["include_sample_schema"])
        for criterion in config["testing_criteria"]:
            self.assertEqual(
                criterion["initialization_parameters"]["deployment_name"], "gpt-5.4-mini",
            )
            self.assertTrue(criterion["evaluator_version"])
            expected = (
                "{{sample.output_items}}" if criterion["name"] == "task_adherence"
                else "{{sample.output_text}}"
            )
            self.assertEqual(criterion["data_mapping"]["response"], expected)

    def test_target_is_pinned_agent_without_injected_instructions(self):
        source = evaluation.run_data_source(
            {"agent_name": "foundry-iq-demo-dixit", "agent_version": "5"}, "dataset-id",
        )
        self.assertEqual(source["target"], {
            "type": "azure_ai_agent", "name": "foundry-iq-demo-dixit", "version": "5",
        })
        self.assertEqual(source["source"], {"type": "file_id", "id": "dataset-id"})
        self.assertEqual(
            [message["role"] for message in source["input_messages"]["template"]], ["user"],
        )

    def test_missing_results_are_unscored_not_passes(self):
        summary = evaluation.summarize([{"id": "item", "results": []}], 6)
        self.assertEqual(summary["received_items"], 1)
        for metric in summary["metrics"].values():
            self.assertEqual(metric, {"passed": 0, "failed": 0, "unscored": 1})

    def test_failures_and_missing_reasons_remain_visible(self):
        summary = evaluation.summarize([{
            "id": "item", "results": [
                {"name": "relevance", "passed": True, "reason": "Relevant."},
                {"name": "task_adherence", "passed": False, "reason": "Missed instruction."},
                {"name": "intent_resolution", "passed": True, "reason": None},
            ],
        }], 1)
        self.assertEqual(summary["metrics"]["task_adherence"]["failed"], 1)
        self.assertEqual(
            {entry["metric"] for entry in summary["failures_or_unscored"]},
            {"task_adherence", "intent_resolution"},
        )

    def test_rerunning_resumes_without_another_dataset_group_or_paid_run(self):
        context = {
            "environment": "dev", "agent_name": "foundry-iq-demo-dixit", "agent_version": "5",
        }
        catalog = {metric: {"version": "1"} for metric in evaluation.METRICS}
        project, client = Mock(), Mock()
        project.datasets.get.side_effect = evaluation.ResourceNotFoundError("Missing test dataset.")
        project.datasets.upload_file.return_value = Mock(id="dataset-test")
        client.evals.list.return_value = []
        remote_evaluation = Mock(id="eval-test")
        remote_evaluation.model_dump.return_value = {"id": "eval-test"}

        def create_evaluation(**kwargs):
            remote_evaluation.metadata = kwargs["metadata"]
            return remote_evaluation

        client.evals.create.side_effect = create_evaluation
        client.evals.retrieve.return_value = remote_evaluation
        client.evals.runs.list.return_value = []
        client.evals.runs.create.return_value = Mock(id="run-test")
        run = Mock(id="run-test", status="completed", report_url="https://example.test/report")
        run.model_dump.return_value = {"id": "run-test", "status": "completed"}
        client.evals.runs.retrieve.return_value = run
        client.evals.runs.output_items.list.return_value = [
            Mock(model_dump=Mock(return_value={
                "id": str(index), "results": [
                    {"name": metric, "passed": True, "reason": "Satisfied."}
                    for metric in evaluation.METRICS
                ],
            })) for index in range(6)
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / ".foundry"
            metadata = cache / "agent-metadata.yaml"
            evaluation.write_json(metadata, {
                "environments": {"dev": {"evaluationSuites": [{"id": "other-suite"}]}},
            })
            with patch.multiple(evaluation, AGENT_ROOT=root, CACHE=cache, METADATA=metadata):
                with redirect_stdout(io.StringIO()):
                    for _ in range(2):
                        evaluation.apply_and_collect(
                            project, client, context, catalog, evaluation.load_rows(), timeout=1,
                        )
            saved = json.loads(metadata.read_text(encoding="utf-8"))
            self.assertIn(
                "other-suite",
                {suite["id"] for suite in saved["environments"]["dev"]["evaluationSuites"]},
            )
        project.datasets.upload_file.assert_called_once()
        client.evals.create.assert_called_once()
        client.evals.runs.create.assert_called_once()


if __name__ == "__main__":
    unittest.main()
