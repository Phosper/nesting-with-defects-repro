"""Compile teacher demonstrations into bounded proposals, spatial priors and graph labels."""

import os

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import json
import sys
from pathlib import Path

import numpy as np
import shapely as sh
from prepare import ROOT, lt, prepare
from shapely.affinity import rotate, translate

N = 18


def message(x, mask):
    """Mean feature of material neighbours sharing an edge. Never connect two hides."""
    grid = x.reshape(2, N, N, -1)
    m = mask.reshape(2, N, N, 1)
    grid = np.pad(grid * m, ((0, 0), (1, 1), (1, 1), (0, 0)))
    m = np.pad(m, ((0, 0), (1, 1), (1, 1), (0, 0)))

    def add(a):
        return a[:, :-2, 1:-1] + a[:, 2:, 1:-1] + a[:, 1:-1, :-2] + a[:, 1:-1, 2:]

    return (add(grid) / np.maximum(1, add(m))).reshape(len(x), -1)


def train(x, y, mask, path):
    """Two GraphSAGE-style layers, manual softmax cross-entropy gradients and Adam."""
    rng = np.random.default_rng(3407)
    x = (x - x[mask > 0].mean(0)) / (x[mask > 0].std(0) + 1e-6)
    inp = np.column_stack([x, message(x, mask), np.ones(len(x))])
    w = [rng.normal(0, 0.14, (inp.shape[1], 32)), rng.normal(0, 0.14, (65, 5))]
    m = [0, 0]
    v = [0, 0]
    losses = []
    for epoch in range(401):
        h = np.tanh(inp @ w[0])
        scores = np.column_stack([h, message(h, mask), np.ones(len(x))])
        z = scores @ w[1]
        p = np.exp(z - z.max(1, keepdims=True))
        p /= p.sum(1, keepdims=True)
        if epoch % 50 == 0:
            losses.append(
                float(-(mask[:, None] * y * np.log(p + 1e-16)).sum() / mask.sum())
            )
        if epoch == 400:
            break
        delta = (p - y) * mask[:, None] / mask.sum()
        dh = delta @ w[1].T
        # Adjoint of row-normalized neighbourhood aggregation.
        if epoch == 0:
            a = message(np.eye(len(x)), mask)
        grad_h = dh[:, :32] + a.T @ dh[:, 32:64]
        grads = [inp.T @ (grad_h * (1 - h * h)), scores.T @ delta]
        for i, g in enumerate(grads):
            g += 0.0001 * w[i]
            m[i] = 0.9 * m[i] + 0.1 * g
            v[i] = 0.999 * v[i] + 0.001 * g * g
            w[i] -= (
                0.025
                * m[i]
                / (1 - 0.9 ** (epoch + 1))
                / (np.sqrt(v[i] / (1 - 0.999 ** (epoch + 1))) + 1e-8)
            )
    np.savez_compressed(
        path, w0=w[0], w1=w[1], features=x, mask=mask, labels=y, prob=p, loss=losses
    )
    return p, losses


