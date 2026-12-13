"""Compare summary variant construction with the local base commit.

Run from core: uv run --no-sync python \
    ../scripts/benchmark_summary_variant_records.py
"""

import argparse
import json
import runpy
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

from gpf.variants import variant as head
from gpf.variants.attributes import TransmissionType


def main() -> None:
    """Alternate base and head on fresh substitution records."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        default="f2820fe168be37eac6723dfb71f7d5f7d2e13781",
    )
    args = parser.parse_args()
    git = shutil.which("git")
    assert git is not None
    source = subprocess.check_output(
        [git, "show", f"{args.base}:core/gpf/variants/variant.py"],
        text=True,
    )
    base = types.ModuleType("gpf.variants.variant_benchmark_base")
    sys.modules[base.__name__] = base
    # Load only the module from the explicitly selected local git ref.
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "variant.py"
        path.write_text(source, encoding="utf-8")
        base.__dict__.update(runpy.run_path(str(path), run_name=base.__name__))

    # Substitution record from test_summary_allele_from_record.make_record.
    record = {
        "chrom": "1",
        "position": 10,
        "reference": "A",
        "alternative": "C",
        "summary_index": 3,
        "allele_index": 1,
    }
    print(f"base: {args.base}")
    print(f"head: {head.__file__}")
    print("100,000 fresh records per run; preparation outside the timer")
    results = {}
    for case, transmission in (
        ("default", None), ("override", TransmissionType.denovo),
    ):
        measurements: dict[str, list[float]] = {"base": [], "head": []}
        for run in range(5):
            for name, module in (("base", base), ("head", head)):
                records = [[record.copy()] for _ in range(100_000)]
                factory = (
                    module.SummaryVariantFactory.summary_variant_from_records
                )
                start = time.perf_counter()
                for fresh in records:
                    factory(fresh, transmission_type=transmission)
                elapsed = time.perf_counter() - start
                measurements[name].append(elapsed)
                print(f"{case} {run + 1} {name}: {elapsed:.9f} s")
        medians = {
            name: statistics.median(values)
            for name, values in measurements.items()
        }
        ratio = medians["head"] / medians["base"]
        results[case] = {
            "seconds": measurements,
            "medians": medians,
            "head_base_ratio": ratio,
            "passes": ratio <= 1.05,
        }
    print(json.dumps(results, indent=2))
    if not all(result["passes"] for result in results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
