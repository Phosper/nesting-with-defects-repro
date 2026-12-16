import copy
import json
import tempfile
import unittest
from pathlib import Path

from audit import replay
from prepare import ROOT, lt, prepare
from warm import warm


class PilotTest(unittest.TestCase):
    def test_grade_and_padding(self):
        with tempfile.TemporaryDirectory() as d:
            for t in [7, 11]:
                dst = Path(d) / "input.json"
                prepare(t, dst)
                obj = json.loads(dst.read_bytes())
                self.assertNotIn("angles", obj)
                self.assertEqual(
                    [i["min_quality"] for i in obj["items"]],
                    [4, 4, 2, 1] if t == 7 else [4, 3, 2, 2],
                )
                original = lt.load_input(test=t)
                self.assertEqual(obj["bins"], original["bins"])
                for a, b in zip(obj["items"], original["items"]):
                    self.assertTrue(
                        lt.polygon(a["shape"]).covers(lt.polygon(b["shape"]))
                    )

    def test_angle_prior_only(self):
        src = ROOT / ".cache/teacher_dxf_review/test7_teacher.json"
        if not src.is_file():
            self.skipTest("local teacher file absent")
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d) / "input.json"
            prepare(7, dst, True)
            guided = json.loads(dst.read_bytes())
            prepare(7, dst)
            self.assertEqual([len(a) for a in guided.pop("angles")], [20, 20, 40, 200])
            self.assertEqual(guided, json.loads(dst.read_bytes()))

    def test_roundtrip_and_reject_collisions(self):
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d) / "warm.json"
            warm(ROOT / "results/paper/separate_ph/test7.json", dst)
            bins = [{"container_id": i, "placed_items": []} for i in range(2)]
            for b, i, a, x, y in json.loads(dst.read_bytes())["warm"]:
                bins[b]["placed_items"].append(
                    {
                        "item_id": i,
                        "transformation": {"rotation": a, "translation": [x, y]},
                    }
                )
            data = lt.load_input(test=7)
            m, _, _ = replay(data, {"layouts": bins})
            self.assertEqual(m["placed"], 276)
            self.assertAlmostEqual(m["util1_pct"], 77.10571033, places=6)
            bins[0]["placed_items"].append(copy.deepcopy(bins[0]["placed_items"][0]))
            with self.assertRaisesRegex(ValueError, "boundary, hole, or another piece"):
                replay(data, {"layouts": bins})


if __name__ == "__main__":
    unittest.main()
