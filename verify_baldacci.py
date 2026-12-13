"""Replay the 22 saved BALDACCI layouts and export a comparison with Table 4."""

import csv
import hashlib
import json
from pathlib import Path

from leather_test1 import DATA, load_input, replay, source_url

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def verify(test, step, paper):
    data = load_input(test=test)
    stem = f"baldacci-test{test}" + ("-step50" if step == 50 else "")
    report = json.loads((RESULTS / f"{stem}.json").read_bytes())
    figure = RESULTS / "figures" / f"{stem}.png"
    if not figure.is_file() or not figure.stat().st_size:
        raise ValueError(f"Missing figure for {stem}")
    settings = {
        "source": source_url(test),
        "step": step,
        "patterns": 3,
        "iterations": 6,
        "heuristic": "ph2",
        "seed": 0,
    }
    if any(report[k] != v for k, v in settings.items()):
        raise ValueError(f"Unexpected solver settings for {stem}")
    metrics, _ = replay(data, report["layouts"])
    if metrics != report["metrics"]:
        raise ValueError(f"Saved metrics differ from replay for {stem}")
    if (
        paper["instance"] != f"Leather Test {test}"
        or int(paper["requested"]) != metrics["requested"]
        or int(paper["hides_available"]) != len(data["bins"])
    ):
        raise ValueError(f"Wrong Table 4 instance for {stem}")
    missing = metrics["requested"] - metrics["placed"]
    if min(t["unplaced"] for t in report["trials"]) != missing:
        raise ValueError(f"Unplaced count does not match trials for {stem}")

    def pct(value):
        return "" if value is None else f"{value:.6f}"

    return {
        "test": test,
        "step": step,
        "requested": metrics["requested"],
        "placed": metrics["placed"],
        "unplaced": missing,
        "hides_available": len(data["bins"]),
        "hides_used": metrics["hides"],
        "util1_pct": pct(metrics["util1_pct"]),
        "util0_pct": pct(metrics["util0_pct"]),
        "paper_unplaced": paper["unplaced"],
        "paper_hides_used": paper["hides_used"],
        "paper_util1_pct": paper["util1_pct"],
        "paper_util0_pct": paper["util0_pct"],
        "input": f"data/baldacci/Test{test}.json",
        "input_sha256": hashlib.sha256(
            (DATA / f"Test{test}.json").read_bytes()
        ).hexdigest(),
        "layout": f"results/{stem}.json",
        "figure": figure.relative_to(ROOT).as_posix(),
    }


def main():
    with (ROOT / "reference/paper_table4.csv").open(encoding="utf8") as f:
        paper = list(csv.DictReader(f))
    rows = [
        verify(test, step, paper[test - 1])
        for test in range(1, 12)
        for step in (100, 50)
    ]
    with (RESULTS / "baldacci.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Verified {len(rows)} layouts.")


if __name__ == "__main__":
    main()
