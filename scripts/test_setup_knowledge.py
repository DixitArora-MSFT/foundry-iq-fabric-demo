import io
import os
import sys
import unittest
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import setup_knowledge
from azure.search.documents.indexes.models import KnowledgeSourceFile


DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "knowledge"


class FileRefreshTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ, {
            "SEARCH_ENDPOINT": "https://demo.search.windows.net",
            "SEARCH_API_KEY": "test-placeholder",
        }, clear=True))
        stack.enter_context(patch.object(sys, "argv", [
            "setup_knowledge.py", "--upload-files-only", "--data-dir", str(DATA_DIR),
        ]))
        stack.enter_context(patch("sys.stdout", new=io.StringIO()))
        stack.enter_context(patch("sys.stderr", new=io.StringIO()))
        self.client = stack.enter_context(
            patch.object(setup_knowledge, "SearchIndexClient")
        ).return_value
        self.wait = stack.enter_context(patch.object(setup_knowledge, "wait_for_source"))
        self.retrieval = stack.enter_context(
            patch.object(setup_knowledge, "KnowledgeBaseRetrievalClient")
        )
        self.client.get_knowledge_source.return_value = Mock(
            spec=setup_knowledge.FileKnowledgeSource
        )
        self.client.list_knowledge_source_files.return_value = [
            KnowledgeSourceFile(file_name="architecture.md", file_id="old-architecture"),
            KnowledgeSourceFile(file_name="unrelated.md", file_id="keep-unrelated"),
        ]
        self.client.upload_knowledge_source_file.side_effect = (
            lambda *args, filename, **kwargs: KnowledgeSourceFile(
                file_name=filename, file_id=f"new-{filename}"
            )
        )

    def test_refresh_preserves_connections_and_other_files(self):
        setup_knowledge.main()
        self.client.get_knowledge_source.assert_called_once_with("enterprise-documents")
        self.assertEqual(self.client.upload_knowledge_source_file.call_count, 3)
        self.client.delete_knowledge_source_file.assert_called_once_with(
            "enterprise-documents", "old-architecture"
        )
        self.client.create_or_update_knowledge_source.assert_not_called()
        self.client.create_or_update_knowledge_base.assert_not_called()
        self.retrieval.assert_not_called()
        self.wait.assert_called_once_with(self.client, "enterprise-documents")
        operations = [call[0] for call in self.client.mock_calls]
        self.assertLess(
            operations.index("upload_knowledge_source_file"),
            operations.index("delete_knowledge_source_file"),
        )

    def test_failed_upload_preserves_existing_files(self):
        self.client.upload_knowledge_source_file.side_effect = RuntimeError("upload failed")
        with self.assertRaisesRegex(RuntimeError, "upload failed"):
            setup_knowledge.main()
        self.client.delete_knowledge_source_file.assert_not_called()
        self.wait.assert_not_called()

    def test_upload_error_metadata_preserves_existing_files(self):
        self.client.upload_knowledge_source_file.side_effect = None
        self.client.upload_knowledge_source_file.return_value = KnowledgeSourceFile(
            file_id="failed-file", error_message="indexing failed"
        )
        with self.assertRaisesRegex(RuntimeError, "indexing failed"):
            setup_knowledge.main()
        self.client.delete_knowledge_source_file.assert_not_called()

    def test_deletion_failure_is_reported(self):
        self.client.delete_knowledge_source_file.side_effect = RuntimeError("delete failed")
        with self.assertRaisesRegex(RuntimeError, "delete failed"):
            setup_knowledge.main()
        self.wait.assert_not_called()

    def test_duplicate_old_versions_are_removed(self):
        self.client.list_knowledge_source_files.return_value.append(
            KnowledgeSourceFile(file_name="architecture.md", file_id="older-architecture")
        )
        setup_knowledge.main()
        self.assertEqual(self.client.delete_knowledge_source_file.call_count, 2)
        self.client.delete_knowledge_source_file.assert_any_call(
            "enterprise-documents", "older-architecture"
        )

    def test_wrong_source_type_is_rejected(self):
        self.client.get_knowledge_source.return_value = object()
        with self.assertRaisesRegex(ValueError, "not an uploaded-file source"):
            setup_knowledge.main()
        self.client.upload_knowledge_source_file.assert_not_called()

    def test_missing_source_is_not_recreated(self):
        self.client.get_knowledge_source.side_effect = RuntimeError("source missing")
        with self.assertRaisesRegex(RuntimeError, "source missing"):
            setup_knowledge.main()
        self.client.create_or_update_knowledge_source.assert_not_called()

    def test_conflicting_flags_are_rejected(self):
        with patch.object(sys, "argv", [
            "setup_knowledge.py", "--upload-files-only", "--skip-file-sync",
        ]):
            with self.assertRaises(SystemExit) as error:
                setup_knowledge.main()
        self.assertEqual(error.exception.code, 2)
        self.client.upload_knowledge_source_file.assert_not_called()

    def test_configure_only_builds_sources_without_a_smoke_model_request(self):
        with patch.object(sys, "argv", ["setup_knowledge.py", "--skip-file-sync", "--configure-only"]), \
                patch.dict(os.environ, {"FOUNDRY_OPENAI_ENDPOINT": "https://test.openai.azure.com"}):
            setup_knowledge.main()
        self.client.create_or_update_knowledge_base.assert_called_once()
        self.assertEqual(self.client.create_or_update_knowledge_source.call_count, 2)
        self.retrieval.assert_not_called()


