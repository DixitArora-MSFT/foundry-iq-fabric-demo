import copy
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch

import setup_router_agent as router


class RouterConfigurationTests(unittest.TestCase):
    def test_missing_target_configuration_fails_before_azure_access(self):
        with patch.object(router, "ACCOUNT", ""), patch.object(sys, "argv", ["setup_router_agent.py", "--apply"]), \
                patch.object(router.deployment, "az_json") as azure:
            with self.assertRaisesRegex(RuntimeError, "Load the target environment"):
                router.main()
        azure.assert_not_called()

    def test_router_is_balanced_and_only_approved_openai_models_are_eligible(self):
        config = router.MODEL_BODY["properties"]
        self.assertEqual(config["routing"]["mode"], "balanced")
        self.assertEqual(
            {model["format"] for model in config["routing"]["models"]}, {"OpenAI"},
        )
        self.assertEqual(
            {model["name"] for model in config["routing"]["models"]},
            {"gpt-5.4-nano", "gpt-5.4-mini", "gpt-5.4", "gpt-5.5"},
        )

    def test_signature_ignores_server_metadata_and_model_order_but_not_configuration(self):
        config = copy.deepcopy(router.MODEL_BODY)
        config["id"] = "/server-generated-id"
        config["properties"]["routing"]["models"].reverse()
        self.assertEqual(router.deployment_signature(config), router.deployment_signature(router.MODEL_BODY))
        config["properties"]["routing"]["models"].pop()
        self.assertNotEqual(router.deployment_signature(config), router.deployment_signature(router.MODEL_BODY))

    def test_agent_must_be_prompt_kind_and_have_no_tools(self):
        definition = {
            "kind": "prompt", "model": router.DEPLOYMENT,
            "tools": [], "instructions": router.INSTRUCTIONS,
        }
        router.verify_agent(definition)
        for changes in ({"kind": "hosted"}, {"model": "other"}, {"tools": [{"type": "web_search"}]}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                router.verify_agent({**definition, **changes})

    def test_async_creation_verifies_the_completed_configuration(self):
        ready = copy.deepcopy(router.MODEL_BODY)
        ready["properties"]["provisioningState"] = "Succeeded"
        api = Mock()
        api.get.side_effect = [
            router.deployment.ServiceError(404, "NotFound", "management.azure.com"), ready,
        ]
        api.request.return_value = (202, {}, {"properties": {"provisioningState": "Creating"}})
        router.ensure_model(api)
        api.pause.assert_called_once_with(5)
        api.request.assert_called_once()

    def test_rejects_unapproved_configuration_after_provisioning(self):
        pending = copy.deepcopy(router.MODEL_BODY)
        pending["properties"]["provisioningState"] = "Updating"
        ready = copy.deepcopy(pending)
        ready["properties"]["provisioningState"] = "Succeeded"
        ready["properties"]["routing"]["models"].pop()
        api = Mock()
        api.get.side_effect = [pending, ready]
        with self.assertRaisesRegex(RuntimeError, "Provisioned router differs"):
            router.ensure_model(api)
        api.request.assert_not_called()

    def test_expanding_the_original_pool_requires_explicit_permission(self):
        previous = copy.deepcopy(router.MODEL_BODY)
        previous["properties"]["routing"]["models"] = router.INITIAL_ROUTING_MODELS
        previous["properties"]["provisioningState"] = "Succeeded"
        ready = copy.deepcopy(router.MODEL_BODY)
        ready["properties"]["provisioningState"] = "Succeeded"
        api = Mock()
        api.get.return_value = previous
        with self.assertRaisesRegex(RuntimeError, "--expand-subset"):
            router.ensure_model(api)
        api.request.assert_not_called()
        api.request.return_value = (200, {}, ready)
        router.ensure_model(api, expand_subset=True)
        self.assertEqual(api.request.call_args.args[2], router.MODEL_BODY)

    def test_expanding_does_not_overwrite_other_configuration_changes(self):
        previous = copy.deepcopy(router.MODEL_BODY)
        previous["properties"]["routing"]["models"] = router.INITIAL_ROUTING_MODELS
        for changes in (
            {"raiPolicyName": "different"},
            {"versionUpgradeOption": "NoAutoUpgrade"},
            {"routing": {"mode": "cost", "models": router.INITIAL_ROUTING_MODELS}},
        ):
            with self.subTest(changes=changes):
                api = Mock()
                api.get.return_value = {
                    **previous, "properties": {**previous["properties"], **changes},
                }
                with self.assertRaisesRegex(RuntimeError, "will not be overwritten"):
                    router.ensure_model(api, expand_subset=True)
                api.request.assert_not_called()

    def test_matching_expanded_pool_is_reused_without_writes(self):
        ready = copy.deepcopy(router.MODEL_BODY)
        ready["properties"]["provisioningState"] = "Succeeded"
        api = Mock()
        api.get.return_value = ready
        router.ensure_model(api, expand_subset=True)
        api.request.assert_not_called()

    def test_smoke_request_uses_the_current_agent_reference_contract(self):
        project = MagicMock()
        response_client = project.get_openai_client.return_value.__enter__.return_value
        response_client.responses.create.return_value = Mock(
            status="completed", output_text="300", model="gpt-5.4-mini",
        )
        router.smoke_test(project, Mock(version="1"))
        request = response_client.responses.create.call_args.kwargs
        self.assertEqual(request["extra_body"], {"agent_reference": {
            "type": "agent_reference", "name": router.AGENT, "version": "1",
        }})
        self.assertNotIn("model", request)


if __name__ == "__main__":
    unittest.main()
