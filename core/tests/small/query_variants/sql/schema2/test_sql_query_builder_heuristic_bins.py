# Pytest passes fixtures as arguments of the same name (W0621). The test
# names describe each test, so the tests carry no docstrings (C0114, C0116).
# The tests compare with `[]` to pin the type of the empty result (C1803).
# pylint: disable=W0621,C0114,C0116,C1803
from typing import cast

import pytest
from gain.genomic_resources.gene_models.gene_models import GeneModels
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import setup_pedigree
from sqlglot.schema import Schema, ensure_schema

from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.loader import FamiliesLoader
from gpf.query_variants.sql.schema2.base_query_builder import (
    RealAttrFilterType,
)
from gpf.query_variants.sql.schema2.sql_query_builder import (
    Db2Layout,
    QueryBuilderBase,
    SqlQueryBuilder,
)

PEDIGREE = {"family_id": "str"}
BINNED_SCHEMA = QueryBuilderBase.build_schema(
    {"frequency_bin": "int", "summary_index": "int"},
    {"frequency_bin": "int", "family_bin": "int", "family_id": "str"},
    PEDIGREE,
)


@pytest.fixture(scope="module")
def families(tmp_path_factory: pytest.TempPathFactory) -> FamiliesData:
    root_path = tmp_path_factory.mktemp("heuristic_bins")
    ped_path = setup_pedigree(
        root_path / "in.ped",
        """
        familyId personId dadId momId sex status role
        f1       m1       0     0     2   1      mom
        f1       d1       0     0     1   1      dad
        f1       p1       d1    m1    1   2      prb
        f2       m2       0     0     2   1      mom
        f2       d2       0     0     1   1      dad
        f2       p2       d2    m2    1   2      prb
        f3       m3       0     0     2   1      mom
        f3       x1       0     0     1   1      dad
        f3       p3       x1    m3    1   2      prb
        f4       m4       0     0     2   1      mom
        f4       x1       0     0     1   1      dad
        f4       p4       x1    m4    1   2      prb
        """)
    return FamiliesLoader.load_pedigree_file(ped_path)


def make_builder(
    families: FamiliesData,
    partition_descriptor: PartitionDescriptor | None,
    schema: Schema | None = None,
) -> QueryBuilderBase:
    return QueryBuilderBase(
        schema if schema is not None else BINNED_SCHEMA,
        families,
        partition_descriptor,
        cast(GeneModels, object()),
        cast(ReferenceGenome, object()),
    )


def descriptor(
    family_bin_size: int = 10,
    rare_boundary: float = 5,
) -> PartitionDescriptor:
    return PartitionDescriptor(
        family_bin_size=family_bin_size,
        rare_boundary=rare_boundary,
    )


def bins_of(*family_ids: str, family_bin_size: int = 10) -> set[str]:
    pd = descriptor(family_bin_size=family_bin_size)
    return {str(pd.make_family_bin(fid)) for fid in family_ids}


@pytest.fixture
def builder(families: FamiliesData) -> QueryBuilderBase:
    return make_builder(families, descriptor())


# calc_family_bins


def test_family_bins_without_partition_descriptor(
    families: FamiliesData,
) -> None:
    builder = make_builder(families, None)

    assert builder.calc_family_bins(["f1"], ["p1"]) == []


def test_family_bins_without_family_bin_size(
    families: FamiliesData,
) -> None:
    builder = make_builder(families, descriptor(family_bin_size=0))

    assert builder.calc_family_bins(["f1"], ["p1"]) == []


def test_family_bins_without_family_bin_column(
    families: FamiliesData,
) -> None:
    schema = QueryBuilderBase.build_schema(
        {"frequency_bin": "int"}, {"frequency_bin": "int"}, PEDIGREE)
    builder = make_builder(families, descriptor(), schema)

    assert builder.calc_family_bins(["f1"], ["p1"]) == []


def test_family_bins_without_family_ids_and_person_ids(
    builder: QueryBuilderBase,
) -> None:
    assert builder.calc_family_bins(None, None) == []


def test_family_bins_of_family_ids(builder: QueryBuilderBase) -> None:
    result = builder.calc_family_bins(["f1", "f2"], None)

    assert sorted(result) == sorted(bins_of("f1", "f2"))


