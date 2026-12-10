"""Small-raster reproduction of the SNH1 / SNCPH / MCH path."""
import argparse
import json
import random
import time
from collections import Counter
from dataclasses import dataclass
from functools import cache
from heapq import nlargest
from itertools import accumulate
from pathlib import Path


def grid(rows):
    if not rows or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
        raise ValueError("expected a nonempty rectangular raster")
    if any(c not in ".123456789" for r in rows for c in r):
        raise ValueError("raster cells must be . or a quality grade 1-9")
    if all(c == "." for r in rows for c in r):
        raise ValueError("empty raster footprint")
    return tuple(rows)


def orientations(piece):
    angles = piece["rotations"]
    if not angles or any(a not in (0, 90, 180, 270) for a in angles):
        raise ValueError("rotations must be a nonempty subset of 0,90,180,270")
    rows = grid(piece["rows"])
    if any(not r.strip(".") for r in (rows[0], rows[-1])) or any(
        all(r[x] == "." for r in rows) for x in (0, -1)
    ):
        raise ValueError("piece raster must fit tightly in its bounding box")
    seen = set()
    for angle in range(0, 360, 90):
        if angle in angles and rows not in seen:
            yield angle, rows
            seen.add(rows)
        rows = tuple("".join(col) for col in zip(*rows))[::-1]


@dataclass(frozen=True)
class Spot:
    x: int
    y: int
    angle: int
    mask: int
    box: int
    right: int
    rays: tuple
    bottom_rays: tuple


class Surface:
    def __init__(self, rows):
        self.rows = grid(rows)
        self.width = len(rows[0])
        self.height = len(rows)
        self.material = self.bits((x, y) for y, r in enumerate(rows)
                                  for x, c in enumerate(r) if c != ".")
        self.prefix = list(accumulate(sum(r[x] != "." for r in rows)
                                      for x in range(self.width)))
        self.grades = [self.bits((x, y) for y, r in enumerate(rows)
                                 for x, c in enumerate(r) if c == str(q))
                       for q in range(1, 10)]
        self.cost = self.value(self.material)

    def bits(self, cells):
        return sum(1 << (self.width * y + x) for x, y in cells)

    def value(self, mask):
        return sum(q * (grade & mask).bit_count()
                   for q, grade in enumerate(self.grades, 1))

    def spots(self, piece):
        # Each group is one orientation, scanned column first, then top down.
        groups = []
        for angle, rows in orientations(piece):
            cells = [(x, y, c) for y, row in enumerate(rows)
                     for x, c in enumerate(row) if c != "."]
            h, w = len(rows), len(rows[0])
            left = [(len(row) - len(row.lstrip(".")), y)
                    for y, row in enumerate(rows) if row.strip(".")]
            columns = {dx: [y for xx, y, _ in cells if xx == dx]
                       for dx in sorted({dx for dx, _, _ in cells})}
            group = []
            for x in range(self.width - w + 1):
                for y in range(self.height - h + 1):
                    if any(self.rows[y+dy][x+dx] < c for dx, dy, c in cells):
                        continue
                    mask = self.bits((x+dx, y+dy) for dx, dy, _ in cells)
                    box = self.bits((x+dx, y+dy) for dy in range(h) for dx in range(w))
                    rays = []
                    for dx, dy in left:
                        rays.append(tuple(1 << ((y+dy)*self.width + i)
                                          for i in range(x+dx-1, -1, -1)))
                    above = [tuple(1 << (j*self.width + x+dx)
                                   for j in range(y+min(ys)-1, -1, -1))
                             for dx, ys in columns.items()]
                    below = [tuple(1 << (j*self.width + x+dx)
                                   for j in range(y+max(ys)+1, self.height))
                             for dx, ys in columns.items()]
                    group.append(Spot(x, y, angle, mask, box, x+w-1,
                                      tuple(rays + above), tuple(rays + below)))
            groups.append(group)
        return groups


def score(surface, occupied, right, spot, history, bottom=False):
    free = surface.material & ~occupied
    gaps = 0
    for ray in (spot.bottom_rays if bottom else spot.rays):
        for bit in ray:
            if not free & bit:
                break
            gaps |= bit
    area = spot.mask.bit_count()
    density = (occupied.bit_count() + area) / surface.prefix[max(right, spot.right)]
    blocked_in_box = (spot.box & ~free).bit_count()
    # With price=penalty=1, v = 1 + trials - 2 * times previously covered.
    delta = area * (1 + len(history)) - 2 * sum(
        (spot.mask & previous).bit_count() for previous in history)
    return density + blocked_in_box - gaps.bit_count() + delta


