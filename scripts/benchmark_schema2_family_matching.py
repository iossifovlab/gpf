"""Compare local base and checkout loaders on the #1483 workload.

Run from core in a prepared environment:
    uv run --no-sync python ../scripts/benchmark_schema2_family_matching.py \
        --output ../scripts/benchmark_schema2_family_matching.json

Fixture construction and loader initialization are outside the timed passes.
Each workload alternates base and head five times, with three passes per run.
"""

import argparse
import hashlib
import json
import logging
import pathlib
import platform
import random
import shutil
import statistics
import subprocess
import tempfile
import time
import types
from importlib.metadata import version

from gain.genomic_resources.repository_factory import (
    build_genomic_resource_repository,
)
from gain.genomic_resources.testing import (
    setup_empty_gene_models,
    setup_genome,
    setup_pedigree,
    setup_vcf,
)
from gain.utils.regions import Region

from gpf.parquet.schema2.loader import ParquetLoader
from gpf.schema2_storage.schema2_layout import load_schema2_dataset_layout
from gpf.testing.import_helpers import vcf_study
from gpf.testing.setup_helpers import setup_gpf_instance

REPO = pathlib.Path(__file__).resolve().parents[1]
LOADER_PATH = "core/gpf/parquet/schema2/loader.py"
SEED = 1483
ROWS = 20_000
RUNS = 5
PASSES = 3


def build_fixture(root: pathlib.Path) -> tuple[pathlib.Path, str]:
    """Import four trios with seeded transmitted genotypes into schema2."""
    genome = setup_genome(
        root / "grr" / "genome" / "chr1.fa",
        ">chr1\n" + "A" * (ROWS * 10 + 100) + "\n",
    )
    genome.close()
    setup_empty_gene_models(root / "grr" / "genes" / "empty.txt")
    grr = build_genomic_resource_repository({
        "id": "family_matching_benchmark",
        "type": "directory",
        "directory": str(root / "grr"),
    })
    instance = setup_gpf_instance(
        root / "instance", grr=grr,
        reference_genome_id="genome", gene_models_id="genes",
    )
    pedigree = ["familyId personId dadId momId sex status role"]
    samples = []
    for family in range(4):
        mom, dad, child = (f"{role}{family}" for role in ("mom", "dad", "ch"))
        samples.extend((mom, dad, child))
        pedigree.extend((
            f"f{family} {mom} 0 0 2 1 mom",
            f"f{family} {dad} 0 0 1 1 dad",
            f"f{family} {child} {dad} {mom} 2 2 prb",
        ))
    ped_path = setup_pedigree(root / "input" / "study.ped", "\n".join(pedigree))
    rows = [
        "##fileformat=VCFv4.2",
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        f"##contig=<ID=chr1,length={ROWS * 10 + 100}>",
        "#CHROM POS ID REF ALT QUAL FILTER INFO FORMAT " + " ".join(samples),
    ]
    # Reproducible fixture data, without cryptographic use.
    rng = random.Random(SEED)  # ruff: ignore[suspicious-non-cryptographic-random-usage]
    for row in range(1, ROWS + 1):
        multiallelic = row % 5 == 0
        alternative = "C,G" if multiallelic else "C"
        genotypes = []
        for _ in range(4):
            mom_alt = rng.randint(1, 2) if multiallelic else 1
            dad_alt = rng.randint(1, 2) if multiallelic else 1
            child_gt = rng.choice((f"0/{mom_alt}", f"{dad_alt}/0"))
            genotypes.extend((f"0/{mom_alt}", f"0/{dad_alt}", child_gt))
        rows.append(
            f"chr1 {row * 10} . A {alternative} . PASS . GT "
            + " ".join(genotypes),
        )
    vcf_path = setup_vcf(root / "input" / "study.vcf.gz", "\n".join(rows))
    vcf_digest = hashlib.sha256(
        vcf_path.with_suffix("").read_bytes(),
    ).hexdigest()
    try:
        vcf_study(
            root, "timing", ped_path, [vcf_path], gpf_instance=instance,
            project_config_update={
                "partition_description": {
                    "region_bin": {
                        "chromosomes": ["chr1"], "region_length": 50_000,
                    },
                    "family_bin": {"family_bin_size": 2},
                },
            },
            project_config_overwrite={
                "destination": {"storage_type": "schema2"},
            },
        )
    finally:
        instance.shutdown()
    return root / "work_dir" / "timing", vcf_digest