def test_family_ids_prune_the_family_scan(families: FamiliesData) -> None:
    builder = SqlQueryBuilder(
        Db2Layout(
            db=None, study="study", pedigree="pedigree_table",
            summary="summary_table", family="family_table", meta="meta_table",
        ),
        schema=BINNED_SCHEMA,
        partition_descriptor=descriptor(),
        families=families,
        gene_models=cast(GeneModels, object()),
        reference_genome=cast(ReferenceGenome, object()),
    )

    queries = builder.build_family_variants_query(
        family_ids=["f1"], return_reference=True, return_unknown=True)

    assert len(queries) == 1
    assert "WHERE fa.family_id = 'f1' AND fa.family_bin = 9" in queries[0]


def test_family_bins_keep_the_bin_of_an_unknown_family_id(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_family_bins(["f1", "f2", "zz"], None)

    assert set(result) == bins_of("f1", "f2", "zz")
    assert len(result) == len(bins_of("f1", "f2", "zz"))


def test_family_bins_of_empty_family_ids(builder: QueryBuilderBase) -> None:
    assert builder.calc_family_bins([], None) == []


def test_family_bins_read_a_family_ids_generator(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_family_bins(
        (fid for fid in ["f1", "f2"]), None)

    assert set(result) == bins_of("f1", "f2")


def test_family_bins_of_person_ids(builder: QueryBuilderBase) -> None:
    result = builder.calc_family_bins(None, ["p1", "m2"])

    assert set(result) == bins_of("f1", "f2")


def test_family_bins_drop_an_unknown_person_id(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_family_bins(None, ["p1", "unknown"])

    assert result == [str(descriptor().make_family_bin("f1"))]


def test_family_bins_of_only_unknown_person_ids(
    builder: QueryBuilderBase,
) -> None:
    assert builder.calc_family_bins(None, ["unknown"]) == []


def test_family_bins_count_a_shared_person_for_the_first_family(
    builder: QueryBuilderBase,
) -> None:
    assert bins_of("f3") != bins_of("f4")

    result = builder.calc_family_bins(None, ["x1"])

    assert result == [str(descriptor().make_family_bin("f3"))]


def test_family_bins_join_family_ids_and_person_ids(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_family_bins(["f1"], ["p2"])

    assert set(result) == bins_of("f1", "f2")


def test_family_bins_below_the_cutoff(builder: QueryBuilderBase) -> None:
    family_ids = ["f0", "f1", "f2", "f3"]
    assert len(bins_of(*family_ids)) == 4

    result = builder.calc_family_bins(family_ids, None)

    assert set(result) == bins_of(*family_ids)


def test_family_bins_at_the_cutoff(builder: QueryBuilderBase) -> None:
    family_ids = ["f0", "f1", "f2", "f3", "f5"]
    assert len(bins_of(*family_ids)) == 5

    assert builder.calc_family_bins(family_ids, None) == []


def test_family_bins_cutoff_is_at_most_ten(families: FamiliesData) -> None:
    large = descriptor(family_bin_size=100)
    builder = make_builder(families, large)
    first_family_of_bin: dict[int, str] = {}
    for fid in (f"f{i}" for i in range(200)):
        first_family_of_bin.setdefault(large.make_family_bin(fid), fid)
    picked = list(first_family_of_bin.values())
    assert len(picked) > 10

    assert len(builder.calc_family_bins(picked[:9], None)) == 9
    assert builder.calc_family_bins(picked[:10], None) == []


@pytest.mark.parametrize("family_bin_size", [1, 2, 3])
def test_family_bins_small_family_bin_size_gives_no_bins(
    families: FamiliesData, family_bin_size: int,
) -> None:
    builder = make_builder(
        families, descriptor(family_bin_size=family_bin_size))

    assert builder.calc_family_bins(["f1"], None) == []


# calc_frequency_bins


def test_frequency_bins_without_partition_descriptor(
    families: FamiliesData,
) -> None:
    builder = make_builder(families, None)

    assert builder.calc_frequency_bins(ultra_rare=True) == []


def test_frequency_bins_without_frequency_bin_column(
    families: FamiliesData,
) -> None:
    schema = QueryBuilderBase.build_schema(
        {"summary_index": "int"}, {"frequency_bin": "int"}, PEDIGREE)
    builder = make_builder(families, descriptor(), schema)

    assert builder.calc_frequency_bins(ultra_rare=True) == []


def test_frequency_bins_without_summary_table(
    families: FamiliesData,
) -> None:
    schema = ensure_schema({"family_table": {"frequency_bin": "int"}})
    builder = make_builder(families, descriptor(), schema)

    assert builder.calc_frequency_bins(ultra_rare=True) == []


def test_frequency_bins_without_family_frequency_bin_column(
    families: FamiliesData,
) -> None:
    schema = QueryBuilderBase.build_schema(
        {"frequency_bin": "int"}, {"family_id": "str"}, PEDIGREE)
    builder = make_builder(families, descriptor(), schema)

    with pytest.raises(AssertionError):
        builder.calc_frequency_bins(ultra_rare=True)


def test_frequency_bins_of_denovo_only_roles(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_frequency_bins(
        roles="prb and not mom and not dad")

    assert result == ["0"]


def test_frequency_bins_of_roles_that_are_not_denovo_only(
    builder: QueryBuilderBase,
) -> None:
    assert builder.calc_frequency_bins(roles="prb") == []


def test_frequency_bins_of_denovo_only_inheritance(
    builder: QueryBuilderBase,
) -> None:
    assert builder.calc_frequency_bins(inheritance=["denovo"]) == ["0"]


@pytest.mark.parametrize("inheritance", [
    pytest.param(["not denovo"], id="not-denovo"),
    pytest.param(["not mendelian"], id="not-mendelian"),
])
def test_frequency_bins_of_negated_inheritance_are_unrestricted(
    builder: QueryBuilderBase, inheritance: list[str],
) -> None:
    bins = builder.calc_frequency_bins(inheritance=inheritance)

    assert bins == []


@pytest.mark.parametrize("inheritance", [
    "mendelian",
    pytest.param("omission", marks=pytest.mark.xfail(
        strict=True, raises=AssertionError,
        reason="Standalone omission prunes to bin zero",
    )),
    pytest.param("unknown", marks=pytest.mark.xfail(
        strict=True, raises=AssertionError,
        reason="Standalone unknown prunes to bin zero",
    )),
])
def test_frequency_bins_of_inheritance_that_is_not_denovo_only(
    builder: QueryBuilderBase, inheritance: str,
) -> None:
    bins = builder.calc_frequency_bins(inheritance=[inheritance])

    assert bins == []


@pytest.mark.parametrize("inheritance", ["mendelian", "omission", "unknown"])
@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason="Ultra-rare queries prune bins for these inheritance filters",
)
def test_frequency_bins_of_ultra_rare_inheritance_that_refuses_zero(
    builder: QueryBuilderBase, inheritance: str,
) -> None:
    bins = builder.calc_frequency_bins(
        inheritance=[inheritance], ultra_rare=True)

    assert bins == []


@pytest.mark.parametrize(
    ("roles", "inheritance", "ultra_rare", "frequency_filter"),
    [
        pytest.param(None, ["denovo"], True, None, id="inheritance-ultra-rare"),
        pytest.param(
            None, ["denovo"], None, [("af_allele_freq", (None, 10.0))],
            id="inheritance-wide-frequency-bound",
        ),
        pytest.param(
            None, ["denovo"], True, [("af_allele_freq", (None, 50.0))],
            id="inheritance-combined",
        ),
        pytest.param(
            "prb and not mom and not dad", None, True,
            [("af_allele_freq", (None, 50.0))], id="roles-combined",
        ),
    ],
)
def test_frequency_bins_denovo_only_wins_over_the_frequency_filter(
    builder: QueryBuilderBase,
    roles: str | None,
    inheritance: list[str] | None,
    ultra_rare: bool | None,
    frequency_filter: RealAttrFilterType | None,
) -> None:
    bins = builder.calc_frequency_bins(
        roles=roles, inheritance=inheritance, ultra_rare=ultra_rare,
        frequency_filter=frequency_filter,
    )

    assert bins == ["0"]


def test_frequency_bins_without_ultra_rare_and_frequency_filter(
    builder: QueryBuilderBase,
) -> None:
    assert builder.calc_frequency_bins() == []
    assert builder.calc_frequency_bins(ultra_rare=False) == []


def test_frequency_bins_of_ultra_rare(builder: QueryBuilderBase) -> None:
    assert builder.calc_frequency_bins(ultra_rare=True) == ["0", "1"]


def test_frequency_bins_of_ultra_rare_with_not_denovo(
    builder: QueryBuilderBase,
) -> None:
    bins = builder.calc_frequency_bins(
        inheritance=["not denovo"], ultra_rare=True)

    assert bins == ["0", "1"]


def test_frequency_bins_of_rare_frequency_filter(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_frequency_bins(
        frequency_filter=[("af_allele_freq", (None, 5.0))])

    assert result == ["0", "1", "2"]


def test_frequency_bins_of_ultra_rare_and_rare_frequency_filter(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_frequency_bins(
        ultra_rare=True,
        frequency_filter=[("af_allele_freq", (None, 1.0))])

    assert result == ["0", "1", "2"]


def test_frequency_bins_of_zero_right_bound(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_frequency_bins(
        frequency_filter=[("af_allele_freq", (None, 0.0))])

    assert result == ["0", "1", "2"]


def test_frequency_bins_skip_other_frequency_filters(
    builder: QueryBuilderBase,
) -> None:
    frequency_filter: RealAttrFilterType = [
        ("other_freq", (None, 50.0)),
        ("other_freq", (None, None)),
    ]

    assert builder.calc_frequency_bins(
        frequency_filter=frequency_filter) == []
    assert builder.calc_frequency_bins(
        ultra_rare=True, frequency_filter=frequency_filter) == ["0", "1"]


def test_frequency_bins_ignore_parental_bounds_with_allele_frequency(
    builder: QueryBuilderBase,
) -> None:
    bins = builder.calc_frequency_bins(frequency_filter=[
        ("af_parents_freq", (10.0, None)),
        ("af_allele_freq", (None, 1.0)),
    ])

    assert bins == ["0", "1", "2"]


def test_frequency_bins_count_only_the_right_bound(
    builder: QueryBuilderBase,
) -> None:
    result = builder.calc_frequency_bins(
        frequency_filter=[("af_allele_freq", (50.0, 1.0))])

    assert result == ["0", "1", "2"]


def test_frequency_bins_of_right_bound_none(
    builder: QueryBuilderBase,
) -> None:
    frequency_filter: RealAttrFilterType = [
        ("af_allele_freq", (1.0, None))]

    assert builder.calc_frequency_bins(
        frequency_filter=frequency_filter) == []
    assert builder.calc_frequency_bins(
        ultra_rare=True, frequency_filter=frequency_filter) == []


def test_frequency_bins_of_right_bound_above_the_boundary(
    builder: QueryBuilderBase,
) -> None:
    frequency_filter: RealAttrFilterType = [
        ("af_allele_freq", (None, 5.5))]

    assert builder.calc_frequency_bins(
        frequency_filter=frequency_filter) == []


@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason="A wide allele-frequency bound disables ultra-rare bin pruning",
)
def test_ultra_rare_frequency_bins_take_precedence_over_a_wide_bound(
    builder: QueryBuilderBase,
) -> None:
    bins = builder.calc_frequency_bins(
        ultra_rare=True,
        frequency_filter=[("af_allele_freq", (None, 10.0))],
    )

    assert bins == ["0", "1"]


@pytest.mark.parametrize("frequency_filter", [
    [("af_allele_freq", (None, 1.0)), ("af_allele_freq", (None, 50.0))],
    [("af_allele_freq", (None, 50.0)), ("af_allele_freq", (None, 1.0))],
    [("af_allele_freq", (None, 1.0)), ("af_allele_freq", (None, None))],
    [("af_allele_freq", (None, None)), ("af_allele_freq", (None, 1.0))],
])
def test_frequency_bins_one_wide_entry_wins(
    builder: QueryBuilderBase,
    frequency_filter: RealAttrFilterType,
) -> None:
    assert builder.calc_frequency_bins(
        ultra_rare=True, frequency_filter=frequency_filter) == []


def test_frequency_bins_of_nan_right_bound(
    builder: QueryBuilderBase,
) -> None:
    frequency_filter: RealAttrFilterType = [
        ("af_allele_freq", (None, float("nan")))]

    assert builder.calc_frequency_bins(
        frequency_filter=frequency_filter) == []
    assert builder.calc_frequency_bins(
        ultra_rare=True, frequency_filter=frequency_filter) == ["0", "1"]


def test_frequency_bins_of_empty_frequency_filter(
    builder: QueryBuilderBase,
) -> None:
    assert builder.calc_frequency_bins(frequency_filter=[]) == []
    assert builder.calc_frequency_bins(
        ultra_rare=True, frequency_filter=[]) == ["0", "1"]


def test_frequency_bins_ignore_has_frequency_bins(
    families: FamiliesData,
) -> None:
    builder = make_builder(families, descriptor(rare_boundary=0))
    assert not descriptor(rare_boundary=0).has_frequency_bins()

    assert builder.calc_frequency_bins(
        roles="prb and not mom and not dad") == ["0"]
    assert builder.calc_frequency_bins(ultra_rare=True) == ["0", "1"]
