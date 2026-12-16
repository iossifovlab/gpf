# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the columns that GeneProfileDBWriter gives the gene_profile table."""
import pathlib
from typing import Any

import duckdb
import pytest
from box import Box

from gpf.gene_profile.db import GeneProfileDBWriter


def _writer(configuration: Any) -> GeneProfileDBWriter:
    """Build a writer without a database file."""
    writer = GeneProfileDBWriter.__new__(GeneProfileDBWriter)
    writer.configuration = configuration
    return writer


def _sql(configuration: Any, *, with_types: bool = True) -> list[str]:
    columns = _writer(configuration)._gp_table_columns(with_types=with_types)
    return [c.sql() for c in columns]


def _probe_config(
    *,
    sets: list[dict] | None = None,
    scores: list[dict] | None = None,
    person_sets: list[dict] | None = None,
    statistics: list[dict] | None = None,
) -> dict:
    return {
        "gene_sets": [{
            "category": "gs",
            "sets": [{"collection_id": "c", "set_id": "s1"}]
            if sets is None else sets,
        }],
        "gene_scores": [{
            "category": "sc",
            "scores": [{"score_name": "a"}] if scores is None else scores,
        }],
        "datasets": {
            "ds": {
                "person_sets": [{"set_name": "aut"}]
                if person_sets is None else person_sets,
                "statistics": [{"id": "lgd"}]
                if statistics is None else statistics,
            },
        },
    }


def test_none_configuration_gives_only_symbol_name(
    tmp_path: pathlib.Path,
) -> None:
    writer = GeneProfileDBWriter(None, str(tmp_path / "gpdb"))

    columns = writer._gp_table_columns()

    assert [c.sql() for c in columns] == ["symbol_name VARCHAR PRIMARY KEY"]


def test_none_configuration_without_types(tmp_path: pathlib.Path) -> None:
    writer = GeneProfileDBWriter(None, str(tmp_path / "gpdb"))

    columns = writer._gp_table_columns(with_types=False)

    assert [c.sql() for c in columns] == ["symbol_name"]


def test_empty_configuration_gives_only_symbol_name() -> None:
    assert _sql({}) == ["symbol_name VARCHAR PRIMARY KEY"]


def test_probe_configuration_columns_with_types() -> None:
    assert _sql(_probe_config()) == [
        "symbol_name VARCHAR PRIMARY KEY",
        '"gs_rank" INT',
        '"c_s1" INT',
        '"sc_a" FLOAT',
        '"ds_aut_lgd" FLOAT',
        '"ds_aut_lgd_rate" FLOAT',
    ]


def test_probe_configuration_columns_without_types() -> None:
    assert _sql(_probe_config(), with_types=False) == [
        "symbol_name",
        '"gs_rank"',
        '"c_s1"',
        '"sc_a"',
        '"ds_aut_lgd"',
        '"ds_aut_lgd_rate"',
    ]


def test_symbol_name_constraints_follow_with_types() -> None:
    writer = _writer({})

    typed = writer._gp_table_columns()[0]
    untyped = writer._gp_table_columns(with_types=False)[0]

    assert typed.name == "symbol_name"
    assert len(typed.constraints) == 1
    assert untyped.kind is None
    assert untyped.constraints == []


def test_column_name_keeps_the_double_quotes() -> None:
    columns = _writer(_probe_config())._gp_table_columns()

    assert [c.name for c in columns] == [
        "symbol_name",
        '"gs_rank"',
        '"c_s1"',
        '"sc_a"',
        '"ds_aut_lgd"',
        '"ds_aut_lgd_rate"',
    ]


def test_person_set_is_the_outer_loop_of_dataset_columns() -> None:
    config = _probe_config(
        person_sets=[{"set_name": "aut"}, {"set_name": "unaf"}],
        statistics=[{"id": "lgd"}, {"id": "mis"}],
    )

    assert _sql(config, with_types=False)[4:] == [
        '"ds_aut_lgd"',
        '"ds_aut_lgd_rate"',
        '"ds_aut_mis"',
        '"ds_aut_mis_rate"',
        '"ds_unaf_lgd"',
        '"ds_unaf_lgd_rate"',
        '"ds_unaf_mis"',
        '"ds_unaf_mis_rate"',
    ]


def test_rank_column_precedes_the_set_columns_of_each_category() -> None:
    config = _probe_config(sets=[
        {"collection_id": "c", "set_id": "s1"},
        {"collection_id": "d", "set_id": "s2"},
    ])
    config["gene_sets"].append({
        "category": "gt",
        "sets": [{"collection_id": "e", "set_id": "s3"}],
    })

    assert _sql(config)[1:5] == [
        '"gs_rank" INT',
        '"c_s1" INT',
        '"d_s2" INT',
        '"gt_rank" INT',
    ]
    assert _sql(config)[5] == '"e_s3" INT'


def test_scores_follow_category_order() -> None:
    config = _probe_config(scores=[{"score_name": "a"}, {"score_name": "b"}])
    config["gene_scores"].append({
        "category": "sd", "scores": [{"score_name": "z"}],
    })

    assert _sql(config)[3:6] == [
        '"sc_a" FLOAT',
        '"sc_b" FLOAT',
        '"sd_z" FLOAT',
    ]


def test_datasets_follow_dict_order() -> None:
    config = _probe_config()
    config["datasets"]["ab"] = {
        "person_sets": [{"set_name": "p"}],
        "statistics": [{"id": "s"}],
    }

    assert _sql(config, with_types=False)[4:] == [
        '"ds_aut_lgd"',
        '"ds_aut_lgd_rate"',
        '"ab_p_s"',
        '"ab_p_s_rate"',
    ]


