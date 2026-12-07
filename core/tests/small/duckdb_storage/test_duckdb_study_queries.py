# pylint: disable=W0621,C0114,C0116,W0212,W0613

from pathlib import Path

import pytest
from gain.genomic_resources.testing import setup_pedigree, setup_vcf
from gain.utils.regions import Region

from gpf.duckdb_storage.duckdb_legacy_genotype_storage import (
    DuckDbLegacyStorage,
)
from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
    get_genotype_storage_factory,
)
from gpf.inmemory_storage.inmemory_genotype_storage import (
    InmemoryGenotypeStorage,
)
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import vcf_study

QUOTED_CHROM = "nope' OR '1'='1"
# The storage filters the region in Python after the SQL query, so only the
# categorical filter proves the escaping of the SQL literal end to end.
QUOTED_VALUE = "x' OR '1'='1"


@pytest.mark.parametrize("query,ecount", [
    ({}, 2),
    ({"genes": ["g1"]}, 2),
    ({"genes": ["g2"]}, 0),
    ({"effect_types": ["missense"]}, 1),
    ({"effect_types": ["splice-site"]}, 1),
    ({"regions": [Region(QUOTED_CHROM)]}, 0),
    ({"categorical_attr_filter": [("chromosome", [QUOTED_VALUE])]}, 0),
])
def test_family_queries(
        imported_study: GenotypeData,
        foobar_storage_registry: GenotypeStorageRegistry,
        query: dict, ecount: int) -> None:
    vs = list(
        foobar_storage_registry.query_variants(
            [(imported_study.study_id, query)],
        ),
    )
    assert len(vs) == ecount


@pytest.mark.parametrize("query,ecount", [
    ({}, 2),
    ({"genes": ["g1"]}, 2),
    ({"genes": ["g2"]}, 0),
    ({"effect_types": ["missense"]}, 1),
    ({"effect_types": ["splice-site"]}, 1),
    ({"regions": [Region(QUOTED_CHROM)]}, 0),
])
def test_summary_queries(
        imported_study: GenotypeData,
        foobar_storage_registry: GenotypeStorageRegistry,
        query: dict, ecount: int) -> None:
    vs = list(
        foobar_storage_registry.query_summary_variants(
            [imported_study.study_id], query,
        ),
    )
    assert len(vs) == ecount


def test_legacy_study_applies_every_categorical_attribute(
    tmp_path: Path, request: pytest.FixtureRequest,
) -> None:
    storage = DuckDbLegacyStorage({
        "id": "legacy",
        "storage_type": "duckdb_legacy",
        "db": "storage.db",
        "base_dir": str(tmp_path),
    })
    instance = foobar_gpf(tmp_path, storage)
    request.addfinalizer(instance.shutdown)
    pedigree = setup_pedigree(
        tmp_path / "input.ped",
        """
        familyId personId dadId momId sex status role
        f1       p1       0     0     2   2      prb
        """)
    vcf = setup_vcf(
        tmp_path / "input.vcf.gz",
        """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT p1
        foo    7   .  a   T   .    .      .    GT     0/1
        foo    8   .  a   T   .    .      .    GT     1/1
        foo    9   .  b   T   .    .      .    GT     0/1
        """)
    study = vcf_study(
        tmp_path, "categorical_filters", pedigree, [vcf],
        gpf_instance=instance)

    positions = sorted(variant.position for variant in study.query_variants(
        categorical_attr_filter=[
            ("reference", ["a", "b"]), ("af_allele_count", [1]),
        ],
    ))

    assert positions == [7, 9]


@pytest.fixture(params=["inmemory", "duckdb_legacy", "duckdb_parquet"])
def member_filter_storage(
    tmp_path: Path, request: pytest.FixtureRequest,
) -> GenotypeStorage:
    if request.param == "duckdb_parquet":
        return get_genotype_storage_factory("duckdb_parquet")({
            "id": "parquet",
            "storage_type": "duckdb_parquet",
            "base_dir": str(tmp_path / "storage"),
        })
    if request.param == "duckdb_legacy":
        return DuckDbLegacyStorage({
            "id": "legacy",
            "storage_type": "duckdb_legacy",
            "db": "storage.db",
            "base_dir": str(tmp_path),
        })
    return InmemoryGenotypeStorage({
        "id": "inmemory",
        "storage_type": "inmemory",
        "dir": str(tmp_path),
    })


@pytest.mark.parametrize(
    "member_filter, variant_type",
    [
        ({"affected_statuses": "affected"}, None),
        ({"affected_statuses": "affected"}, "sub"),
        ({"roles": "prb"}, "sub"),
    ],
)
def test_member_filter_matches_only_the_allele_carried_by_the_proband(
    tmp_path: Path,
    request: pytest.FixtureRequest,
    member_filter_storage: GenotypeStorage,
    member_filter: dict[str, str],
    variant_type: str | None,
) -> None:
    instance = foobar_gpf(tmp_path, member_filter_storage)
    request.addfinalizer(instance.shutdown)
    pedigree = setup_pedigree(
        tmp_path / "input.ped",
        """
        familyId personId dadId momId sex status role
        f1       dad      0     0     1   1      dad
        f1       mom      0     0     2   1      mom
        f1       prb      dad   mom   2   2      prb
        f1       sib      dad   mom   1   1      sib
        """)
    vcf = setup_vcf(
        tmp_path / "input.vcf.gz",
        """
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT dad mom prb sib
        foo    7   .  a   T,G .    .      .    GT     0/0 0/0 0/1 0/2
        """)
    study = vcf_study(
        tmp_path, "member_filter", pedigree, [vcf], gpf_instance=instance)

    variants = list(study.query_variants(
        variant_type=variant_type, **member_filter))

    assert [variant.matched_alleles_indexes for variant in variants] == [[1]]
