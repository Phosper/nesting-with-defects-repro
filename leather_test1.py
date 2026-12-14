"""Polygon-verified PH1/PH2, SNH1, SNCPH and MCH on BALDACCI Tests 1-11."""

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from random import Random
from urllib.request import urlopen

import cv2
import numpy as np
import shapely
from shapely import Polygon
from shapely.affinity import rotate, translate

REV = "e2e151cf241ab97d860f657cbfe515232e7096d7"
DATA = Path(__file__).resolve().parent / "data" / "baldacci"


def source_url(test):
    name = "Scarpa" if test == 11 else f"Test{test}"
    return (
        f"https://raw.githubusercontent.com/Oscar-Oliveira/OR-Datasets/{REV}/"
        f"Cutting-and-Packing/2D-Irregular/Datasets/BALDACCI/json/Test{test}/{name}.json"
    )


def load_input(path=None, test=1):
    path = path or DATA / f"Test{test}.json"
    if not path.is_file():
        with urlopen(source_url(test), timeout=45) as response:
            raw = response.read()
        json.loads(raw)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    data = json.loads(path.read_bytes())
    expected = "Scarpa" if test == 11 else f"Test{test}"
    if data["name"] != expected or (
        test == 1 and sum(i["demand"] for i in data["items"]) != 54
    ):
        raise ValueError(f"expected BALDACCI {expected}")
    return data


def pristine_grade(data):
    return 1 + max(z["quality"] for b in data["bins"] for z in b["zones"])


def polygon(shape):
    coords = shape["data"]
    if shape["type"] == "simple_polygon":
        geom = Polygon(coords)
    elif shape["type"] == "polygon":
        # Some input hole rings cross the outer boundary. Subtract the union
        # of holes from the shell so no material is added outside the hide.
        geom = Polygon(coords["outer"]).difference(
            shapely.union_all([Polygon(r) for r in coords["inner"]])
        )
    else:
        raise ValueError(shape["type"])
    if not geom.is_valid or geom.is_empty:
        raise ValueError("invalid input polygon")
    return geom


def cell_grid(geom, step):
    x0, y0, x1, y1 = geom.bounds
    yy, xx = np.ogrid[: ceil((y1 - y0) / step), : ceil((x1 - x0) / step)]
    return shapely.box(
        x0 + xx * step, y0 + yy * step, x0 + (xx + 1) * step, y0 + (yy + 1) * step
    )


def interiors_intersect(cells, geom):
    # DE-9IM distinguishes shared edges from nonempty interior intersections.
    return shapely.relate_pattern(cells, geom, "T********")


def hide_grid(b, step, pristine):
    geom = polygon(b["shape"])
    cells = cell_grid(geom, step)
    shapely.prepare(geom)
    grade = np.where(shapely.covers(geom, cells), pristine, 0).astype("uint8")
    for z in b["zones"]:
        zone = polygon(z["shape"])
        shapely.prepare(zone)
        hit = shapely.intersects(zone, cells)
        hit[hit] = interiors_intersect(cells[hit], zone)
        grade[hit] = np.minimum(grade[hit], z["quality"])
    return grade


def oriented(item, angle):
    geom = rotate(polygon(item["shape"]), angle, origin=(0, 0))
    x, y = geom.bounds[:2]
    return translate(geom, -x, -y)


def required_regions(item, angle, pristine):
    # Subregions share the part's rotation origin and bounding-box shift.
    outline = rotate(polygon(item["shape"]), angle, origin=(0, 0))
    x, y = outline.bounds[:2]
    rest = outline
    for z in item["zones"]:
        raw = Polygon(z["shape"]["data"])
        if not raw.is_valid:  # Four self-intersecting zone rings in Test 10.
            raw = shapely.make_valid(raw)
            raw = shapely.union_all([g for g in shapely.get_parts(raw) if g.area > 0])
        region = rotate(raw, angle, origin=(0, 0)).intersection(outline)
        rest = rest.difference(region)
        if region.area:
            yield (
                max(1, z["quality"], item.get("min_quality", 1)),
                translate(region, -x, -y),
            )
    if rest.area:
        yield item.get("min_quality", pristine), translate(rest, -x, -y)