def time_pass(
    loader: ParquetLoader, region: Region | None,
) -> tuple[float, int, int]:
    """Fully consume both summary and family variants without retaining them."""
    summary_count = family_count = 0
    start = time.perf_counter()
    for _, families in loader.fetch_variants(region):
        summary_count += 1
        family_count += len(families)
    return time.perf_counter() - start, summary_count, family_count


def main() -> None:
    """Build once, alternate loaders, and save every pass and both ratios."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base", default="origin/stack/1522/01-protect-input-study",
    )
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.relative_to(REPO)
    logging.basicConfig(level=logging.WARNING)

    git = shutil.which("git")
    assert git is not None
    base_sha = subprocess.check_output(
        [git, "rev-parse", args.base], cwd=REPO, text=True,
    ).strip()
    source = subprocess.check_output(
        [git, "show", f"{base_sha}:{LOADER_PATH}"], cwd=REPO, text=True,
    )
    base_module = types.ModuleType("schema2_loader_base")
    # Execute only the local base source required by the comparison.
    # pylint: disable=exec-used
    exec(  # ruff: ignore[exec-builtin]
        compile(source, f"{base_sha}:{LOADER_PATH}", "exec"),
        base_module.__dict__,
    )
    scratch = REPO / ".tmp"
    scratch.mkdir(exist_ok=True)
    root = pathlib.Path(
        tempfile.mkdtemp(prefix="family-matching-", dir=scratch),
    )
    study_dir, vcf_digest = build_fixture(root)
    layout = load_schema2_dataset_layout(str(study_dir))
    loaders = {
        "base": base_module.ParquetLoader(layout),
        "head": ParquetLoader(layout),
    }
    report = {
        "base_ref": args.base,
        "base_sha": base_sha,
        "base_loader_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "head_loader_sha256": hashlib.sha256(
            (REPO / LOADER_PATH).read_bytes(),
        ).hexdigest(),
        "python": platform.python_version(),
        "packages": {name: version(name) for name in (
            "gpf-core", "gain-core", "pyarrow", "numpy",
        )},
        "fixture": {
            "path": str(root.relative_to(REPO)),
            "seed": SEED, "trios": 4, "vcf_rows": ROWS,
            "vcf_sha256": vcf_digest,
            "position_step": 10, "two_alternatives_every": 5,
            "region_bin_length": 50_000, "family_bin_size": 2,
        },
        "method": {
            "runs_per_loader": RUNS, "passes_per_run": PASSES,
            "statistic": "median of per-run minimum seconds",
            "order": "base, head, repeated five times per workload",
            "timed": "fetch_variants iteration including deserialization",
            "memory_scope": "8 GB agent scope",
        },
        "measurements": {},
    }
    passed = True
    for name, region, expected_summaries in (
        ("full", None, ROWS),
        ("chr1:40000-160000", Region("chr1", 40_000, 160_000), 12_001),
    ):
        runs: dict[str, list[dict]] = {"base": [], "head": []}
        for run in range(RUNS):
            for side, loader in loaders.items():
                passes = []
                for _ in range(PASSES):
                    seconds, summaries, families = time_pass(loader, region)
                    assert summaries == expected_summaries, (name, summaries)
                    assert families == expected_summaries * 4, (name, families)
                    passes.append(seconds)
                best = min(passes)
                runs[side].append({
                    "run": run + 1, "passes_seconds": passes,
                    "best_seconds": best, "summaries": summaries,
                    "families": families,
                })
                print(
                    f"{name} run {run + 1} {side}: {passes}, best={best}",
                    flush=True,
                )
        medians = {
            side: statistics.median(run["best_seconds"] for run in values)
            for side, values in runs.items()
        }
        ratio = medians["head"] / medians["base"]
        report["measurements"][name] = {
            "runs": runs, "median_seconds": medians,
            "head_over_base": ratio, "limit": 1.05, "passed": ratio <= 1.05,
        }
        passed = passed and ratio <= 1.05
        print(f"{name} medians={medians}, head/base={ratio:.6f}", flush=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"All measurements: {output}", flush=True)
    if not passed:
        raise SystemExit("The head median exceeded 1.05 times the base median")


if __name__ == "__main__":
    main()
