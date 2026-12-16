"""Test 7 diagnostic: freeze large pieces and solve small-rectangle conflict subproblems."""

import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import shapely as sh
from pool import ROOT, Catalog, lt, material, restore

sys.path.insert(0, str(ROOT / ".cache/optimization_deps"))
import highspy as hs


def replay_stage(data, r):
    step = float(r["pitch"])
    turn = int(r["direction"])
    side = int(r["bin"])
    stage = int(r["stage"])
    ph = int(r["ph"])
    c = Catalog(data, step, (0, 90, 180, 270))
    c.sizes = [lt.oriented(i, a).bounds[2:] for i in data["items"] for a in c.angles]
    g = material(data["bins"][side], step, lt.pristine_grade(data))
    rot = np.ascontiguousarray(np.rot90(g, turn))
    quota = {i: int(r[f"n{i}"]) for i in range(4)}
    p = []
    if stage:
        ids = {1: (0, 1), 2: (2,), 3: (1,)}[stage]
        p, _, _ = c.run(
            rot,
            None,
            {i: (quota[i] if i in ids else 0) for i in range(4)},
            [],
            1,
            ph,
            8,
            0,
        )
    p, _, _ = c.run(rot, None, quota, p, 1, ph, 8, 0)
    assert len(p) == sum(quota.values())
    return restore(g, turn, p, c, step, data["bins"][side])