class SupportDatasetTests(unittest.TestCase):
    @staticmethod
    def rows(text, first_column):
        return [
            [cell.strip() for cell in line.strip("|").split("|")]
            for line in text.splitlines()
            if line.startswith(f"| {first_column}")
        ]

    @staticmethod
    def business_hours(start, finish):
        current = start
        elapsed = timedelta()
        while current < finish:
            if current.weekday() < 5 and 9 <= current.hour < 18:
                elapsed += min(timedelta(minutes=1), finish - current)
            current += timedelta(minutes=1)
        return elapsed.total_seconds() / 3600

    def setUp(self):
        self.archive = DATA_DIR.parent / "support-archive"
        self.text = (self.archive / "use-cases.md").read_text(encoding="utf-8")
        self.tickets = self.rows(self.text, "DEMO-SUP-")
        self.snapshot = datetime(2026, 10, 14, 17)

    def test_demo_label_and_version_in_all_three_files(self):
        for path in self.archive.glob("*.md"):
            text = path.read_text(encoding="utf-8")
            self.assertIn("SUPPORT-DEMO-2026-10-14-v1", text)
            self.assertIn("fictional", text.lower())

    def test_priority_metrics_and_backlog_reconcile(self):
        rows = [row for row in self.rows(self.text, "P") if row[0] in {"P1", "P2", "P3", "P4"}]
        self.assertEqual(
            [sum(int(row[column]) for row in rows) for column in range(1, 6)],
            [120, 108, 12, 115, 102],
        )
        counts = Counter(ticket[2] for ticket in self.tickets)
        for row in rows:
            self.assertEqual(int(row[1]) - int(row[2]), int(row[3]))
            self.assertEqual(counts[row[0]], int(row[3]))
        self.assertAlmostEqual(115 / 120 * 100, 95.83, places=2)
        self.assertAlmostEqual(102 / 108 * 100, 94.44, places=2)
        self.assertEqual((58 * 5 + 28 * 4 + 10 * 3 + 4 * 2) / 100, 4.4)

    def test_service_metrics_match_active_tickets(self):
        section = self.text.split("## Service performance")[1].split("## Active-ticket ledger")[0]
        services = [
            row for row in self.rows(section, "")
            if row[0] in {"Payments API", "Identity and SSO", "Order Management", "Notifications"}
        ]
        self.assertEqual(
            [sum(int(row[column]) for row in services) for column in range(1, 4)],
            [120, 108, 12],
        )
        counts = Counter(ticket[1] for ticket in self.tickets)
        for row in services:
            self.assertEqual(int(row[1]) - int(row[2]), int(row[3]))
            self.assertEqual(counts[row[0]], int(row[3]))

    def test_ticket_deadlines_and_snapshot_risk(self):
        self.assertEqual(len(self.tickets), 12)
        self.assertEqual(len({ticket[0] for ticket in self.tickets}), 12)
        overdue, at_risk = [], []
        for ticket in self.tickets:
            priority = ticket[2]
            created = datetime.strptime(ticket[3], "%Y-%m-%d %H:%M")
            deadline = datetime.strptime(ticket[4], "%Y-%m-%d %H:%M")
            if priority == "P1":
                self.assertEqual(deadline - created, timedelta(hours=24))
                self.assertEqual(created + timedelta(hours=4) - self.snapshot, timedelta(hours=1))
                expected = "Within SLA"
            else:
                self.assertEqual(
                    self.business_hours(created, deadline),
                    {"P2": 8, "P3": 27, "P4": 45}[priority],
                )
                if deadline < self.snapshot:
                    expected = "Overdue"
                    overdue.append(ticket[0])
                elif self.business_hours(self.snapshot, deadline) <= (2 if priority == "P2" else 9):
                    expected = "At risk"
                    at_risk.append(ticket[0])
                else:
                    expected = "Within SLA"
            self.assertEqual(ticket[5], expected, ticket[0])
        self.assertEqual(overdue, [
            "DEMO-SUP-102", "DEMO-SUP-105", "DEMO-SUP-106", "DEMO-SUP-111",
        ])
        self.assertEqual(at_risk, ["DEMO-SUP-103", "DEMO-SUP-107"])


if __name__ == "__main__":
    unittest.main()