def compile_case(t, out):
    src = ROOT / ".cache/teacher_dxf_review" / f"test{t}_teacher.json"
    teacher = json.loads(src.read_bytes())
    original = lt.load_input(test=t)
    prepare(t, out / f"base{t}.json", True)
    base = json.loads((out / f"base{t}.json").read_bytes())
    # Local origins and centroids for converting rigid motions into Jagua transforms.
    centroids = [lt.polygon(i["shape"]).centroid for i in base["items"]]
    pairs = [[[] for _ in range(4)] for _ in range(4)]
    raw = []
    distances = [[] for _ in range(4)]
    count = np.zeros((2, 4))
    bounds = []
    features = []
    target = []
    dmaps = []
    mat = []
    ys, xs = np.mgrid[0:N, 0:N].reshape(2, -1)
    for h in sorted(teacher["layouts"], key=lambda a: a["bin"]):
        b = h["bin"]
        board = original["bins"][b]
        hide = lt.polygon(board["shape"])
        shell = sh.Polygon(board["shape"]["data"]["outer"])
        defects = sh.union_all([lt.polygon(z["shape"]) for z in board["zones"]])
        holes = sh.union_all([sh.Polygon(r) for r in board["shape"]["data"]["inner"]])
        x0, y0, x1, y1 = shell.bounds
        bounds.append([x0, y0, x1, y1])
        width = x1 - x0
        height = y1 - y0
        scale = max(width, height)
        dx = width / N
        dy = height / N
        cells = sh.box(
            x0 + xs * dx, y0 + ys * dy, x0 + (xs + 1) * dx, y0 + (ys + 1) * dy
        )
        pts = sh.centroid(cells)
        avail = sh.area(sh.intersection(cells, hide))
        mask = avail / (dx * dy)
        mat.append(mask)
        ds = np.column_stack(
            [sh.distance(pts, g) / scale for g in (shell.boundary, defects, holes)]
        )
        dmaps.append(ds)
        features.append(
            np.column_stack(
                [np.full(len(pts), b), xs / N, ys / N, mask, ds]
                + [
                    sh.area(
                        sh.intersection(
                            cells,
                            sh.union_all(
                                [
                                    lt.polygon(z["shape"])
                                    for z in board["zones"]
                                    if z["quality"] == q
                                ]
                            ),
                        )
                    )
                    / (dx * dy)
                    for q in (1, 2, 3)
                ]
            )
        )
        shapes = []
        nodes = []
        for spot in h["placements"]:
            i = spot["item"]
            a = spot["angle"]
            p = translate(lt.oriented(original["items"][i], a), spot["x"], spot["y"])
            ctr = rotate(centroids[i], a, origin=(0, 0))
            ox, oy = rotate(
                lt.polygon(original["items"][i]["shape"]), a, origin=(0, 0)
            ).bounds[:2]
            xy = complex(spot["x"] - ox + ctr.x, spot["y"] - oy + ctr.y)
            count[b, i] += 1
            raw.append([b, i, a, xy.real, xy.imag])
            distances[i].append(
                [
                    g.distance(p.centroid) / scale
                    for g in (shell.boundary, defects, holes)
                ]
            )
            shapes.append(p)
            nodes.append((i, a, xy))
        shapes = np.array(shapes)
        # Each directed edge records a local offset, rotation and quality of interlock.
        gap = sh.distance(shapes[:, None], shapes[None, :])
        np.fill_diagonal(gap, np.inf)
        for j, (i, a, xy) in enumerate(nodes):
            for k in np.argsort(gap[j])[:4]:
                u, v, pos = nodes[k]
                offset = (pos - xy) * np.exp(-1j * np.deg2rad(a))
                ratio = shapes[j].convex_hull.intersection(
                    shapes[k].convex_hull
                ).area / min(shapes[j].area, shapes[k].area)
                pairs[i][u].append(
                    [offset.real, offset.imag, (v - a) % 360, ratio, gap[j, k] / scale]
                )
        fraction = []
        for i in range(4):
            active = [p for p, node in zip(shapes, nodes) if node[0] == i]
            fraction.append(
                sh.area(sh.intersection(cells, sh.union_all(active)))
                / np.maximum(avail, 1e-8)
            )
        y = np.array(fraction).T
        y = np.column_stack([y, np.maximum(0, 1 - y.sum(1))])
        target.append(y / y.sum(1, keepdims=True))
    x = np.vstack(features)
    y = np.vstack(target)
    mask = np.hstack(mat)
    pred, loss = train(x, y, mask, out / f"gnn{t}.npz")
    fit = np.array([np.mean(z, axis=0) for z in distances])
    sd = np.array([np.std(z, axis=0) for z in distances])
    affinity = np.exp(
        -0.5 * ((np.vstack(dmaps)[:, None, :] - fit) / (sd + 0.035)) ** 2
    ).mean(axis=2)

    def field(pr):
        # Occupied-by-type, preservation of blank area, contour and quality/holes proximity.
        return (
            (0.5 * pr[:, :4] + 0.25 * (1 - pr[:, 4:]) + 0.25 * affinity)
            .reshape(2, N * N, 4)
            .tolist()
        )

    for row in pairs:
        for bucket in row:
            bucket.sort(key=lambda a: a[4] - 0.1 * a[3])
    stats = {
        "test": t,
        "counts": count.tolist(),
        "edges": sum(len(v) for r in pairs for v in r),
        "interlocking": sum(e[3] > 0.02 for r in pairs for v in r for e in v),
        "grid": N,
        "train_loss": loss,
    }
    for mode in "FGHI":
        hints = {"anchors": raw} if mode == "F" else {"pairs": pairs}
        if mode in "HI":
            hints.update(
                bounds=bounds,
                field=field(y if mode == "H" else pred),
                quota=count.tolist(),
                n=N,
            )
        (out / f"{mode}{t}.json").write_text(
            json.dumps(dict(base, **hints)), encoding="utf8"
        )
    (out / f"stats{t}.json").write_text(json.dumps(stats, indent=1), encoding="utf8")
    print(stats, flush=True)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=False)
    for t in (7, 11):
        compile_case(t, out)
