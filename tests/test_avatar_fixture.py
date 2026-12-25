from pathlib import Path
import unittest

from avatar.fixture import build_glb,javascript
from avatar.preflight import inspect_glb


class AvatarFixtureTests(unittest.TestCase):
    def test_reproducible_local_fixture_preflight_and_budget(self):
        raw=build_glb()
        self.assertEqual(raw,build_glb())
        result=inspect_glb(raw,"economy")
        self.assertEqual(result["triangles_instanced"],880)
        self.assertEqual(result["draw_calls_instanced"],1)
        self.assertLess(result["bytes"],64*1024)
        self.assertFalse(result["rig_verified"])
        self.assertFalse(result["renderer_approved"])
        file=Path(__file__).resolve().parents[1]/"app"/"avatar-fixture.js"
        self.assertEqual(file.read_text(),javascript())
