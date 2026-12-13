"""Compare local base and checkout VCF loaders on the #1484 workload.

Run from core in a prepared environment:
    uv run --no-sync python ../scripts/benchmark_vcf_family_genotypes.py \
        --output ../scripts/benchmark_vcf_family_genotypes.json

Fixture construction and loader initialization are outside the timed passes.
Each method alternates base and head five times, with three passes per run.
"""

import argparse
import hashlib
import json
import pathlib
import platform
import random
import shutil
import statistics
import subprocess
import time
import types
from collections import Counter
from importlib.metadata import version
from typing import Any, cast

from gpf.pedigrees.family import Family, Person
from gpf.variants_loaders.vcf.loader import VcfFamiliesGenotypes

REPO = pathlib.Path(__file__).resolve().parents[1]
LOADER_PATH = "core/gpf/variants_loaders/vcf/loader.py"
SEED = 0
FAMILIES = 2_000
DICTIONARIES = 50
RUNS = 5
PASSES = 3


def build_workload() -> tuple[types.SimpleNamespace, list[dict]]:
    """Build real families with diploid, haploid and missing calls."""
    rng = random.Random(SEED)  # ruff: ignore[suspicious-non-cryptographic-random-usage]
    families = {}
    independent = set()
    samples = []
    sizes: dict[int, int] = {3: 0, 4: 0, 5: 0}
    for index in range(FAMILIES):
        size = 3 + index % 3
        sizes[size] += 1
        family_id = f"f{index}"
        mom, dad = f"{family_id}_mom", f"{family_id}_dad"
        persons = [
            Person(
                family_id=family_id, person_id=mom, sample_id=mom,
                sex="F", role="mom", status="unaffected",
            ),
            Person(
                family_id=family_id, person_id=dad, sample_id=dad,
                sex="M", role="dad", status="unaffected",
            ),
        ]
        persons.extend(
            Person(
                family_id=family_id, person_id=f"{family_id}_ch{child}",
                sample_id=f"{family_id}_ch{child}", mom_id=mom, dad_id=dad,
                sex="M", role="prb" if child == 0 else "sib",
                status="affected" if child == 0 else "unaffected",
            )
            for child in range(size - 2)
        )
        families[family_id] = Family.from_persons(persons)
        independent.update((mom, dad))
        samples.extend(person.sample_id for person in persons)
    calls = (
        [(0, 0)] * 90 + [(0, 1)] * 4 + [(1, 1)]
        + [(None, None)] * 3 + [(0, None), (0,)]
    )
    dictionaries = [
        {sample: rng.choice(calls) for sample in samples
         if rng.random() >= 0.02}
        for _ in range(DICTIONARIES)
    ]
    loader = types.SimpleNamespace(
        families=families, independent_persons=independent,
        _fill_missing_value=-1, include_reference_genotypes=False,
        include_unknown_family_genotypes=False,
        include_unknown_person_genotypes=False,
        family_sizes=sizes, people=len(samples), calls=calls,
    )
    return loader, dictionaries


def time_pass(loaders: list, method: str) -> float:
    """Time collection separately from full iterator consumption."""
    start = time.perf_counter()
    if method == "_collect_family_genotype":
        for loader in loaders:
            for family in loader.loader.families.values():
                # pylint: disable=protected-access
                loader._collect_family_genotype(family, -1)  # ruff: ignore[private-member-access]
    else:
        for loader in loaders:
            for _ in loader.family_genotype_iterator():
                pass
    return time.perf_counter() - start


def main() -> None:
    """Alternate local base and head and retain all passes and median ratios."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base", default="origin/stack/1522/16-remove-unused-region-filter",
    )
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.relative_to(REPO)
    git = shutil.which("git")
    assert git is not None
    base_sha = subprocess.check_output(
        [git, "rev-parse", args.base], cwd=REPO, text=True,
    ).strip()
    source = subprocess.check_output(
        [git, "show", f"{base_sha}:{LOADER_PATH}"], cwd=REPO, text=True,
    )
    base = types.ModuleType("vcf_loader_base")
    # Execute the loader source from the local base commit.
    # pylint: disable=exec-used
    exec(  # ruff: ignore[exec-builtin]
        compile(source, f"{base_sha}:{LOADER_PATH}", "exec"), base.__dict__,
    )
    workload, dictionaries = build_workload()
    loaders = {
        side: [cls(cast(Any, workload), calls) for calls in dictionaries]
        for side, cls in (
            ("base", base.VcfFamiliesGenotypes), ("head", VcfFamiliesGenotypes),
        )
    }
    report = {
        "base_ref": args.base, "base_sha": base_sha,
        "base_loader_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "head_loader_sha256": hashlib.sha256(
            (REPO / LOADER_PATH).read_bytes(),
        ).hexdigest(),
        "python": platform.python_version(),
        "packages": {name: version(name) for name in (
            "gpf-core", "gain-core", "numpy",
        )},
        "workload": {
            "seed": SEED, "families": FAMILIES,
            "family_sizes": workload.family_sizes, "people": workload.people,
            "genotype_dictionaries": DICTIONARIES,
            "call_weights": list(Counter(workload.calls).items()),
            "missing_sample_probability": 0.02,
        },
        "method": {
            "runs_per_loader": RUNS, "passes_per_run": PASSES,
            "statistic": "median of per-run minimum seconds",
            "order": "base, head, repeated five times per method",
            "memory_scope": "8 GB agent scope",
            "iterator_flags": "exclude reference, unknown family and person",
        },
        "measurements": {},
    }
    passed = True
    for method in ("_collect_family_genotype", "family_genotype_iterator"):
        runs: dict[str, list[dict]] = {"base": [], "head": []}
        for run in range(RUNS):
            for side, instances in loaders.items():
                passes = [time_pass(instances, method) for _ in range(PASSES)]
                runs[side].append({
                    "run": run + 1, "passes_seconds": passes,
                    "best_seconds": min(passes),
                })
                print(method, side, run + 1, passes, flush=True)
        medians = {
            side: statistics.median(row["best_seconds"] for row in rows)
            for side, rows in runs.items()
        }
        ratio = medians["head"] / medians["base"]
        report["measurements"][method] = {
            "runs": runs, "median_seconds": medians,
            "head_over_base": ratio, "limit": 1.05, "passed": ratio <= 1.05,
        }
        passed &= ratio <= 1.05
        print(f"{method}: head/base={ratio:.4f}", flush=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    if not passed:
        raise SystemExit("The head median exceeded 1.05 times the base median")


if __name__ == "__main__":
    main()
