import json
import unittest
from pathlib import Path

from nesting import Surface, ph3, score, solve, verify


def problem(hides, rows, count=1, rotations=(0,)):
    return {"hides": [{"id": str(i), "rows": raster} for i, raster in enumerate(hides)],
            "pieces": [{"id": "p", "rows": rows, "demand": count, "rotations": rotations}]}


class NestingTests(unittest.TestCase):
    def test_quality_rotates_with_asymmetric_piece(self):
        # CCW rotated shape is [1., 32].
        data = problem([["1.", "32"]], ["31", "2."], rotations=[90])
        for ph in ("ph1", "ph2"):
            layouts = solve(data, heuristic=ph)
            self.assertEqual(verify(data, layouts)["util1_pct"], 100)
            self.assertEqual(layouts[0]["placements"][0]["angle"], 90)
        data["hides"][0]["rows"] = ["1.", "23"]
        self.assertEqual(solve(data), [])

    def test_hole_overlap_boundary_and_excess_demand(self):
        data = problem([["1.11"]], ["11"])
        spot = {"x": 2, "y": 0, "angle": 0, "piece": "p"}
        for placements in ([dict(spot, x=0)], [dict(spot, x=3)], [spot, spot]):
            with self.assertRaises(ValueError):
                verify(data, [{"hide": "0", "placements": placements}])
        data["hides"][0]["rows"] = ["1111"]
        with self.assertRaisesRegex(ValueError, "demand"):
            verify(data, [{"hide": "0", "placements": [spot, dict(spot, x=0)]}])

    def test_partial_and_empty_solution(self):
        data = problem([["21.2"]], ["2"], count=3)
        metrics = verify(data, solve(data))
        self.assertEqual((metrics["placed"], metrics["unplaced"]), (2, 1))
        self.assertIsNone(metrics["util0_pct"])
        self.assertAlmostEqual(metrics["util1_pct"], 200/3)
        data["pieces"][0]["rows"] = ["3"]
        self.assertIsNone(verify(data, solve(data))["util1_pct"])

    def test_exclude_lowest_fill_even_when_it_is_first(self):
        data = problem([["1111"], ["11"], ["1"]], ["1"], count=4)
        spot = {"piece": "p", "x": 0, "y": 0, "angle": 0}
        layouts = [{"hide": "0", "placements": [spot]},
                   {"hide": "1", "placements": [spot, dict(spot, x=1)]},
                   {"hide": "2", "placements": [spot]}]
        metrics = verify(data, layouts)
        self.assertAlmostEqual(metrics["util1_pct"], 400/7)
        self.assertEqual(metrics["util0_pct"], 100)

    def test_pixel_price_and_penalty(self):
        surface = Surface(["11"])
        spot = surface.spots({"rows": ["1"], "rotations": [0]})[0][0]
        initial = score(surface, 0, -1, spot, [])
        self.assertEqual(score(surface, 0, -1, spot, [1]), initial - 1)
        self.assertEqual(score(surface, 0, -1, spot, [2]), initial + 1)

    def test_example_replays_deterministically(self):
        data = json.loads((Path(__file__).parent / "examples/graded-leather.json").read_text())
        for constructor in ("snh1", "snh2"):
            layouts = solve(data, constructor=constructor)
            self.assertEqual(layouts, solve(data, constructor=constructor))
            self.assertEqual(verify(data, layouts)["placed"], 17)

    def test_compression_alternates_vertical_direction(self):
        surface = Surface(["1", "1", "1"])
        spots, = surface.spots({"rows": ["1"], "rotations": [0]})
        index = {(s.x, s.y, s.angle): s for s in spots}
        self.assertEqual(ph3(surface, 0, -1, spots[1], index, [0], [], False).y, 0)
        self.assertEqual(ph3(surface, 0, -1, spots[1], index, [0], [], True).y, 2)


if __name__ == "__main__":
    unittest.main()
