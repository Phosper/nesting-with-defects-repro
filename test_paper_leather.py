import itertools
import unittest
from fractions import Fraction

try:
    import numpy as np
    import shapely

    import leather_test1 as lt
    import paper_native as pn
    from paper_leather import Config, Solver
except ModuleNotFoundError as e:
    if e.name not in {"cv2", "numpy", "shapely"}:
        raise
    pn = None


def example():
    def shape(points):
        return {"type": "simple_polygon", "data": points}

    return {
        "items": [
            {
                "id": 6,
                "shape": shape([(0, 0), (4, 0), (4, 3), (2, 3), (2, 1), (0, 1)]),
                "zones": [],
                "demand": 12,
                "min_quality": 2,
            }
        ],
        "bins": [
            {
                "id": 9,
                "shape": shape([(0, 0), (20, 0), (20, 16), (0, 16)]),
                "zones": [
                    {"quality": 1, "shape": shape([(0, 0), (4, 0), (4, 4), (0, 4)])}
                ],
            }
        ],
    }


def inspect(c, grid, weights, t, x, y, op=0, down=False):
    pose = np.array([t, x, y], dtype=np.int32)
    demand = np.ones(len(c.ids), dtype=np.int32)
    result = c.lib.inspect_pose(
        c.ptr,
        grid.shape[1],
        grid.shape[0],
        c.pristine,
        len(c.angles),
        grid.ctypes.data,
        weights.ctypes.data,
        demand.ctypes.data,
        pose.ctypes.data,
        op,
        down,
    )
    return result, pose.tolist()


def scalar(grid, mask, weights, x, y, down, grade=None, right=0):
    h, w = mask.shape
    free = grid > 0
    rays = set()
    for j, i in zip(*np.nonzero(mask)):
        if i == np.flatnonzero(mask[j])[0]:
            for u in range(x + i - 1, -1, -1):
                if not free[y + j, u]:
                    break
                rays.add((u, y + j))
        if j == np.flatnonzero(mask[:, i])[0 if down else -1]:
            dy = -1 if down else 1
            for v in range(y + j + dy, -1 if down else len(grid), dy):
                if not free[v, x + i]:
                    break
                rays.add((x + i, v))
    if grade is None:
        grade = grid
    used = np.count_nonzero(grade) - np.count_nonzero(free)
    alpha = Fraction(
        used + np.count_nonzero(mask), np.count_nonzero(grade[:, : max(right, x + w)])
    )
    beta = h * w - np.count_nonzero(free[y : y + h, x : x + w])
    delta = weights[y : y + h, x : x + w][mask > 0].sum()
    return alpha + int(beta - len(rays) + delta)


