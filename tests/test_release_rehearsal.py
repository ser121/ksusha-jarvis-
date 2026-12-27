import unittest
from scripts.rehearse_release import rehearse


class RehearsalTests(unittest.TestCase):
    def assert_safe(self, report):
        self.assertTrue(report["synthetic_only"])
        self.assertFalse(report["deployment_authorized"])
        self.assertTrue(report["source_preserved"])

    def test_success_real_backup_restore_then_modeled_switch(self):
        r = rehearse()
        self.assert_safe(r)
        self.assertEqual(r["status"],"passed")
        self.assertEqual(r["active_release"],"candidate")
        self.assertTrue(r["backup_verified"] and r["restore_verified"] and r["backup_preserved"])
        self.assertTrue(r["traffic_open"] and r["new_session_required"])
        self.assertLess(r["events"].index("writers_and_runner_quiesced"),r["events"].index("backup_verified"))
        self.assertLess(r["events"].index("restore_verified"),r["events"].index("simulated_switch"))

    def test_preflight_stops_before_touching_backup_or_switch(self):
        for scenario, reason in [("candidate_corrupt","candidate_rejected"),
                                 ("insufficient_disk","insufficient_disk"),
                                 ("writers_active","writers_not_quiesced")]:
            with self.subTest(scenario=scenario):
                r = rehearse(scenario)
                self.assert_safe(r)
                self.assertEqual((r["status"],r["reason"],r["active_release"]),("blocked",reason,"previous"))
                self.assertFalse(r["backup_verified"])
                self.assertNotIn("simulated_switch",r["events"])

    def test_bad_schema_corrupt_backup_and_staging_health_prevent_switch(self):
        for scenario, reason in [("schema_mismatch","backup_rejected"),
                                 ("backup_corrupt","backup_rejected"),
                                 ("preflight_unhealthy","staging_health_failed")]:
            with self.subTest(scenario=scenario):
                r = rehearse(scenario)
                self.assert_safe(r)
                self.assertEqual((r["status"],r["reason"],r["active_release"]),("blocked",reason,"previous"))
                self.assertFalse(r["traffic_open"])
                self.assertNotIn("simulated_switch",r["events"])

    def test_post_switch_failure_rolls_back_without_overwriting_source_or_backup(self):
        r = rehearse("post_switch_unhealthy")
        self.assert_safe(r)
        self.assertEqual((r["status"],r["active_release"]),("rolled_back","previous"))
        self.assertTrue(r["backup_preserved"] and r["traffic_open"] and r["new_session_required"])
        self.assertIn("rollback_health_ok",r["events"])

    def test_failed_rollback_health_keeps_traffic_closed(self):
        r = rehearse("rollback_unhealthy")
        self.assert_safe(r)
        self.assertEqual((r["status"],r["reason"],r["active_release"]),("blocked","rollback_health_failed","previous"))
        self.assertTrue(r["backup_preserved"])
        self.assertFalse(r["traffic_open"])
        self.assertNotIn("rollback_health_ok",r["events"])
