# pylint: disable=W0621,C0114,C0116
import math
import pathlib
from typing import Any

import pytest

from gpf.gene_profile.db import GeneProfileDB


def _config(
    *,
    person_sets: tuple[str, ...] = ("aut",),
    statistics: tuple[str, ...] = ("mis",),
) -> dict[str, Any]:
    return {
        "gene_sets": [
            {
                "category": "cat",
                "sets": [
                    {"set_id": "s1", "collection_id": "main"},
                    {"set_id": "s2", "collection_id": "main"},
                ],
            },
        ],
        "gene_scores": [
            {
                "category": "sc",
                "scores": [{"score_name": "RVIS", "format": "%s"}],
            },
        ],
        "datasets": {
            "ds": {
                "person_sets": [
                    {"set_name": name, "collection_name": "phenotype"}
                    for name in person_sets
                ],
                "statistics": [
                    {"id": stat_id, "effects": ["missense"]}
                    for stat_id in statistics
                ],
            },
        },
    }


@pytest.fixture
def gpdb(tmp_path: pathlib.Path) -> GeneProfileDB:
    return GeneProfileDB(_config(), str(tmp_path / "gpdb"))


def _row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "symbol_name": "G",
        "sc_RVIS": 1.5,
        "main_s1": 1,
        "main_s2": 0,
        "ds_aut_mis": 3,
        "ds_aut_mis_rate": 0.12345,
    }
    row.update(overrides)
    return row


def test_full_row_builds_every_cell(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row())

    assert result == {
        "geneSymbol": "G",
        "sc.RVIS": 1.5,
        "cat_rank.s1": "✓",
        "cat_rank.s2": None,
        "ds.aut.mis": "3 (0.12)",
    }


def test_keys_come_in_group_order(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row())

    assert list(result) == [
        "geneSymbol", "sc.RVIS", "cat_rank.s1", "cat_rank.s2", "ds.aut.mis",
    ]


def test_zero_values_become_none(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(
        _row(main_s1=0, ds_aut_mis=0),
    )

    assert result["cat_rank.s1"] is None
    assert result["ds.aut.mis"] is None


def test_zero_score_stays_zero(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row(sc_RVIS=0.0))

    assert result["sc.RVIS"] == 0.0


def test_none_values_become_none(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(
        _row(sc_RVIS=None, main_s1=None, ds_aut_mis=None),
    )

    assert result["sc.RVIS"] is None
    assert result["cat_rank.s1"] is None
    assert result["ds.aut.mis"] is None


def test_zero_count_never_reads_the_rate(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(
        _row(ds_aut_mis=0, ds_aut_mis_rate=None),
    )

    assert result["ds.aut.mis"] is None


@pytest.mark.parametrize("count, expected", [(3, "3"), (3.0, "3.0")])
def test_count_with_none_rate_shows_the_count_alone(
    gpdb: GeneProfileDB, count: float, expected: str,
) -> None:
    result = gpdb.gp_from_table_row(
        _row(ds_aut_mis=count, ds_aut_mis_rate=None),
    )

    assert result["ds.aut.mis"] == expected


def test_count_with_zero_rate(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row(ds_aut_mis=2, ds_aut_mis_rate=0.0))

    assert result["ds.aut.mis"] == "2 (0.0)"


def test_float_count_keeps_its_float_form(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row(ds_aut_mis=3.0))

    assert result["ds.aut.mis"] == "3.0 (0.12)"


def test_rate_is_rounded_without_zero_padding(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row(ds_aut_mis_rate=1.005))

    assert result["ds.aut.mis"] == "3 (1.0)"


def test_nan_score_stays_nan(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row(sc_RVIS=math.nan))

    assert math.isnan(result["sc.RVIS"])


def test_any_truthy_gene_set_value_counts(gpdb: GeneProfileDB) -> None:
    result = gpdb.gp_from_table_row(_row(main_s1=2))

    assert result["cat_rank.s1"] == "✓"


def test_missing_row_key_raises_key_error(gpdb: GeneProfileDB) -> None:
    row = _row()
    del row["ds_aut_mis"]

    with pytest.raises(KeyError, match="ds_aut_mis"):
        gpdb.gp_from_table_row(row)


def test_none_configuration_raises_key_error(tmp_path: pathlib.Path) -> None:
    gpdb = GeneProfileDB(None, str(tmp_path / "gpdb"))

    with pytest.raises(KeyError, match="gene_scores"):
        gpdb.gp_from_table_row({"symbol_name": "X"})


def test_empty_config_lists_give_only_the_symbol(
    tmp_path: pathlib.Path,
) -> None:
    config: dict[str, Any] = {
        "gene_sets": [], "gene_scores": [], "datasets": {},
    }
    gpdb = GeneProfileDB(config, str(tmp_path / "gpdb"))

    assert gpdb.gp_from_table_row({"symbol_name": "X"}) == {
        "geneSymbol": "X",
    }


def test_empty_config_categories_give_only_the_symbol(
    tmp_path: pathlib.Path,
) -> None:
    config = {
        "gene_sets": [{"category": "cat", "sets": []}],
        "gene_scores": [{"category": "sc", "scores": []}],
        "datasets": {"ds": {"person_sets": [], "statistics": []}},
    }
    gpdb = GeneProfileDB(config, str(tmp_path / "gpdb"))

    assert gpdb.gp_from_table_row({"symbol_name": "X"}) == {
        "geneSymbol": "X",
    }


def test_dataset_keys_follow_person_set_then_statistic_order(
    tmp_path: pathlib.Path,
) -> None:
    config = _config(person_sets=("a", "b"), statistics=("x", "y"))
    gpdb = GeneProfileDB(config, str(tmp_path / "gpdb"))
    row = _row()
    for name in ("ds_a_x", "ds_a_y", "ds_b_x", "ds_b_y"):
        row[name] = 1
        row[f"{name}_rate"] = 0.5

    result = gpdb.gp_from_table_row(row)

    assert list(result)[-4:] == ["ds.a.x", "ds.a.y", "ds.b.x", "ds.b.y"]
    assert result["ds.a.x"] == "1 (0.5)"
