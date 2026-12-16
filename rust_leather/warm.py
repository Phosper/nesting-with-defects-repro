"""Create a Test 7 refill input using only an independently verified A layout."""

import json
import sys
from pathlib import Path

from prepare import lt, prepare
from shapely.affinity import rotate


def warm(src, dst):
    report = json.loads(src.read_bytes())
    assert report["test"] == 7
    data = lt.load_input(test=7)
    metrics, _ = lt.replay(data, report["layouts"])
    assert metrics == report["metrics"]
    prepare(7, dst)
    raw = json.loads(dst.read_bytes())
    raw["warm"] = []
    for h in report["layouts"]:
        for p in h["placements"]:
            i = p["item"]
            ang = p["angle"]
            x, y = rotate(
                lt.polygon(data["items"][i]["shape"]), ang, origin=(0, 0)
            ).bounds[:2]
            raw["warm"].append([h["bin"], i, ang, p["x"] - x, p["y"] - y])
    dst.write_text(json.dumps(raw), encoding="utf8")


if __name__ == "__main__":
    warm(Path(sys.argv[1]), Path(sys.argv[2]))
