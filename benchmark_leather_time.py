"""Record complete MCH orders under a wall-clock budget, starting before input load."""

import argparse
import csv
import hashlib
import json
import time
from dataclasses import asdict
from pathlib import Path

import paper_leather as pl
import verify_paper_leather as verify


class BudgetReached(Exception):
    pass


def benchmark(test, seconds, output):
    output.mkdir(parents=True, exist_ok=False)
    cfg = pl.Config(iterations=1_000_000)
    start = time.perf_counter()

    def elapsed():
        return time.perf_counter() - start

    data = pl.lt.load_input(test=test)
    solver = pl.Solver(data, cfg)
    meta = {
        "test": test,
        "source": pl.lt.source_url(test),
        "input_sha256": hashlib.sha256(
            (pl.lt.DATA / f"Test{test}.json").read_bytes()
        ).hexdigest(),
        "config": asdict(cfg),
        "steps": solver.steps,
        "budget_seconds": seconds,
    }
    (output / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf8")

    # Interrupt between native searches. A partial order cannot win a checkpoint.
    def limited(run):
        def wrapped(*args, **kwargs):
            if elapsed() >= seconds:
                raise BudgetReached
            return run(*args, **kwargs)

        return wrapped

    for catalog in solver.catalogs:
        catalog.run = limited(catalog.run)

    count = 0
    with (output / "orders.jsonl").open("x", encoding="utf8") as stream:

        def record(trial, layouts, winner):
            nonlocal count
            at = elapsed()
            if at > seconds:
                raise BudgetReached
            count += 1
            row = {"seconds": at, "trial": trial, "layouts": layouts, "winner": winner}
            print(json.dumps(row, separators=(",", ":")), file=stream, flush=True)
            print(
                f"{at:.3f}s order {count} hides {len(layouts)} missing {trial['unplaced']} best {winner + 1}",
                flush=True,
            )

        try:
            solver.solve(on_trial=record)
            stop = "exhausted"
        except BudgetReached:
            stop = "budget"
    stats = {"elapsed": elapsed(), "stop": stop, "completed": count}
    (output / "stop.json").write_text(json.dumps(stats), encoding="utf8")
    print(stats)


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summarize(output):
    meta = json.loads((output / "run.json").read_bytes())
    stop = json.loads((output / "stop.json").read_bytes())
    rows = [
        json.loads(line) for line in (output / "orders.jsonl").read_bytes().splitlines()
    ]
    verify.check(len(rows) == stop["completed"], "Incomplete trial log")
    if not rows:
        raise ValueError("No complete order within the time budget")
    test, limit = meta["test"], meta["budget_seconds"]
    data = pl.lt.load_input(test=test)
    best_key = None
    scored = []
    for i, row in enumerate(rows):
        t = row["trial"]
        verify.check(
            (rows[i - 1]["seconds"] if i else 0) < row["seconds"] <= limit,
            "Invalid finish time",
        )
        key = (t["unplaced"], t["raster_cost"], t["unused_quality"])
        if best_key is None or key < best_key:
            winner, best_key = i, key
        verify.check(winner == row["winner"], "Incorrect running incumbent")
        m, _ = pl.lt.replay(
            data, row["layouts"], allowed_angles=meta["config"]["angles"]
        )
        verify.check(
            (m["requested"] - m["placed"], m["hides"]) == (key[0], t["hides"]),
            "Trial totals mismatch",
        )
        scored.append(
            dict(
                order_index=i + 1,
                finished_s=row["seconds"],
                **m,
                raster_cost=key[1],
                unused_quality=key[2],
                selected_index=winner + 1,
                selected_util1_pct=m["util1_pct"]
                if i == winner
                else scored[winner]["util1_pct"],
                hide_ids=" ".join(str(h["bin"]) for h in row["layouts"]),
            )
        )
    write_csv(output / "per_order.csv", scored)
    summary = []
    for at in sorted({p for p in (30, 60, 180, 300, limit) if p <= limit}):
        done = [r for r in scored if r["finished_s"] <= at]
        if not done:
            continue
        pick = scored[done[-1]["selected_index"] - 1]
        summary.append(
            {
                "budget_s": at,
                "completed": len(done),
                "selected_index": pick["order_index"],
                "found_s": pick["finished_s"],
                "placed": pick["placed"],
                "hides": pick["hides"],
                "util1_pct": pick["util1_pct"],
                "util0_pct": pick["util0_pct"],
            }
        )
    write_csv(output / "checkpoints.csv", summary)
    layouts = rows[winner]["layouts"]
    metrics, geoms = pl.lt.replay(
        data, layouts, allowed_angles=meta["config"]["angles"]
    )
    report = dict(
        **meta,
        solver_seconds=stop["elapsed"],
        winner=winner,
        metrics=metrics,
        layouts=layouts,
        trials=[row["trial"] for row in rows],
    )
    (output / f"test{test}.json").write_text(
        json.dumps(report, indent=1) + "\n", encoding="utf8"
    )
    if geoms:
        pl.lt.draw(output / f"test{test}.png", geoms, metrics, test)
        verify.main(output, [test])
    return scored, summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summarize-only", action="store_true")
    args = parser.parse_args()
    if not args.summarize_only:
        benchmark(args.test, args.seconds, args.output)
    summarize(args.output)
