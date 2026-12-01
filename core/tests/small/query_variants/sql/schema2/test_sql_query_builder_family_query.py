# Pytest passes fixtures as arguments of the same name (W0621). The test
# names describe each test, so the tests carry no docstrings (C0114, C0116).
# pylint: disable=W0621,C0114,C0116
from typing import cast

import pytest
from gain.genomic_resources.gene_models.gene_models import GeneModels
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import setup_pedigree
from sqlglot import exp, parse_one

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.loader import FamiliesLoader
from gpf.query_variants.sql.schema2.sql_query_builder import (
    Db2Layout,
    QueryBuilderBase,
    SqlQueryBuilder,
    TagsQuery,
)

SCHEMA = QueryBuilderBase.build_schema(
    {"summary_index": "int"},
    {"family_id": "str"},
    {"family_id": "str"},
)


@pytest.fixture(scope="module")
def families(tmp_path_factory: pytest.TempPathFactory) -> FamiliesData:
    root_path = tmp_path_factory.mktemp("family_query")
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


@pytest.fixture
def builder(families: FamiliesData) -> SqlQueryBuilder:
    layout = Db2Layout(
        db=None,
        study="study",
        pedigree="pedigree_table",
        summary="summary_table",
        family="family_table",
        meta="meta_table",
    )
    return SqlQueryBuilder(
        layout,
        schema=SCHEMA,
        partition_descriptor=None,
        families=families,
        gene_models=cast(GeneModels, object()),
        reference_genome=cast(ReferenceGenome, object()),
    )


def cte_names(query: exp.Select) -> list[str]:
    return [cte.alias for cte in query.ctes]


def cte_sql(query: exp.Select, name: str) -> str:
    for cte in query.ctes:
        if cte.alias == name:
            return str(cte.this.sql())
    raise KeyError(name)


def family_filter_values(query: exp.Select) -> set[str] | None:
    """Return the family IDs of the family filter, or None for IS NULL."""
    base = parse_one(cte_sql(query, "family_base"))
    where = base.args["where"].this
    if isinstance(where, exp.Is):
        return None
    if isinstance(where, exp.EQ):
        return {where.right.this}
    assert isinstance(where, exp.In)
    return {item.this for item in where.expressions}


# no filter


