"""Try moving a piece into residual space on Test 11, starting from corrected teacher coordinates."""

import copy
import json
import sys
import time
from pathlib import Path

import numpy as np
import shapely as sh
from prepare import lt
from shapely.affinity import translate


def verify(d, ls):
    return lt.replay(
        d, ls, allowed_angles={p["angle"] for h in ls for p in h["placements"]}
    )


def refine(root, budget=60):
    start = time.perf_counter()
    rng = np.random.default_rng(3407)
    d = lt.load_input(test=11)
    ls = json.loads((root / "repaired11.json").read_bytes())["layouts"]
    m, g = verify(d, ls)
    moved = []
    n = 0
    while time.perf_counter() - start < budget:
        _, hide, zones, parts = g[0]
        vacant = hide.difference(sh.union_all(parts))
        found = False
        for i in (1, 2):
            if not any(p["item"] == i for p in ls[1]["placements"]):
                continue
            it = d["items"][i]
            free = vacant.difference(
                sh.union_all([zone for q, zone in zones if q < it["min_quality"]])
            )
            sh.prepare(free)
            part = lt.polygon(it["shape"])
            mic = sh.maximum_inscribed_circle(part, tolerance=0.25)
            cx, cy = mic.coords[0]
            islands = sh.get_parts(free.buffer(-mic.length + 0.1, quad_segs=6))
            if not len(islands):
                continue
            bounds = sh.bounds(islands)
            weights = sh.area(islands)
            v = sh.get_coordinates(part) - [cx, cy]
            v = v[np.argsort(-(v**2).sum(1))]
            for _ in range(30):
                if time.perf_counter() - start >= budget:
                    break
                k = 20000
                boxes = bounds[
                    rng.choice(len(bounds), size=k, p=weights / weights.sum())
                ]
                x, y = rng.uniform(boxes[:, :2], boxes[:, 2:]).T
                a = rng.uniform(0, 2 * np.pi, size=k)
                s, c = np.sin(a), np.cos(a)
                n += k
                ids = np.arange(k)
                for u, w in v[:: max(1, len(v) // 14)]:
                    ids = ids[
                        sh.contains_xy(
                            free,
                            x[ids] + c[ids] * u - s[ids] * w,
                            y[ids] + s[ids] * u + c[ids] * w,
                        )
                    ]
                    if not len(ids):
                        break
                for j in ids:
                    if time.perf_counter() - start >= budget:
                        break
                    xx = x[j] + min(c[j] * v[:, 0] - s[j] * v[:, 1])
                    yy = y[j] + min(s[j] * v[:, 0] + c[j] * v[:, 1])
                    angle = np.rad2deg(a[j])
                    if not free.covers(translate(lt.oriented(it, angle), xx, yy)):
                        continue
                    candidate = copy.deepcopy(ls)
                    candidate[1]["placements"].remove(
                        next(p for p in candidate[1]["placements"] if p["item"] == i)
                    )
                    candidate[0]["placements"].append(
                        {"item": i, "angle": angle, "x": xx, "y": yy}
                    )
                    m, g = verify(d, candidate)
                    ls = candidate
                    moved.append(i)
                    found = True
                    print(m, moved, flush=True)
                    break
                if found:
                    break
            if found:
                break
        if not found:
            break
    out = {
        "test": 11,
        "layouts": ls,
        "metrics": m,
        "moved": moved,
        "attempted": n,
        "wall": time.perf_counter() - start,
    }
    (root / "refined11.json").write_text(json.dumps(out, indent=1), encoding="utf8")
    lt.draw(root / "refined11.png", g, m, 11)
    print(m, n, out["wall"])


if __name__ == "__main__":
    refine(Path(sys.argv[1]))
