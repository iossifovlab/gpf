"""Check that DuckDB files written by gpf move between DuckDB majors.

The `gpf-duckdb-compat` job (`Jenkinsfile.duckdb-compat`, gpf#1662)
runs this script with the python of a conda env that holds gpf from
the dev channel. The script has three commands:

- `check-version --major N` fails when the major version of the
  installed DuckDB is not N.
- `write --out DIR` writes a small pheno database and a small gene
  profile database with gpf. The pheno database comes from the pheno
  fixtures of the repo, `core/tests/small/pheno/fixtures`. The gene
  profile comes from the `gp_config` and `sample_gp` fixtures of
  `core/tests/small/gene_profiles/conftest.py`. A file
  `writer.json` records the DuckDB version of the writer.
- `read --in DIR --written-by-major N` reads the files of `write`
  with gpf and compares the values with the expected values. It fails
  on a difference.
- `record-build --env-list FILE --channel-list FILE --out DIR` fails
  when the env holds a `gpf-core` that is not the newest build of the
  channel. Then the command records the `gpf-core` and `gain-core` of
  the env in `DIR/build.json`, and their match specs in
  `DIR/specs.txt`. FILE of `--env-list` is the output of
  `micromamba list --json`. FILE of `--channel-list` is the output of
  `micromamba search --json gpf-core`.
- `check-build --env-list FILE --expected DIR` fails when the
  `gpf-core` or the `gain-core` of the env differs from the record of
  `record-build`.

Run the script from the root of the repo, so that it finds the
fixtures. The script imports gpf from the environment, not from the
checkout.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import duckdb

from gpf.gene_profile.db import GeneProfileDB, GeneProfileDBWriter
from gpf.gene_profile.statistic import GPStatistic
from gpf.pheno.common import DestinationConfig, PhenoImportConfig
from gpf.pheno.pheno_data import PhenotypeStudy
from gpf.pheno.pheno_import import import_pheno_data
from gpf.utils.duckdb_connect import duckdb_connect

REPO_ROOT = Path(__file__).resolve().parents[1]
PHENO_FIXTURES = REPO_ROOT / "core" / "tests" / "small" / "pheno" / "fixtures"
PEDIGREE = PHENO_FIXTURES / "pedigree_data" / "fake_pheno.ped"
INSTRUMENT = PHENO_FIXTURES / "instruments" / "i1.csv"
PERSON_COLUMN = "personId"

PHENO_ID = "compat"
CONTINUOUS_MEASURES = ["age", "iq", "m1"]
CATEGORICAL_MEASURES = ["m5"]
MEASURES = CONTINUOUS_MEASURES + CATEGORICAL_MEASURES

# DuckDB 1.0 and later write this tag for the storage version v1.0.0.
STORAGE_VERSION = "v1.0.0+"

# The `gp_config` and `sample_gp` fixtures of
# core/tests/small/gene_profiles/conftest.py.
GP_CONFIG: dict[str, Any] = {
    "gene_sets": [
        {
            "category": "relevant_gene_sets",
            "display_name": "Relevant Gene Sets",
            "sets": [
                {"set_id": "CHD8 target genes", "collection_id": "main"},
                {"set_id": "FMRP Darnell", "collection_id": "main"},
            ],
        },
    ],
    "gene_scores": [
        {
            "category": "protection_scores",
            "display_name": "Protection scores",
            "scores": [
                {"score_name": "SFARI gene score", "format": "%s"},
                {"score_name": "RVIS_rank", "format": "%s"},
                {"score_name": "RVIS", "format": "%s"},
            ],
        },
        {
            "category": "autism_scores",
            "display_name": "Autism scores",
            "scores": [
                {"score_name": "SFARI gene score", "format": "%s"},
                {"score_name": "RVIS_rank", "format": "%s"},
                {"score_name": "RVIS", "format": "%s"},
            ],
        },
    ],
    "datasets": {
        "iossifov_2014": {
            "statistics": [
                {
                    "id": "denovo_noncoding",
                    "display_name": "Noncoding",
                    "effects": ["noncoding"],
                    "category": "denovo",
                },
                {
                    "id": "denovo_missense",
                    "display_name": "Missense",
                    "effects": ["missense"],
                    "category": "denovo",
                },
            ],
            "person_sets": [
                {"set_name": "autism", "collection_name": "phenotype"},
                {"set_name": "unaffected", "collection_name": "phenotype"},
            ],
        },
    },
}
GP_SYMBOL = "CHD8"
GP_GENE_SETS = ["main_CHD8 target genes"]
GP_SCORES: dict[str, dict[str, float]] = {
    "protection_scores": {
        "SFARI gene score": 1, "RVIS_rank": 193.0, "RVIS": -2.34,
    },
    "autism_scores": {
        "SFARI gene score": 1, "RVIS_rank": 193.0, "RVIS": -2.34,
    },
}
GP_COUNTS: dict[str, dict[str, dict[str, int]]] = {
    "autism": {
        "denovo_noncoding": {"count": 53, "rate": 1},
        "denovo_missense": {"count": 21, "rate": 2},
    },
    "unaffected": {
        "denovo_noncoding": {"count": 43, "rate": 3},
        "denovo_missense": {"count": 51, "rate": 4},
    },
}


class CompatError(Exception):
    """A check found a difference."""


def major_of(version: str) -> int:
    return int(version.split(".", 1)[0])


def check_version(major: int) -> None:
    print(f"DuckDB {duckdb.__version__} in {sys.executable}")
    if major_of(duckdb.__version__) != major:
        raise CompatError(
            f"expected DuckDB {major}.x, found {duckdb.__version__}")


def write(out_dir: Path) -> None:
    """Write the pheno database and the gene profile database."""
    out_dir.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as work_dir:
        import_pheno_data(PhenoImportConfig(
            id=PHENO_ID,
            input_dir=str(PHENO_FIXTURES),
            work_dir=work_dir,
            instrument_files=[str(INSTRUMENT)],
            pedigree=str(PEDIGREE),
            person_column=PERSON_COLUMN,
            destination=DestinationConfig(storage_dir=str(out_dir / "pheno")),
        ))

    writer = GeneProfileDBWriter(GP_CONFIG, str(gpdb_path(out_dir)))
    variant_counts: dict[str, int] = {}
    for set_name, stats in GP_COUNTS.items():
        for stat_id, values in stats.items():
            prefix = f"iossifov_2014_{set_name}_{stat_id}"
            variant_counts[prefix] = values["count"]
            variant_counts[f"{prefix}_rate"] = values["rate"]
    writer.insert_gp(GPStatistic(
        GP_SYMBOL, GP_GENE_SETS, GP_SCORES, variant_counts))

    (out_dir / "writer.json").write_text(
        json.dumps({"duckdb": duckdb.__version__}) + "\n")
    print(f"wrote {out_dir} with DuckDB {duckdb.__version__}")


def pheno_db_path(in_dir: Path) -> Path:
    return in_dir / "pheno" / PHENO_ID / f"{PHENO_ID}.db"


def gpdb_path(in_dir: Path) -> Path:
    return in_dir / "gpdb.duckdb"


def storage_version(dbfile: Path) -> str:
    """Return the `storage_version` tag of a DuckDB database file."""
    with duckdb_connect(dbfile, read_only=True) as connection:
        row = connection.execute(
            "SELECT tags['storage_version'] FROM duckdb_databases() "
            "WHERE path = ?",
            [str(dbfile)],
        ).fetchone()
    if row is None:
        raise CompatError(f"no database with the path {dbfile}")
    return str(row[0])


def expected_pheno_values() -> dict[str, dict[str, str]]:
    """Return the values of the instrument fixture, by person."""
    with INSTRUMENT.open(newline="") as infile:
        return {
            row[PERSON_COLUMN]: row for row in csv.DictReader(infile)
        }


def is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def compare_pheno(dbfile: Path) -> list[str]:
    """Compare the measure values of the pheno database with the fixture."""
    expected = expected_pheno_values()
    measures = [f"i1.{m}" for m in MEASURES]
    study = PhenotypeStudy(PHENO_ID, str(dbfile))
    try:
        rows = {
            row["person_id"]: row
            for row in study.get_people_measure_values(measures)
        }
    finally:
        study.close()

    errors = []
    if set(rows) != set(expected):
        errors.append(
            f"pheno: {len(rows)} people read, {len(expected)} expected")
    for person_id, row in rows.items():
        want = expected.get(person_id, {})
        for name in MEASURES:
            got, raw = row.get(f"i1.{name}"), want.get(name, "")
            if not same_value(got, raw, continuous=name in CONTINUOUS_MEASURES):
                errors.append(
                    f"pheno {person_id} i1.{name}: {got!r} != {raw!r}")
    print(f"pheno: compared {len(rows)} people x {len(measures)} measures")
    return errors


def same_value(got: Any, raw: str, *, continuous: bool) -> bool:
    """Tell if a value read through gpf equals a raw value of the CSV."""
    if raw == "" or is_missing(got):
        return raw == "" and is_missing(got)
    if continuous:
        # The pheno database stores a continuous value as a 32-bit float.
        return math.isclose(float(got), float(raw), rel_tol=1e-6)
    return bool(got == raw)


def compare_gene_profile(dbfile: Path) -> list[str]:
    """Compare the gene profile of the database with the fixture."""
    gp = GeneProfileDB(GP_CONFIG, str(dbfile)).get_gp(GP_SYMBOL)
    if gp is None:
        return [f"gene profile: no {GP_SYMBOL}"]
    errors = []
    if gp.gene_sets != GP_GENE_SETS:
        errors.append(f"gene profile gene sets: {gp.gene_sets!r}")
    for category, scores in GP_SCORES.items():
        for score_id, value in scores.items():
            got = gp.gene_scores[category][score_id]["value"]
            # The gene profile table stores a score as a 32-bit float.
            if is_missing(got) or not math.isclose(got, value, rel_tol=1e-6):
                errors.append(
                    f"gene profile {category} {score_id}: {got!r} != {value}")
    counts = gp.variant_counts["iossifov_2014"]
    if counts != GP_COUNTS:
        errors.append(f"gene profile variant counts: {counts!r}")
    print(f"gene profile: compared {GP_SYMBOL}")
    return errors


def read(in_dir: Path, written_by_major: int) -> None:
    """Read the files of `write` and compare them with the fixtures."""
    writer = json.loads((in_dir / "writer.json").read_text())
    print(f"files of DuckDB {writer['duckdb']}, "
          f"read with DuckDB {duckdb.__version__}")
    errors = []
    if major_of(writer["duckdb"]) != written_by_major:
        errors.append(
            f"expected files of DuckDB {written_by_major}.x, "
            f"found files of DuckDB {writer['duckdb']}")

    # Read copies: gpf can open a file for write, and the stashed files
    # stay as the writer left them.
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp, "files")
        shutil.copytree(in_dir, copy)
        for dbfile in (pheno_db_path(copy), gpdb_path(copy)):
            version = storage_version(dbfile)
            if version != STORAGE_VERSION:
                errors.append(
                    f"{dbfile.name}: storage version {version}, "
                    f"expected {STORAGE_VERSION}")
        errors.extend(compare_pheno(pheno_db_path(copy)))
        errors.extend(compare_gene_profile(gpdb_path(copy)))

    if errors:
        raise CompatError("\n".join(errors))
    print("read check passed")


BUILD_PACKAGES = ("gpf-core", "gain-core")


def installed_builds(env_list: Path) -> dict[str, dict[str, str]]:
    """Return the version and the build of each package of BUILD_PACKAGES.

    `env_list` is the output of `micromamba list --json`.
    """
    packages = {
        pkg["name"]: pkg for pkg in json.loads(env_list.read_text())
    }
    builds = {}
    for name in BUILD_PACKAGES:
        if name not in packages:
            raise CompatError(f"the env holds no {name}")
        pkg = packages[name]
        builds[name] = {
            "version": str(pkg["version"]),
            "build": str(pkg["build_string"]),
        }
    return builds


def newest_channel_build(channel_list: Path) -> dict[str, str]:
    """Return the newest `gpf-core` of the channel, by build timestamp.

    `channel_list` is the output of `micromamba search --json gpf-core`.
    """
    pkgs = [
        pkg for pkg in json.loads(channel_list.read_text())["result"]["pkgs"]
        if pkg["name"] == "gpf-core"
    ]
    if not pkgs:
        raise CompatError("the channel holds no gpf-core")
    newest = max(pkgs, key=lambda pkg: int(pkg.get("timestamp", 0)))
    return {
        "version": str(newest["version"]),
        "build": str(newest["build_string"]),
    }


def record_build(env_list: Path, channel_list: Path, out_dir: Path) -> None:
    """Record the builds of the env. Fail on an older `gpf-core`.

    An older `gpf-core` means that the solver could not install the
    newest one, so the job must not go on with the older one.
    """
    builds = installed_builds(env_list)
    newest = newest_channel_build(channel_list)
    print(f"installed: {builds}, newest gpf-core of the channel: {newest}")
    if builds["gpf-core"] != newest:
        raise CompatError(
            f"the env holds gpf-core {builds['gpf-core']}, "
            f"the newest build of the channel is {newest}")
    out_dir.mkdir(parents=True, exist_ok=False)
    (out_dir / "build.json").write_text(json.dumps(builds) + "\n")
    specs = " ".join(
        f"{name}=={build['version']}" for name, build in builds.items())
    (out_dir / "specs.txt").write_text(specs + "\n")
    print(f"recorded {specs}")


def check_build(env_list: Path, expected_dir: Path) -> None:
    """Fail when the builds of the env differ from the recorded builds."""
    builds = installed_builds(env_list)
    expected = json.loads((expected_dir / "build.json").read_text())
    print(f"installed: {builds}, recorded: {expected}")
    if builds != expected:
        raise CompatError(
            f"the env holds {builds}, stage 1 recorded {expected}")


def main(argv: list[str] | None = None) -> int:
    """Run one command of the check. Return 1 when a check fails."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n", maxsplit=1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    version_parser = commands.add_parser("check-version")
    version_parser.add_argument("--major", type=int, required=True)
    write_parser = commands.add_parser("write")
    write_parser.add_argument("--out", type=Path, required=True)
    read_parser = commands.add_parser("read")
    read_parser.add_argument("--in", dest="in_dir", type=Path, required=True)
    read_parser.add_argument("--written-by-major", type=int, required=True)
    record_parser = commands.add_parser("record-build")
    record_parser.add_argument("--env-list", type=Path, required=True)
    record_parser.add_argument("--channel-list", type=Path, required=True)
    record_parser.add_argument("--out", type=Path, required=True)
    check_build_parser = commands.add_parser("check-build")
    check_build_parser.add_argument("--env-list", type=Path, required=True)
    check_build_parser.add_argument("--expected", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "check-version":
            check_version(args.major)
        elif args.command == "write":
            write(args.out)
        elif args.command == "record-build":
            record_build(args.env_list, args.channel_list, args.out)
        elif args.command == "check-build":
            check_build(args.env_list, args.expected)
        else:
            read(args.in_dir, args.written_by_major)
    except CompatError as error:
        print(f"FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
