"""Build summaries from A and independently checked Rust incumbent logs."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Patch
from prepare import lt
from shapely.affinity import translate
from shapely.plotting import plot_polygon

names = {
    "A": "原算法",
    "B": "LBF 多起点",
    "C": "自适应重排",
    "D": "重排 + 教师角度",
    "E": "原算法 + Rust 补排",
}
colors = ["#4f499d", "#3679a8", "#dc8645", "#54ab98"]
ink = "#173148"
normal = FontProperties(fname="C:/Windows/Fonts/msyh.ttc")
bold = FontProperties(fname="C:/Windows/Fonts/msyhbd.ttc")


def load(p):
    return json.loads(p.read_bytes())


def record(src, t, mode, offset=0):
    report = load(src / f"test{t}.json")
    stop = load(src / "stop.json")
    m = report["metrics"]
    data = lt.load_input(test=t)
    allowed = {p["angle"] for h in report["layouts"] for p in h["placements"]}
    actual, _ = lt.replay(data, report["layouts"], allowed_angles=allowed)
    if actual != m:
        raise ValueError("Report differs from independent replay")
    left = Counter({i["id"]: i["demand"] for i in data["items"]})
    left.subtract(p["item"] for h in report["layouts"] for p in h["placements"])
    if mode == "A":
        trials = [
            json.loads(row) for row in (src / "orders.jsonl").read_bytes().splitlines()
        ]
        found = trials[report["winner"]]["seconds"]
        wall = stop["elapsed"]
    else:
        found = report["selected"]["seconds"]
        wall = stop["wall_s"]
    return dict(
        test=t,
        mode=mode,
        **m,
        found_seconds=offset + found,
        wall_seconds=offset + wall,
        steps=stop.get("completed", stop.get("attempts")),
        invalid_saved=report.get("invalid", 0),
        checked=report.get("checked", len(report.get("trials", []))),
        **{f"missing_{i}": n for i, n in left.items()},
    )


def figure(root, t, rows):
    data = lt.load_input(test=t)
    fig, axes = plt.subplots(
        len(rows), 2, figsize=(11.6, 1.45 + 3.38 * len(rows)), dpi=128
    )
    for k, row in enumerate(rows):
        key = row["mode"]
        report = load(root / f"{key}{t}" / f"test{t}.json")
        for h in report["layouts"]:
            idx = h["bin"]
            ax = axes[k, idx]
            board = data["bins"][idx]
            g = lt.polygon(board["shape"])
            ax.axis("off")
            ax.set_aspect("equal")
            plot_polygon(g, ax=ax, add_points=False, fc="#f6f5f0", ec=ink, lw=1)
            for zone in board["zones"]:
                plot_polygon(
                    lt.polygon(zone["shape"]).intersection(g),
                    ax=ax,
                    add_points=False,
                    fc="#ecdfc1",
                    ec="#ad9659",
                    lw=0.4,
                )
            for p in h["placements"]:
                i = p["item"]
                piece = translate(
                    lt.oriented(data["items"][i], p["angle"]), p["x"], p["y"]
                )
                plot_polygon(
                    piece, ax=ax, add_points=False, fc=colors[i], ec="white", lw=0.38
                )
            ax.set_title(
                f"皮料 {idx}   ·   {len(h['placements'])} 件",
                fontsize=10,
                color=ink,
                fontproperties=normal,
                pad=1,
            )
    fig.subplots_adjust(
        left=0.22,
        right=0.99,
        top=1 - 0.82 / fig.get_figheight(),
        bottom=0.64 / fig.get_figheight(),
        hspace=0.2,
        wspace=0.045,
    )
    fig.text(
        0.04,
        1 - 0.44 / fig.get_figheight(),
        f"BALDACCI   /   Test {t}     五分钟限时排料对比",
        fontproperties=bold,
        fontsize=17,
        color=ink,
    )
    for k, row in enumerate(rows):
        key = row["mode"]
        pos = axes[k, 0].get_position()
        y = (pos.y0 + pos.y1) * 0.5
        fig.text(
            0.04,
            y + 0.028,
            f"{key}  {names[key]}",
            fontproperties=bold,
            fontsize=11.5,
            color=ink,
        )
        fig.text(
            0.04,
            y - 0.001,
            f"{row['placed']} / {row['requested']} 件",
            fontproperties=normal,
            fontsize=12,
            color=ink,
        )
        fig.text(
            0.04,
            y - 0.025,
            f"去洞利用率  {row['util1_pct']:.2f}%",
            fontproperties=normal,
            fontsize=10.5,
            color="#3a606b",
        )
        fig.text(
            0.04,
            y - 0.046,
            f"较满一张     {row['util0_pct']:.2f}%",
            fontproperties=normal,
            fontsize=10.5,
            color="#3a606b",
        )
    fig.legend(
        handles=[Patch(color=c, label=f"裁片 {j}") for j, c in enumerate(colors)]
        + [Patch(color="#ecdfc1", label="质量区")],
        prop=normal,
        loc="lower center",
        ncol=5,
        frameon=False,
        bbox_to_anchor=(0.5, 0.006),
    )
    fig.savefig(root / f"test{t}_compare.png")
    plt.close(fig)


def main(root):
    rows = []
    for t in (7, 11):
        sample = []
        for mode in names:
            if mode == "E" and t != 7:
                continue
            sample.append(
                record(
                    root / f"{mode}{t}",
                    t,
                    mode,
                    sample[0]["wall_seconds"] if mode == "E" else 0,
                )
            )
        rows.extend(sample)
        figure(root, t, sample)
    with (root / "comparison.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