@dataclass
class Template:
    item: int
    angle: int
    quality: int
    mask: np.ndarray
    left: np.ndarray
    top: np.ndarray
    cross_y: np.ndarray
    cross_x: np.ndarray
    layers: tuple = ()


def templates(data, step):
    pristine = pristine_grade(data)
    result = []
    for item in data["items"]:
        for angle in (0, 90, 180, 270):
            geom = oriented(item, angle)
            cells = cell_grid(geom, step)
            mask = interiors_intersect(cells, geom).astype("uint8")
            layers = ()
            if item["zones"]:
                required = np.zeros_like(mask)
                for quality, region in required_regions(item, angle, pristine):
                    hit = interiors_intersect(cells, region)
                    required[hit] = np.maximum(required[hit], quality)
                layers = tuple(
                    (int(q), (required == q).astype("uint8"))
                    for q in np.unique(required)
                    if q > 1
                )
            # Rows increase in world y. The top edge is the last occupied row.
            top = len(mask) - 1 - mask[::-1].argmax(axis=0)
            left = mask.argmax(axis=1)
            yy, xx = np.ogrid[: len(mask), : mask.shape[1]]
            cross_y, cross_x = np.where((xx < left[:, None]) & (yy > top))
            result.append(
                Template(
                    item["id"],
                    angle,
                    1 if item["zones"] else item.get("min_quality", pristine),
                    mask,
                    left,
                    top,
                    cross_y,
                    cross_x,
                    layers,
                )
            )
    return result


def feasible_map(blocked, mask):
    # Integer overlap counts with a tolerance for OpenCV float roundoff.
    return cv2.matchTemplate(blocked.astype("uint8"), mask, cv2.TM_CCORR) < 0.5


def gap_lengths(free):
    h, w = free.shape
    x = np.arange(w)[None, :]
    y = np.arange(h)[:, None]
    left = x - np.maximum.accumulate(np.where(free, -1, x), axis=1)
    above = np.minimum.accumulate(np.where(free, h, y)[::-1], axis=0)[::-1] - y
    return np.pad(left, ((0, 0), (1, 0))), np.pad(above, ((0, 1), (0, 0)))


def column_scores(t, xs, ys, free_sum, runs, occupied_count, right, prefix, weight_map):
    h, w = t.mask.shape
    area = int(t.mask.sum())
    density = (occupied_count + area) / prefix[np.maximum(right, xs + w - 1)]
    empty = (
        free_sum[ys + h, xs + w]
        - free_sum[ys, xs + w]
        - free_sum[ys + h, xs]
        + free_sum[ys, xs]
    )
    left, above = runs
    horizontal = left[ys[:, None] + np.arange(h), xs[:, None] + t.left]
    vertical = above[ys[:, None] + t.top + 1, xs[:, None] + np.arange(w)]
    # Both rays can cross only inside the item's bounding box.
    r, c = t.cross_y, t.cross_x
    duplicates = (horizontal[:, r] >= t.left[r] - c) & (vertical[:, c] >= r - t.top[c])
    gamma = horizontal.sum(axis=1) + vertical.sum(axis=1) - duplicates.sum(axis=1)
    return density + h * w - empty - gamma + weight_map[ys, xs]


def pattern(grade, available, demand, weights, heuristic):
    occupied = np.zeros_like(grade)
    remaining = demand.copy()
    layout = []
    right = 0
    prefix = np.cumsum((grade > 0).sum(axis=0))
    weights_by_pose = {
        (t.item, t.angle): np.rint(
            cv2.matchTemplate(
                weights.astype("float32"), t.mask.astype("float32"), cv2.TM_CCORR
            )
        ).astype(int)
        for t, _ in available
    }
    while any(remaining.values()):
        best_value = -np.inf
        best = None
        free = (grade > 0) & (occupied == 0)
        occupied_count = np.count_nonzero(occupied)
        runs = gap_lengths(free)
        free_sum = cv2.integral(free.astype("uint8"))
        for t, valid in available:
            if not remaining[t.item]:
                continue
            options = valid & feasible_map(occupied, t.mask) if layout else valid
            columns = np.flatnonzero(options.any(axis=0))
            if columns.size == 0:
                continue
            if heuristic == "ph1":
                columns = columns[:1]
            ys = len(options) - 1 - options[::-1, columns].argmax(axis=0)
            values = column_scores(
                t,
                columns,
                ys,
                free_sum,
                runs,
                occupied_count,
                right,
                prefix,
                weights_by_pose[t.item, t.angle],
            )
            winner = int(values.argmax())
            x, y, value = int(columns[winner]), int(ys[winner]), values[winner]
            if value > best_value:
                best_value, best = value, (t, x, y)
        if best is None:
            break
        t, x, y = best
        h, w = t.mask.shape
        occupied[y : y + h, x : x + w] |= t.mask
        remaining[t.item] -= 1
        right = max(right, x + w - 1)
        layout.append((t.item, t.angle, x, y))
    return layout, occupied.astype(bool)