def test_no_argument_gives_the_family_base(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query()

    assert query.sql() == "SELECT * FROM family_table AS fa"
    assert cte_names(query) == []


# attribute filters


def test_attribute_filters_join_in_fixed_order(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(
        roles="prb",
        inheritance="denovo",
        sexes="male",
        affected_statuses="affected",
    )

    assert query.sql() == (
        "SELECT * FROM family_table AS fa WHERE "
        "(((fa.allele_in_roles & 128) <> 0 "
        "AND (fa.inheritance_in_members & 4) <> 0) "
        "AND (fa.allele_in_sexes & 1) <> 0) "
        "AND (fa.allele_in_statuses & 2) <> 0"
    )


def test_roles_alone_adds_one_condition(builder: SqlQueryBuilder) -> None:
    query = builder.family_query(roles="prb")

    assert query.sql() == (
        "SELECT * FROM family_table AS fa "
        "WHERE (fa.allele_in_roles & 128) <> 0"
    )


def test_inheritance_list_items_join_with_and(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(inheritance=["denovo", "not mendelian"])

    assert query.sql() == (
        "SELECT * FROM family_table AS fa "
        "WHERE (fa.inheritance_in_members & 4) <> 0 "
        "AND NOT (fa.inheritance_in_members & 2) <> 0"
    )


# family IDs


def test_empty_family_ids_gives_family_id_is_null(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(family_ids=[])

    assert query.sql() == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id IS NULL")


def test_unknown_family_id_stays_in_the_filter(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(family_ids=["zz"])

    assert query.sql() == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id = 'zz'")


@pytest.mark.parametrize(
    "family_ids", [("f1", "f2"), {"f1", "f2"}], ids=["tuple", "set"])
def test_tuple_or_set_of_family_ids_works(
    builder: SqlQueryBuilder, family_ids: tuple[str, ...] | set[str],
) -> None:
    query = builder.family_query(family_ids=cast(tuple[str, ...], family_ids))

    where = parse_one(query.sql()).args["where"].this
    assert isinstance(where, exp.In)
    assert {item.this for item in where.expressions} == {"f1", "f2"}


def test_generator_of_family_ids_raises_type_error(
    builder: SqlQueryBuilder,
) -> None:
    family_ids = (fid for fid in ["f1"])

    with pytest.raises(TypeError, match="has no len"):
        builder.family_query(family_ids=cast(list[str], family_ids))


def test_family_ids_follow_the_attribute_filters(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(family_ids=["f1"], roles="prb")

    assert query.sql() == (
        "SELECT * FROM family_table AS fa "
        "WHERE (fa.allele_in_roles & 128) <> 0 AND fa.family_id = 'f1'"
    )


# person IDs


def test_one_person_gives_member_ctes(builder: SqlQueryBuilder) -> None:
    query = builder.family_query(person_ids=["p1"])

    assert cte_names(query) == ["family_base", "family_members", "family"]
    assert query.sql() == (
        "WITH family_base AS ("
        "SELECT * FROM family_table AS fa WHERE fa.family_id = 'f1'), "
        "family_members AS ("
        "SELECT *, UNNEST(fa.allele_in_members) AS aim "
        "FROM family_base AS fa), "
        "family AS (SELECT * FROM family_members AS fa WHERE fa.aim = 'p1') "
        "SELECT * FROM family"
    )


def test_unknown_and_duplicate_person_ids(builder: SqlQueryBuilder) -> None:
    query = builder.family_query(person_ids=["p1", "zz", "p1"])

    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id = 'f1'")
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa WHERE fa.aim IN ('p1', 'p1')")


@pytest.mark.parametrize(
    "person_ids", [[], ["zz"]], ids=["empty", "unknown"])
def test_no_known_person_gives_null_filters(
    builder: SqlQueryBuilder, person_ids: list[str],
) -> None:
    query = builder.family_query(person_ids=person_ids)

    assert cte_names(query) == ["family_base", "family_members", "family"]
    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id IS NULL")
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa WHERE fa.aim IS NULL")


def test_person_in_two_families_counts_for_the_first_family(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(person_ids=["x1"])

    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id = 'f3'")
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa WHERE fa.aim = 'x1'")


def test_empty_intersection_still_lists_the_persons(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(person_ids=["p1"], family_ids=["f2"])

    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id IS NULL")
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa WHERE fa.aim = 'p1'")


def test_intersection_keeps_persons_of_dropped_families(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(person_ids=["p1", "p2"], family_ids=["f2"])

    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id = 'f2'")
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa WHERE fa.aim IN ('p1', 'p2')")


def test_families_of_persons_form_a_set_and_persons_keep_input_order(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(person_ids=["p1", "p2", "p3"])

    assert family_filter_values(query) == {"f1", "f2", "f3"}
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa "
        "WHERE fa.aim IN ('p1', 'p2', 'p3')")


def test_generator_of_person_ids_works(builder: SqlQueryBuilder) -> None:
    person_ids = (pid for pid in ["p1"])

    query = builder.family_query(person_ids=cast(list[str], person_ids))

    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id = 'f1'")
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa WHERE fa.aim = 'p1'")


def test_generator_of_family_ids_works_with_person_ids(
    builder: SqlQueryBuilder,
) -> None:
    family_ids = (fid for fid in ["f1"])

    query = builder.family_query(
        person_ids=["p1"], family_ids=cast(list[str], family_ids))

    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa WHERE fa.family_id = 'f1'")


# tags


def test_one_selected_tag_gives_tagged_cte(builder: SqlQueryBuilder) -> None:
    query = builder.family_query(
        tags_query=TagsQuery(selected_family_tags=["tag_a"]))

    assert cte_names(query) == ["family_base", "tagged", "family"]
    assert cte_sql(query, "family_base") == "SELECT * FROM family_table AS fa"
    assert cte_sql(query, "tagged") == (
        "SELECT family_id FROM pedigree_table AS ped "
        "WHERE ped.tag_a = 'True'")
    assert cte_sql(query, "family") == (
        "SELECT family_base.* FROM family_base "
        "JOIN tagged ON family_base.family_id = tagged.family_id")
    assert query.sql().endswith("SELECT * FROM family")


def test_two_selected_tags_join_with_and(builder: SqlQueryBuilder) -> None:
    query = builder.family_query(
        tags_query=TagsQuery(selected_family_tags=["tag_a", "tag_b"]))

    assert cte_sql(query, "tagged") == (
        "SELECT family_id FROM pedigree_table AS ped "
        "WHERE ped.tag_a = 'True' AND ped.tag_b = 'True'")


def test_selected_and_deselected_tags_in_or_mode(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(
        tags_query=TagsQuery(
            selected_family_tags=["tag_a"],
            deselected_family_tags=["tag_b"],
            tags_or_mode=True,
        ))

    assert cte_sql(query, "tagged") == (
        "SELECT family_id FROM pedigree_table AS ped "
        "WHERE ped.tag_a = 'True' OR ped.tag_b = 'False'")


def test_tags_with_persons_and_roles_chain_all_ctes(
    builder: SqlQueryBuilder,
) -> None:
    query = builder.family_query(
        person_ids=["p1"],
        roles="prb",
        tags_query=TagsQuery(selected_family_tags=["tag_a"]),
    )

    assert cte_names(query) == [
        "family_base", "tagged", "filtered_by_tags",
        "family_members", "family",
    ]
    assert cte_sql(query, "family_base") == (
        "SELECT * FROM family_table AS fa "
        "WHERE (fa.allele_in_roles & 128) <> 0 AND fa.family_id = 'f1'")
    assert cte_sql(query, "filtered_by_tags") == (
        "SELECT family_base.* FROM family_base "
        "JOIN tagged ON family_base.family_id = tagged.family_id")
    assert cte_sql(query, "family_members") == (
        "SELECT *, UNNEST(fa.allele_in_members) AS aim "
        "FROM filtered_by_tags AS fa")
    assert cte_sql(query, "family") == (
        "SELECT * FROM family_members AS fa WHERE fa.aim = 'p1'")


@pytest.mark.parametrize(
    "tags_query",
    [
        None,
        TagsQuery(),
        TagsQuery(selected_family_tags=[], deselected_family_tags=[]),
    ],
    ids=["none", "default", "empty-lists"],
)
def test_empty_tags_query_adds_no_cte(
    builder: SqlQueryBuilder, tags_query: TagsQuery | None,
) -> None:
    query = builder.family_query(roles="prb", tags_query=tags_query)

    assert cte_names(query) == []
    assert query.sql() == (
        "SELECT * FROM family_table AS fa "
        "WHERE (fa.allele_in_roles & 128) <> 0"
    )