@unittest.skipIf(pn is None, "requires leather benchmark dependencies")
class PaperTests(unittest.TestCase):
    def test_raster_matches_polygon_predicates(self):
        hole = shapely.Polygon(
            [(0, 0), (10, 0), (10, 8), (0, 8)], [[(2, 1), (7, 2), (5, 6)]]
        )
        diagonal = shapely.Polygon([(0, 0), (8, 8), (1, 7), (0, 5.5)])
        rng = np.random.default_rng(7)
        polygons = [hole, diagonal] + [
            shapely.MultiPoint(rng.random((10, 2)) * 9).convex_hull for _ in range(10)
        ]
        for g in polygons:
            for step in (1, 0.5, 0.875):
                cells = lt.cell_grid(g, step)
                for inner in (True, False):
                    expected = (
                        shapely.covers(g, cells)
                        if inner
                        else lt.interiors_intersect(cells, g)
                    )
                    actual = pn.raster(g, g.bounds[:2], step, cells.shape, inner)
                    np.testing.assert_array_equal(actual, expected)

    def test_first_feasible_and_scores(self):
        rng = np.random.default_rng(19)
        c = pn.Catalog(example(), 1, (0, 90, 180, 270))
        for _ in range(10):
            grid = rng.choice([0, 1, 2], size=(13, 12), p=[0.09, 0.08, 0.83]).astype(
                np.uint8
            )
            weights = rng.integers(-3, 5, grid.shape, dtype=np.int32)
            for t, part in enumerate(c.masks):
                h, w = part.shape
                for x in range(grid.shape[1] - w + 1):
                    expected = -1
                    for y in range(len(grid) - h, -1, -1):
                        if np.all(grid[y : y + h, x : x + w] >= part):
                            expected = y
                            for down in (True, False):
                                self.assertAlmostEqual(
                                    inspect(c, grid, weights, t, x, y, 0, down)[0],
                                    scalar(grid, part, weights, x, y, down),
                                )
                            break
                    self.assertEqual(
                        inspect(c, grid, weights, t, x, len(grid) - h, 1)[0], expected
                    )

    def test_infeasible_climb(self):
        c = pn.Catalog(example(), 1, (0, 90, 180, 270))
        grid = np.full((6, 7), 2, dtype=np.uint8)
        grid[:, 0] = 0
        weights = np.ones(grid.shape, dtype=np.int32)
        score, (t, x, y) = inspect(c, grid, weights, 0, 0, 1, 2)
        self.assertGreater(score, -1e10)
        h, w = c.masks[t].shape
        self.assertTrue(np.all(grid[y : y + h, x : x + w] >= c.masks[t]))

    def test_snh2_and_refinement(self):
        data = example()
        cfg = Config(
            levels=(20, 40, 80), initial=2, heuristics=(1, 2, 3), iterations=1, k=3
        )
        layouts, _, trials = Solver(data, cfg).solve()
        metrics, _ = lt.replay(data, layouts)
        self.assertGreater(metrics["placed"], 0)
        for record in trials[0]["history"][0]["patterns"]:
            stages = record["stages"]
            self.assertGreater(stages[0]["shortlist_inserted"], 0)
            for a, b in itertools.pairwise(stages):
                self.assertEqual(a["placed"], b["inherited"])
                self.assertEqual(b["shortlist_inserted"], 0)
                self.assertGreater(b["top_passes"], 0)
                self.assertGreater(b["bottom_passes"], 0)
                self.assertGreaterEqual(b["placed"], a["placed"])

    def test_real_quality_masks(self):
        for n in (8, 10, 11):
            data = lt.load_input(test=n)
            grade = lt.pristine_grade(data)
            for item in data["items"]:
                if item["zones"]:
                    mask = pn.requirement(item, 90, 32, grade)
                    cells = lt.cell_grid(lt.oriented(item, 90), 32)
                    ref = lt.interiors_intersect(cells, lt.oriented(item, 90)).astype(
                        "uint8"
                    )
                    for q, area in lt.required_regions(item, 90, grade):
                        np.maximum(
                            ref,
                            q * lt.interiors_intersect(cells, area),
                            out=ref,
                            casting="unsafe",
                        )
                    np.testing.assert_array_equal(mask, ref)

    def test_full_greedy_pattern_against_reference(self):
        data = example()
        c = pn.Catalog(data, 1, (0, 90, 180, 270))
        demand = {6: 12}
        rng = np.random.default_rng(31)
        for ph in (1, 2):
            for _ in range(6):
                grade = rng.choice(
                    [0, 1, 2], size=(17, 19), p=[0.05, 0.05, 0.9]
                ).astype("uint8")
                weights = rng.integers(-3, 4, grade.shape, dtype=np.int32)
                poses, mask, _ = c.run(grade, weights, demand, [], 1, ph, 8, 2)
                # Reconstruct each decision directly on cells. Distinct poses
                # can tie exactly even if double arithmetic orders them differently.
                remaining = grade.copy()
                right = 0
                for n in range(demand[6]):
                    choices = {}
                    for t, part in enumerate(c.masks):
                        h, w = part.shape
                        for x in range(grade.shape[1] - w + 1):
                            for y in range(len(grade) - h, -1, -1):
                                if np.all(remaining[y : y + h, x : x + w] >= part):
                                    choices[t, x, y] = scalar(
                                        remaining,
                                        part,
                                        weights,
                                        x,
                                        y,
                                        False,
                                        grade,
                                        right,
                                    )
                                    break
                            else:
                                continue
                            if ph == 1:
                                break
                    if not choices:
                        self.assertEqual(n, len(poses))
                        break
                    t, x, y = poses[n].tolist()
                    self.assertEqual(choices[t, x, y], max(choices.values()))
                    part = c.masks[t]
                    h, w = part.shape
                    remaining[y : y + h, x : x + w][part > 0] = 0
                    right = max(right, x + w)
                np.testing.assert_array_equal(mask, remaining != grade)

    def test_angle_and_weight_reset(self):
        cfg = Config(
            levels=(40, 80),
            angles=tuple(range(0, 360, 45)),
            heuristics=(2, 2),
            repeats=2,
            iterations=1,
        )
        data = example()
        solver = Solver(data, cfg)
        layout, _, trials = solver.solve()
        records = trials[0]["history"][0]["patterns"]
        self.assertEqual(records[:2], records[2:])
        lt.replay(data, layout, allowed_angles=cfg.angles)
        self.assertEqual(solver.solve()[0], layout)

    def test_invalid_initial_pose_fails(self):
        c = pn.Catalog(example(), 1, (0, 90, 180, 270))
        grade = np.zeros((8, 8), dtype=np.uint8)
        with self.assertRaisesRegex(ValueError, "survive refinement"):
            c.run(grade, None, {6: 1}, [[0, 0, 0]], 3, 2, 8, 1)
