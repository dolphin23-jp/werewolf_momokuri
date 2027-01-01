"""Run a reproducible FO tournament. Results never overwrite shipped weights."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from momokuri.evolution import train


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=33001)
    parser.add_argument("--generations", type=int, default=3)
    parser.add_argument("--size", type=int, default=3)
    parser.add_argument("--deals", type=int, default=24)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.jobs) as pool:
        result = train(seed=args.seed, generations=args.generations, size=args.size,
                       deals=args.deals, mapper=pool.map)
    args.json.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(result["champion"], result["validation"]["matrix"])


if __name__ == "__main__":
    main()
