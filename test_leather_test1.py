import unittest

try:
    import cv2
    import numpy as np
    import leather_test1 as lt
except ModuleNotFoundError as err:
    if err.name not in {"shapely", "numpy", "cv2"}:
        raise
    lt = None


def score(t, x, y, free, occupied_count, right, prefix, weights):
    h, w = t.mask.shape
    area = int(t.mask.sum())
    density = (occupied_count + area) / int(prefix[max(right, x + w - 1)])
    beta = h * w - np.count_nonzero(free[y : y + h, x : x + w])
    gaps = np.zeros_like(free)
    for r, left in enumerate(t.left):
        edge = x + left
        blocked = np.flatnonzero(~free[y + r, :edge])
        gaps[y + r, blocked[-1] + 1 if blocked.size else 0 : edge] = True
    for c, top in enumerate(t.top):
        edge = y + top + 1
        blocked = np.flatnonzero(~free[edge:, x + c])
        gaps[edge : edge + blocked[0] if blocked.size else len(free), x + c] = True
    delta = np.sum(weights[y : y + h, x : x + w], where=t.mask.astype(bool))
    return density + beta - np.count_nonzero(gaps) + delta


@unittest.skipIf(lt is None, "install the optional leather benchmark dependencies")
class PolygonTests(unittest.TestCase):
    def test_clipped_hole_cannot_add_material(self):
        hide = lt.polygon(
            {
                "type": "polygon",
                "data": {
                    "outer": [(0, 0), (4, 0), (4, 4), (0, 4)],
                    "inner": [[(3, 1), (5, 1), (5, 2), (3, 2)]],
                },
            }
        )
        self.assertEqual(hide.area, 15)
        self.assertEqual(hide.bounds, (0, 0, 4, 4))

    def test_vectorized_column_scores_match_ray_union(self):
        mask = np.array([[1, 1, 0], [0, 1, 1], [0, 0, 1]], dtype="uint8")
        left = mask.argmax(axis=1)
        top = len(mask) - 1 - mask[::-1].argmax(axis=0)
        yy, xx = np.ogrid[:3, :3]
        cy, cx = np.where((xx < left[:, None]) & (yy > top))
        t = lt.Template(0, 0, 1, mask, left, top, cy, cx)
        rng = np.random.default_rng(8)
        free = rng.random((10, 11)) > 0.21
        weights = rng.integers(-3, 6, size=free.shape, dtype=np.int32)
        prefix = np.cumsum(np.full(11, 10))
        xs = np.arange(9)
        ys = np.array([3, 0, 6, 7, 4, 2, 5, 0, 3])
        delta = cv2.matchTemplate(
            weights.astype("float32"), mask.astype("float32"), cv2.TM_CCORR
        ).round()
        values = lt.column_scores(
            t,
            xs,
            ys,
            cv2.integral(free.astype("uint8")),
            lt.gap_lengths(free),
            6,
            4,
            prefix,
            delta,
        )
        expected = [score(t, x, y, free, 6, 4, prefix, weights) for x, y in zip(xs, ys)]
        np.testing.assert_allclose(values, expected)
