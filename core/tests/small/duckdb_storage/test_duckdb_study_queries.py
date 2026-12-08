# pylint: disable=W0621,C0114,C0116,W0212,W0613

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

import pytest
from gain.genomic_resources.testing import setup_pedigree, setup_vcf
from gain.utils.regions import Region

from gpf.duckdb_storage.duckdb2_variants import DuckDb2Variants
from gpf.duckdb_storage.duckdb_legacy_genotype_storage import (
    DuckDbLegacyStorage,
)
from gpf.duckdb_storage.duckdb_variants import DuckDbVariants
from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
    get_genotype_storage_factory,
)
from gpf.inmemory_storage.inmemory_genotype_storage import (
    InmemoryGenotypeStorage,
)
from gpf.query_variants.query_runners import QueryResult
from gpf.studies.study import GenotypeData
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import vcf_study
from gpf.variants.family_variant import FamilyVariant, SummaryVariant

QUOTED_CHROM = "nope' OR '1'='1"
# The storage filters the region in Python after the SQL query, so only the
# categorical filter proves the escaping of the SQL literal end to end.
QUOTED_VALUE = "x' OR '1'='1"
REGION_BIN_PREDICATE = re.compile(
    r'\bregion_bin\b["`]?\s*(?:=|\bin\s*\()', re.IGNORECASE)


