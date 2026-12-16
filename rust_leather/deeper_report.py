"""Recompute outputs from the three experimental branches on the continuous input."""

import csv
import json
from collections import Counter

import shapely as sh
from prepare import ROOT, lt
from report import Patch, bold, colors, ink, normal, plt
from shapely.plotting import plot_polygon

base = ROOT / "results"
out = base / "deeper"


def audit(test, src, name):
    obj = json.loads((base / src / f"test{test}.json").read_bytes())
    data = lt.load_input(test=test)
    ls = obj["layouts"]
    angles = {p["angle"] for h in ls for p in h["placements"]}
    if src.startswith("rust_pilot") or src.endswith("test7_pool"):
        assert angles.issubset({0, 90, 180, 270})
    elif src.endswith("rect7"):
        assert angles.issubset(range(0, 360, 3))
    elif src.endswith("test11_focus"):
        assert angles.issubset(range(0, 360, 15))
    else:
        assert all(0 <= a < 360 for a in angles)
    m, gs = lt.replay(data, ls, allowed_angles=angles)
    assert m == obj["metrics"]
    left = Counter({it["id"]: it["demand"] for it in data["items"]})
    left.subtract(a["item"] for l in ls for a in l["placements"])
    result = dict(
        test=test, method=name, **m, **{f"missing_{k}": v for k, v in left.items()}
    )
    best = 0
    diameter = 0
    for b, hide, zones, parts in gs:
        occupied = sh.union_all(parts)
        x = occupied.bounds[2]
        if x < hide.bounds[2]:
            rest = hide.intersection(
                sh.box(x, hide.bounds[1], hide.bounds[2], hide.bounds[3])
            )
            best = max(best, max(sh.area(sh.get_parts(rest)), default=0))
        if test == 11:
            gap = hide.difference(occupied)
            diameter = max(
                diameter, sh.maximum_inscribed_circle(gap, tolerance=0.2).length * 2
            )
    result.update(
        right_uncut_component=best, empty_circle_diameter=diameter if test == 11 else ""
    )
    return result, ls, gs


def draw(t, configs):
    fig, axes = plt.subplots(
        len(configs), 2, figsize=(11.6, 1.63 + 3.65 * len(configs)), dpi=132
    )
    fig.subplots_adjust(
        left=0.23,
        right=0.99,
        top=1 - 0.9 / fig.get_figheight(),
        bottom=0.66 / fig.get_figheight(),
        wspace=0.01,
        hspace=0.18,
    )
    fig.text(
        0.035,
        1 - 0.46 / fig.get_figheight(),
        f"BALDACCI   /   Test {t}     "
        + ("分皮配对与小矩形重排" if t == 7 else "裁片集中程度与可用余料"),
        fontproperties=bold,
        fontsize=17,
        color=ink,
    )
    for k, (r, ls, gs) in enumerate(configs):
        for h, (b, hide, zones, ps) in zip(ls, gs):
            ax = axes[k, b]
            ax.axis("off")
            ax.set_aspect("equal")
            plot_polygon(hide, ax=ax, add_points=False, fc="#f9f6ee", ec=ink, lw=0.9)
            for q, z in zones:
                plot_polygon(
                    z.intersection(hide),
                    ax=ax,
                    add_points=False,
                    fc="#e8d5ad",
                    ec="#b6935a",
                    lw=0.4,
                )
            for a, p in zip(h["placements"], ps):
                plot_polygon(
                    p, ax=ax, add_points=False, fc=colors[a["item"]], ec="white", lw=0.4
                )
            if t == 11:
                occ = sh.union_all(ps)
                x = occ.bounds[2]
                if x < hide.bounds[2] - 100:
                    rest = hide.intersection(
                        sh.box(x, hide.bounds[1], hide.bounds[2], hide.bounds[3])
                    )
                    plot_polygon(
                        max(sh.get_parts(rest), key=lambda a: a.area),
                        ax=ax,
                        add_points=False,
                        fc="#cfe7b2",
                        ec="#729250",
                        lw=0.65,
                        alpha=0.76,
                    )
            ax.set_title(
                f"皮料 {b}    ·    {len(ps)} 件    ·    {sum(p.area for p in ps) / hide.area:.2%}",
                fontproperties=normal,
                fontsize=11,
                color=ink,
                pad=0,
            )
        y = sum([axes[k, 0].get_position().y0, axes[k, 0].get_position().y1]) / 2
        lines = [
            r["method"],
            f"{r['placed']} / {r['requested']} 件",
            f"总利用率   {r['util1_pct']:.2f}%",
        ]
        if t == 7:
            lines.append(
                "缺件   "
                + "、".join(
                    f"类型 {j} × {r[f'missing_{j}']}"
                    for j in range(4)
                    if r[f"missing_{j}"]
                )
            )
        else:
            lines.append(f"较满一张   {r['util0_pct']:.2f}%")
        for j, s in enumerate(lines):
            fig.text(
                0.033,
                y + (0.37 - 0.28 * j) / fig.get_figheight(),
                s,
                fontproperties=bold if j == 0 else normal,
                fontsize=12 if j == 0 else 10.4,
                color=ink,
            )
    handles = [Patch(color=c, label=f"裁片 {i}") for i, c in enumerate(colors)] + [
        Patch(color="#e8d5ad", label="质量分区")
    ]
    if t == 11:
        handles.append(Patch(color="#cfe7b2", label="最右裁片以外的最大连通余料"))
    fig.legend(
        handles=handles,
        prop=normal,
        loc="lower center",
        ncol=len(handles),
        frameon=False,
        bbox_to_anchor=(0.5, 0.01),
    )
    fig.savefig(out / f"test{t}_comparison.png")
    plt.close(fig)


def main():
    all_rows = []
    for t, sources in [
        (
            7,
            [
                ("rust_pilot/A7", "原算法"),
                ("deeper/test7_pool", "分皮配对"),
                ("deeper/rect7", "大件固定后重排"),
            ],
        ),
        (
            11,
            [
                ("rust_pilot/A11", "原算法"),
                ("teacher_pilot/G11", "相邻组合"),
                ("deeper/test11_focus", "优先填满一张皮"),
            ],
        ),
    ]:
        rows = [audit(t, *s) for s in sources]
        draw(t, rows)
        all_rows.extend(r[0] for r in rows)
    with (out / "comparison.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=all_rows[0].keys())
        writer.writeheader()
        writer.writerows(all_rows)


if __name__ == "__main__":
    main()