def valid_positions(grade, t):
    valid = feasible_map(grade < t.quality, t.mask)
    for quality, mask in t.layers:
        valid &= feasible_map(grade < quality, mask)
    return valid


def solve(data, step, rounds, heuristic, iterations):
    pristine = pristine_grade(data)
    shapes = templates(data, step)
    bins = []
    for b in data["bins"]:
        grade = hide_grid(b, step, pristine)
        available = [
            (t, valid_positions(grade, t))
            for t in shapes
            if all(side <= limit for side, limit in zip(t.mask.shape, grade.shape))
        ]
        bins.append((b, grade, available))
    priorities = [int(grade.sum()) for _, grade, _ in bins]
    limit = 2 * max(priorities)
    rng = Random(0)
    seen = set()
    best_key = None
    trials = []
    for _ in range(iterations):
        order = tuple(sorted(range(len(bins)), key=lambda j: -priorities[j]))
        seen.add(order)
        layouts, waste, cost, left = pass_in_order(
            data, bins, order, rounds, heuristic, step
        )
        trials.append(
            {
                "order": [bins[j][0]["id"] for j in order],
                "hides": len(layouts),
                "unplaced": left,
                "raster_cost": cost,
            }
        )
        key = (left, cost, sum(waste))
        if best_key is None or key < best_key:
            best_key, best = key, layouts
        for attempt in range(50):
            for j, value in enumerate(waste):
                eps = rng.random()
                priorities[j] += eps * value
                if priorities[j] > limit:
                    priorities[j] *= eps
            if (
                tuple(sorted(range(len(bins)), key=lambda j: -priorities[j]))
                not in seen
            ):
                break
        else:
            break
    return best, trials


def pass_in_order(data, bins, order, rounds, heuristic, step):
    demand = Counter({i["id"]: i["demand"] for i in data["items"]})
    layouts = []
    waste = [int(grade.sum()) for _, grade, _ in bins]
    cost = 0
    for j in order:
        b, grade, catalog = bins[j]
        available = [(t, valid) for t, valid in catalog if demand[t.item]]
        best, best_key = [], (-1, -1)
        weights = np.ones_like(grade, dtype=np.int32)
        for _ in range(rounds):
            placed, mask = pattern(grade, available, demand, weights, heuristic)
            key = (int(grade[mask].sum()), len(placed))
            if key > best_key:
                best, best_key = placed, key
            weights += np.where(mask, -1, 1)
        if best:
            cost += int(grade.sum())
            waste[j] -= best_key[0]
            x0, y0 = polygon(b["shape"]).bounds[:2]
            layouts.append(
                {
                    "bin": b["id"],
                    "placements": [
                        {"item": i, "angle": a, "x": x0 + x * step, "y": y0 + y * step}
                        for i, a, x, y in best
                    ],
                }
            )
            demand.subtract(i for i, _, _, _ in best)
        if not any(demand.values()):
            break
    return layouts, waste, cost, demand.total()