def snh1(surface, catalogs, demand, heuristic, history, initial=()):
    remaining = demand.copy()
    placed = list(initial)
    occupied, right = 0, -1
    for i, spot in placed:
        remaining[i] -= 1
        occupied |= spot.mask
        right = max(right, spot.right)
    while any(remaining):
        best_score = float("-inf")
        best = None
        for i, groups in enumerate(catalogs):
            if not remaining[i]:
                continue
            for group in groups:
                last_column = -1
                for spot in group:
                    if spot.x == last_column or spot.mask & occupied:
                        continue
                    last_column = spot.x
                    value = score(surface, occupied, right, spot, history)
                    if value > best_score:
                        best_score, best = value, (i, spot)
                    if heuristic == "ph1":
                        break
        if best is None:
            break
        i, spot = best
        remaining[i] -= 1
        placed.append(best)
        occupied |= spot.mask
        right = max(right, spot.right)
    return placed, occupied


def ph3(surface, occupied, right, start, by_pose, angles, history, bottom):
    """Strict ascent from an existing feasible placement (SNH2 compression)."""
    current = start
    value = score(surface, occupied, right, current, history, bottom)
    while True:
        x, y, a = current.x, current.y, current.angle
        k = angles.index(a)
        poses = [(x+1, y, a), (x-1, y, a), (x, y+1, a), (x, y-1, a),
                 (x, y, angles[(k+1) % len(angles)]), (x, y, angles[k-1])]
        previous = current
        for pose in poses:
            spot = by_pose.get(pose)
            if spot is None or spot.mask & occupied:
                continue
            candidate = score(surface, occupied, right, spot, history, bottom)
            if candidate > value:
                current, value = spot, candidate
        if current is previous:
            return current


def snh2(surface, catalogs, demand, heuristic, history, lookahead=8, idle_passes=2):
    remaining = demand.copy()
    placed = []
    occupied, right = 0, -1
    shortlists = []
    indices = []
    for groups in catalogs:
        spots = [s for group in groups for s in group]
        shortlists.append(nlargest(lookahead, spots,
                                   key=lambda s: score(surface, 0, -1, s, history)))
        indices.append(({(s.x, s.y, s.angle): s for s in spots},
                        [group[0].angle for group in groups if group]))
    while True:
        candidates = ((i, s) for i, options in enumerate(shortlists) if remaining[i]
                      for s in options if not s.mask & occupied)
        best = max(candidates, default=None,
                   key=lambda pair: score(surface, occupied, right, pair[1], history))
        if best is None:
            break
        i, spot = best
        placed.append(best)
        remaining[i] -= 1
        occupied |= spot.mask
        right = max(right, spot.right)

    idle = 0
    while idle <= idle_passes:
        before = len(placed)
        placed, occupied = snh1(surface, catalogs, demand, heuristic, history, placed)
        if len(placed) == sum(demand):
            break
        if len(placed) > before:
            idle = 0
        seen = set()
        while True:
            state = tuple((i, s.x, s.y, s.angle) for i, s in placed)
            if state in seen:
                break
            seen.add(state)
            changed = False
            for j, (i, old) in enumerate(placed):
                occupied ^= old.mask
                right = max((s.right for k, (_, s) in enumerate(placed) if k != j), default=-1)
                spot = ph3(surface, occupied, right, old, *indices[i], history, bool(idle % 2))
                placed[j] = i, spot
                occupied |= spot.mask
                changed |= spot is not old
            if not changed:
                break
        idle += 1
    return placed, occupied


def sncph(surface, catalogs, demand, patterns, heuristic, constructor):
    history = []
    best, best_mask = [], 0
    for _ in range(patterns):
        placed, mask = constructor(surface, catalogs, demand, heuristic, history)
        if (surface.value(mask), len(placed)) > (surface.value(best_mask), len(best)):
            best, best_mask = placed, mask
        history.append(mask)
        if not mask or mask == surface.material:
            break
    return best, best_mask


