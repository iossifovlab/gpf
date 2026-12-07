# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin ``SqlSchema2Variants.build_family_variants_query_runner``."""
import logging
import re
from collections.abc import Callable
from typing import Any

import duckdb
import pandas as pd
import pytest

from gpf.duckdb_storage.duckdb_variants import DuckDbQueryDialect
from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.pedigrees.families_data import tag_families_data
from gpf.pedigrees.testing import build_families_data
from gpf.query_variants.query_runners import QueryRunner
from gpf.query_variants.sql.schema2.base_query_builder import Dialect
from gpf.query_variants.sql.schema2.base_variants import SqlSchema2Variants
from gpf.query_variants.sql.schema2.sql_query_builder import TagsQuery
from gpf.variants.attributes import Status
from gpf.variants.family_variant import FamilyVariant
from gpf.variants.variant import SummaryVariant

from .test_query_builders import (
    FAMILY_VARIANT_SCHEMA,
    PEDIGREE_SCHEMA,
    SUMMARY_ALLELE_SCHEMA,
)

PEDIGREE = """
    familyId personId dadId  momId  sex status role
    f1       m1       0      0      2   1      mom
    f1       d1       0      0      1   1      dad
    f1       p1       d1     m1     2   2      prb
    f1       s1       d1     m1     1   1      sib
    f2       m2       0      0      2   1      mom
    f2       d2       0      0      1   1      dad
    f2       p2       d2     m2     1   2      prb
"""

LOGGER_NAME = "gpf.query_variants.sql.schema2.base_variants"


class RecordingRunner(QueryRunner):
    """Keep the arguments that the function passes to the runner."""

    def __init__(self, **kwargs: Any):
        super().__init__(**kwargs)
        self.query = kwargs["query"]
        self.connection_factory = kwargs["connection_factory"]

    def run(self) -> None:
        raise NotImplementedError


CONNECTION_FACTORY = object()


class StubVariants(SqlSchema2Variants):
    """A ``SqlSchema2Variants`` with stub fetch methods."""

    RUNNER_CLASS = RecordingRunner

    def _fetch_schema(
        self,
        table: str,  # ruff: ignore[unused-method-argument]
    ) -> dict[str, str]:
        return dict(PEDIGREE_SCHEMA)

    def _fetch_summary_schema(self) -> dict[str, str]:
        return dict(SUMMARY_ALLELE_SCHEMA)

    def _fetch_family_schema(self) -> dict[str, str]:
        return dict(FAMILY_VARIANT_SCHEMA)

    def _fetch_variants_data_schema(self) -> dict[str, Any] | None:
        return None

    def _fetch_pedigree(self) -> pd.DataFrame:
        families = build_families_data(PEDIGREE)
        tag_families_data(families)
        return families.ped_df

    def _fetch_variants_blob_serializer(self) -> str:
        return "json"

    def _fetch_tblproperties(self) -> str:
        return ""

    def _get_connection_factory(self) -> Any:
        return CONNECTION_FACTORY

    def _deserialize_summary_variant(self, record: Any) -> SummaryVariant:
        raise NotImplementedError

    def _deserialize_family_variant(self, record: Any) -> FamilyVariant:
        return ("deserialized", record)  # type: ignore[return-value]


def build_variants(
    *,
    family_variant_table: str | None = "family_alleles",
    summary_allele_table: str | None = "summary_alleles",
) -> StubVariants:
    return StubVariants(
        Dialect(),
        "db",
        family_variant_table=family_variant_table,
        summary_allele_table=summary_allele_table,
        pedigree_table="pedigree",
        meta_table="meta",
    )


@pytest.fixture
def variants() -> StubVariants:
    return build_variants()


