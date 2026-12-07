# pylint: disable=W0621,C0114,C0116,W0212,W0613

from collections.abc import Iterator
from pathlib import Path

import pytest
from gain.genomic_resources.testing import setup_pedigree, setup_vcf
from gain.utils.regions import Region
from pytest_mock import MockerFixture
from sqlglot import parse_one

from gpf.duckdb_storage.duckdb2_variants import DuckDb2Runner
from gpf.duckdb_storage.duckdb_genotype_storage import DuckDbStorage
from gpf.duckdb_storage.duckdb_storage_config import DuckDbConf
from gpf.duckdb_storage.duckdb_variants import DuckDbRunner
from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import vcf_study


def test_legacy_runner_stops_fetching_after_cancellation(
    mocker: MockerFixture,
) -> None:
    connection = mocker.MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(1,), (2,), None]
    cursor.execute.return_value.fetchall.return_value = [(1,), (2,)]

    def cancel_after_first_row(_record: tuple[int]) -> None:
        runner.close()

    runner = DuckDbRunner(connection, "SELECT 1", cancel_after_first_row)

    runner.run()

    cursor.fetchone.assert_called_once_with()
    cursor.execute.return_value.fetchall.assert_not_called()


@pytest.fixture
def binned_multiallelic_study(tmp_path: Path) -> Iterator[GenotypeData]:
    storage = DuckDbStorage(DuckDbConf.model_validate({
        "id": "duckdb",
        "storage_type": "duckdb",
        "db": "storage.db",
        "base_dir": str(tmp_path),
    }))
    pedigree = setup_pedigree(
        tmp_path / "input.ped",
        """
        familyId personId dadId momId sex status role
        f1       p1       0     0     2   2      prb
        """)
    # One summary supplies enough SQL rows to exhaust the overfetch cap.
    alternates = ",".join("G" + "A" * size for size in range(1, 41))
    vcf = setup_vcf(
        tmp_path / "input.vcf.gz",
        f"""
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT p1
        foo    13  .  G   {alternates} . . . GT     0/1
        foo    14  .  C   T   .    .      .    GT     0/1
        foo    24  .  A   T   .    .      .    GT     0/1
        """)
    instance = foobar_gpf(tmp_path, storage)
    try:
        yield vcf_study(
            tmp_path, "binned_multiallelic", pedigree, [vcf],
            gpf_instance=instance,
            project_config_update={
                "partition_description": {
                    "region_bin": {"chromosomes": ["foo"], "region_length": 10},
                },
            },
        )
    finally:
        instance.shutdown()


def test_summary_limit_preserves_order_across_region_batches(
    binned_multiallelic_study: GenotypeData,
) -> None:
    variants = list(binned_multiallelic_study.query_summary_variants(limit=2))

    assert [variant.position for variant in variants] == [13, 14]


def test_summary_limit_stops_reading_later_region_batches(
    binned_multiallelic_study: GenotypeData, mocker: MockerFixture,
) -> None:
    create_runner = mocker.spy(DuckDbStorage, "create_summary_runner")
    list(binned_multiallelic_study.query_summary_variants())
    full_scan = create_runner.spy_return

    variants = list(binned_multiallelic_study.query_summary_variants(limit=1))

    assert [variant.position for variant in variants] == [13]
    limited_scan = create_runner.spy_return
    limited_scan._future.result(timeout=5)
    assert limited_scan._raw_rows_read < full_scan._raw_rows_read


@pytest.mark.parametrize(("regions", "expected_positions"), [
    (None, [13, 14, 24]),
    ([Region("foo", 14, 14)], [14]),
])
def test_short_summary_query_does_not_repeat_the_scan(
    binned_multiallelic_study: GenotypeData, mocker: MockerFixture,
    regions: list[Region] | None, expected_positions: list[int],
) -> None:
    create_runner = mocker.spy(DuckDbStorage, "create_summary_runner")

    variants = list(binned_multiallelic_study.query_summary_variants(
        regions=regions, limit=4))

    positions = sorted(variant.position for variant in variants)
    assert positions == expected_positions
    assert create_runner.call_count == 1


def test_summary_limit_recovers_missing_results_from_single_batch(
    binned_multiallelic_study: GenotypeData,
) -> None:
    # An explicit region uses one batch, with all three summaries eligible.
    regions = [Region("foo", 13, 24)]

    variants = list(binned_multiallelic_study.query_summary_variants(
        regions=regions, limit=3))

    assert sorted(variant.position for variant in variants) == [13, 14, 24]


def test_imported_study(imported_study: GenotypeData) -> None:
    assert imported_study is not None


def test_imported_study_family_variants(imported_study: GenotypeData) -> None:
    vs = list(imported_study.query_variants())

    assert len(vs) == 2


def test_imported_study_summary_variants(imported_study: GenotypeData) -> None:
    vs = list(imported_study.query_summary_variants())

    assert len(vs) == 2


@pytest.mark.parametrize(("limit", "expected_count"), [
    (1, 1), (2**63 - 1, 2),
])
def test_imported_study_summary_query_applies_output_limit(
    imported_study: GenotypeData, limit: int, expected_count: int,
) -> None:
    variants = list(imported_study.query_summary_variants(limit=limit))

    assert len(variants) == expected_count


def test_capped_study_summary_query_avoids_an_uncapped_scan(
    imported_study: GenotypeData, duckdb_storage_fixture: GenotypeStorage,
    mocker: MockerFixture,
) -> None:
    create_runner = mocker.spy(duckdb_storage_fixture, "create_summary_runner")

    variants = list(imported_study.query_summary_variants(limit=1))

    assert len(variants) == 1
    assert create_runner.call_count == 1
    runner = create_runner.spy_return
    assert isinstance(runner, (DuckDb2Runner, DuckDbRunner))
    queries = (
        [runner.query] if isinstance(runner, DuckDbRunner) else runner.query
    )
    assert len(queries) == 1
    assert parse_one(queries[0]).args.get("limit") is not None
