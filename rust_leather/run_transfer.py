"""Run and verify the F-I series. Keep teacher-derived inputs in local cache."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from audit import audit
from learn import compile_case
from prepare import ROOT


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(mode, t, args):
    path = args.output / f"{mode}{t}"
    src = args.features / f"{mode}{t}.json"
    binary = (
        ROOT
        / ".cache/rust-target/release"
        / ("transfer.exe" if os.name == "nt" else "transfer")
    )
    with path.with_suffix(".log").open("x") as log:
        subprocess.run(
            [
                str(binary),
                str(src),
                str(t),
                mode,
                str(args.budget),
                str(args.seed),
                str(path),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            env=dict(os.environ, RAYON_NUM_THREADS="1"),
            check=True,
        )
    print(mode, t, (path / "stop.json").read_text(), flush=True)
    return path


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--features", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--budget", type=float, default=300)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--seed", type=int, default=3407)
    args = p.parse_args()
    if not args.features.exists():
        args.features.mkdir(parents=True)
        for t in [7, 11]:
            compile_case(t, args.features)
    args.output.mkdir(parents=True, exist_ok=False)
    tasks = [(mode, t) for mode in "FGHI" for t in [7, 11]]
    files = [args.features / f"{m}{t}.json" for m, t in tasks] + [
        ROOT / "rust_leather/src/bin/transfer.rs",
        ROOT / "rust_leather/learn.py",
        ROOT
        / ".cache/rust-target/release"
        / ("transfer.exe" if os.name == "nt" else "transfer"),
    ]
    (args.output / "run_config.json").write_text(
        json.dumps(
            {"argv": sys.argv, "hashes": {f.name: digest(f) for f in files}}, indent=1
        ),
        encoding="utf8",
    )
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        paths = list(pool.map(lambda job: run(*job, args), tasks))
    for path in paths:
        audit(path)
