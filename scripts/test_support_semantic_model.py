import base64
import copy
import csv
import io
import json
import os
import sys
import tempfile
import time
import types
import unittest
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timedelta
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import build_support_semantic_model as support
import deploy_support_semantic_model as deploy
import setup_fabric_knowledge as setup_fabric


def decode_parts(payload):
    return {
        part["path"]: json.loads(base64.b64decode(part["payload"]))
        for part in payload["definition"]["parts"]
    }


def dax_result(metrics):
    return {"results": [{"tables": [{"rows": [{f"[{name}]": value for name, value in metrics.items()}]}]}]}


class ConfiguredDeploymentCase(unittest.TestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        stack = ExitStack()
        self.addCleanup(stack.close)
        subscription = "11111111-1111-4111-8111-111111111111"
        group = f"/subscriptions/{subscription}/resourceGroups/test-fabric-demo"
        stack.enter_context(patch.multiple(
            deploy, SUBSCRIPTION=subscription, TENANT="22222222-2222-4222-8222-222222222222",
            RESOURCE_GROUP="test-fabric-demo", CAPACITY_NAME="testfabriccapacity", FABRIC_LOCATION="westus2",
            SEARCH="https://test-fabric.search.windows.net", RG_PATH=group,
            CAPACITY_URL=f"{deploy.ARM}{group}/providers/Microsoft.Fabric/capacities/testfabriccapacity",
            STATE_PATH=Path(folder.name) / "fabric-state.json",
        ))


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.dataset = support.build_dataset()

    def test_complete_fixture_matches_private_totals(self):
        self.assertEqual({name: len(rows) for name, rows in self.dataset.items()}, {
            "support_services": 4, "support_tickets": 120,
            "support_surveys": 100, "support_service_status": 4,
        })
        metrics = support.expected_metrics(self.dataset)
        for name, value in {
            "Opened": 120, "Resolved": 108, "Open": 12, "Overdue": 4,
            "FinalRisk": 2, "MitigationRisk": 1, "CSAT": 4.4, "Surveys": 100,
            "AvailabilityMisses": 2, "FirstResponse": 115 / 120,
            "Resolution": 102 / 108, "PositiveSurvey": 0.86,
        }.items():
            self.assertAlmostEqual(metrics[name], value, msg=name)
        self.assertEqual(Counter(row["Score"] for row in self.dataset["support_surveys"]),
                         {5: 58, 4: 28, 3: 10, 2: 4})

    def test_active_ticket_ids_and_risks(self):
        rows = [row for row in self.dataset["support_tickets"] if not row["IsResolved"]]
        self.assertEqual({row["TicketID"] for row in rows},
                         {f"DEMO-SUP-{index}" for index in range(101, 113)})
        self.assertEqual({row["TicketID"] for row in rows if row["FinalSLAStatus"] == "Overdue"},
                         {"DEMO-SUP-102", "DEMO-SUP-105", "DEMO-SUP-106", "DEMO-SUP-111"})
        self.assertEqual([row["TicketID"] for row in rows if row["MitigationAtRisk"]], ["DEMO-SUP-101"])

    def test_priority_acknowledgements_match_private_file(self):
        rows = self.dataset["support_tickets"]
        self.assertEqual({priority: sum(row["FirstResponseOnTime"] for row in rows if row["Priority"] == priority)
                          for priority in ("P1", "P2", "P3", "P4")},
                         {"P1": 4, "P2": 19, "P3": 57, "P4": 35})

    def test_business_clock_skips_weekend_and_preserves_partial_hours(self):
        friday = datetime(2026, 10, 9, 17, 30, tzinfo=support.IST)
        self.assertEqual(support.business_add(friday, 1),
                         datetime(2026, 10, 12, 9, 30, tzinfo=support.IST))

    def test_parser_keeps_first_row_and_rejects_missing_heading(self):
        rows = support.table_rows("architecture.md", "Support services and ownership")
        self.assertEqual(rows[0][:2], ["Payments API", "PAY"])
        self.assertEqual(len(rows), 4)
        with self.assertRaisesRegex(ValueError, "missing section"):
            support.table_rows("architecture.md", "missing")

    def test_parser_rejects_bad_table(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "bad.md").write_text(
                f"{support.VERSION}\n## Test\n| A | B |\n|---|---|\n| 1 |\n", encoding="utf-8",
            )
            with patch.object(support, "KNOWLEDGE_DIR", path), self.assertRaisesRegex(ValueError, "columns"):
                support.table_rows("bad.md", "Test")

    def test_invalid_keys_types_and_deadlines_are_rejected(self):
        changes = [
            ("support_services", 1, "ServiceCode", "PAY", "duplicate"),
            ("support_tickets", 0, "ServiceCode", "unknown", "unknown service"),
            ("support_surveys", 0, "TicketID", "unknown", "unknown ticket"),
            ("support_tickets", 0, "IsResolved", "false", "invalid boolean"),
            ("support_tickets", 0, "SnapshotUTC", support.SNAPSHOT.isoformat(), "must be UTC"),
            ("support_tickets", 0, "FinalDeadlineUTC", "2026-10-20T08:30:00+00:00", "SLA deadline"),
            ("support_tickets", 0, "ResolvedAtUTC", "2026-10-14T09:00:00+00:00", "resolution data"),
        ]
        for table, index, column, value, error in changes:
            with self.subTest(column=column, error=error):
                dataset = copy.deepcopy(self.dataset)
                dataset[table][index][column] = value
                with self.assertRaisesRegex(ValueError, error):
                    support.validate_dataset(dataset)

    def test_service_breakdowns_reconcile_to_global_metrics(self):
        metrics = support.expected_service_metrics(self.dataset)
        self.assertEqual([metrics[name]["Open"] for name in metrics], [4, 3, 3, 2])
        self.assertEqual(sum(row["Resolved"] for row in metrics.values()), 108)
        self.assertEqual({name for name, row in metrics.items() if row["Availability"] < 0.9995},
                         {"Payments API", "Order Management"})

    def test_generated_files_are_persistent_deterministic_and_csv_shapes_correct(self):
        with tempfile.TemporaryDirectory() as folder, patch("sys.stdout", new=io.StringIO()):
            output = Path(folder)
            support.write_artifacts(output)
            first = {path.name: path.read_bytes() for path in output.iterdir()}
            support.write_artifacts(output)
            self.assertEqual(first, {path.name: path.read_bytes() for path in output.iterdir()})
            for table, rows in self.dataset.items():
                with (output / f"{table}.csv").open(newline="", encoding="utf-8") as stream:
                    reader = csv.DictReader(stream)
                    self.assertEqual(reader.fieldnames, [name for name, _ in support.TABLES[table][1]])
                    self.assertEqual(len(list(reader)), len(rows))
            manifest = json.loads((output / "manifest.json").read_text())
            self.assertEqual(manifest["status"], "prepared-locally-not-deployed")
            self.assertIn("additional fictional fixtures", manifest["note"])


class DefinitionTests(unittest.TestCase):
    def test_direct_lake_model_partitions_and_relationships(self):
        payload = support.semantic_payload('server"x', "database")
        self.assertEqual(payload["definition"]["format"], "TMSL")
        parts = decode_parts(payload)
        self.assertEqual(set(parts), {"model.bim", "definition.pbism"})
        model = parts["model.bim"]["model"]
        self.assertEqual(parts["model.bim"]["compatibilityLevel"], 1702)
        self.assertIn('Sql.Database("server""x", "database"', model["expressions"][0]["expression"])
        tables = {table["name"]: table for table in model["tables"]}
        tags = []
        for physical, (name, columns) in support.TABLES.items():
            table = tables[name]
            self.assertEqual(table["partitions"][0], {
                "name": physical, "mode": "directLake",
                "source": {"type": "entity", "entityName": physical,
                           "schemaName": "dbo", "expressionSource": "SupportLakehouse"},
            })
            self.assertEqual([(column["name"], column["dataType"]) for column in table["columns"]], columns)
            tags.extend(column["lineageTag"] for column in table["columns"])
        self.assertEqual(len(tags), len(set(tags)))
        for relationship in model["relationships"]:
            self.assertEqual(relationship["crossFilteringBehavior"], "oneDirection")
            self.assertEqual((relationship["fromCardinality"], relationship["toCardinality"]), ("many", "one"))
            self.assertIn(relationship["fromColumn"], {column["name"] for column in tables[relationship["fromTable"]]["columns"]})
            self.assertIn(relationship["toColumn"], {column["name"] for column in tables[relationship["toTable"]]["columns"]})
        self.assertEqual(len(model["relationships"]), 3)
        self.assertEqual(len(tables["Tickets"]["measures"]), 14)
        self.assertEqual(parts["definition.pbism"]["version"], "5.0")

    def test_measures_use_correct_denominators_and_fixed_snapshot(self):
        measures = {name: expression for name, expression, _, _ in support.MEASURES}
        self.assertIn("[Resolved Tickets])", measures["Resolution Compliance %"])
        self.assertIn("[Tickets Opened])", measures["First Response Compliance %"])
        self.assertIn("[Survey Responses])", measures["Positive Survey %"])
        self.assertIn("AVERAGE('Surveys'[Score])", measures["CSAT"])
        self.assertFalse(any("NOW(" in value or "TODAY(" in value for value in measures.values()))

    def test_data_agent_draft_and_published_match_model_lineage(self):
        parts = decode_parts(support.data_agent_payload("workspace", "model"))
        model = support.model_definition("server", "database")["model"]
        self.assertEqual(len(parts), 8)
        for stage in ("draft", "published"):
            prefix = f"Files/Config/{stage}/semantic_model-EnterpriseSupportSemanticModel"
            source = parts[f"{prefix}/datasource.json"]
            self.assertEqual((source["workspaceId"], source["artifactId"], source["type"]),
                             ("workspace", "model", "semantic_model"))
            self.assertEqual({element["id"] for element in source["elements"]},
                             {table["lineageTag"] for table in model["tables"]})
            children = [child for table in source["elements"] for child in table["children"]]
            self.assertEqual(sum(child["type"] == "semantic_model.measure" for child in children), 14)
            self.assertTrue(all(child["is_selected"] for child in children))
            self.assertIn("not today's live data", source["dataSourceInstructions"])
            self.assertEqual(len(parts[f"{prefix}/fewshots.json"]["fewShots"]), 3)
            self.assertEqual(set(parts[f"Files/Config/{stage}/stage_config.json"]), {"$schema", "aiInstructions"})
        self.assertIn("publish_info.json", " ".join(parts))

    def test_notebook_compiles_and_executes_all_four_schemas_with_mock_spark(self):
        dataset = support.build_dataset()
        notebook = support.notebook_definition(dataset, "workspace-id", "lakehouse-id")
        code = "".join(notebook["cells"][0]["source"])
        compile(code, "<support-notebook>", "exec")
        self.assertNotIn("${", code)
        self.assertEqual(notebook["metadata"]["kernel_info"]["name"], "synapse_pyspark")
        module = types.ModuleType("pyspark.sql.types")
        module.StructType = lambda fields: fields
        module.StructField = lambda name, kind, nullable: (name, kind, nullable)
        for name in ("StringType", "TimestampType", "BooleanType", "DoubleType", "LongType"):
            setattr(module, name, lambda label=name: label)
        saved = {}
        spark = Mock()
        def create_frame(rows, schema):
            self.assertTrue(all(len(row) == len(schema) for row in rows))
            frame = Mock()
            frame.write.format.return_value.mode.return_value.option.return_value.save.side_effect = (
                lambda path: saved.update({path: len(rows)})
            )
            return frame
        spark.createDataFrame.side_effect = create_frame
        spark.read.format.return_value.load.side_effect = lambda path: Mock(count=lambda: saved[path])
        with patch.dict(sys.modules, {"pyspark": types.ModuleType("pyspark"),
                                     "pyspark.sql": types.ModuleType("pyspark.sql"),
                                     "pyspark.sql.types": module}), patch("sys.stdout", new=io.StringIO()):
            exec(code, {"spark": spark})
        self.assertEqual(spark.createDataFrame.call_count, 4)
        self.assertEqual(saved, {
            f"abfss://workspace-id@onelake.dfs.fabric.microsoft.com/lakehouse-id/Tables/{table}": len(rows)
            for table, rows in dataset.items()
        })


class ApiTests(unittest.TestCase):
    def response(self, value, *, status=200, headers=None, raw=None):
        response = Mock()
        response.status = status
        response.headers = Message()
        for key, content in (headers or {}).items():
            response.headers[key] = content
        response.read.return_value = (raw if raw is not None else json.dumps(value)).encode()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        return response

    def test_http_headers_are_normalized_and_redirects_rejected(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.opener = Mock()
        api.opener.open.return_value = self.response({}, status=202, headers={"LOCATION": "job", "Retry-After": "7"})
        _, headers, _ = api.request("POST", deploy.FABRIC + "/jobs", {})
        self.assertEqual(headers, {"location": "job", "retry-after": "7"})
        self.assertIsNone(deploy.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com"))

    def test_cross_host_and_http_urls_fail_before_authentication(self):
        api = deploy.Api(deploy.FABRIC, "fabric")
        with patch.object(api, "authenticate") as authenticate:
            for url in ("https://example.com/result", "http://api.fabric.microsoft.com/v1/result"):
                with self.assertRaisesRegex(RuntimeError, "unexpected API"):
                    api.get(url)
            authenticate.assert_not_called()

    def test_raw_response_preserves_csv_bytes_without_json_decoding(self):
        api = deploy.Api("https://onelake.dfs.fabric.microsoft.com", None)
        api.opener = Mock()
        api.opener.open.return_value = self.response({}, raw="id,name\r\n1,Demo\r\n")
        self.assertEqual(api.request("GET", api.base + "/file.csv", raw_response=True)[2],
                         b"id,name\r\n1,Demo\r\n")

    def test_whitespace_acknowledgement_is_empty_and_invalid_json_is_actionable(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.opener = Mock()
        api.opener.open.return_value = self.response({}, raw=" \r\n")
        self.assertEqual(api.request("POST", deploy.FABRIC + "/mcp", {})[2], {})
        api.opener.open.return_value = self.response({}, raw="Accepted", status=202,
                                                   headers={"Content-Type": "text/plain"})
        with self.assertRaisesRegex(RuntimeError, "invalid JSON.*RPC='initialize'"):
            api.request("POST", deploy.FABRIC + "/mcp", {"method": "initialize"})

    def test_fabric_long_running_operation_waits_then_fetches_result(self):
        api = deploy.Api(deploy.FABRIC, None)
        poll = deploy.FABRIC + "/operations/op"
        api.request = Mock(side_effect=[
            (202, {"location": poll, "retry-after": "7"}, {}),
            (200, {"retry-after": "3"}, {"status": "Running"}),
            (200, {}, {"status": "Succeeded"}),
            (200, {}, {"id": "created-item"}),
        ])
        with patch.object(api, "pause") as wait:
            result = api.operation("POST", deploy.FABRIC + "/items", {}, result=True)
        self.assertEqual(result["id"], "created-item")
        self.assertEqual([call.args[0] for call in wait.call_args_list], [7, 3])
        self.assertEqual(api.request.call_args.args[:2], ("GET", poll + "/result"))

    def test_arm_async_header_is_used_even_on_201(self):
        api = deploy.Api(deploy.ARM, None)
        api.request = Mock(side_effect=[
            (201, {"azure-asyncoperation": deploy.ARM + "/operation"}, {}),
            (200, {}, {"status": "Succeeded"}),
        ])
        with patch.object(api, "pause"):
            api.operation("PUT", deploy.CAPACITY_URL, {})
        self.assertEqual(api.request.call_args.args[1], deploy.ARM + "/operation")

    def test_fabric_operation_id_uses_canonical_host_instead_of_redirect_location(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.request = Mock(side_effect=[
            (202, {"location": "https://unexpected.example/operation",
                   "x-ms-operation-id": "operation-id", "retry-after": "1"}, {}),
            (200, {}, {"status": "Succeeded"}),
            (200, {}, {"id": "notebook"}),
        ])
        with patch.object(api, "pause"):
            self.assertEqual(api.operation("POST", deploy.FABRIC + "/items", {}, result=True),
                             {"id": "notebook"})
        self.assertEqual([call.args[1] for call in api.request.call_args_list[1:]], [
            deploy.FABRIC + "/operations/operation-id",
            deploy.FABRIC + "/operations/operation-id/result",
        ])

    def test_fabric_relative_operation_location_is_resolved_without_allowing_foreign_hosts(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.request = Mock(side_effect=[
            (202, {"location": "/v1/operations/op"}, {}),
            (200, {}, {"status": "Succeeded"}),
        ])
        with patch.object(api, "pause"):
            api.operation("POST", deploy.FABRIC + "/items")
        self.assertEqual(api.request.call_args.args[1], deploy.FABRIC + "/operations/op")

    def test_job_failure_and_missing_polling_location_are_reported(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.request = Mock(return_value=(202, {}, {}))
        with self.assertRaisesRegex(RuntimeError, "missing a polling URL"):
            api.operation("POST", deploy.FABRIC + "/items", {})
        api.request.return_value = (200, {}, {"status": "Failed", "failureReason": {"errorCode": "PolicyBlocked"}})
        with patch.object(api, "pause"), self.assertRaisesRegex(RuntimeError, "PolicyBlocked"):
            api.wait(deploy.FABRIC + "/job", {})

    def test_expired_deadline_prevents_polling(self):
        api = deploy.Api(deploy.FABRIC, None, deadline=time.monotonic() - 1)
        with self.assertRaises(TimeoutError):
            api.pause(1)

    def test_pagination_supports_fabric_and_lakehouse_shapes(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.get = Mock(side_effect=[
            {"data": [{"name": "a"}], "continuationUri": deploy.FABRIC + "/next"},
            {"data": [{"name": "b"}]},
        ])
        self.assertEqual(api.values(deploy.FABRIC + "/tables", field="data"), [{"name": "a"}, {"name": "b"}])

    def test_mcp_sse_matches_request_id(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.opener = Mock()
        raw = 'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/message"}\n\n'
        raw += 'event: message\ndata: {"jsonrpc":"2.0","id":3,"result":{"ok":true}}\n\n'
        api.opener.open.return_value = self.response({}, headers={"Content-Type": "text/event-stream"}, raw=raw)
        self.assertEqual(api.request("POST", deploy.FABRIC + "/mcp", {"id": 3})[2]["result"], {"ok": True})

    def test_throttling_respects_retry_after(self):
        api = deploy.Api(deploy.FABRIC, None)
        api.opener = Mock()
        headers = Message()
        headers["Retry-After"] = "5"
        error = HTTPError(deploy.FABRIC, 429, "throttled", headers, io.BytesIO(b"{}"))
        api.opener.open.side_effect = [error, self.response({"ok": True})]
        with patch.object(api, "pause") as wait:
            self.assertEqual(api.get(deploy.FABRIC)["ok"], True)
        wait.assert_called_once_with(5)


class DeploymentGuardTests(ConfiguredDeploymentCase):
    def test_missing_target_fails_before_cloud_access(self):
        with patch.object(deploy, "SUBSCRIPTION", ""), patch.object(deploy, "az_json") as azure:
            with self.assertRaisesRegex(RuntimeError, "AZURE_SUBSCRIPTION_ID"):
                deploy.preflight(Mock(), Mock(), Mock(), Mock())
        azure.assert_not_called()

    def test_different_environment_state_is_not_overwritten(self):
        deploy.STATE_PATH.write_text(json.dumps({**deploy.deployment_scope(), "tenantId": "another"}))
        with self.assertRaisesRegex(RuntimeError, "another or legacy"):
            deploy.require_matching_state()
        deploy.STATE_PATH.write_text(json.dumps(deploy.deployment_scope()))
        deploy.require_matching_state()

    def test_configured_region_and_subscription_are_not_baseline_specific(self):
        with patch.object(deploy, "FABRIC_LOCATION", "westeurope"):
            deploy.require_configuration(search=True)
            deploy.validate_capacity({
                "location": "West Europe", "sku": {"name": "F2"},
                "id": deploy.CAPACITY_URL.removeprefix(deploy.ARM),
                "tags": {"purpose": "foundry-iq-support-semantic"},
            })

    def test_lakehouse_lookup_ignores_same_named_companion_sql_endpoint(self):
        lakehouse = {"displayName": "HR", "type": "Lakehouse", "id": "lakehouse"}
        endpoint = {"displayName": "HR", "type": "SQLEndpoint", "id": "endpoint"}
        self.assertEqual(deploy.one_named([endpoint, lakehouse], "HR", "Lakehouse"), lakehouse)
        with self.assertRaisesRegex(RuntimeError, "unexpected item type"):
            deploy.one_named([endpoint], "HR", "Lakehouse")
        with self.assertRaisesRegex(RuntimeError, "Ambiguous"):
            deploy.one_named([lakehouse, dict(lakehouse)], "HR", "Lakehouse")

    def test_default_preparation_does_not_use_azure_or_http(self):
        with patch.object(sys, "argv", ["deploy_support_semantic_model.py"]), \
                patch.object(support, "write_artifacts", return_value={}) as builder, \
                patch.object(deploy, "Api") as api, patch.object(deploy, "az_json") as az, \
                patch("sys.stdout", new=io.StringIO()):
            deploy.main()
        builder.assert_called_once()
        api.assert_not_called()
        az.assert_not_called()

    def test_free_or_disabled_license_is_rejected(self):
        for plans in (
            [{"servicePlanName": "BI_AZURE_P0", "provisioningStatus": "Success"}],
            [{"servicePlanName": "BI_AZURE_P2", "provisioningStatus": "Disabled"}],
        ):
            with self.assertRaisesRegex(RuntimeError, "Free is insufficient"):
                deploy.require_publishing_license([{"servicePlans": plans}])
        for plan in ("BI_AZURE_P2", "BI_AZURE_P3"):
            deploy.require_publishing_license([{"servicePlans": [
                {"servicePlanName": plan, "provisioningStatus": "Success"},
            ]}])

    def test_preflight_free_license_never_reaches_paid_actions(self):
        graph = Mock()
        graph.get.return_value = {"userPrincipalName": "demo@example.invalid"}
        graph.values.return_value = [{"servicePlans": [
            {"servicePlanName": "BI_AZURE_P0", "provisioningStatus": "Success"},
        ]}]
        arm, fabric, powerbi = Mock(), Mock(), Mock()
        with patch.object(deploy, "az_json", return_value={"id": deploy.SUBSCRIPTION, "tenantId": deploy.TENANT}), \
                self.assertRaisesRegex(RuntimeError, "publishing entitlement"):
            deploy.preflight(arm, fabric, graph, powerbi)
        arm.request.assert_not_called()
        fabric.values.assert_not_called()
        powerbi.values.assert_not_called()

    def test_lakehouse_preflight_skips_only_powerbi_and_publishing_license(self):
        graph, arm, fabric, powerbi = Mock(), Mock(), Mock(), Mock()
        graph.get.return_value = {"userPrincipalName": "demo@example.invalid"}
        arm.values.return_value = [{"name": {"value": "CapacityQuota"},
                                    "currentValue": 0, "limit": 512}]
        with patch.object(deploy, "az_json", return_value={"id": deploy.SUBSCRIPTION, "tenantId": deploy.TENANT}), \
                patch.object(deploy, "get_capacity", return_value=None), \
                patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(deploy.preflight(arm, fabric, graph, powerbi, publishing=False),
                             "demo@example.invalid")
        graph.values.assert_not_called()
        powerbi.values.assert_not_called()
        arm.request.assert_not_called()
        arm.values.assert_called_once()
        fabric.values.assert_called_once()
        arm.operation.assert_not_called()

    def test_preflight_quota_and_subscription_fail_before_paid_actions(self):
        graph = Mock()
        graph.get.return_value = {"userPrincipalName": "demo@example.invalid"}
        graph.values.return_value = [{"servicePlans": [
            {"servicePlanName": "BI_AZURE_P2", "provisioningStatus": "Success"},
        ]}]
        for mode in ("quota", "account"):
            arm, fabric, powerbi = Mock(), Mock(), Mock()
            arm.values.return_value = [{"name": {"value": "CapacityQuota"},
                                        "currentValue": 0, "limit": 0}]
            account = {"id": "wrong" if mode == "account" else deploy.SUBSCRIPTION, "tenantId": deploy.TENANT}
            with self.subTest(mode=mode), patch.object(deploy, "az_json", return_value=account), \
                    patch.object(deploy, "get_capacity", return_value=None), \
                    patch("sys.stdout", new=io.StringIO()), self.assertRaises(RuntimeError):
                deploy.preflight(arm, fabric, graph, powerbi)
            arm.operation.assert_not_called()
            fabric.request.assert_not_called()

    def test_publishing_preflight_does_not_require_cost_management_access(self):
        graph, arm, fabric, powerbi = Mock(), Mock(), Mock(), Mock()
        graph.get.return_value = {"userPrincipalName": "demo@example.invalid"}
        graph.values.return_value = [{"servicePlans": [
            {"servicePlanName": "BI_AZURE_P2", "provisioningStatus": "Success"},
        ]}]
        arm.values.return_value = [{"name": {"value": "CapacityQuota"},
                                    "currentValue": 0, "limit": 512}]
        arm.request.side_effect = AssertionError("Cost Management must not be queried")
        with patch.object(deploy, "az_json", return_value={"id": deploy.SUBSCRIPTION, "tenantId": deploy.TENANT}), \
                patch.object(deploy, "get_capacity", return_value=None):
            self.assertEqual(deploy.preflight(arm, fabric, graph, powerbi), "demo@example.invalid")
        arm.request.assert_not_called()
        powerbi.values.assert_called_once()

    def test_scope_guard_refuses_wrong_capacity(self):
        capacity = {
            "location": "westus2", "sku": {"name": "F2"},
            "id": deploy.CAPACITY_URL.removeprefix(deploy.ARM),
            "tags": {"purpose": "foundry-iq-support-semantic"},
        }
        deploy.validate_capacity(capacity)
        for key, value in (("location", "centralindia"), ("sku", {"name": "F4"}), ("tags", {})):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                deploy.validate_capacity({**capacity, key: value})

    def test_name_lookup_rejects_ambiguous_or_wrong_type(self):
        self.assertIsNone(deploy.one_named([], "model"))
        with self.assertRaisesRegex(RuntimeError, "Ambiguous"):
            deploy.one_named([{"displayName": "model"}, {"displayName": "model"}], "model")
        with self.assertRaisesRegex(RuntimeError, "item type"):
            deploy.one_named([{"displayName": "model", "type": "Notebook"}], "model", "SemanticModel")

    def test_idempotent_item_updates_definition_without_duplicates(self):
        fabric = Mock()
        fabric.values.return_value = [{
            "displayName": "model", "type": "SemanticModel", "id": "existing", "description": deploy.MARKER,
        }]
        self.assertEqual(deploy.ensure_item(fabric, "workspace", "SemanticModel", "model",
                                            {"definition": {"parts": []}}), "existing")
        self.assertIn("/existing/updateDefinition", fabric.operation.call_args.args[1])
        self.assertEqual(fabric.operation.call_count, 1)
        fabric.values.return_value[0]["description"] = "unrelated model"
        with self.assertRaisesRegex(RuntimeError, "unrecognized"):
            deploy.ensure_item(fabric, "workspace", "SemanticModel", "model", {})

    def test_dax_values_shapes_errors_and_nulls(self):
        expected = support.expected_metrics(support.build_dataset())
        deploy.verify_measures(dax_result(expected), expected)
        for value in (
            dax_result({**expected, "Open": 13}),
            dax_result({**expected, "Open": None}),
            dax_result({**expected, "CSAT": float("nan")}),
            dax_result({"Open": 12}),
            {"results": [{"error": {"code": "QueryFailed"}}]},
            {"error": {"code": "QueryFailed"}},
        ):
            with self.assertRaises(RuntimeError):
                deploy.verify_measures(value, expected)

    def test_search_token_audience_delegation_tenant_and_expiry(self):
        def token(**changes):
            claims = {"aud": "https://search.azure.com", "tid": deploy.TENANT,
                      "scp": "user_impersonation", "exp": time.time() + 3600, **changes}
            return "header." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".signature"
        deploy.require_search_user_token(token())
        for value in (
            token(aud="https://api.fabric.microsoft.com"), token(scp=""), token(tid="wrong"),
            token(exp=time.time()), "malformed",
        ):
            with self.assertRaises(RuntimeError):
                deploy.require_search_user_token(value)

    def test_data_agent_answer_requires_actual_expected_measures(self):
        deploy.require_answer("Open Tickets: 12. Resolved Tickets: 108. CSAT: 4.4.")
        for answer in ("", "Tool available.", "Open Tickets: 13; Resolved Tickets: 108; CSAT: 4.4"):
            with self.assertRaises(RuntimeError):
                deploy.require_answer(answer)

    def test_pause_does_not_require_publishing_license(self):
        capacity = {
            "location": "westus2", "sku": {"name": "F2"},
            "id": deploy.CAPACITY_URL.removeprefix(deploy.ARM),
            "tags": {"purpose": "foundry-iq-support-semantic"}, "properties": {"state": "Active"},
        }
        arm = Mock()
        with patch.object(deploy, "Api", return_value=arm), \
                patch.object(deploy, "get_capacity", return_value=capacity), \
                patch.object(deploy, "capacity_state") as state, \
                patch.object(deploy, "require_publishing_license") as license_check, \
                patch("sys.stdout", new=io.StringIO()):
            deploy.pause_capacity()
        license_check.assert_not_called()
        self.assertIn("/suspend?", arm.operation.call_args.args[1])
        state.assert_called_once_with(arm, {"Paused", "Suspended"})


class ApplyLifecycleTests(ConfiguredDeploymentCase):
    def setUp(self):
        super().setUp()
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.dataset = support.build_dataset()
        self.args = types.SimpleNamespace(connect_iq=False, leave_active=False)
        self.arm, self.fabric, self.graph, self.powerbi = Mock(), Mock(), Mock(), Mock()
        stack.enter_context(patch.object(deploy, "Api", side_effect=[self.arm, self.fabric, self.graph, self.powerbi]))
        stack.enter_context(patch.object(deploy, "preflight", return_value="demo@example.invalid"))
        self.capacity = stack.enter_context(patch.object(deploy, "get_capacity", return_value=None))
        stack.enter_context(patch.object(deploy, "capacity_state"))
        self.save = stack.enter_context(patch.object(deploy, "save_state"))
        self.pause = stack.enter_context(patch.object(deploy, "pause_capacity", return_value=True))
        self.item = stack.enter_context(patch.object(deploy, "ensure_item", side_effect=["lakehouse", "notebook", "model", "agent"]))
        self.mcp = stack.enter_context(patch.object(deploy, "mcp_answer", return_value="Open 12; Resolved 108; CSAT 4.4"))
        self.iq = stack.enter_context(patch.object(deploy, "connect_iq"))
        stack.enter_context(patch("sys.stdout", new=io.StringIO()))
        stack.enter_context(patch("sys.stderr", new=io.StringIO()))
        def values(url, **kwargs):
            if url.endswith("/capacities"):
                return [{"displayName": deploy.CAPACITY_NAME, "id": "capacity", "state": "Active", "region": "West US 2"}]
            if url.endswith("/workspaces") or url.endswith("/items"):
                return []
            if url.endswith("/tables"):
                return [{"name": name, "format": "Delta"} for name in support.TABLES]
            raise AssertionError(url)
        self.fabric.values.side_effect = values
        self.fabric.get.return_value = {"properties": {"sqlEndpointProperties": {
            "provisioningStatus": "Success", "connectionString": "sql-server", "id": "sql-endpoint",
        }}}
        self.fabric.request.side_effect = [
            (201, {}, {"id": "workspace"}),
            (202, {"location": deploy.FABRIC + "/job", "retry-after": "5"}, {}),
        ]
        self.fabric.operation.return_value = {"value": [
            {"tableName": table, "status": "Success"} for table in support.TABLES
        ]}
        services = support.expected_service_metrics(self.dataset)
        service_result = {"results": [{"tables": [{"rows": [
            {"Services[ServiceName]": name, **{f"[{key}]": value for key, value in metrics.items()}}
            for name, metrics in services.items()
        ]}]}]}
        self.powerbi.request.side_effect = [
            (200, {}, dax_result(support.expected_metrics(self.dataset))),
            (200, {}, service_result),
        ]

    def test_success_validates_before_connecting_and_remains_active_by_default(self):
        deploy.apply(self.args, self.dataset)
        self.mcp.assert_called_once_with(self.fabric, "workspace", "agent")
        self.iq.assert_not_called()
        self.pause.assert_not_called()
        self.fabric.wait.assert_called_once_with(
            deploy.FABRIC + "/job", {"location": deploy.FABRIC + "/job", "retry-after": "5"},
            successes=("Completed",),
        )
        self.assertEqual(self.powerbi.request.call_count, 2)
        self.assertEqual(self.item.call_args_list[0].args[4], {})
        self.assertEqual(self.item.call_args_list[1].args[4]["definition"]["format"], "ipynb")

    def test_mcp_failure_does_not_rewire_iq_or_automatically_pause(self):
        self.args.leave_active = True
        self.mcp.side_effect = RuntimeError("DisallowedForCrossGeo")
        with self.assertRaisesRegex(RuntimeError, "DisallowedForCrossGeo"):
            deploy.apply(self.args, self.dataset)
        self.iq.assert_not_called()
        self.pause.assert_not_called()

    def test_dax_mismatch_prevents_agent_creation_without_automatic_pausing(self):
        self.powerbi.request.side_effect = [(200, {}, dax_result({"Open": 99}))]
        with self.assertRaisesRegex(RuntimeError, "unexpected measure columns"):
            deploy.apply(self.args, self.dataset)
        self.assertEqual(self.item.call_count, 3)
        self.mcp.assert_not_called()
        self.pause.assert_not_called()

    def test_legacy_leave_active_flag_is_compatible_with_always_on_default(self):
        self.args.leave_active = True
        with patch("sys.stderr", new=io.StringIO()) as errors:
            deploy.apply(self.args, self.dataset)
        self.pause.assert_not_called()
        self.assertIn("billable", errors.getvalue())

    def test_original_error_is_not_replaced_by_disabled_pause_cleanup(self):
        self.mcp.side_effect = RuntimeError("DisallowedForCrossGeo")
        self.pause.side_effect = RuntimeError("SuspendDenied")
        with self.assertRaisesRegex(RuntimeError, "^DisallowedForCrossGeo$"):
            deploy.apply(self.args, self.dataset)
        self.pause.assert_not_called()

    def test_successful_iq_option_is_called_only_after_mcp_success(self):
        self.args.connect_iq = True
        def iq(*args, **kwargs):
            self.mcp.assert_called_once()
        self.iq.side_effect = iq
        with patch.dict(os.environ, {"SEARCH_API_KEY": "placeholder", "SEARCH_QUERY_SOURCE_TOKEN": "placeholder"}), \
                patch.object(deploy, "require_search_user_token"):
            deploy.apply(self.args, self.dataset)
        self.iq.assert_called_once()
        self.pause.assert_not_called()

    def test_existing_active_capacity_is_not_modified(self):
        self.capacity.return_value = {
            "location": "westus2", "sku": {"name": "F2"}, "properties": {"state": "Active"},
            "id": deploy.CAPACITY_URL.removeprefix(deploy.ARM),
            "tags": {"purpose": "foundry-iq-support-semantic"},
        }
        deploy.apply(self.args, self.dataset)
        self.arm.operation.assert_not_called()
        self.pause.assert_not_called()
        self.mcp.assert_called_once()

    def test_transitioning_capacity_still_fails_without_conflicting_operations(self):
        self.capacity.return_value = {
            "location": "westus2", "sku": {"name": "F2"}, "properties": {"state": "Resuming"},
            "id": deploy.CAPACITY_URL.removeprefix(deploy.ARM),
            "tags": {"purpose": "foundry-iq-support-semantic"},
        }
        with self.assertRaisesRegex(RuntimeError, "transitioning"):
            deploy.apply(self.args, self.dataset)
        self.arm.operation.assert_not_called()
        self.pause.assert_not_called()


class McpAndIqTests(ConfiguredDeploymentCase):
    def test_first_connection_creates_source_and_preserves_existing_references(self):
        search, _, kb, result = self.iq_fixture()
        kb["knowledgeSources"] = kb["knowledgeSources"][:-1]
        kb["@odata.etag"] = "kb-original"
        expected = [*kb["knowledgeSources"], {"name": "fabric-support-analytics"}]
        search.get.side_effect = [deploy.ServiceError(404, "NotFound", "test-fabric.search.windows.net"),
                                  kb, {"knowledgeSources": expected}]
        search.request.side_effect = [(201, {}, {}), (200, {}, {}), (200, {}, result)]
        with patch.object(deploy, "Api", return_value=search), patch.dict(os.environ, {
            "SEARCH_API_KEY": "placeholder", "SEARCH_QUERY_SOURCE_TOKEN": "placeholder",
        }), patch("sys.stdout", new=io.StringIO()):
            deploy.connect_iq("new-workspace", "new-agent", deadline=time.monotonic() + 100)
        calls = search.request.call_args_list
        self.assertEqual([call.args[0] for call in calls], ["PUT", "PUT", "POST"])
        self.assertEqual(calls[0].kwargs["headers"], {"If-None-Match": "*"})
        self.assertEqual(calls[1].kwargs["headers"], {"If-Match": "kb-original"})
        self.assertEqual(calls[1].args[2]["knowledgeSources"], expected)
        self.assertEqual(len(kb["knowledgeSources"]), 3)

    def test_failed_first_connection_restores_references_and_removes_only_new_source(self):
        search, _, kb, result = self.iq_fixture()
        kb["knowledgeSources"] = kb["knowledgeSources"][:-1]
        kb["@odata.etag"] = "kb-original"
        expected = [*kb["knowledgeSources"], {"name": "fabric-support-analytics"}]
        source = {"@odata.etag": "source-created", "description": deploy.MARKER,
                  "fabricDataAgentParameters": {"workspaceId": "new-workspace", "dataAgentId": "new-agent"}}
        search.get.side_effect = [deploy.ServiceError(404, "NotFound", "test-fabric.search.windows.net"), kb,
                                  {"knowledgeSources": expected, "@odata.etag": "kb-updated"}, kb, source]
        result["references"] = []
        search.request.side_effect = [(201, {}, {}), (200, {}, {}), (200, {}, result),
                                      (200, {}, {}), (204, {}, {})]
        with patch.object(deploy, "Api", return_value=search), patch.dict(os.environ, {
            "SEARCH_API_KEY": "placeholder", "SEARCH_QUERY_SOURCE_TOKEN": "placeholder",
        }), patch("sys.stderr", new=io.StringIO()), self.assertRaisesRegex(RuntimeError, "no answer"):
            deploy.connect_iq("new-workspace", "new-agent", deadline=time.monotonic() + 100)
        calls = search.request.call_args_list
        self.assertEqual([call.args[0] for call in calls], ["PUT", "PUT", "POST", "PUT", "DELETE"])
        self.assertEqual(calls[-2].args[2]["knowledgeSources"], kb["knowledgeSources"])
        self.assertEqual(calls[-1].kwargs["headers"], {"If-Match": "source-created"})

    def test_mcp_handshake_discovers_question_argument_and_preserves_session(self):
        fabric = Mock()
        fabric.request.side_effect = [
            (200, {"mcp-session-id": "session"}, {"result": {"protocolVersion": "2025-03-26"}}),
            (202, {}, b"Accepted"),
            (200, {}, {"result": {"tools": [{"name": "SupportAgent", "inputSchema": {
                "properties": {"userQuestion": {"type": "string"}},
            }}]}}),
            (200, {}, {"result": {"content": [
                {"type": "text", "text": "Open Tickets 12. Resolved Tickets 108. CSAT 4.4."},
            ]}}),
        ]
        answer = deploy.mcp_answer(fabric, "workspace", "agent")
        self.assertIn("4.4", answer)
        calls = fabric.request.call_args_list
        self.assertEqual([call.args[2]["method"] for call in calls],
                         ["initialize", "notifications/initialized", "tools/list", "tools/call"])
        self.assertEqual(calls[-1].args[2]["params"]["arguments"], {"userQuestion": deploy.QUESTION})
        self.assertEqual(calls[-1].kwargs["headers"]["Mcp-Session-Id"], "session")
        self.assertTrue(calls[1].kwargs["raw_response"])

    def iq_fixture(self):
        search = Mock()
        original = {
            "name": "fabric-support-analytics", "kind": "fabricDataAgent", "@odata.etag": "old-etag",
            "fabricDataAgentParameters": {"workspaceId": "old-workspace", "dataAgentId": "old-agent"},
        }
        kb = {"knowledgeSources": [{"name": name} for name in (
            "enterprise-documents", "microsoft-learn", "live-web", "fabric-support-analytics",
        )]}
        result = {
            "activity": [{"type": "fabricDataAgent", "knowledgeSourceName": "fabric-support-analytics"}],
            "references": [{"type": "fabricDataAgent", "workspaceId": "new-workspace", "dataAgentId": "new-agent",
                            "sourceData": {"fabricAnswer": "Open Tickets 12; Resolved Tickets 108; CSAT 4.4"}}],
        }
        updated = {**original, "description": deploy.MARKER, "@odata.etag": "new-etag",
                   "fabricDataAgentParameters": {"workspaceId": "new-workspace", "dataAgentId": "new-agent"}}
        search.get.side_effect = [copy.deepcopy(original), copy.deepcopy(kb), updated, copy.deepcopy(original)]
        search.request.side_effect = [(200, {}, {}), (200, {}, result), (200, {}, {})]
        return search, original, kb, result

    def test_iq_failure_rolls_back_source_without_rewriting_kb(self):
        search, original, _, result = self.iq_fixture()
        result["references"] = []
        with patch.object(deploy, "Api", return_value=search), \
                patch.dict(os.environ, {"SEARCH_API_KEY": "placeholder", "SEARCH_QUERY_SOURCE_TOKEN": "placeholder"}), \
                patch("sys.stderr", new=io.StringIO()), self.assertRaisesRegex(RuntimeError, "no answer"):
            deploy.connect_iq("new-workspace", "new-agent", deadline=time.monotonic() + 100)
        calls = search.request.call_args_list
        self.assertEqual([call.args[0] for call in calls], ["PUT", "POST", "PUT"])
        self.assertEqual(calls[0].kwargs["headers"], {"If-Match": "old-etag"})
        self.assertEqual(calls[2].args[2]["fabricDataAgentParameters"], original["fabricDataAgentParameters"])
        self.assertEqual(calls[2].kwargs["headers"], {"If-Match": "new-etag"})
        self.assertEqual(calls[1].kwargs["headers"]["x-ms-query-source-authorization"], "placeholder")

    def test_iq_success_requires_matching_fabric_reference_and_preserves_four_sources(self):
        search, original, kb, _ = self.iq_fixture()
        search.get.side_effect = [copy.deepcopy(original), kb, copy.deepcopy(kb)]
        with patch.object(deploy, "Api", return_value=search), \
                patch.dict(os.environ, {"SEARCH_API_KEY": "placeholder", "SEARCH_QUERY_SOURCE_TOKEN": "placeholder"}), \
                patch("sys.stdout", new=io.StringIO()):
            deploy.connect_iq("new-workspace", "new-agent", deadline=time.monotonic() + 100)
        self.assertEqual(search.request.call_count, 2)
        self.assertFalse(any(call.args[0] == "PUT" and "/knowledgebases/" in call.args[1]
                             for call in search.request.call_args_list))


class FabricSetupTests(ConfiguredDeploymentCase):
    def test_configure_only_skips_retrieval_and_preserves_existing_sources(self):
        client = Mock()
        kb = types.SimpleNamespace(knowledge_sources=[types.SimpleNamespace(name=name) for name in (
            "enterprise-documents", "microsoft-learn", "live-web", "fabric-support-analytics",
        )])
        client.get_knowledge_base.return_value = kb
        with patch.object(sys, "argv", ["setup_fabric_knowledge.py", "--configure-only"]), \
                patch.dict(os.environ, {
                    "SEARCH_ENDPOINT": deploy.SEARCH, "SEARCH_API_KEY": "placeholder",
                    "FABRIC_WORKSPACE_ID": "workspace", "FABRIC_DATA_AGENT_ID": "agent",
                }, clear=True), patch.object(setup_fabric, "SearchIndexClient", return_value=client), \
                patch.object(setup_fabric, "KnowledgeBaseRetrievalClient") as retrieval, \
                patch("sys.stdout", new=io.StringIO()):
            setup_fabric.main()
        client.create_or_update_knowledge_source.assert_called_once()
        client.create_or_update_knowledge_base.assert_not_called()
        retrieval.assert_not_called()

    def test_custom_question_and_original_default_are_preserved(self):
        for question in (None, "Show Open Tickets and CSAT"):
            client = Mock()
            client.get_knowledge_base.return_value = types.SimpleNamespace(
                knowledge_sources=[types.SimpleNamespace(name="fabric-support-analytics")],
            )
            retrieval = Mock()
            retrieval.retrieve.return_value = types.SimpleNamespace(response=[], activity=[], references=[])
            argv = ["setup_fabric_knowledge.py"]
            if question:
                argv.extend(["--question", question])
            with self.subTest(question=question), patch.object(sys, "argv", argv), \
                    patch.dict(os.environ, {
                        "SEARCH_ENDPOINT": deploy.SEARCH, "SEARCH_API_KEY": "placeholder",
                        "FABRIC_WORKSPACE_ID": "workspace", "FABRIC_DATA_AGENT_ID": "agent",
                        "SEARCH_QUERY_SOURCE_TOKEN": "placeholder",
                    }, clear=True), patch.object(setup_fabric, "SearchIndexClient", return_value=client), \
                    patch.object(setup_fabric, "KnowledgeBaseRetrievalClient", return_value=retrieval), \
                    patch("sys.stdout", new=io.StringIO()):
                setup_fabric.main()
            text = retrieval.retrieve.call_args.args[0].messages[0].content[0].text
            if question:
                self.assertEqual(text, question)
            else:
                self.assertIn("September 2026", text)
            self.assertEqual(retrieval.retrieve.call_args.kwargs["query_source_authorization"], "placeholder")


if __name__ == "__main__":
    unittest.main()