@pytest.mark.parametrize("query,ecount", [
    ({}, 2),
    ({"limit": 0}, 2),
    ({"limit": -1}, 2),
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
    ({"limit": 0}, 2),
    ({"limit": -1}, 2),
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


@pytest.mark.parametrize("storage_type", ["duckdb_legacy", "duckdb"])
def test_study_applies_every_categorical_attribute(
    tmp_path: Path, request: pytest.FixtureRequest,
    storage_type: str,
) -> None:
    storage = get_genotype_storage_factory(storage_type)({
        "id": "categorical",
        "storage_type": storage_type,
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


@pytest.fixture
def legacy_binned_study(
    tmp_path: Path,
) -> Iterator[tuple[GenotypeData, DuckDbLegacyStorage]]:
    storage = DuckDbLegacyStorage({
        "id": "legacy",
        "storage_type": "duckdb_legacy",
        "db": "storage.db",
        "base_dir": str(tmp_path),
    })
    with _import_binned_study(tmp_path, storage) as study:
        yield study, storage


@pytest.fixture
def binned_study(tmp_path: Path) -> Iterator[GenotypeData]:
    storage = get_genotype_storage_factory("duckdb")({
        "id": "duckdb",
        "storage_type": "duckdb",
        "db": "storage.db",
        "base_dir": str(tmp_path),
    })
    with _import_binned_study(tmp_path, storage) as study:
        yield study


@contextmanager
def _import_binned_study(
    tmp_path: Path, storage: GenotypeStorage,
) -> Iterator[GenotypeData]:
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
        foo    8   .  AACG A   .    .      .    GT     0/1
        foo    11  .  G    T   .    .      .    GT     0/1
        foo    12  .  T    A   .    .      .    GT     0/1
        foo    24  .  A    T   .    .      .    GT     0/1
        """)
    instance = foobar_gpf(tmp_path, storage)
    try:
        yield vcf_study(
            tmp_path, "region_bins", pedigree, [vcf], gpf_instance=instance,
            project_config_update={
                "partition_description": {
                    "region_bin": {"chromosomes": ["foo"], "region_length": 10},
                },
            },
        )
    finally:
        instance.shutdown()


@pytest.fixture(params=["summary", "family"])
def legacy_query(request: pytest.FixtureRequest) -> str:
    return request.param


def _legacy_region_results(
    study: GenotypeData, query: str, regions: list[Region],
    *, genes: list[str] | None = None,
) -> Counter[tuple[str, int, int | None, str | None, str | None, str | None]]:
    variants = (
        study.query_variants(regions=regions, genes=genes) if query == "family"
        else study.query_summary_variants(regions=regions, genes=genes)
    )
    return _allele_identities(variants)


def _allele_identities(
    variants: Iterable[SummaryVariant],
) -> Counter[tuple[str, int, int | None, str | None, str | None, str | None]]:
    return Counter(
        (allele.chrom, allele.position, allele.end_position,
         allele.reference, allele.alternative,
         variant.family_id if isinstance(variant, FamilyVariant) else None)
        for variant in variants for allele in variant.alt_alleles
    )


def test_legacy_gene_outside_requested_region_returns_no_rows(
    legacy_binned_study: tuple[GenotypeData, DuckDbLegacyStorage],
    legacy_query: str, caplog: pytest.LogCaptureFixture,
) -> None:
    study, _ = legacy_binned_study
    genes = ["g1"]

    known = _legacy_region_results(
        study, legacy_query, [Region("foo", 11, 11)], genes=genes)
    with caplog.at_level("DEBUG", logger=DuckDbVariants.__module__):
        unknown = _legacy_region_results(
            study, legacy_query, [Region("unknown", 1, 10)], genes=genes)

    assert known
    assert unknown == Counter()
    assert "sa.chromosome = 'unknown'" in caplog.text


def test_legacy_gene_intersection_skips_pruning_for_mixed_chromosomes(
    legacy_binned_study: tuple[GenotypeData, DuckDbLegacyStorage],
    legacy_query: str, caplog: pytest.LogCaptureFixture,
) -> None:
    study, _ = legacy_binned_study
    regions = [Region("foo", 11, 11), Region("unknown", 1, 10)]

    with caplog.at_level("DEBUG", logger=DuckDbVariants.__module__):
        results = _legacy_region_results(
            study, legacy_query, regions, genes=["g1"])

    assert results
    assert "sa.chromosome = 'foo'" in caplog.text
    assert "sa.position >= 11 AND sa.position <= 11" in caplog.text
    assert "sa.chromosome = 'unknown'" not in caplog.text
    assert REGION_BIN_PREDICATE.search(caplog.text) is None


def test_legacy_bounded_region_prunes_bins(
    legacy_binned_study: tuple[GenotypeData, DuckDbLegacyStorage],
    legacy_query: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    regions = [Region("foo", 11, 11)]
    study, storage = legacy_binned_study
    backend = storage.loaded_variants[study.study_id]
    assert isinstance(backend, DuckDbVariants)
    backend_without_genome = DuckDbVariants(
        backend.connection_factory,
        backend.db,
        family_variant_table=backend.family_variant_table,
        summary_allele_table=backend.summary_allele_table,
        pedigree_table=backend.pedigree_table,
        meta_table=backend.meta_table,
        gene_models=backend.gene_models,
    )

    with caplog.at_level("DEBUG", logger=DuckDbVariants.__module__):
        pruned = _legacy_region_results(study, legacy_query, regions)
    pruned_sql = caplog.text
    caplog.clear()
    build_runner = (
        backend_without_genome.build_family_variants_query_runner
        if legacy_query == "family"
        else backend_without_genome.build_summary_variants_query_runner
    )
    runner = build_runner(regions=regions)
    assert runner is not None
    with (
        caplog.at_level("DEBUG", logger=DuckDbVariants.__module__),
        ThreadPoolExecutor(max_workers=1) as executor,
        closing(QueryResult(executor, [runner])) as query_result,
    ):
        query_result.start()
        unpruned = _allele_identities(
            variant for variant in query_result if variant is not None)

    assert "sa.region_bin IN ('foo_0','foo_1')" in pruned_sql
    assert "sa.position >= 11 AND sa.position <= 11" in pruned_sql
    assert REGION_BIN_PREDICATE.search(caplog.text) is None
    family_id = "f1" if legacy_query == "family" else None
    assert pruned == unpruned == Counter({
        ("foo", 8, 11, "AACG", "A", family_id): 1,
        ("foo", 11, 11, "G", "T", family_id): 1,
    })


@pytest.mark.parametrize(("regions", "positions"), [
    pytest.param(
        [Region("foo", 11, 11), Region("unknown", 1, 10)], [8, 11],
        id="known-and-unknown",
    ),
    pytest.param([Region("unknown", 1, 10)], [], id="unknown-only"),
    pytest.param([Region("foo", 24, 25)], [24], id="past-reference-end"),
])
def test_legacy_unmappable_region_keeps_exact_predicate(
    legacy_binned_study: tuple[GenotypeData, DuckDbLegacyStorage],
    legacy_query: str, caplog: pytest.LogCaptureFixture,
    regions: list[Region], positions: list[int],
) -> None:
    study, _ = legacy_binned_study

    with caplog.at_level("DEBUG", logger=DuckDbVariants.__module__):
        results = _legacy_region_results(study, legacy_query, regions)

    for region in regions:
        assert re.search(
            rf"sa\.chromosome\s*=\s*'{re.escape(region.chrom)}'\s+AND"
            rf"[\s(]+sa\.position\s*>=\s*{region.start}\b"
            rf"[\s)]+AND[\s(]+sa\.position\s*<=\s*{region.stop}\b",
            caplog.text,
        )
    assert REGION_BIN_PREDICATE.search(caplog.text) is None
    assert sorted(row[1] for row in results.elements()) == positions


class RegionPruningMismatch(AssertionError):
    """Signal a known region-pruning failure."""


@pytest.mark.xfail(
    strict=True,
    raises=RegionPruningMismatch,
    reason="Region pruning drops deletions that start in an earlier bin",
)
def test_current_bounded_region_keeps_spanning_deletion(
    binned_study: GenotypeData,
    legacy_query: str,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    regions = [Region("foo", 11, 11)]
    family_id = "f1" if legacy_query == "family" else None
    backend = binned_study.backend
    assert isinstance(backend, DuckDb2Variants)

    with caplog.at_level("INFO", logger=DuckDb2Variants.__module__):
        pruned = _legacy_region_results(binned_study, legacy_query, regions)
    pruned_sql = caplog.text
    caplog.clear()
    monkeypatch.setattr(backend.query_builder, "partition_descriptor", None)
    with caplog.at_level("INFO", logger=DuckDb2Variants.__module__):
        unpruned = _legacy_region_results(binned_study, legacy_query, regions)

    assert REGION_BIN_PREDICATE.search(pruned_sql) is not None
    assert REGION_BIN_PREDICATE.search(caplog.text) is None
    assert re.search(r"sa\.position\s*>\s*11\b", pruned_sql)
    assert re.search(r"COALESCE\(sa\.end_position, sa\.position\)\s*<\s*11\b",
                     pruned_sql)
    spanning_deletion = ("foo", 8, 11, "AACG", "A", family_id)
    assert unpruned == Counter({
        spanning_deletion: 1,
        ("foo", 11, 11, "G", "T", family_id): 1,
    })
    if pruned == unpruned - Counter({spanning_deletion: 1}):
        raise RegionPruningMismatch(f"Pruned results omit {spanning_deletion}")
    assert pruned == unpruned


def test_current_gene_outside_requested_region_returns_no_rows(
    binned_study: GenotypeData,
    legacy_query: str,
) -> None:
    genes = ["g1"]

    known = _legacy_region_results(
        binned_study, legacy_query, [Region("foo", 11, 11)], genes=genes)
    unknown = _legacy_region_results(
        binned_study, legacy_query, [Region("unknown", 1, 10)], genes=genes)

    assert known
    assert unknown == Counter()


@pytest.mark.xfail(
    strict=True,
    raises=RegionPruningMismatch,
    reason="Mixed-chromosome gene intersections still prune region bins",
)
def test_current_gene_intersection_keeps_only_matching_regions(
    binned_study: GenotypeData,
    legacy_query: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    regions = [Region("foo", 11, 11), Region("unknown", 1, 10)]

    with caplog.at_level("INFO", logger=DuckDb2Variants.__module__):
        results = _legacy_region_results(
            binned_study, legacy_query, regions, genes=["g1"])

    sql = next(
        message for message in caplog.messages if "VARIANTS QUERY:" in message
    )
    assert results
    assert "sa.chromosome = 'foo'" in sql
    assert re.search(r"sa\.position\s*>\s*11\b", sql)
    assert re.search(r"COALESCE\(sa\.end_position, sa\.position\)\s*<\s*11\b",
                     sql)
    assert "sa.chromosome = 'unknown'" not in sql
    if REGION_BIN_PREDICATE.search(sql) is not None:
        raise RegionPruningMismatch("Mixed-chromosome query pruned region bins")


UNKNOWN_CHROMOSOME_XFAIL = pytest.mark.xfail(
    strict=True,
    raises=KeyError,
    reason="Partition pruning raises for chromosomes absent from the genome",
)


@pytest.mark.parametrize(("regions", "positions"), [
    pytest.param(
        [Region("foo", 11, 11), Region("unknown", 1, 10)], [8, 11],
        marks=UNKNOWN_CHROMOSOME_XFAIL, id="known-and-unknown",
    ),
    pytest.param(
        [Region("unknown", 1, 10)], [],
        marks=UNKNOWN_CHROMOSOME_XFAIL, id="unknown-only",
    ),
    pytest.param(
        [Region("foo", 24, 25)], [24],
        marks=pytest.mark.xfail(
            strict=True,
            raises=RegionPruningMismatch,
            reason="Regions beyond the reference end still prune region bins",
        ),
        id="past-reference-end",
    ),
])
def test_current_unmappable_region_keeps_exact_predicate(
    binned_study: GenotypeData,
    legacy_query: str,
    caplog: pytest.LogCaptureFixture,
    regions: list[Region],
    positions: list[int],
) -> None:
    with caplog.at_level("INFO", logger=DuckDb2Variants.__module__):
        results = _legacy_region_results(binned_study, legacy_query, regions)

    assert sorted(row[1] for row in results.elements()) == positions
    for region in regions:
        assert re.search(
            rf"sa\.chromosome\s*=\s*'{re.escape(region.chrom)}'\s+AND"
            rf"\s+NOT\s*\(COALESCE\(sa\.end_position, sa\.position\)"
            rf"\s*<\s*{region.start}\s+OR\s+sa\.position\s*>\s*{region.stop}\b",
            caplog.text,
        )
    if REGION_BIN_PREDICATE.search(caplog.text) is not None:
        raise RegionPruningMismatch("Unmappable region pruned region bins")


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
