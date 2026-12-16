"""Search over whole-hide production patterns. No teacher coordinates or demand split."""

import csv
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
from prepare import lt

from paper_native import Catalog, material


def restore(grid, rot, poses, cat, step, b):
    # np.rot90 rotates raster indices, in the positive-y grid this is clockwise.
    x0, y0 = lt.polygon(b["shape"]).bounds[:2]
    H, W = grid.shape
    rec = []
    for t, x, y in poses.tolist():
        i, a = divmod(t, 4)
        # Transform the true part bbox, not its outward-rounded pixel extent.
        w, h = cat.sizes[t]
        x = x * step
        y = y * step
        x, y = [
            (x, y),
            (W * step - y - h, x),
            (W * step - x - w, H * step - y - h),
            (y, H * step - x - w),
        ][rot]
        rec.append({"item": i, "x": x0 + x, "y": y0 + y, "angle": (a + rot) % 4 * 90})
    return {"bin": b["id"], "placements": rec}


def run(path, budget, seed=3407):
    path.mkdir(exist_ok=False, parents=True)
    start = time.perf_counter()
    elapsed = lambda: time.perf_counter() - start
    d = lt.load_input(test=7)
    target = np.array([i["demand"] for i in d["items"]])
    areas = np.array([lt.polygon(i["shape"]).area for i in d["items"]])
    rng = random.Random(seed)
    pitches = [6.25, 8.35, 5.025, 4.54, 7.34]
    grids = {}
    pats = [[], []]
    counts = [[], []]
    sets = [set(), set()]
    history = []
    best = None
    elite = []
    ranked = set()
    with (path / "trials.csv").open("x", encoding="utf8", newline="") as log:
        writer = csv.writer(log)
        writer.writerow(
            [
                "trial",
                "time",
                "bin",
                "pitch",
                "direction",
                "ph",
                "stage",
                "n0",
                "n1",
                "n2",
                "n3",
                "capacity_pct",
                "best_pieces",
            ]
        )
        turn = 0
        while elapsed() < budget:
            side = turn % 2
            other = 1 - side
            turn += 1
            step = rng.choice(pitches)
            rot = rng.randrange(4)
            ph = rng.choice([1, 1, 3])
            stage = rng.choice([0, 0, 0, 1, 2, 3])
            if step not in grids:
                cat = Catalog(d, step, (0, 90, 180, 270))
                cat.sizes = [
                    lt.oriented(i, a).bounds[2:] for i in d["items"] for a in cat.angles
                ]
                gs = [material(b, step, lt.pristine_grade(d)) for b in d["bins"]]
                grids[step] = cat, gs
            cat, gs = grids[step]
            grid = gs[side]
            g = np.ascontiguousarray(np.rot90(grid, rot))
            if len(pats[other]) > 4 and rng.random() < 0.73:
                if elite and rng.random() < 0.72:
                    opp = rng.choice(elite[:25])[2 + other]
                    if rng.random() < 0.55:
                        prev = pats[side][rng.choice(elite[:15])[2 + side]]
                        if prev[1] == step:
                            rot = prev[2]
                            g = np.ascontiguousarray(np.rot90(grid, rot))
                else:
                    opp = rng.randrange(len(pats[other]))
                want = target - np.array(counts[other][opp])
                if rng.random() < 0.34:
                    want[rng.randrange(3)] += rng.choice([-1, 1, 2, 3])
            else:
                want = np.array(
                    [rng.randint(3, 16), rng.randint(4, 15), rng.randint(12, 29), 200]
                )
            want = np.clip(want, 0, target)
            want[3] = 200
            # Reserve room for the high-grade pieces or the curved pieces before filling gaps.
            demand = dict(enumerate(want.tolist()))
            p = []
            if stage:
                ids = {1: (0, 1), 2: (2,), 3: (1,)}[stage]
                part = {i: (demand[i] if i in ids else 0) for i in range(4)}
                p, _, _ = cat.run(g, None, part, p, 1, ph, 8, 0)
            p, _, _ = cat.run(g, None, demand, p, 1, ph, 8, 0)
            nums = tuple(np.bincount(p[:, 0] // 4, minlength=4).tolist())
            if elapsed() > budget:
                break
            util = 100 * np.dot(nums, areas) / lt.polygon(d["bins"][side]["shape"]).area
            if nums not in sets[side]:
                sets[side].add(nums)
                mine = len(pats[side])
                counts[side].append(nums)
                pats[side].append((p, step, rot))
                if counts[other]:
                    total = np.minimum(target, np.array(counts[other]) + nums)
                    score = total.sum(axis=1)
                    mass = total @ areas
                    high = score.max()
                    idx = int(np.argmax(np.where(score == high, mass, -1)))
                    key = (int(high), float(mass[idx]))
                    pair = (mine, idx) if side == 0 else (idx, mine)
                    if key not in ranked:
                        ranked.add(key)
                        elite.append((*key, *pair))
                        elite.sort(reverse=True)
                        elite = elite[:50]
                    if best is None or key > best:
                        remaining = target.copy()
                        layouts = []
                        for b, j in enumerate(pair):
                            poses, s, r = pats[b][j]
                            c, grids_at_s = grids[s]
                            raw = restore(grids_at_s[b], r, poses, c, s, d["bins"][b])
                            keep = []
                            for a in raw["placements"]:
                                if remaining[a["item"]] > 0:
                                    keep.append(a)
                                    remaining[a["item"]] -= 1
                            raw["placements"] = keep
                            layouts.append(raw)
                        found = elapsed()
                        if found > budget:
                            break
                        metrics, _ = lt.replay(d, layouts)
                        assert metrics["placed"] == key[0]
                        best = key
                        record = {
                            "test": 7,
                            "seconds": found,
                            "trial": turn,
                            "metrics": metrics,
                            "layouts": layouts,
                            "missing": remaining.tolist(),
                            "raw_patterns": [counts[b][j] for b, j in enumerate(pair)],
                        }
                        history.append(record)
                        (path / "test7.json").write_text(
                            json.dumps(record, indent=1), encoding="utf8"
                        )
                        print(
                            round(found, 2),
                            key[0],
                            remaining.tolist(),
                            record["raw_patterns"],
                            flush=True,
                        )
            writer.writerow(
                [
                    turn,
                    round(elapsed(), 5),
                    side,
                    step,
                    rot,
                    ph,
                    stage,
                    *nums,
                    round(util, 6),
                    best[0] if best else 0,
                ]
            )
            if turn % 50 == 0:
                log.flush()
            if best and best[0] == target.sum():
                break
    stats = {
        "budget": budget,
        "seed": seed,
        "wall": time.perf_counter() - start,
        "unique": [len(q) for q in pats],
        "trials": turn,
    }
    print(stats, flush=True)
    (path / "stop.json").write_text(json.dumps(stats, indent=1), encoding="utf8")
    (path / "history.json").write_text(json.dumps(history), encoding="utf8")
    metrics, geom = lt.replay(d, history[-1]["layouts"])
    lt.draw(path / "test7.png", geom, metrics, 7)


if __name__ == "__main__":
    run(Path(sys.argv[1]), float(sys.argv[2]))
