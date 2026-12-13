"""Time fixed variant pairs against an exported or working core tree."""

import argparse
import importlib
import itertools
import json
import sys
import timeit
from pathlib import Path


def main() -> None:
    """Print module paths and separate times for 150,000 comparisons."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("core", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.core.resolve()))
    factory_module = importlib.import_module(
        "tests.small.variants.test_summary_variant_ordering",
    )
    variant_module = importlib.import_module("gpf.variants.variant")
    print(f"factory: {factory_module.__file__}")
    print(f"variants: {variant_module.__file__}")
    make = factory_module.make_variant
    pairs = [
        (make("chr1", 1), make("chr1", 2)),
        (make("chr2", 900), make("chr10", 10)),
        (make("chr1", 1), make("chr1", 1, alternative="G")),
    ]
    times = {}
    for operation in ("<", ">"):
        times[operation] = timeit.timeit(
            f"first, second = next(pairs); first {operation} second",
            globals={"pairs": itertools.cycle(pairs)},
            number=150_000,
        )
    print(json.dumps(times))


if __name__ == "__main__":
    main()
