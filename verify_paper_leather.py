"""Validate saved experiments without running the optimizer. Write Table 4 comparison."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

from PIL import Image

import leather_test1 as lt

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results" / "paper"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def audit(report, data):
    cfg = report["config"]
    levels = cfg["levels"]
    repeats = cfg.get("repeats", 0)
    phs = [p for p in cfg["heuristics"] for _ in range(repeats or 1)]
    ids = sorted(b["id"] for b in data["bins"])
    extent = max(
        max(u - x, v - y)
        for x, y, u, v in (lt.polygon(b["shape"]).bounds for b in data["bins"])
    )
    check(
        report["steps"] == [math.ceil(extent) / n for n in levels],
        "Resolution mismatch",
    )
    trials = report["trials"]
    total = sum(i["demand"] for i in data["items"])
    check(
        0
        < len(trials)
        == len({tuple(t["order"]) for t in trials})
        <= cfg["iterations"],
        "MCH repeated order",
    )
    winner = min(
        range(len(trials)),
        key=lambda i: tuple(
            trials[i][k] for k in ("unplaced", "raster_cost", "unused_quality")
        ),
    )
    check(winner == report["winner"], "MCH selection mismatch")
    for trial in trials:
        check(sorted(trial["order"]) == ids, "Invalid order")
        check(
            [h["bin"] for h in trial["history"]]
            == trial["order"][: len(trial["history"])],
            "Wrong processing order",
        )
        counts = {}
        for h in trial["history"]:
            patterns = h["patterns"]
            check(
                [p["ph"] for p in patterns] == phs, "Wrong placement heuristic sequence"
            )
            for p in patterns:
                check([s["level"] for s in p["stages"]] == levels, "Level missing")
                previous = 0
                for i, s in enumerate(p["stages"]):
                    check(previous == s["inherited"], "Lost inherited poses")
                    check(
                        previous + s["inserted"] + s["shortlist_inserted"]
                        == s["placed"],
                        "Incorrect additions",
                    )
                    if i:
                        check(
                            not s["shortlist_inserted"] and s["top_passes"] >= 1,
                            "Refinement restarted",
                        )
                        if cfg["maxit"] > 0:
                            check(s["bottom_passes"] >= 1, "Missing bottom-left pass")
                    previous = s["placed"]
            index = max(
                range(len(patterns)),
                key=lambda k: (
                    patterns[k]["covered_quality"],
                    patterns[k]["stages"][-1]["placed"],
                ),
            )
            check(index == h["winner"], "SNCPH selection mismatch")
            n = patterns[index]["stages"][-1]["placed"]
            if n:
                counts[h["bin"]] = n
        check(
            sum(counts.values()) == total - trial["unplaced"]
            and len(counts) == trial["hides"],
            "Wrong trial totals",
        )
        if trial is trials[winner]:
            check(
                counts == {h["bin"]: len(h["placements"]) for h in report["layouts"]},
                "Saved layout count mismatch",
            )
    metrics, _ = lt.replay(data, report["layouts"], allowed_angles=cfg["angles"])
    for k, v in metrics.items():
        saved = report["metrics"][k]
        check(
            v == saved or (v is not None and math.isclose(v, saved, rel_tol=1e-10)),
            f"Wrong {k}",
        )
    return metrics


def verify(directory, test, paper, base):
    path = directory / f"test{test}.json"
    report = json.loads(path.read_bytes())
    check(
        report["test"] == test and report["source"] == lt.source_url(test),
        "Wrong instance",
    )
    digest = hashlib.sha256((lt.DATA / f"Test{test}.json").read_bytes()).hexdigest()
    check(digest == report["input_sha256"] == base["input_sha256"], "Wrong input")
    data = lt.load_input(test=test)
    m = audit(report, data)
    check(
        m["requested"] == int(paper["requested"])
        and len(data["bins"]) == int(paper["hides_available"]),
        "Paper instance mismatch",
    )
    with Image.open(path.with_suffix(".png")) as image:
        image.verify()
    trial = report["trials"][report["winner"]]
    stages = [h["patterns"][h["winner"]]["stages"] for h in trial["history"]]

    def pct(value):
        return "" if value is None else round(value, 6)

    return {
        "test": test,
        "requested": m["requested"],
        "placed": m["placed"],
        "unplaced": m["requested"] - m["placed"],
        "hides": m["hides"],
        "util1_pct": pct(m["util1_pct"]),
        "util0_pct": pct(m["util0_pct"]),
        "paper_unplaced": paper["unplaced"],
        "paper_hides": paper["hides_used"],
        "paper_util1_pct": paper["util1_pct"],
        "paper_util0_pct": paper["util0_pct"],
        "step50_unplaced": base["unplaced"],
        "step50_hides": base["hides_used"],
        "step50_util1_pct": base["util1_pct"],
        **{
            f"added_at_{level}": sum(s[i]["placed"] - s[i]["inherited"] for s in stages)
            for i, level in enumerate(report["config"]["levels"])
        },
        "ph3_moves": sum(x["moves"] for s in stages for x in s),
        "cycle_stops": sum(x["cycles"] for s in stages for x in s),
        "orders": len(report["trials"]),
        "seconds": report["solver_seconds"],
        "layout": path.name,
        "figure": path.with_suffix(".png").name,
    }


def main(directory, tests):
    with (ROOT / "reference/paper_table4.csv").open(encoding="utf8") as f:
        paper = list(csv.DictReader(f))
    with (ROOT / "results/baldacci.csv").open(encoding="utf8") as f:
        base = {
            int(row["test"]): row for row in csv.DictReader(f) if row["step"] == "50"
        }
    rows = [verify(directory, t, paper[t - 1], base[t]) for t in tests]
    with (directory / "comparison.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(
        directory,
        len(rows),
        "verified layouts,",
        sum(r["placed"] for r in rows),
        "placed,",
        sum(r["hides"] for r in rows),
        "hides",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=RESULTS / "separate_ph")
    parser.add_argument("--tests", type=int, nargs="+", default=list(range(1, 12)))
    args = parser.parse_args()
    main(args.directory, args.tests)