def solve(data, patterns=3, iterations=4, seed=0, heuristic="ph2", constructor="snh1"):
    if min(patterns, iterations) < 1 or heuristic not in ("ph1", "ph2"):
        raise ValueError("invalid search settings")
    construct = {"snh1": snh1, "snh2": snh2}[constructor]
    pieces, hides = data["pieces"], data["hides"]
    if not pieces or not hides:
        raise ValueError("supply at least one hide and piece type")
    for entries in (pieces, hides):
        if len({e["id"] for e in entries}) != len(entries):
            raise ValueError("duplicate id")
    demand = [p["demand"] for p in pieces]
    if any(type(d) != int or d < 1 for d in demand):
        raise ValueError("expected positive integer demands")

    @cache
    def prepare(rows):
        surface = Surface(rows)
        return surface, [surface.spots(p) for p in pieces]

    prepared = [prepare(tuple(h["rows"])) for h in hides]
    priority = [s.cost for s, _ in prepared]
    hmax = 2 * max(priority)
    rng = random.Random(seed)
    seen = set()
    best_key = None
    for _ in range(iterations):
        order = tuple(sorted(range(len(hides)), key=lambda j: -priority[j]))
        seen.add(order)
        remaining = demand.copy()
        layouts = []
        unused_cost = [s.cost for s, _ in prepared]
        total_cost = 0
        for j in order:
            surface, catalogs = prepared[j]
            placed, mask = sncph(surface, catalogs, remaining, patterns, heuristic, construct)
            if placed:
                layouts.append({"hide": hides[j]["id"], "placements": [
                    {"piece": pieces[i]["id"], "x": p.x, "y": p.y, "angle": p.angle}
                    for i, p in placed]})
                total_cost += surface.cost
                unused_cost[j] -= surface.value(mask)
                for i, _spot in placed:
                    remaining[i] -= 1
            if not any(remaining):
                break
        key = (sum(remaining), total_cost, sum(unused_cost))
        if best_key is None or key < best_key:
            best_key, best = key, layouts
        if len({tuple(h["rows"]) for h in hides}) == 1:
            break
        # A bounded retry also handles exhausted or unreachable permutations.
        for _attempt in range(50):
            for j, waste in enumerate(unused_cost):
                eps = rng.random()
                priority[j] += eps * waste
                if priority[j] > hmax:
                    priority[j] *= eps
            if tuple(sorted(order, key=lambda j: (-priority[j], j))) not in seen:
                break
        else:
            break
    return best


def verify(data, layouts):
    """Replay placements directly against input rasters and recompute all totals."""
    pieces = {p["id"]: p for p in data["pieces"]}
    hides = {h["id"]: h["rows"] for h in data["hides"]}
    count, used, areas = Counter(), set(), []
    for layout in layouts:
        hid = layout["hide"]
        if hid not in hides or hid in used or not layout["placements"]:
            raise ValueError("unknown, repeated or empty hide")
        used.add(hid)
        rows = hides[hid]
        covered = set()
        for p in layout["placements"]:
            piece = pieces[p["piece"]]
            angle = p["angle"]
            if angle not in piece["rotations"]:
                raise ValueError("rotation not allowed")
            for y, row in enumerate(piece["rows"]):
                for x, c in enumerate(row):
                    if c == ".":
                        continue
                    dx, dy = x, y
                    w, h = len(row), len(piece["rows"])
                    for _ in range(angle // 90):
                        dx, dy, w, h = dy, w-1-dx, h, w
                    col, r = p["x"]+dx, p["y"]+dy
                    if not (0 <= r < len(rows) and 0 <= col < len(rows[r])):
                        raise ValueError("out of bounds")
                    if (col, r) in covered or rows[r][col] < c:
                        raise ValueError("overlap or inadequate quality")
                    covered.add((col, r))
            count[p["piece"]] += 1
            if count[p["piece"]] > piece["demand"]:
                raise ValueError("excess demand")
        areas.append((len(covered), sum(c != "." for row in rows for c in row)))

    def utilization(pairs):
        if pairs:
            return 100 * sum(a for a, _ in pairs) / sum(b for _, b in pairs)
        return None

    areas.sort(key=lambda ab: ab[0] / ab[1])
    requested = sum(p["demand"] for p in pieces.values())
    return dict(requested=requested, placed=count.total(), unplaced=requested-count.total(),
                hides_used=len(areas), util1_pct=utilization(areas),
                util0_pct=utilization(areas[1:]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--patterns", type=int, default=3)
    parser.add_argument("--iterations", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--heuristic", choices=("ph1", "ph2"), default="ph2")
    parser.add_argument("--constructor", choices=("snh1", "snh2"), default="snh1")
    args = parser.parse_args()
    data = json.loads(args.instance.read_text(encoding="utf8"))
    settings = {k: getattr(args, k) for k in ("patterns", "iterations", "seed", "heuristic", "constructor")}
    start = time.perf_counter()
    layouts = solve(data, **settings)
    seconds = time.perf_counter() - start
    result = dict(instance=data["name"], settings=settings, metrics=verify(data, layouts),
                  solve_seconds=seconds, layouts=layouts)
    encoded = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf8")
    else:
        print(encoded)
