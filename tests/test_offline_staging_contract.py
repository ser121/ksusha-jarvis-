"""Contract for the first approved synthetic-only stage, not a deployment."""
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


class OfflineStagingContractTests(unittest.TestCase):
    def test_isolated_preview_cannot_inherit_real_provider_config(self):
        spec = yaml.safe_load((ROOT / "deploy/k01-stage-125.compose.yml").read_text())
        self.assertEqual(set(spec), {"name", "services", "volumes"})
        self.assertTrue(spec["name"].startswith("k01-stage-${K01_STAGE_INSTANCE:?"))
        self.assertEqual(set(spec["services"]), {"preview"})
        service = spec["services"]["preview"]
        self.assertEqual(service["image"], "k01:candidate-0d8fb3ce698ea190768bd3fb29d3a17e10adffe8")
        self.assertEqual(service["pull_policy"], "never")
        self.assertEqual(service["network_mode"], "none")
        self.assertEqual(service["restart"], "no")
        self.assertTrue(service["read_only"])
        self.assertEqual(service["user"], "10001")
        self.assertEqual(service["cap_drop"], ["ALL"])
        self.assertEqual(service["security_opt"], ["no-new-privileges:true"])
        self.assertEqual(service["volumes"], ["stage_data:/data"])
        self.assertEqual(spec["volumes"], {"stage_data": None})
        for forbidden in ("ports", "privileged", "build", "env_file", "command", "entrypoint",
                          "container_name", "devices", "pid", "network", "extends"):
            self.assertNotIn(forbidden, service)
        env = service["environment"]
        self.assertEqual(env["AGENT_PLAN_RUNTIME_MODE"], "disabled")
        self.assertEqual(env["VOICE_PROVIDER"], "disabled")
        for key in ("AI_OPENAI_ALLOW_REMOTE", "AI_OPENAI_ALLOW_PAYG", "AI_OPENAI_FORWARD_MEMORY",
                    "AI_YANDEX_ALLOW_PAYG", "AI_YANDEX_FORWARD_MEMORY",
                    "VOICE_YANDEX_ALLOW_PAYG", "VOICE_YANDEX_ALLOW_STT"):
            self.assertEqual(env[key], "false")
        for key in ("AI_API_KEY", "AI_BASE_URL", "AI_MODEL", "AI_YANDEX_FOLDER_ID",
                    "AI_YANDEX_IAM_TOKEN", "VOICE_YANDEX_API_KEY", "APP_API_TOKEN", "AI_REMOTE_DURABLE_BUDGET_PATH",
                    "AGENT_PLAN_RUNTIME_PATH", "AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH"):
            self.assertEqual(env[key], "")
        for key in ("K01_LOGIN_PASSWORD", "APP_SESSION_SECRET"):
            self.assertTrue(env[key].startswith("${K01_STAGE_"))
            self.assertIn(":?", env[key])
        self.assertIn(":?", service["mem_limit"])
        self.assertIn(":?", service["cpus"])
        self.assertIn("127.0.0.1", service["healthcheck"]["test"][-1])
        self.assertIn("ai_configured", service["healthcheck"]["test"][-1])
