"""Independent replay using the original, unpadded geometry and grade map."""

import csv
import json
import math
import sys
from pathlib import Path

from prepare import lt
from shapely.affinity import rotate


def replay(data, sol):
    layouts = []
    angles = set()
    for layout in sol["layouts"]:
        spots = []
        for p in layout["placed_items"]:
            item = p["item_id"]
            tr = p["transformation"]
            if tr.get("reflected", False):
                raise ValueError("unexpected reflection")
            angle = tr["rotation"] % 360
            angles.add(angle)
            ox, oy = rotate(
                lt.polygon(data["items"][item]["shape"]), angle, origin=(0, 0)
            ).bounds[:2]
            x, y = tr["translation"]
            if not all(map(math.isfinite, [angle, x, y])):
                raise ValueError("non-finite pose")
            spots.append({"item": item, "angle": angle, "x": x + ox, "y": y + oy})
        layouts.append({"bin": layout["container_id"], "placements": spots})
    metrics, geoms = lt.replay(data, layouts, allowed_angles=angles)
    return metrics, layouts, geoms


def audit(d):
    meta = json.loads((d / "run.json").read_bytes())
    t = meta["test"]
    data = lt.load_input(test=t)
    best = None
    summary = []
    for row in map(json.loads, (d / "candidates.jsonl").read_bytes().splitlines()):
        if row["seconds"] > meta["budget"]:
            continue
        entry = {"seconds": row["seconds"], "round": row["round"], "valid": False}
        try:
            m, l, g = replay(data, row["solution"])
            if m["placed"] != row["placed"]:
                raise ValueError("wrong count")
        except ValueError as e:
            entry["error"] = str(e)
        else:
            entry.update(valid=True, **m)
            rank = (
                m["placed"],
                -m["hides"],
                round(m["util1_pct"], 8),
                m["util0_pct"] or 0,
            )
            if best is None or rank > best[0]:
                best = (rank, m, l, g, entry.copy())
        summary.append(entry)
    with (d / "audit.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "seconds",
                "round",
                "valid",
                "error",
                "requested",
                "placed",
                "hides",
                "util1_pct",
                "util0_pct",
            ],
        )
        writer.writeheader()
        writer.writerows(summary)
    if not best:
        raise ValueError("no valid incumbent")
    _, m, l, g, entry = best
    result = dict(
        **meta,
        metrics=m,
        layouts=l,
        selected=entry,
        checked=len(summary),
        invalid=sum(not e["valid"] for e in summary),
    )
    (d / f"test{t}.json").write_text(json.dumps(result, indent=1), encoding="utf8")
    lt.draw(d / f"test{t}.png", g, m, t)
    print(d, entry, "checked", len(summary), "invalid", result["invalid"])


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        audit(Path(arg))
