"""Test 11: saturate a primary hide and give the remainder to the other hide."""

import csv
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
from prepare import lt

from paper_native import Catalog, material


def decode(poses, cat, g, turn, step, bin):
    x0, y0 = lt.polygon(bin["shape"]).bounds[:2]
    H, W = g.shape
    spots = []
    for k, x, y in poses.tolist():
        i, a = divmod(k, len(cat.angles))
        w, h = cat.sizes[k]
        x *= step
        y *= step
        u, v = [
            (x, y),
            (W * step - y - h, x),
            (W * step - x - w, H * step - y - h),
            (y, H * step - x - w),
        ][turn]
        spots.append(
            {
                "item": i,
                "x": x0 + u,
                "y": y0 + v,
                "angle": (cat.angles[a] + 90 * turn) % 360,
            }
        )
    return {"bin": bin["id"], "placements": spots}


def run(path, limit, seed=3407):
    path.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    elapsed = lambda: time.perf_counter() - start
    data = lt.load_input(test=11)
    target = np.array([i["demand"] for i in data["items"]])
    area = np.array([lt.polygon(i["shape"]).area for i in data["items"]])
    net = [lt.polygon(b["shape"]).area for b in data["bins"]]
    cache = {}
    rng = random.Random(seed)

    def model(pitch, offset):
        if (pitch, offset) not in cache:
            angles = tuple(range(offset, 360, 90))
            cat = Catalog(data, pitch, angles)
            cat.sizes = [
                lt.oriented(i, a).bounds[2:] for i in data["items"] for a in angles
            ]
            cache[pitch, offset] = (
                cat,
                [material(b, pitch, lt.pristine_grade(data)) for b in data["bins"]],
            )
        return cache[pitch, offset]

    history = []
    best = 0.0
    rounds = 0
    bad = 0
    with (path / "trials.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "round",
                "seconds",
                "bin",
                "pitch",
                "turn",
                "angle",
                "ph",
                "stage",
                "focus_pct",
                "n0",
                "n1",
                "n2",
                "n3",
            ]
        )
        while elapsed() < limit:
            rounds += 1
            side = rng.randrange(2)
            turn = rng.randrange(4)
            pitch = rng.choice([1.02, 1.28, 1.52, 1.81, 2.08])
            offset = rng.choice([0, 0, 0, 0, 15, 30, 45, 60, 75])
            ph = rng.choice([1, 1, 3, 1, 3])
            stage = rng.choice(
                [[], [0], [0, 3], [3], [1, 3], [1], [0, 1], [], [3, 2], [2]]
            )
            cat, grids = model(pitch, offset)
            grid = np.ascontiguousarray(np.rot90(grids[side], turn))
            poses = []
            if stage:
                first = {
                    k: (rng.randint(12, 60) if k in stage else 0) for k in range(4)
                }
                poses, _, _ = cat.run(grid, None, first, [], 1, ph, 8, 0)
            poses, _, _ = cat.run(
                grid, None, dict(enumerate(target.tolist())), poses, 1, ph, 8, 0
            )
            count = np.bincount(poses[:, 0] // 4, minlength=4)
            approx = 100 * (area @ count) / net[side]
            if elapsed() > limit:
                break
            writer.writerow(
                [
                    rounds,
                    elapsed(),
                    side,
                    pitch,
                    turn,
                    offset,
                    ph,
                    str(stage),
                    approx,
                    *count,
                ]
            )
            if rounds % 30 == 0:
                f.flush()
            if approx < best - 2:
                continue
            if approx < best and rng.random() < 0.65:
                continue
            poses, _, _ = cat.run(
                grid, None, dict(enumerate(target.tolist())), poses, 3, 1, 8, 1
            )
            count = np.bincount(poses[:, 0] // 4, minlength=4)
            if 100 * (area @ count) / net[side] <= best + 1e-7:
                continue
            other, gs = model(1.28, 0)
            remaining = target - count
            fill, _, _ = other.run(
                gs[1 - side], None, dict(enumerate(remaining.tolist())), [], 1, 1, 8, 0
            )
            if len(fill) != remaining.sum():
                continue
            ls = [
                decode(poses, cat, grids[side], turn, pitch, data["bins"][side]),
                decode(fill, other, gs[1 - side], 0, 1.28, data["bins"][1 - side]),
            ]
            at = elapsed()
            if at > limit:
                break
            try:
                m, _ = lt.replay(data, ls, allowed_angles=range(360))
            except ValueError:
                bad += 1
                continue
            if m["util0_pct"] <= best:
                continue
            best = m["util0_pct"]
            entry = {
                "test": 11,
                "metrics": m,
                "layouts": ls,
                "seconds": at,
                "trial": rounds,
                "focus": side,
                "primary_counts": count.tolist(),
                "angle_offset": offset,
            }
            history.append(entry)
            (path / "test11.json").write_text(json.dumps(entry, indent=1))
            print(round(at, 2), rounds, side, offset, count, best, flush=True)
    stats = {
        "seed": seed,
        "budget": limit,
        "wall": elapsed(),
        "rounds": rounds,
        "invalid_improvements": bad,
    }
    print(stats, flush=True)
    (path / "stop.json").write_text(json.dumps(stats, indent=1))
    (path / "history.json").write_text(json.dumps(history))
    m, g = lt.replay(data, history[-1]["layouts"], allowed_angles=range(360))
    lt.draw(path / "test11.png", g, m, 11)


if __name__ == "__main__":
    run(Path(sys.argv[1]), float(sys.argv[2]))
