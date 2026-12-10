"""Run the ten public CLASS01_020 instances corresponding to Table 2, row 1."""
import argparse
import csv
import json
import time
from pathlib import Path
from urllib.request import urlopen

from nesting import solve, verify

REVISION = "b2994e1a12670354008cce02bf48513dfc974a38"
SOURCE = f"https://raw.githubusercontent.com/ktnr/BinPacking2D/{REVISION}/data/input/BPP/CLASS"


def load_instance(folder, index):
    path = folder / f"{index}.json"
    if not path.exists():
        folder.mkdir(exist_ok=True, parents=True)
        with urlopen(f"{SOURCE}/{index}.json", timeout=45) as response:
            raw = response.read()
        data = json.loads(raw)
        if data["Name"] != f"CLASS01_020_{index:02d}":
            raise ValueError("unexpected source instance")
        path.write_bytes(raw)
    data = json.loads(path.read_bytes())
    stock, = data["Objects"]
    items = data["Items"]
    n = sum(item["Demand"] for item in items)
    if (data["Name"], stock["Length"], stock["Height"], n) != (
        f"CLASS01_020_{index:02d}", 10, 10, 20
    ):
        raise ValueError("input does not match the selected benchmark group")
    pieces = [dict(id=str(i), rows=["1" * item["Length"]] * item["Height"],
                   demand=item["Demand"], rotations=[0, 90]) for i, item in enumerate(items)]
    return dict(name=data["Name"], pieces=pieces,
                hides=[dict(id=str(i), rows=["1" * 10] * 10) for i in range(n)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(".cache/class01"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--constructor", choices=("snh1", "snh2"), default="snh1")
    args = parser.parse_args()
    results = []
    for index in range(1, 11):
        data = load_instance(args.cache, index)
        start = time.perf_counter()
        layouts = solve(data, patterns=3, heuristic="ph2", iterations=1, seed=0,
                        constructor=args.constructor)
        seconds = time.perf_counter() - start
        metrics = verify(data, layouts)
        if metrics["unplaced"]:
            raise ValueError(f"incomplete solution for {data['name']}")
        results.append(dict(instance=data["name"], constructor=args.constructor, placed=metrics["placed"],
                            bins=metrics["hides_used"], solve_seconds=round(seconds, 4)))
    with args.output.open("w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=results[0])
        writer.writeheader()
        writer.writerows(results)
    mean_bins = sum(row["bins"] for row in results) / len(results)
    print(f"10 verified instances. Mean bins {mean_bins:.1f}. Paper 6.7. Difference {mean_bins-6.7:+.1f}.")


if __name__ == "__main__":
    main()