def candidates(free):
    # Scan in each rotated frame, then reject with the true polygon.
    sh.prepare(free)
    coords = sh.get_coordinates(free)
    parts = list(sh.get_parts(free))
    rings = [
        (np.asarray(r.coords), v)
        for p in parts
        for r, v in [(p.exterior, 1)] + [(s, 0) for s in p.interiors]
    ]
    output = []
    for deg in range(0, 180, 3):
        angle = np.deg2rad(deg)
        c = np.cos(angle)
        s = np.sin(angle)
        R = np.array([[c, -s], [s, c]])
        step = 6.0
        xy = coords @ R
        origin = xy.min(0) - step * 3
        W, H = np.ceil((xy.max(0) - origin) / step).astype(int) + 4
        raster = np.zeros((H, W), np.uint8)
        for ring, val in rings:
            cv2.fillPoly(
                raster, [np.rint((ring @ R - origin) / step).astype(np.int32)], val
            )
        x1, y1 = 249.0 / 2, 551.0 / 2
        kernel = np.ones((93, 43), np.uint8)
        valid = cv2.erode(raster, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
        # Corners of feasible regions, plus a sparse sample of their boundaries.
        updown = cv2.erode(valid, np.ones((3, 1), np.uint8))
        sides = cv2.erode(valid, np.ones((1, 3), np.uint8))
        j, i = np.where(valid & (1 - updown * sides))
        use = (updown[j, i] + sides[j, i] == 0) | ((j + i) % 17 == 0)
        centers = (np.column_stack((i[use], j[use])) * step + origin) @ R.T
        xy = (
            centers[:, None, :]
            + np.array([[-x1, -y1], [x1, -y1], [x1, y1], [-x1, y1]]) @ R.T
        )
        polygons = sh.polygons(xy)
        for idx in np.where(sh.covers(free, polygons))[0]:
            x, y = xy[idx].min(0)
            output.append(({"item": 3, "angle": deg, "x": x, "y": y}, polygons[idx]))
    return output


def select(old, extra, seconds):
    rects = np.array([p for a, p in old + extra])
    n = len(rects)
    u, v = sh.STRtree(rects).query(rects, predicate="intersects")
    u, v = u[u < v], v[u < v]
    # Form clique constraints from spatially common points; all remaining edges are explicit.
    adj = [set() for _ in range(n)]
    for i, j in zip(u.tolist(), v.tolist()):
        adj[i].add(j)
        adj[j].add(i)
    rows = []
    for i in sorted(range(n), key=lambda k: len(adj[k])):
        while adj[i]:
            group = [i]
            options = adj[i].copy()
            while options:
                j = min(options)
                group.append(j)
                options.intersection_update(adj[j])
            rows.append(group)
            for j in group:
                adj[j].difference_update(group)
    var = hs.Highs()
    for k, val in [
        ("output_flag", False),
        ("threads", 1),
        ("time_limit", seconds),
        ("mip_rel_gap", 0.0),
    ]:
        var.setOptionValue(k, val)
    var.addCols(n, -np.ones(n), np.zeros(n), np.ones(n), 0, [], [], [])
    var.changeColsIntegrality(
        n, np.arange(n, dtype=np.int32), np.ones(n, dtype=np.uint8)
    )
    index = np.array([k for row in rows for k in row], np.int32)
    starts = np.cumsum([0] + list(map(len, rows)), dtype=np.int32)
    var.addRows(
        len(rows),
        np.zeros(len(rows)),
        np.ones(len(rows)),
        len(index),
        starts,
        index,
        np.ones(len(index)),
    )
    var.setSolution(n, np.arange(n, dtype=np.int32), np.arange(n) < len(old))
    var.run()
    sol = var.getSolution()
    if not sol.value_valid:
        return old
    selected = [a for a, x in zip(old + extra, sol.col_value) if x > 0.5]
    return selected if len(selected) > len(old) else old


def optimize(data, layer, history, start, budget):
    b = layer["bin"]
    fixed = [p for p in layer["placements"] if p["item"] != 3]
    _, gg = lt.replay(data, [layer])
    polygons = gg[0][-1]
    large = [g for a, g in zip(layer["placements"], polygons) if a["item"] != 3]
    small = [(a, g) for a, g in zip(layer["placements"], polygons) if a["item"] == 3]
    free = gg[0][1].difference(sh.union_all(large))
    t = time.perf_counter()
    bank = candidates(free)
    print(
        b,
        "candidates",
        len(bank),
        "time",
        time.perf_counter() - t,
        "start",
        len(small),
        flush=True,
    )
    rng = np.random.default_rng(701 + b)
    all_p = np.array([p for a, p in bank])
    tree = sh.STRtree(all_p)
    count = len(small)
    for r in range(65):
        if time.perf_counter() - start >= budget:
            break
        # Resample a local region of the conflict graph. Lock all unaffected pieces.
        geoms = np.array([p for a, p in small])
        xy = sh.get_coordinates(sh.centroid(geoms))
        origin = xy[rng.integers(len(xy))]
        nearest = np.argsort(((xy - origin) ** 2).sum(axis=1))
        keep = nearest[rng.integers(6, 22) :]
        active = np.ones(len(geoms), bool)
        active[keep] = False
        old = [small[i] for i in np.where(active)[0]]
        conflicts = tree.query(geoms[keep], predicate="intersects")[1]
        allowed = np.ones(len(bank), bool)
        allowed[conflicts] = False
        pool = np.flatnonzero(allowed)
        if len(pool) > 330:
            pool = rng.choice(pool, 330, replace=False)
        best = select(old, [bank[i] for i in pool], 0.65)
        if len(best) > len(old):
            small = [small[i] for i in keep] + best
            print("gain", b, r, len(small), flush=True)
        if r % 5 == 0:
            history.append([b, r, len(small), time.perf_counter() - start])
    print("total gain", b, len(small) - count, flush=True)
    return {"bin": b, "placements": fixed + [a for a, p in small]}


def run(base, output, orders, budget):
    output.mkdir(parents=True, exist_ok=False)
    d = lt.load_input(test=7)
    rr = list(csv.DictReader((base / "trials.csv").open()))
    seed = [replay_stage(d, rr[k - 1]) for k in orders]
    before, _ = lt.replay(d, seed)
    print(before, flush=True)
    history = []
    ls = []
    start = time.perf_counter()
    for idx, h in enumerate(seed):
        ls.append(optimize(d, h, history, start, budget * (idx + 1) / 2))
    left = 200
    for layer in ls:
        selected = []
        for a in layer["placements"]:
            if a["item"] == 3:
                if left == 0:
                    continue
                left -= 1
            selected.append(a)
        layer["placements"] = selected
    metrics, geom = lt.replay(d, ls, allowed_angles=range(360))
    res = {
        "test": 7,
        "metrics": metrics,
        "layouts": ls,
        "history": history,
        "baseline": before,
        "source_trials": orders,
        "seconds": time.perf_counter() - start,
    }
    (output / "test7.json").write_text(json.dumps(res, indent=1))
    lt.draw(output / "test7.png", geom, metrics, 7)
    print(metrics, res["seconds"], flush=True)


if __name__ == "__main__":
    run(
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        list(map(int, sys.argv[3:5])),
        float(sys.argv[5]),
    )
