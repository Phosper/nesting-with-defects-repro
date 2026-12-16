"""Table 4 reproduction with SNH3, SNCPH and MCH. No benchmark targets in search."""

import argparse
import hashlib
import json
import math
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random

import numpy as np

import leather_test1 as lt
from paper_native import Catalog, material

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "results" / "paper"


@dataclass(frozen=True)
class Config:
    levels: tuple = (512, 1024, 2048)
    heuristics: tuple = (2, 1, 3)
    initial: int = 1
    iterations: int = 6
    maxit: int = 2
    k: int = 8
    seed: int = 0
    angles: tuple = (0, 90, 180, 270)
    repeats: int = 3

    def __post_init__(self):
        if (
            not self.levels
            or self.levels[0] < 1
            or any(b <= a or b % a for a, b in zip(self.levels, self.levels[1:]))
        ):
            raise ValueError("Each finer resolution must be an integer multiple")
        if (
            not self.heuristics
            or set(self.heuristics) - {1, 2, 3}
            or self.initial not in (1, 2)
        ):
            raise ValueError("Invalid heuristic")
        if min(self.iterations, self.k) < 1 or self.maxit < 0 or self.repeats < 0:
            raise ValueError("Invalid iteration or shortlist limit")
        if not self.angles or any(a < 0 or a >= 360 for a in self.angles):
            raise ValueError("Invalid orientation")


class Solver:
    def __init__(self, data, cfg):
        self.cfg = cfg
        self.data = data
        self.bins = data["bins"]
        self.pristine = lt.pristine_grade(data)
        self.origins = []
        extent = 0
        for b in self.bins:
            x, y, u, v = lt.polygon(b["shape"]).bounds
            self.origins.append((x, y))
            extent = max(extent, u - x, v - y)
        # A common pitch makes weighted areas comparable across all hides.
        self.steps = [math.ceil(extent) / level for level in cfg.levels]
        self.catalogs = [Catalog(data, s, cfg.angles) for s in self.steps]
        self.grids = [
            [material(b, s, self.pristine) for s in self.steps] for b in self.bins
        ]
        self.costs = [int(g[-1].sum()) for g in self.grids]
        self.cache = {}

    def single(self, j, demand):
        key = (j, tuple(sorted(demand.items())))
        if key in self.cache:
            return self.cache[key]
        best = None
        records = []
        grids = self.grids[j]
        # With repeats=0 reproduce the exploratory mixed-PH sequence.
        schedule = [
            (ph, r) for ph in self.cfg.heuristics for r in range(self.cfg.repeats)
        ]
        if not schedule:
            schedule = list(zip(self.cfg.heuristics, range(len(self.cfg.heuristics))))
        for index, (ph, r) in enumerate(schedule):
            if r == 0:
                weights = [None] * len(grids)
            poses = []
            stages = []
            for level, (grid, catalog) in enumerate(zip(grids, self.catalogs)):
                if level:
                    poses[:, 1:] *= self.cfg.levels[level] // self.cfg.levels[level - 1]
                count = len(poses)
                poses, mask, stats = catalog.run(
                    grid,
                    weights[level],
                    demand,
                    poses,
                    self.cfg.initial if not level else 3,
                    ph,
                    self.cfg.k,
                    self.cfg.maxit,
                )
                stages.append(
                    dict(
                        level=self.cfg.levels[level],
                        inherited=count,
                        placed=len(poses),
                        **stats,
                    )
                )
                # Each resolution keeps its own history, avoiding resampling
                # of rewards at piece edges when the grid changes.
                if index + 1 < len(schedule) and schedule[index + 1][1] > 0:
                    if weights[level] is None:
                        weights[level] = np.ones(grid.shape, dtype=np.int32)
                    weights[level] += 1
                    weights[level][mask] -= 2
            value = int(grids[-1][mask].sum())
            records.append({"ph": ph, "covered_quality": value, "stages": stages})
            if best is None or (value, len(poses)) > best[:2]:
                best = value, len(poses), index, poses
        value, _n, index, poses = best
        x0, y0 = self.origins[j]
        step = self.steps[-1]
        placements = []
        for t, x, y in poses.tolist():
            item, rotation = divmod(t, len(self.cfg.angles))
            placements.append(
                {
                    "item": self.catalogs[-1].ids[item],
                    "angle": self.cfg.angles[rotation],
                    "x": x0 + step * x,
                    "y": y0 + step * y,
                }
            )
        result = {"bin": self.bins[j]["id"], "placements": placements}
        log = {"bin": self.bins[j]["id"], "winner": index, "patterns": records}
        self.cache[key] = result, value, log
        return self.cache[key]

    def solve(self, verbose=False, on_trial=None):
        priority = self.costs.copy()
        rng = Random(self.cfg.seed)
        seen = set()
        best = None
        trials = []

        def order():
            return tuple(sorted(range(len(priority)), key=lambda j: -priority[j]))

        for i in range(self.cfg.iterations):
            seq = order()
            seen.add(seq)
            demand = Counter({a["id"]: a["demand"] for a in self.data["items"]})
            layouts = []
            logs = []
            waste = self.costs.copy()
            cost = 0
            for j in seq:
                layout, value, trace = self.single(j, demand)
                logs.append(trace)
                if layout["placements"]:
                    layouts.append(layout)
                    demand.subtract(p["item"] for p in layout["placements"])
                    cost += self.costs[j]
                    waste[j] -= value
                if not demand.total():
                    break
            key = (demand.total(), cost, sum(waste))
            if best is None or key < best[0]:
                best = key, i, layouts
            trials.append(
                {
                    "order": [self.bins[j]["id"] for j in seq],
                    "unplaced": key[0],
                    "raster_cost": cost,
                    "unused_quality": key[2],
                    "hides": len(layouts),
                    "history": logs,
                }
            )
            if on_trial is not None:
                on_trial(trials[-1], layouts, best[1])
            if verbose:
                print(
                    self.data["name"],
                    "MCH",
                    i + 1,
                    "hides",
                    len(layouts),
                    "unplaced",
                    key[0],
                    flush=True,
                )
            for _ in range(50):
                for j, v in enumerate(waste):
                    eps = rng.random()
                    priority[j] += eps * v
                    if priority[j] > 2 * max(self.costs):
                        priority[j] *= eps
                if order() not in seen:
                    break
            else:
                break
        return best[2], best[1], trials


