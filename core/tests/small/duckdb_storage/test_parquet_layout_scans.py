# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from typing import cast

import pytest
import pytest_mock
from gain.genomic_resources.testing import (
    setup_pedigree,
    setup_vcf,
)

from gpf.duckdb_storage.duckdb_genotype_storage import DuckDbParquetStorage
from gpf.duckdb_storage.duckdb_legacy_genotype_storage import (
    DuckDbLegacyStorage,
)
from gpf.duckdb_storage.duckdb_storage_config import DuckDbParquetConf
from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.genotype_storage.genotype_storage_registry import (
    get_genotype_storage_factory,
)
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import vcf_study


@pytest.fixture
def duckdb_storage_parquet(
    tmp_path_factory: pytest.TempPathFactory,
) -> DuckDbLegacyStorage:
    storage_path = tmp_path_factory.mktemp("duckdb_storage")
    storage_config = {
        "id": "dev_duckdb_storage",
        "storage_type": "duckdb_legacy",
        "base_dir": str(storage_path / "duckdb_genotype_storage"),
    }
    storage_factory = get_genotype_storage_factory("duckdb_legacy")
    genotype_storage = cast(
        DuckDbLegacyStorage, storage_factory(storage_config))
    genotype_storage.start()
    return genotype_storage


def imported_study(
    root_path: pathlib.Path,
    duckdb_storage: GenotypeStorage,
) -> GenotypeData:

    gpf_instance = foobar_gpf(root_path, duckdb_storage)
    ped_path = setup_pedigree(
        root_path / "vcf_data" / "in.ped",
        """
        familyId personId dadId	 momId	sex status role
        f1       m1       0      0      2   1      mom
        f1       d1       0      0      1   1      dad
        f1       p1       d1     m1     2   2      prb
        """)
    vcf_path = setup_vcf(
        root_path / "vcf_data" / "in.vcf.gz",
        """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1
        foo    13  .  G   C   .    .      .    GT     0/1 0/0 0/1
        foo    14  .  C   T   .    .      .    GT     0/0 0/1 0/1
        """)

    return vcf_study(
        root_path,
        "minimal_vcf", ped_path, [vcf_path],
        gpf_instance=gpf_instance)


@pytest.mark.parametrize(
    "base_dir,parquet_scan,expected",
    [
        ("/test/base/dir", "parquet_scan('aa/bb')",
         "parquet_scan('/test/base/dir/aa/bb')"),
        (None, "parquet_scan('aa/bb')",
         "parquet_scan('aa/bb')"),
        ("/test/base/dir", "parquet_scan('/aa/bb')",
         "parquet_scan('/aa/bb')"),
        ("/test/base/dir", None,
         None),
        ("/test/base/dir", "ala_bala",
         "ala_bala"),
    ],
)
def test_base_dir_join_parquet_scan(
        base_dir: str | None, parquet_scan: str, expected: str,
        duckdb_storage_parquet: DuckDbLegacyStorage,
        mocker: pytest_mock.MockerFixture) -> None:

    mocker.patch.object(
        duckdb_storage_parquet,
        "get_base_dir",
        return_value=base_dir,
    )
    res = duckdb_storage_parquet\
        ._base_dir_join_parquet_scan_or_table(parquet_scan)
    assert res == expected


def test_parquet_storage(
        tmp_path_factory: pytest.TempPathFactory,
        duckdb_storage_parquet: DuckDbLegacyStorage) -> None:

    root_path = tmp_path_factory.mktemp("test_parquet_storage")
    study = imported_study(root_path, duckdb_storage_parquet)
    assert study is not None

    vs = list(study.query_variants())
    assert len(vs) == 2


def test_current_parquet_storage_queries_imported_variants(
    tmp_path: pathlib.Path,
    request: pytest.FixtureRequest,
) -> None:
    storage = get_genotype_storage_factory("duckdb_parquet")({
        "id": "parquet",
        "storage_type": "duckdb_parquet",
        "base_dir": str(tmp_path / "storage"),
    })
    request.addfinalizer(storage.shutdown)
    study = imported_study(tmp_path, storage)

    variants = list(study.query_variants())

    assert sorted(variant.position for variant in variants) == [13, 14]


@pytest.mark.parametrize(("summary", "expected"), [
    ("parquet_scan('data/summary.parquet')",
     "parquet_scan('/test/base/data/summary.parquet')"),
    ("parquet_scan('/data/summary.parquet')",
     "parquet_scan('/data/summary.parquet')"),
    (None, None),
    ("summary_view", "summary_view"),
])
def test_current_parquet_layout_resolves_configured_summary_scan(
    summary: str | None,
    expected: str | None,
) -> None:
    storage = DuckDbParquetStorage(DuckDbParquetConf.model_validate({
        "id": "parquet",
        "storage_type": "duckdb_parquet",
        "base_dir": "/test/base",
    }))
    config = {
        "id": "study",
        "genotype_storage": {"tables": {
            "pedigree": "pedigree",
            "meta": "meta",
            "summary": summary,
        }},
    }

    layout = storage.build_study_layout(config)

    assert layout.summary == expected
