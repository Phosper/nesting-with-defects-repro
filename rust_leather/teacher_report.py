"""Compare strict incumbent replays and visualize the learned occupancy fields."""

import csv
import json
import sys
from pathlib import Path

import numpy as np
from matplotlib.colors import to_rgb
from prepare import ROOT
from report import Patch, bold, colors, figure, ink, names, normal, plt, record

names.update(F="坐标引导修复", G="相邻组合", H="组合 + 空间引导", I="组合 + 图网络")


def fields(features, root):
    fig, axes = plt.subplots(2, 4, figsize=(12.6, 6.45), dpi=135)
    palette = np.array([to_rgb(c) for c in colors] + [to_rgb("#efe5d0")])
    for k, t in enumerate([7, 11]):
        net = np.load(features / f"gnn{t}.npz")
        for j in range(4):
            ax = axes[k, j]
            b = j // 2
            key = "prob" if j % 2 else "labels"
            dist = net[key].reshape(2, 18, 18, 5)[b]
            m = net["mask"].reshape(2, 18, 18, 1)[b]
            img = (dist @ palette) * m + (1 - m)
            ax.imshow(img.clip(0, 1), origin="lower", interpolation="nearest")
            ax.set_axis_off()
            ax.set_title(
                f"皮料 {b}   /   " + ("网络预测" if j % 2 else "教师布局"),
                fontproperties=normal,
                color=ink,
                fontsize=11,
            )
            if j == 0:
                ax.text(
                    -0.04,
                    0.5,
                    f"Test {t}",
                    transform=ax.transAxes,
                    rotation=90,
                    va="center",
                    ha="right",
                    color=ink,
                    fontsize=12,
                    fontweight="bold",
                )
    fig.subplots_adjust(
        left=0.045, right=0.99, top=0.84, bottom=0.098, hspace=0.28, wspace=0.04
    )
    fig.text(
        0.045,
        0.928,
        "教师布局与图网络的区域预测",
        fontproperties=bold,
        color=ink,
        fontsize=17,
    )
    fig.text(
        0.952,
        0.928,
        "18 × 18  网格   /   训练样例内",
        fontproperties=normal,
        ha="right",
        color=ink,
        fontsize=11,
    )
    fig.legend(
        handles=[Patch(color=c, label=f"裁片 {i}") for i, c in enumerate(colors)]
        + [Patch(color="#efe5d0", label="余料")],
        loc="lower center",
        ncol=5,
        prop=normal,
        frameon=False,
        bbox_to_anchor=(0.5, 0.01),
    )
    fig.savefig(root / "fields.png")
    plt.close(fig)


def report(root, features):
    fields(features, root)
    rows = []
    for t in [7, 11]:
        sample = []
        for key in "ADFGHI":
            src = (ROOT / "results/rust_pilot" if key in "AD" else root) / f"{key}{t}"
            row = record(src, t, key)
            if key not in "AD":
                entries = list(csv.DictReader((src / "trials.csv").open()))
                meta = json.loads((src / f"test{t}.json").read_bytes())
                entry = entries[meta["selected"]["round"] - 1]
                assert len(entries) == row["steps"]
                assert all(
                    int(e["placed"])
                    == sum(int(e[v]) for v in ("anchor", "pair_seed", "free"))
                    for e in entries
                )
                assert (
                    all(int(e["anchor"]) == 0 for e in entries) if key != "F" else True
                )
                row.update({v: int(entry[v]) for v in ("anchor", "pair_seed", "free")})
                sample.append(row)
            rows.append(row)
        figure(root, t, sample)
    with (root / "summary.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[-1]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    report(*map(Path, sys.argv[1:]))
