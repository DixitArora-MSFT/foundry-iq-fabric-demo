import base64
import importlib.util
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "chat"))


spec = importlib.util.spec_from_file_location(
    "chat_server", Path(__file__).resolve().parents[1] / "chat" / "server.py",
)
chat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chat)


def token(**changes):
    claims = {
        "aud": "https://search.azure.com", "tid": chat.TENANT,
        "oid": "user-id", "scp": "user_impersonation", "exp": time.time() + 3600,
    }
    claims.update(changes)
    return "header." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".signature"


class HRChatTests(unittest.TestCase):
    def setUp(self):
        scope = patch.multiple(
            chat, TENANT="22222222-2222-4222-8222-222222222222",
            HR_WORKSPACE="33333333-3333-4333-8333-333333333333",
            HR_AGENT="44444444-4444-4444-8444-444444444444",
            SEARCH_ENDPOINT="https://test-fabric.search.windows.net",
        )
        scope.start()
        self.addCleanup(scope.stop)

    def test_missing_deployment_settings_never_use_the_original_environment(self):
        with patch.object(chat, "HR_WORKSPACE", ""), patch.object(chat, "get_resource_token") as token_call:
            with self.assertRaisesRegex(RuntimeError, "FABRIC_WORKSPACE_ID"):
                chat.retrieve_hr("Show counts", "delegated-token")
        token_call.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "FOUNDRY_AGENT_ENDPOINT"):
            chat.configured_endpoint("FOUNDRY_AGENT_ENDPOINT", "")

    def test_only_platform_user_token_with_correct_audience_identity_and_scope_is_used(self):
        headers = {"X-MS-TOKEN-AAD-ACCESS-TOKEN": token(), "X-MS-CLIENT-PRINCIPAL-ID": "user-id"}
        with patch.dict(os.environ, {"WEBSITE_HOSTNAME": "demo.azurewebsites.net"}):
            self.assertEqual(chat.hr_user_token(headers), headers["X-MS-TOKEN-AAD-ACCESS-TOKEN"])
            for changes in ({"aud": "https://graph.microsoft.com"}, {"tid": "other"},
                            {"oid": "another-user"}, {"scp": ""}, {"exp": time.time()}):
                with self.subTest(changes=changes), self.assertRaises(chat.SignInRequired):
                    chat.hr_user_token({**headers, "X-MS-TOKEN-AAD-ACCESS-TOKEN": token(**changes)})

    def test_no_managed_identity_or_browser_authorization_fallback_for_user(self):
        with patch.dict(os.environ, {"WEBSITE_HOSTNAME": "demo.azurewebsites.net"}):
            with self.assertRaises(chat.SignInRequired):
                chat.hr_user_token({"Authorization": "Bearer browser-token"})
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(chat.SignInRequired):
                chat.hr_user_token({
                    "X-MS-TOKEN-AAD-ACCESS-TOKEN": token(), "X-MS-CLIENT-PRINCIPAL-ID": "user-id",
                })

    def result(self):
        return {
            "activity": [{"type": "fabricDataAgent", "knowledgeSourceName": "fabric-support-analytics"}],
            "references": [{
                "type": "fabricDataAgent", "workspaceId": chat.HR_WORKSPACE, "dataAgentId": chat.HR_AGENT,
                "sourceData": {"fabricAnswer": "Employee Count: 5000. Active Employees: 2980."},
            }],
        }

    def retrieve(self, result):
        response = Mock()
        response.read.return_value = json.dumps(result).encode()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.return_value = response
        with patch.object(chat, "build_opener", return_value=opener), \
                patch.object(chat, "get_resource_token", return_value="service-token") as service:
            answer = chat.retrieve_hr("Show live HR counts", "delegated-user-token")
        service.assert_called_once_with("https://search.azure.com")
        return answer, opener.open.call_args.args[0]

    def test_live_hr_requires_actual_matching_fabric_evidence_and_keeps_tokens_separate(self):
        (text, citations), request = self.retrieve(self.result())
        self.assertIn("5000", text)
        self.assertEqual(request.get_header("Authorization"), "Bearer service-token")
        self.assertEqual(request.get_header("X-ms-query-source-authorization"), "delegated-user-token")
        self.assertEqual(len(citations), 1)
        payload = json.loads(request.data)
        self.assertEqual(payload["knowledgeSourceParams"][0]["kind"], "fabricDataAgent")
        self.assertNotIn("delegated-user-token", json.dumps(payload))

    def test_other_workspace_or_agent_and_no_fabric_answer_cannot_look_successful(self):
        for key, value in (("workspaceId", "other"), ("dataAgentId", "other"), ("sourceData", {})):
            result = self.result()
            result["references"][0][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, "no verified Fabric evidence"):
                self.retrieve(result)

    def test_upstream_errors_and_missing_activity_are_explicit(self):
        result = self.result()
        result["activity"][0]["error"] = {"code": "CapacityNotActive"}
        with self.assertRaisesRegex(RuntimeError, "CapacityNotActive"):
            self.retrieve(result)
        result["activity"] = []
        with self.assertRaisesRegex(RuntimeError, "no verified Fabric evidence"):
            self.retrieve(result)


if __name__ == "__main__":
    unittest.main()