def run(test, cfg, directory):
    start = time.perf_counter()
    data = lt.load_input(test=test)
    solver = Solver(data, cfg)
    layouts, winner, trials = solver.solve(verbose=True)
    elapsed = time.perf_counter() - start
    metrics, geoms = lt.replay(data, layouts, allowed_angles=cfg.angles)
    path = directory / f"test{test}.json"
    report = {
        "test": test,
        "source": lt.source_url(test),
        "input_sha256": hashlib.sha256(
            (lt.DATA / f"Test{test}.json").read_bytes()
        ).hexdigest(),
        "config": asdict(cfg),
        "steps": solver.steps,
        "solver_seconds": round(elapsed, 3),
        "winner": winner,
        "metrics": metrics,
        "layouts": layouts,
        "trials": trials,
    }
    directory.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf8")
    print(test, metrics, "seconds", round(elapsed, 2), flush=True)
    if geoms:
        lt.draw(path.with_suffix(".png"), geoms, metrics, test)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tests", type=int, nargs="+", default=list(range(1, 12)), choices=range(1, 12)
    )
    parser.add_argument("--levels", type=int, nargs="+", default=Config.levels)
    parser.add_argument("--ph", type=int, nargs="+", default=Config.heuristics)
    parser.add_argument("--initial", type=int, default=1, choices=[1, 2])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--angle-step", type=int, default=90)
    parser.add_argument("--iterations", type=int, default=6)
    parser.add_argument("--maxit", type=int, default=2)
    parser.add_argument("--k", type=int, default=8)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.angle_step < 1 or 360 % args.angle_step:
        parser.error("angle step must divide 360")
    cfg = Config(
        tuple(args.levels),
        tuple(args.ph),
        args.initial,
        args.iterations,
        args.maxit,
        args.k,
        args.seed,
        tuple(range(0, 360, args.angle_step)),
        args.repeats,
    )
    if args.output is None:
        args.output = OUTPUT / ("separate_ph" if cfg == Config() else "custom")
    for test in args.tests:
        run(test, cfg, args.output)
