"""Compare complete transmitted DAE iterations against an exported local base.

Export the base's core tree under .timing, then run from core:
    uv run --no-sync python ../scripts/benchmark_dae_transmitted.py \
        --base-core ../.timing/<export>/core \
        --base-ref 5dce57ae303a370add755efc8388487052df4692 \
        --output ../scripts/benchmark_dae_transmitted.json

Each side uses the committed dae_import fixture and an absolute instance path.
Fixture setup and the initial check of 15 rows are outside the timed operation.
"""

import argparse
import importlib
import json
import logging
import pathlib
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from importlib.metadata import version

REPO = pathlib.Path(__file__).resolve().parents[1]
BASE = "5dce57ae303a370add755efc8388487052df4692"
ITERATIONS = 2_000
RUNS = 5


def worker(core: pathlib.Path, root: pathlib.Path) -> dict:
    """Measure one side in a fresh interpreter with an explicit core path."""
    sys.path.insert(0, str(core))
    modules = {
        name: importlib.import_module(name) for name in (
            "gpf.testing.alla_import",
            "gpf.pedigrees.loader",
            "gpf.variants_loaders.dae.loader",
        )
    }
    paths = {}
    for name, module in modules.items():
        path = module.__file__
        assert path is not None
        print(f"{name}: {path}", flush=True)
        assert pathlib.Path(path).is_relative_to(core), path
        paths[name] = pathlib.Path(path).relative_to(REPO).as_posix()
    instance = modules["gpf.testing.alla_import"].alla_gpf(root / "instance")
    fixture = REPO / "core/tests/small/import_tools/resources/dae_import"
    families = modules["gpf.pedigrees.loader"].FamiliesLoader(
        str(fixture / "transmission.families.txt"),
        ped_file_format="simple",
    ).load()
    loader = modules["gpf.variants_loaders.dae.loader"].DaeTransmittedLoader(
        families, str(fixture / "transmission.txt.gz"),
        genome=instance.reference_genome,
    )
    try:
        assert len(list(loader.full_variants_iterator())) == 15
        start = time.perf_counter()
        for _ in range(ITERATIONS):
            list(loader.full_variants_iterator())
        seconds = time.perf_counter() - start
    finally:
        loader.close()
        instance.shutdown()
    print(f"{ITERATIONS} complete iterations: {seconds:.9f} s", flush=True)
    return {"seconds": seconds, "module_paths": paths, "checked_rows": 15}


def main() -> None:
    """Alternate five base and head measurements in the same environment."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-core", type=pathlib.Path)
    parser.add_argument("--base-ref", default=BASE)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--worker-core", type=pathlib.Path)
    parser.add_argument("--worker-root", type=pathlib.Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    output = args.output.resolve()
    output.relative_to(REPO)
    if args.worker_core is not None:
        result = worker(args.worker_core.resolve(), args.worker_root.resolve())
        output.write_text(json.dumps(result, indent=2) + "\n")
        return

    base_core = args.base_core.resolve()
    base_core.relative_to(REPO / ".timing")
    git = shutil.which("git")
    uv = shutil.which("uv")
    assert git is not None
    assert uv is not None
    base_sha = subprocess.check_output(
        [git, "rev-parse", "--verify", f"{args.base_ref}^{{commit}}"],
        cwd=REPO, text=True,
    ).strip()
    scratch = REPO / ".timing"
    scratch.mkdir(exist_ok=True)
    root = pathlib.Path(tempfile.mkdtemp(prefix="dae-benchmark-", dir=scratch))
    runs: dict[str, list[dict]] = {"base": [], "head": []}
    for run in range(RUNS):
        for side, core in (("base", base_core), ("head", REPO / "core")):
            run_root = root / f"{side}-{run + 1}"
            run_root.mkdir()
            run_output = run_root / "measurement.json"
            subprocess.run([
                uv, "run", "--no-sync", "python", str(pathlib.Path(__file__)),
                "--worker-core", str(core),
                "--worker-root", str(run_root),
                "--output", str(run_output),
            ], cwd=REPO / "core", check=True)
            runs[side].append(json.loads(run_output.read_text()))
    medians = {
        side: statistics.median(run["seconds"] for run in values)
        for side, values in runs.items()
    }
    ratio = medians["head"] / medians["base"]
    report = {
        "base_ref": args.base_ref, "base_sha": base_sha,
        "iterations_per_run": ITERATIONS, "runs_per_side": RUNS,
        "operation": "complete full_variants_iterator including TOOMANY",
        "order": "base, head, repeated five times",
        "memory_scope": "8 GB agent scope",
        "packages": {name: version(name) for name in (
            "gain-core", "numpy", "pysam",
        )},
        "runs": runs, "median_seconds": medians,
        "head_over_base": ratio, "limit": 1.05, "passed": ratio <= 1.05,
    }
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"medians={medians}, head/base={ratio:.6f}", flush=True)
    if ratio > 1.05:
        raise SystemExit("The head median exceeded 1.05 times the base median")


if __name__ == "__main__":
    main()