def test_gene_set_category_without_sets_keeps_its_rank_column() -> None:
    assert _sql(_probe_config(sets=[]), with_types=False) == [
        "symbol_name",
        '"gs_rank"',
        '"sc_a"',
        '"ds_aut_lgd"',
        '"ds_aut_lgd_rate"',
    ]


def test_score_category_without_scores_adds_no_column() -> None:
    assert _sql(_probe_config(scores=[]), with_types=False) == [
        "symbol_name",
        '"gs_rank"',
        '"c_s1"',
        '"ds_aut_lgd"',
        '"ds_aut_lgd_rate"',
    ]


def test_dataset_without_person_sets_adds_no_column() -> None:
    assert _sql(_probe_config(person_sets=[]), with_types=False) == [
        "symbol_name",
        '"gs_rank"',
        '"c_s1"',
        '"sc_a"',
    ]


def test_dataset_without_statistics_adds_no_column() -> None:
    assert _sql(_probe_config(statistics=[]), with_types=False) == [
        "symbol_name",
        '"gs_rank"',
        '"c_s1"',
        '"sc_a"',
    ]


def test_duplicate_names_are_not_checked() -> None:
    config = _probe_config(sets=[{"collection_id": "x", "set_id": "rank"}])
    config["gene_sets"][0]["category"] = "x"

    assert _sql(config, with_types=False)[1:3] == ['"x_rank"', '"x_rank"']


def test_duplicate_names_fail_the_table_creation(
    tmp_path: pathlib.Path,
) -> None:
    config = _probe_config(sets=[{"collection_id": "x", "set_id": "rank"}])
    config["gene_sets"][0]["category"] = "x"

    with pytest.raises(
        duckdb.CatalogException,
        # DuckDB 2 quotes the column name, and DuckDB 1.5 does not.
        match=r'Column with name "?x_rank"? already exists!',
    ):
        GeneProfileDBWriter(config, str(tmp_path / "gpdb"))


def test_double_quote_in_name_is_not_escaped() -> None:
    config = _probe_config()
    config["gene_sets"][0]["category"] = 'q"t'

    columns = _writer(config)._gp_table_columns()

    assert columns[1].this == '"q"t_rank"'


def test_non_empty_configuration_needs_gene_sets() -> None:
    config = _probe_config()
    del config["gene_sets"]

    with pytest.raises(KeyError, match="gene_sets"):
        _writer(config)._gp_table_columns()


def test_box_configuration_gives_the_same_columns() -> None:
    config = _probe_config()
    boxed = Box(config)
    mixed = dict(config)
    mixed["datasets"] = {"ds": Box(config["datasets"]["ds"])}

    assert _sql(boxed) == _sql(config)
    assert _sql(mixed) == _sql(config)


def test_gp_config_full_column_order(gp_config: Box) -> None:
    assert _sql(gp_config) == [
        "symbol_name VARCHAR PRIMARY KEY",
        '"relevant_gene_sets_rank" INT',
        '"main_CHD8 target genes" INT',
        '"main_FMRP Darnell" INT',
        '"protection_scores_SFARI gene score" FLOAT',
        '"protection_scores_RVIS_rank" FLOAT',
        '"protection_scores_RVIS" FLOAT',
        '"autism_scores_SFARI gene score" FLOAT',
        '"autism_scores_RVIS_rank" FLOAT',
        '"autism_scores_RVIS" FLOAT',
        '"iossifov_2014_autism_denovo_noncoding" FLOAT',
        '"iossifov_2014_autism_denovo_noncoding_rate" FLOAT',
        '"iossifov_2014_autism_denovo_missense" FLOAT',
        '"iossifov_2014_autism_denovo_missense_rate" FLOAT',
        '"iossifov_2014_unaffected_denovo_noncoding" FLOAT',
        '"iossifov_2014_unaffected_denovo_noncoding_rate" FLOAT',
        '"iossifov_2014_unaffected_denovo_missense" FLOAT',
        '"iossifov_2014_unaffected_denovo_missense_rate" FLOAT',
    ]


def test_gp_config_1_full_column_names(gp_config_1: dict) -> None:
    columns = _writer(gp_config_1)._gp_table_columns(with_types=False)

    assert [c.name for c in columns] == [
        "symbol_name",
        '"gene_set_rank"',
        '"gene_sets_test_gene_set_1"',
        '"gene_sets_test_gene_set_2"',
        '"gene_sets_test_gene_set_3"',
        '"gene_score_gene_score1"',
        '"study_1_autism_lgds"',
        '"study_1_autism_lgds_rate"',
        '"study_1_autism_denovo_missense"',
        '"study_1_autism_denovo_missense_rate"',
        '"study_1_unaffected_lgds"',
        '"study_1_unaffected_lgds_rate"',
        '"study_1_unaffected_denovo_missense"',
        '"study_1_unaffected_denovo_missense_rate"',
    ]


def test_describe_shows_the_names_without_quotes(
    tmp_path: pathlib.Path,
) -> None:
    dbfile = str(tmp_path / "gpdb")
    GeneProfileDBWriter(_probe_config(), dbfile)

    with duckdb.connect(dbfile, read_only=True) as connection:
        rows = connection.execute("DESCRIBE gene_profile").fetchall()

    assert [(r[0], r[1]) for r in rows] == [
        ("symbol_name", "VARCHAR"),
        ("gs_rank", "INTEGER"),
        ("c_s1", "INTEGER"),
        ("sc_a", "FLOAT"),
        ("ds_aut_lgd", "FLOAT"),
        ("ds_aut_lgd_rate", "FLOAT"),
    ]