def replay(data, layouts, allowed_angles=(0, 90, 180, 270)):
    pristine = pristine_grade(data)
    bins = {b["id"]: b for b in data["bins"]}
    items = {i["id"]: i for i in data["items"]}
    used, counts, areas, geometries = set(), Counter(), [], []
    for row in layouts:
        hid = row["bin"]
        if hid in used:
            raise ValueError("repeated hide")
        used.add(hid)
        b = bins[hid]
        hide = polygon(b["shape"])
        zones = [(z["quality"], polygon(z["shape"])) for z in b["zones"]]
        parts = []
        for p in row["placements"]:
            item = items[p["item"]]
            if p["angle"] not in allowed_angles:
                raise ValueError("unexpected rotation")
            piece = translate(oriented(item, p["angle"]), p["x"], p["y"])
            if not hide.covers(piece) or any(
                piece.relate_pattern(q, "T********") for q in parts
            ):
                raise ValueError("piece crosses boundary, hole, or another piece")
            for quality, region in required_regions(item, p["angle"], pristine):
                area = translate(region, p["x"], p["y"])
                if any(
                    q < quality and area.relate_pattern(zone, "T********")
                    for q, zone in zones
                ):
                    raise ValueError("incompatible quality")
            counts[item["id"]] += 1
            if counts[item["id"]] > item["demand"]:
                raise ValueError("excess demand")
            parts.append(piece)
        areas.append((sum(p.area for p in parts), hide.area))
        geometries.append((hid, hide, zones, parts))

    def utilization(pairs):
        return (
            100 * sum(a for a, b in pairs) / sum(b for a, b in pairs) if pairs else None
        )

    areas.sort(key=lambda ab: ab[0] / ab[1])
    return (
        {
            "placed": counts.total(),
            "requested": sum(i["demand"] for i in items.values()),
            "hides": len(used),
            "util1_pct": utilization(areas),
            "util0_pct": utilization(areas[1:]),
        },
        geometries,
    )


def draw(path, geometries, metrics, test=1):
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from shapely.plotting import plot_polygon

    fig, axes = plt.subplots(
        ceil(len(geometries) / 3),
        3,
        squeeze=False,
        figsize=(11, 3.2 * ceil(len(geometries) / 3) + 1.4),
    )
    for ax in axes.flat:
        ax.axis("off")
        ax.set_aspect("equal")
    for ax, (hid, hide, zones, parts) in zip(axes.flat, geometries):
        plot_polygon(hide, ax=ax, add_points=False, fc="#faf6ec", ec="#534f4c", lw=1)
        for grade, zone in zones:
            plot_polygon(
                zone, ax=ax, add_points=False, fc="#eac18e", ec="#a97e51", lw=0.6
            )
        for part in parts:
            plot_polygon(
                part,
                ax=ax,
                add_points=False,
                fc="#8fbabe",
                ec="#24535b",
                lw=0.8,
                alpha=0.91,
            )
        ax.set_title(
            f"Hide ID {hid}    /    {len(parts)} pieces", loc="left", fontsize=11
        )
    fig.suptitle(
        f"BALDACCI Test {test}    |    {metrics['placed']}/{metrics['requested']} pieces on {metrics['hides']} hides",
        x=0.05,
        ha="left",
        fontsize=18,
        weight="bold",
    )
    fig.legend(
        handles=[
            Patch(fc="#8fbabe", label="Placed piece"),
            Patch(fc="#eac18e", label="Quality zone"),
            Patch(fc="#faf6ec", ec="#534f4c", label="Hide material"),
        ],
        loc="lower center",
        ncol=3,
    )
    fig.tight_layout(rect=(0.02, 0.05, 0.98, 0.94))
    fig.savefig(path, dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", type=int, choices=range(1, 12), default=1)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--step", type=int, default=100)
    parser.add_argument("--heuristic", choices=("ph1", "ph2"), default="ph2")
    parser.add_argument("--patterns", type=int, default=3)
    parser.add_argument("--iterations", type=int, default=6)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--figure", type=Path)
    args = parser.parse_args()
    if min(args.step, args.patterns, args.iterations) < 1:
        parser.error("positive step and pattern count required")
    stem = f"baldacci-test{args.test}" + (
        f"-step{args.step}" if args.step != 100 else ""
    )
    args.output = args.output or Path(f"results/{stem}.json")
    args.figure = args.figure or Path(f"results/figures/{stem}.png")
    data = load_input(args.input, args.test)
    layouts, trials = solve(
        data, args.step, args.patterns, args.heuristic, args.iterations
    )
    metrics, geoms = replay(data, layouts)
    report = {
        "source": source_url(args.test),
        "step": args.step,
        "patterns": args.patterns,
        "heuristic": args.heuristic,
        "iterations": args.iterations,
        "seed": 0,
        "trials": trials,
        "metrics": metrics,
        "layouts": layouts,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    args.figure.parent.mkdir(parents=True, exist_ok=True)
    draw(args.figure, geoms, metrics, args.test)
    print(metrics)
