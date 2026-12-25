"""Contract checks for the proposed AVATAR profile, not a 3D rendering test."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AvatarProfileTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads((ROOT / "avatar/profile.json").read_text())

    def test_mobile_profiles_are_bounded_and_progressive(self):
        self.assertIs(self.profile["limits_are_targets_not_measured"],True)
        profiles = self.profile["mobile"]
        self.assertEqual(set(profiles),{"economy","balanced","quality"})
        for key in ("max_download_bytes","max_triangles","max_texture_edge","max_draw_calls",
                    "target_fps","max_device_pixel_ratio"):
            values = [profiles[tier][key] for tier in ("economy","balanced","quality")]
            self.assertTrue(all(type(x) in (int,float) and x>0 for x in values))
            self.assertEqual(values,sorted(values))
        self.assertLessEqual(profiles["quality"]["max_download_bytes"],15*1024*1024)
        self.assertLessEqual(profiles["balanced"]["target_fps"],30)

    def test_avatar_shape_is_a_contract_not_an_asset(self):
        for key in ("required_bones","required_expression_channels","required_visemes",
                    "required_clips","optional_clips","states","emotions"):
            entries = self.profile[key]
            self.assertTrue(all(isinstance(x,str) and x for x in entries))
            self.assertEqual(len(entries),len(set(entries)))
        self.assertEqual(self.profile["preferred_delivery"],"GLB")
        self.assertIn("rest",self.profile["required_visemes"])
        self.assertIn("jawOpen",self.profile["required_expression_channels"])
        self.assertIn("speaking",self.profile["states"])
        self.assertIn("paused",self.profile["states"])
        self.assertFalse(any(path.suffix.lower() in {".glb",".gltf",".blend",".png",".jpg"}
                             for path in (ROOT/"avatar").iterdir()))