@pytest.fixture
def filter_kwargs(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record the keyword arguments of each filter function call."""
    calls: list[dict[str, Any]] = []
    original = RawFamilyVariants.family_variant_filter_function

    def recording(**kwargs: Any) -> Callable[[Any], Any]:
        calls.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(
        RawFamilyVariants, "family_variant_filter_function", recording)
    return calls


def run_query(variants: StubVariants, **kwargs: Any) -> RecordingRunner:
    runner = variants.build_family_variants_query_runner(**kwargs)
    assert isinstance(runner, RecordingRunner)
    return runner


def flat(query: str) -> str:
    """Collapse the white space of a query to single spaces."""
    return " ".join(query.split())


MISSING_TABLES = pytest.mark.parametrize("missing_table", [
    "family_variant_table",
    "summary_allele_table",
])


@MISSING_TABLES
def test_missing_table_returns_none_and_warns(
    caplog: pytest.LogCaptureFixture,
    missing_table: str,
) -> None:
    variants = build_variants(**{missing_table: None})

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        runner = variants.build_family_variants_query_runner()

    assert runner is None
    assert "No family or summary allele table defined in db" \
        in caplog.messages


@MISSING_TABLES
def test_guard_returns_before_tags_to_family_ids(
    monkeypatch: pytest.MonkeyPatch,
    missing_table: str,
) -> None:
    variants = build_variants(**{missing_table: None})
    calls: list[Any] = []
    monkeypatch.setattr(
        variants, "tags_to_family_ids", lambda *args: calls.append(args))

    runner = variants.build_family_variants_query_runner(
        tags_query=TagsQuery(selected_family_tags=["tag_trio_family"]))

    assert runner is None
    assert not calls


def test_runner_gets_connection_factory_and_query(
    variants: StubVariants,
) -> None:
    runner = run_query(variants)

    assert runner.connection_factory is CONNECTION_FACTORY
    assert flat(runner.query).startswith("SELECT ")
    assert "db.family_alleles AS fa" in runner.query
    assert "db.summary_alleles AS sa" in runner.query


def test_query_is_logged_at_info(
    variants: StubVariants,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        runner = run_query(variants)

    records = [
        rec for rec in caplog.records
        if rec.getMessage().startswith("FAMILY VARIANTS QUERY:\n")
    ]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    assert records[0].getMessage() == \
        f"FAMILY VARIANTS QUERY:\n{runner.query}"


@pytest.mark.parametrize("limit", [None, -1, -5])
def test_no_or_negative_limit_gives_no_limit(
    variants: StubVariants,
    limit: int | None,
) -> None:
    runner = run_query(variants, limit=limit)

    assert "LIMIT" not in runner.query


@pytest.mark.parametrize(("limit", "expected"), [
    (0, "LIMIT 0"),
    (3, "LIMIT 30"),
])
def test_limit_of_zero_or_more_gives_ten_times_limit(
    variants: StubVariants,
    limit: int,
    expected: str,
) -> None:
    runner = run_query(variants, limit=limit)

    assert flat(runner.query).endswith(expected)


def test_limit_is_not_passed_to_filter_function(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(variants, limit=3)

    assert len(filter_kwargs) == 1
    assert "limit" not in filter_kwargs[0]


def test_person_ids_join_the_pedigree(variants: StubVariants) -> None:
    runner = run_query(variants, person_ids=["p1", "zz"])

    query = flat(runner.query)
    assert "fa.allele_in_members AS pi" in query
    assert "ON (pi.item = pedigree.person_id)" in query
    # The builder passes the person IDs through a set, so the order of
    # the IN list depends on PYTHONHASHSEED. Compare the list as a set.
    match = re.search(r"pi\.item in \(([^)]*)\)", query)
    assert match is not None
    assert set(re.findall(r"'([^']*)'", match.group(1))) == {"p1", "zz"}


def test_empty_person_ids_join_the_pedigree_and_match_nothing(
    variants: StubVariants,
) -> None:
    runner = run_query(variants, person_ids=[])

    query = flat(runner.query)
    assert "ON (pi.item = pedigree.person_id)" in query
    assert "pi.item IS NULL" in query


def test_no_person_ids_do_not_join_the_pedigree(
    variants: StubVariants,
) -> None:
    runner = run_query(variants)

    assert "pedigree.person_id" not in runner.query
    assert "allele_in_members AS pi" not in runner.query


def test_empty_family_ids_match_no_family(variants: StubVariants) -> None:
    runner = run_query(variants, family_ids=[])

    assert "fa.family_id IS NULL" in flat(runner.query)


def test_family_ids_without_tags_query_pass_unchanged(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    runner = run_query(variants, family_ids=["f2", "f2", "zz"])

    assert "fa.family_id in ( 'f2' , 'f2' , 'zz' )" in flat(runner.query)
    assert filter_kwargs[0]["family_ids"] == ["f2", "f2", "zz"]


def test_tags_query_without_family_ids_gives_tagged_families(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    runner = run_query(
        variants,
        tags_query=TagsQuery(selected_family_tags=["tag_trio_family"]))

    assert filter_kwargs[0]["family_ids"] == ["f2"]
    assert "fa.family_id in ( 'f2' )" in flat(runner.query)


def test_tags_query_with_disjoint_family_ids_gives_empty_list(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    runner = run_query(
        variants,
        family_ids=["f1"],
        tags_query=TagsQuery(selected_family_tags=["tag_trio_family"]))

    assert filter_kwargs[0]["family_ids"] == []
    assert "fa.family_id IS NULL" in flat(runner.query)


def test_tags_query_with_family_ids_gives_intersection(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(
        variants,
        family_ids=["f1", "f2", "f1", "zz"],
        tags_query=TagsQuery(selected_family_tags=["tag_quad_family"]))

    assert filter_kwargs[0]["family_ids"] == ["f1"]


def test_tags_query_intersection_drops_duplicates_and_unknowns(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(
        variants,
        family_ids=["f1", "f2", "f1", "zz", "f2"],
        tags_query=TagsQuery(selected_family_tags=["tag_nuclear_family"]))

    assert sorted(filter_kwargs[0]["family_ids"]) == ["f1", "f2"]


def test_tags_query_without_tags_leaves_family_ids_unchanged(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(variants, family_ids=["f2", "f2"], tags_query=TagsQuery())

    assert filter_kwargs[0]["family_ids"] == ["f2", "f2"]


def test_roles_in_parent_and_child_are_combined_with_and(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(
        variants, roles_in_parent="mom", roles_in_child="prb")

    assert filter_kwargs[0]["roles"] == "(mom) and (prb)"


def test_runner_rejects_mixed_role_arguments(variants: StubVariants) -> None:
    with pytest.raises(ValueError, match="roles cannot be combined"):
        run_query(variants, roles_in_child="prb", roles="sib")


def test_roles_alone_pass_unchanged(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(variants, roles="sib")

    assert filter_kwargs[0]["roles"] == "sib"


def test_affected_status_sql_keeps_only_rows_with_affected_carriers(
    variants: StubVariants,
) -> None:
    variants.dialect = DuckDbQueryDialect()
    runner = run_query(variants, affected_statuses="affected")

    with duckdb.connect() as connection:
        connection.execute(
            """
            CREATE TEMP TABLE summary_alleles(
                bucket_index, summary_index, allele_index, summary_variant_data
            ) AS VALUES (0, 0, 1, 'summary')
            """,
        )
        connection.execute(
            """
            CREATE TEMP TABLE family_alleles(
                bucket_index, summary_index, allele_index, family_index,
                family_id, family_variant_data, allele_in_statuses
            ) AS VALUES (0, 0, 1, 0, 'f1', 'affected carrier', ?),
                        (0, 0, 1, 1, 'f2', 'unaffected carrier', ?)
            """,
            [Status.affected.value, Status.unaffected.value],
        )

        matches = connection.sql(runner.query).project("family_id").fetchall()

    assert matches == [("f1",)]


def test_affected_status_reaches_python_filter(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(variants, affected_statuses="affected")

    assert filter_kwargs[0]["affected_statuses"] == "affected"


def test_zygosity_query_study_filters_and_unknown_keyword_are_ignored(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    plain = run_query(variants)
    runner = run_query(
        variants,
        zygosity_query=object(),
        study_filters=["study_1"],
        unknown_keyword="value",
    )

    assert runner.query == plain.query
    assert filter_kwargs[1] == filter_kwargs[0]


def test_filter_function_gets_the_query_arguments(
    variants: StubVariants,
    filter_kwargs: list[dict[str, Any]],
) -> None:
    run_query(variants, person_ids=["p1"], sexes="M", variant_type="sub")

    assert filter_kwargs[0]["person_ids"] == ["p1"]
    assert filter_kwargs[0]["sexes"] == "M"
    assert filter_kwargs[0]["variant_type"] == "sub"


def test_filter_is_applied_to_the_deserialized_variant(
    variants: StubVariants,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[Any] = []

    def marker_filter(variant: Any) -> Any:
        seen.append(variant)
        return ("filtered", variant)

    def marker_factory(**_kwargs: Any) -> Callable[[Any], Any]:
        return marker_filter

    monkeypatch.setattr(
        RawFamilyVariants, "family_variant_filter_function", marker_factory)
    runner = run_query(variants)

    result = runner.deserializer("raw-record")

    assert seen == [("deserialized", "raw-record")]
    assert result == ("filtered", ("deserialized", "raw-record"))


class BaseSchemaVariants(StubVariants):
    """Use the base ``_fetch_family_schema`` and ``_fetch_summary_schema``."""

    def _fetch_summary_schema(self) -> dict[str, str]:
        return SqlSchema2Variants._fetch_summary_schema(self)

    def _fetch_family_schema(self) -> dict[str, str]:
        return SqlSchema2Variants._fetch_family_schema(self)


def test_base_family_schema_fetch_fails_without_family_table() -> None:
    with pytest.raises(AssertionError):
        BaseSchemaVariants(
            Dialect(),
            "db",
            family_variant_table=None,
            summary_allele_table="summary_alleles",
            pedigree_table="pedigree",
            meta_table="meta",
        )
