"""Diagnose teacher contacts and try to separate round-off contacts by translations.
Use original local quality regions and original outlines, never a relaxed validator.
"""

import copy
import json
import sys
import time
from pathlib import Path

import numpy as np
import shapely as sh
from prepare import ROOT, lt
from shapely.affinity import translate


def build(data, layout):
    b = data["bins"][layout["bin"]]
    hide = lt.polygon(b["shape"])
    zones = {
        k: sh.union_all(
            [lt.polygon(z["shape"]) for z in b["zones"] if z["quality"] < k]
        )
        for k in range(1, 5)
    }
    exterior = sh.box(*hide.buffer(100).bounds).difference(hide)
    parts = []
    subs = []
    for n, spot in enumerate(layout["placements"]):
        it = data["items"][spot["item"]]

        def place(g, spot=spot):
            return translate(g, spot["x"], spot["y"])

        parts.append(place(lt.oriented(it, spot["angle"])))
        for grade, g in lt.required_regions(it, spot["angle"], lt.pristine_grade(data)):
            if not zones[grade].is_empty:
                subs.append((n, place(g), zones[grade]))
    pairs = [
        (int(i), int(j), parts[i], parts[j])
        for i, j in sh.STRtree(parts).query(parts, predicate="dwithin", distance=1.0).T
        if i < j
    ]
    edges = [
        (i, -1, p, exterior) for i, p in enumerate(parts) if p.distance(exterior) < 1.0
    ]
    quality = [(i, -1, p, q) for i, p, q in subs if p.distance(q) < 1.0]
    stats = {}
    for name, group in [("pair", pairs), ("edge", edges), ("grade", quality)]:
        area = [p.intersection(q).area for i, j, p, q in group]
        stats[name] = {
            "positive": sum(a > 0 for a in area),
            "above_1e-6": sum(a > 1e-6 for a in area),
            "max": max(area, default=0),
        }
    stats["grade_conflicts"] = sorted(
        {i for i, j, p, q in quality if p.intersection(q).area > 1e-6}
    )
    return pairs + edges + quality, stats


def repair(layout, contacts):
    shift = np.zeros((len(layout["placements"]) + 1, 2))
    constraints = []
    for i, j, p, q in contacts:
        gap = p.distance(q)
        if gap > 0.04:
            continue
        ca, cb = p.buffer(-0.0001), q.buffer(-0.0001)
        tests = [(ca, cb)]
        if gap < 0.001:
            for corner in sh.get_parts(
                p.buffer(0.00002).intersection(q.buffer(0.00002))
            ):
                if corner.is_empty:
                    continue
                window = corner.buffer(0.02)
                tests.append((ca.intersection(window), cb.intersection(window)))
        for u, v in tests:
            segment = sh.shortest_line(u, v)
            if segment.is_empty:
                continue
            a, b = segment.coords
            diff = np.subtract(b, a)
            if np.linalg.norm(diff) < 1e-12:
                continue
            normal = diff / np.linalg.norm(diff)
            constraints.append((i, j, normal, 0.00005 - gap))
    for step in range(800):
        worst = 0
        for i, j, v, minimum in constraints:
            correction = minimum - np.dot(shift[j] - shift[i], v)
            worst = max(worst, correction)
            if correction <= 0:
                continue
            inc = correction * v / (1 if j == -1 else 2)
            shift[i] -= inc
            if j != -1:
                shift[j] += inc
        if worst < 1e-9:
            break
    movement = float(np.linalg.norm(shift, axis=1).max())
    if movement > 0.01:
        raise ValueError("correction is too large for a precision diagnostic")
    for s, (u, v) in zip(layout["placements"], shift):
        s["x"] += u
        s["y"] += v
    return movement


def run(t, root):
    start = time.perf_counter()
    teacher = json.loads(
        (ROOT / f".cache/teacher_dxf_review/test{t}_teacher.json").read_bytes()
    )
    data = lt.load_input(test=t)
    layouts = copy.deepcopy(teacher["layouts"])
    angles = {p["angle"] for h in layouts for p in h["placements"]}
    checked = [build(data, h) for h in layouts]
    info = {"test": t, "contacts": [s for _, s in checked]}
    if any(s["grade_conflicts"] for _, s in checked):
        info["status"] = "material conflict"
    else:
        move = [repair(h, c) for h, (c, _) in zip(layouts, checked)]
        info["max_displacement"] = max(move)
        try:
            m, g = lt.replay(data, layouts, allowed_angles=angles)
        except ValueError as e:
            info.update(status=str(e), after=[build(data, h)[1] for h in layouts])
        else:
            info.update(status="verified", metrics=m)
            (root / f"repaired{t}.json").write_text(
                json.dumps({"test": t, "layouts": layouts, "metrics": m}, indent=1),
                encoding="utf8",
            )
            lt.draw(root / f"repaired{t}.png", g, m, t)
    info["wall_s"] = time.perf_counter() - start
    (root / f"contacts{t}.json").write_text(json.dumps(info, indent=1), encoding="utf8")
    print(info)


if __name__ == "__main__":
    dst = Path(sys.argv[1])
    dst.mkdir(exist_ok=True, parents=True)
    for t in (7, 11):
        run(t, dst)
