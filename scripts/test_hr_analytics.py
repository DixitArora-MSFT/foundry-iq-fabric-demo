import base64
import csv
import hashlib
import io
import json
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import build_hr_analytics as hr
import deploy_hr_analytics as hr_deploy
import deploy_support_semantic_model as deployment
from test_support_semantic_model import ApplyLifecycleTests, dax_result, decode_parts


class HRDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = hr.build_dataset()

    def test_all_50_tables_250000_rows_and_source_unchanged(self):
        self.assertEqual(len(self.data), 50)
        self.assertEqual(sum(len(rows) for rows in self.data.values()), 250000)
        self.assertEqual({len(rows) for rows in self.data.values()}, {5000})
        self.assertEqual(hr.SOURCE, hr.ROOT / "data" / "fabric-hr")
        for filename, digest in hr.PROVENANCE.items():
            self.assertEqual(hashlib.sha256((hr.SOURCE / "csv" / filename).read_bytes()).hexdigest(), digest)

    def test_corrected_links_dates_codes_and_payroll(self):
        hr.validate_dataset(self.data)
        for table, start, end in (
            ("leave_requests", "start_date", "end_date"),
            ("payroll_results", "pay_period_start", "pay_period_end"),
            ("performance_cycles", "start_date", "end_date"),
        ):
            self.assertTrue(all(row[end] >= row[start] for row in self.data[table]))
        self.assertEqual({row["currency_code"] for row in self.data["compensation_history"]},
                         {"USD", "INR", "GBP", "EUR", "CAD", "AUD", "SGD", "JPY", "BRL"})
        for row in self.data["learning_enrollments"]:
            completed = row["enrollment_status"] == "Completed"
            self.assertEqual(row["completion_date"] is not None, completed)
            if completed:
                self.assertEqual(row["completion_pct"], 100)

    def test_metrics_and_function_groups_match_fixture(self):
        metrics = hr.expected_metrics(self.data)
        for name, expected in {
            "Employee Count": 5000, "Active Employees": 2980, "Terminated Employees": 1056,
            "High Risk Employees": 2000, "High Risk %": .4, "Reviewed Employees": 2005,
            "Completed Learning Enrollments": 1019, "Learning Completion %": .2038,
            "Active FTE": 2634.4,
        }.items():
            self.assertAlmostEqual(metrics[name], expected, places=6)
        groups = hr.expected_service_metrics(self.data)
        self.assertEqual(len(groups), 12)
        for metric in ("Employee Count", "Active Employees", "High Risk Employees"):
            self.assertEqual(sum(group[metric] for group in groups.values()), metrics[metric])

    def test_knowledge_and_expected_metrics_are_aligned(self):
        for name in ("architecture.md", "security.md", "use-cases.md"):
            text = (hr.ROOT / "data" / "knowledge" / name).read_text()
            self.assertIn(hr.VERSION, text)
            self.assertIn("fictional", text.lower())
            self.assertNotIn("DEMO-SUP-", text)
        text = (hr.ROOT / "data" / "knowledge" / "use-cases.md").read_text()
        for phrase in ("5,000", "2,980", "2,000", "1,019", "not results from a deployed Fabric"):
            self.assertIn(phrase, text)
        self.assertIn("does not implement RLS/OLS", (hr.ROOT / "data" / "knowledge" / "security.md").read_text())

    def test_knowledge_claims_live_browser_only_for_verified_current_lakehouse_state(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(hr, "ROOT", Path(folder)):
            knowledge = hr.ROOT / "data" / "knowledge"
            knowledge.mkdir(parents=True)
            for name in ("architecture.md", "security.md", "use-cases.md"):
                (knowledge / name).write_text("# Prepared fixture", encoding="utf-8")
            hr.write_knowledge(self.data)
            self.assertIn("prepared Fabric path", (knowledge / "architecture.md").read_text())
            state = hr.ROOT / ".foundry" / "support-semantic-state.json"
            state.parent.mkdir()
            state.write_text(json.dumps({
                "datasetVersion": hr.VERSION, "sourceMode": "lakehouse",
                "status": "fabric-iq-and-browser-chat-validated",
            }), encoding="utf-8")
            hr.write_knowledge(self.data)
            self.assertIn("verified Fabric path", (knowledge / "architecture.md").read_text())
            self.assertIn("paused capacity cannot answer", (knowledge / "architecture.md").read_text())

    def test_corrected_csv_bit_values_and_column_order(self):
        for name, fields in hr.ALL_SCHEMAS.items():
            with (hr.OUTPUT_DIR / "csv" / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(reader.fieldnames, [column for column, *_ in fields])
                rows = list(reader)
            self.assertEqual(len(rows), 5000)
            for column, kind, _ in fields:
                if kind == "BIT":
                    self.assertLessEqual({row[column] for row in rows}, {"0", "1"})

    def test_model_has_10_tables_14_measures_and_no_salary_cases(self):
        parts = decode_parts(hr.semantic_payload("server", "database"))
        model = parts["model.bim"]["model"]
        tables = {table["name"]: table for table in model["tables"]}
        self.assertEqual(len(tables), 10)
        self.assertEqual(len(tables["Employees"]["measures"]), 14)
        self.assertEqual(len(model["relationships"]), 9)
        self.assertEqual(model["expressions"][0]["name"], "HRLakehouse")
        self.assertEqual(tables["Employees"]["measures"][0]["displayFolder"], "HR KPIs")
        for excluded in ("PayrollResults", "CompensationHistory", "Grievances", "EmployeeRelationsCases"):
            self.assertNotIn(excluded, tables)
        # Walk the dimension-to-fact graph: it must have no directed cycle.
        edges = {}
        for relationship in model["relationships"]:
            edges.setdefault(relationship["toTable"], []).append(relationship["fromTable"])
            self.assertEqual(relationship["crossFilteringBehavior"], "oneDirection")
        def visit(node, stack):
            self.assertNotIn(node, stack)
            for child in edges.get(node, []):
                visit(child, stack | {node})
        for table in tables:
            visit(table, set())

    def test_agent_definition_ids_match_model_and_instruction_limits(self):
        agent = decode_parts(hr.data_agent_payload("workspace", "model"))
        model = decode_parts(hr.semantic_payload("server", "database"))["model.bim"]["model"]
        for stage in ("draft", "published"):
            source = agent[f"Files/Config/{stage}/semantic_model-EmployeeAnalytics/datasource.json"]
            self.assertEqual(source["artifactId"], "model")
            self.assertEqual({row["id"] for row in source["elements"]},
                             {row["lineageTag"] for row in model["tables"]})
            self.assertIn("not access controls", source["dataSourceInstructions"])
            self.assertIn("not validated predictions", source["dataSourceInstructions"])

    def test_lakehouse_agent_selects_only_curated_tables_and_uses_sql(self):
        parts = decode_parts(hr.lakehouse_agent_payload("workspace", "lakehouse"))
        self.assertEqual(len(parts), 8)
        for stage in ("draft", "published"):
            prefix = f"Files/Config/{stage}/lakehouse-{hr.LAKEHOUSE_NAME}"
            source = parts[f"{prefix}/datasource.json"]
            self.assertEqual((source["type"], source["artifactId"], source["workspaceId"]),
                             ("lakehouse", "lakehouse", "workspace"))
            tables = source["elements"][0]["children"]
            self.assertEqual({table["display_name"] for table in tables}, set(hr.CURATED))
            self.assertTrue(all(table["type"] == "lakehouse_tables.table" for table in tables))
            self.assertTrue(all(child["type"] == "lakehouse_tables.column"
                                for table in tables for child in table["children"]))
            self.assertIn("not access controls", source["dataSourceInstructions"])
            self.assertEqual(parts[f"{prefix}/fewshots.json"]["fewShots"][0]["query"], hr.VALIDATION_SQL)

    def test_lakehouse_sql_matches_all_metrics_and_function_groups(self):
        with sqlite3.connect(":memory:") as database:
            database.row_factory = sqlite3.Row
            for name in hr.CURATED:
                columns = [column for column, *_ in hr.ALL_SCHEMAS[name]]
                database.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
                database.executemany(
                    f"INSERT INTO {name} VALUES ({', '.join('?' for _ in columns)})",
                    [tuple(value.isoformat() if hasattr(value, "isoformat") else value
                           for value in (row[column] for column in columns)) for row in self.data[name]],
                )
            actual = dict(database.execute(hr.VALIDATION_SQL).fetchone())
            for name, value in hr.expected_metrics(self.data).items():
                self.assertAlmostEqual(actual[name], value, places=6, msg=name)
            groups = {}
            for row in database.execute(hr.VALIDATION_GROUP_SQL):
                values = dict(row)
                groups[values.pop("business_function")] = values
            self.assertEqual(groups, hr.expected_service_metrics(self.data))

    def test_lakehouse_notebook_checks_persisted_sql_and_rejects_mismatch(self):
        notebook = hr.notebook_definition(self.data, "workspace", "lakehouse", validate_sql=True)
        code = "".join(notebook["cells"][0]["source"])
        compile(code, "<hr-sql-notebook>", "exec")
        validation = "import math" + code.split("import math", 1)[1]
        metrics = hr.expected_metrics(self.data)
        groups = hr.expected_service_metrics(self.data)
        spark = Mock()
        def results(query):
            if "GROUP BY" in query:
                return Mock(collect=lambda: [
                    Mock(asDict=lambda name=name, values=values: {"business_function": name, **values})
                    for name, values in groups.items()
                ])
            return Mock(collect=lambda: [Mock(asDict=lambda: dict(metrics))])
        spark.sql.side_effect = results
        with patch("sys.stdout", new=io.StringIO()):
            exec(validation, {"spark": spark, "base": "abfss://test/", "json": json})
        self.assertEqual(spark.read.format.return_value.load.call_count, 10)
        metrics["Active Employees"] -= 1
        with self.assertRaisesRegex(RuntimeError, "Active Employees"):
            exec(validation, {"spark": spark, "base": "abfss://test/", "json": json})

    def test_notebook_is_small_compiles_and_uses_50_csvs_not_embedded_rows(self):
        notebook = hr.notebook_definition(self.data, "workspace", "lakehouse")
        code = "".join(notebook["cells"][0]["source"])
        compile(code, "<hr-notebook>", "exec")
        self.assertLess(len(json.dumps(notebook)), 100000)
        self.assertIn("Files/hr-fixture/", code)
        self.assertIn('column.cast("int").cast("boolean")', code)
        for physical in hr.ALL_SCHEMAS:
            self.assertIn(physical, code)

    def test_answer_requires_expected_named_hr_measures(self):
        hr.require_answer("Employee Count: 5,000; Active Employees: 2,980; High Risk Employees: 2,000", self.data)
        with self.assertRaises(RuntimeError):
            hr.require_answer("Employee Count 4999; Active Employees 2980; High Risk Employees 2000", self.data)

    def test_hr_default_does_not_touch_cloud(self):
        with patch.object(sys, "argv", ["deploy_hr_analytics.py"]), \
                patch.object(hr, "build_dataset", return_value=self.data), \
                patch.object(deployment, "apply") as apply, \
                patch.object(deployment, "pause_capacity") as pause, \
                patch("sys.stdout", new=io.StringIO()):
            hr_deploy.main()
        apply.assert_not_called()
        pause.assert_not_called()

    def test_staging_uses_create_append_flush_and_length_verification(self):
        storage = Mock(base="https://onelake.dfs.fabric.microsoft.com")
        def request(method, url, *args, **kwargs):
            if method == "GET":
                raise deployment.ServiceError(404, "PathNotFound", "onelake.dfs.fabric.microsoft.com")
            return 200, {"content-length": str(len((hr.OUTPUT_DIR / "csv" / "employees.csv").read_bytes()))}, {}
        storage.request.side_effect = request
        with patch.object(deployment, "Api", return_value=storage), \
                patch.dict(hr.ALL_SCHEMAS, {"employees": hr.ALL_SCHEMAS["employees"]}, clear=True), \
                patch("sys.stdout", new=io.StringIO()):
            hr_deploy.stage_files("workspace", "lakehouse", deadline=time.monotonic() + 100)
        self.assertEqual([call.args[0] for call in storage.request.call_args_list],
                         ["PUT", "GET", "PUT", "PATCH", "PATCH", "HEAD"])
        append = storage.request.call_args_list[3]
        self.assertIsInstance(append.args[2], bytes)
        self.assertIn("action=append&position=0", append.args[1])

    def test_staging_reuses_only_byte_identical_remote_csv(self):
        content = (hr.OUTPUT_DIR / "csv" / "employees.csv").read_bytes()
        storage = Mock(base="https://onelake.dfs.fabric.microsoft.com")
        storage.request.side_effect = [(200, {}, {}), (200, {}, content)]
        with patch.object(deployment, "Api", return_value=storage), \
                patch.dict(hr.ALL_SCHEMAS, {"employees": hr.ALL_SCHEMAS["employees"]}, clear=True), \
                patch("sys.stdout", new=io.StringIO()):
            hr_deploy.stage_files("workspace", "lakehouse", deadline=time.monotonic() + 100)
        self.assertEqual([call.args[0] for call in storage.request.call_args_list], ["PUT", "GET"])
        self.assertTrue(storage.request.call_args.kwargs["raw_response"])


class HRApplyLifecycleTests(ApplyLifecycleTests):
    def configure_lakehouse(self):
        data = hr.build_dataset()
        self.args.lakehouse_only = True
        self.item.side_effect = ["lakehouse", "notebook", "agent"]
        self.fabric.values.side_effect = lambda url, **kwargs: (
            [{"displayName": deployment.CAPACITY_NAME, "id": "capacity", "state": "Active", "region": "West US 2"}]
            if url.endswith("/capacities") else
            [{"name": name, "format": "Delta"} for name in data] if url.endswith("/tables") else []
        )
        self.fabric.operation.return_value = {"value": [
            {"tableName": name, "status": "Success"} for name in hr.TABLES
        ]}
        return data

    def test_lakehouse_mode_never_creates_model_or_calls_powerbi(self):
        data = self.configure_lakehouse()
        deployment.apply(self.args, data, profile=hr, stage_files=Mock())
        self.assertEqual([call.args[2] for call in self.item.call_args_list],
                         ["Lakehouse", "Notebook", "DataAgent"])
        self.powerbi.request.assert_not_called()
        self.powerbi.operation.assert_not_called()
        self.assertEqual(self.mcp.call_args.kwargs["question"], hr.LAKEHOUSE_QUESTION)
        self.pause.assert_not_called()
        notebook = decode_parts(self.item.call_args_list[1].args[4])["artifact.content.ipynb"]
        self.assertIn("HR SQL metric mismatch", "".join(notebook["cells"][0]["source"]))

    def test_lakehouse_mcp_failure_does_not_connect_iq_or_automatically_pause(self):
        data = self.configure_lakehouse()
        self.args.leave_active = True
        self.mcp.side_effect = RuntimeError("DisallowedForCrossGeo")
        with self.assertRaisesRegex(RuntimeError, "DisallowedForCrossGeo"):
            deployment.apply(self.args, data, profile=hr, stage_files=Mock())
        self.iq.assert_not_called()
        self.pause.assert_not_called()

    def test_hr_profile_stages_all_50_before_model_and_validates_function_groups(self):
        data = hr.build_dataset()
        self.fabric.values.side_effect = lambda url, **kwargs: (
            [{"displayName": deployment.CAPACITY_NAME, "id": "capacity", "state": "Active", "region": "West US 2"}]
            if url.endswith("/capacities") else
            [{"name": name, "format": "Delta"} for name in data] if url.endswith("/tables") else []
        )
        self.fabric.operation.return_value = {"value": [
            {"tableName": name, "status": "Success"} for name in hr.TABLES
        ]}
        groups = hr.expected_service_metrics(data)
        self.powerbi.request.side_effect = [
            (200, {}, dax_result(hr.expected_metrics(data))),
            (200, {}, {"results": [{"tables": [{"rows": [
                {hr.GROUP_COLUMN: name, **{f"[{key}]": value for key, value in metrics.items()}}
                for name, metrics in groups.items()
            ]}]}]}),
        ]
        stage = Mock()
        deployment.apply(self.args, data, profile=hr, stage_files=stage)
        stage.assert_called_once()
        self.assertEqual(self.item.call_args_list[2].args[3], hr.MODEL_NAME)
        self.assertEqual(self.mcp.call_args.kwargs["question"], hr.QUESTION)
        self.pause.assert_not_called()


if __name__ == "__main__":
    unittest.main()
