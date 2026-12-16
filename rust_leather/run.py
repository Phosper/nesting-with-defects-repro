"""Run matched B/C/D searches on Test 7 and 11. Never overwrite an existing run."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from audit import audit
from prepare import ROOT, prepare


def run(job):
    t, mode = job
    dest = out / f"{mode}{t}"
    src = out / f"input_{mode}{t}.json"
    prepare(t, src, mode == "D")
    cmd = [
        str(binary),
        str(src),
        str(t),
        mode,
        str(args.budget),
        str(args.seed),
        str(dest),
    ]
    with (out / f"{mode}{t}.log").open("x") as log:
        subprocess.run(
            cmd,
            check=True,
            env=dict(os.environ, RAYON_NUM_THREADS="1"),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--budget", type=float, default=300)
    p.add_argument("--seed", type=int, default=3407)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--tests", nargs="+", choices=[7, 11], type=int, default=[7, 11])
    p.add_argument(
        "--modes", nargs="+", choices=["B", "C", "D"], default=["B", "C", "D"]
    )
    args = p.parse_args()
    binary = (
        ROOT
        / ".cache/rust-target/release"
        / ("hide-search.exe" if os.name == "nt" else "hide-search")
    )
    out = args.output.resolve()
    out.mkdir(exist_ok=False, parents=True)
    (out / "build.json").write_text(
        json.dumps(
            {
                "sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                "jobs": args.jobs,
                "argv": sys.argv,
                "jagua": subprocess.check_output(
                    ["git", "-C", str(ROOT / ".cache/jagua-rs"), "rev-parse", "HEAD"],
                    text=True,
                ).strip(),
            },
            indent=1,
        ),
        encoding="utf8",
    )
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        paths = list(pool.map(run, [(t, m) for m in args.modes for t in args.tests]))
    for d in paths:
        audit(d)
