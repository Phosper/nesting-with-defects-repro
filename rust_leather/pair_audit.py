"""Compare three ways to select two patterns from the same Test 7 trial log."""

import csv
import json

import numpy as np
from prepare import ROOT, lt


def compare(path):
    data = lt.load_input(test=7)
    demand = np.array([a["demand"] for a in data["items"]])
    area = np.array([lt.polygon(a["shape"]).area for a in data["items"]])
    net = sum(lt.polygon(b["shape"]).area for b in data["bins"])
    with (path / "trials.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert all(int(r["bin"]) == k % 2 for k, r in enumerate(rows))
    counts = np.array([[int(r[f"n{i}"]) for i in range(4)] for r in rows])
    a, b = counts[::2], counts[1::2]

    def assess(production):
        take = np.minimum(production, demand)
        k = np.lexsort((take @ area, take.sum(1)))[-1]
        return {
            "placed": int(take[k].sum()),
            "net_pct": float(100 * (take[k] @ area) / net),
            "missing": (demand - take[k]).tolist(),
        }

    result = {
        "highest_area_first": assess(a[(a @ area).argmax()] + b),
        "adjacent_trials": assess(a[: len(b)] + b),
    }
    candidates = []
    for u in np.unique(a, axis=0):
        candidates.append(assess(u + b))
    result["cross_pair"] = max(candidates, key=lambda v: (v["placed"], v["net_pct"]))
    saved = json.loads((path / "test7.json").read_bytes())["metrics"]
    assert result["cross_pair"]["placed"] == saved["placed"]
    assert abs(result["cross_pair"]["net_pct"] - saved["util1_pct"]) < 1e-8
    (path / "selection.json").write_text(json.dumps(result, indent=1))
    return result


if __name__ == "__main__":
    print(compare(ROOT / "results/deeper/test7_pool"))
