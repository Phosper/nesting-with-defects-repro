"""Translate BALDACCI coordinates without moving the original local origins."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import leather_test1 as lt


def prepare(t, out, guided=False):
    data = lt.load_input(test=t)
    items = data["items"]
    data["areas"] = [lt.polygon(i["shape"]).area for i in items]
    data["net"] = [lt.polygon(b["shape"]).area for b in data["bins"]]
    # Jagua supports one grade per piece. A stronger global requirement
    # safely covers the grade-4 patch in Scarpa, at some loss of freedom.
    for item in items:
        grade = max(
            [item.get("min_quality", lt.pristine_grade(data))]
            + [a["quality"] for a in item.pop("zones", [])]
        )
        item["min_quality"] = grade
        item["orientation"] = {"rotation": {"mode": "continuous"}}
        raw = lt.polygon(item["shape"])
        padded = raw.buffer(0.08, join_style="mitre")
        assert padded.covers(raw) and not padded.interiors
        item["shape"] = {
            "type": "simple_polygon",
            "data": list(padded.exterior.coords)[:-1],
        }
    if guided:
        teacher = ROOT / ".cache/teacher_dxf_review" / f"test{t}_teacher.json"
        src = json.loads(teacher.read_bytes())
        assert src["test"] == t
        data["angles"] = [
            [
                round(p["angle"] % 360, 3)
                for h in src["layouts"]
                for p in h["placements"]
                if p["item"] == it["id"]
            ]
            for it in items
        ]
        assert all(len(a) == it["demand"] for it, a in zip(items, data["angles"]))
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(data), encoding="utf8")


if __name__ == "__main__":
    for t in (7, 11):
        prepare(t, ROOT / ".cache/hide-input" / f"test{t}.json")
        prepare(t, ROOT / ".cache/hide-input" / f"guided{t}.json", True)
