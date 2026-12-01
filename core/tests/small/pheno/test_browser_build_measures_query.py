# pylint: disable=W0621,C0114,C0116,W0212,W0613
from pathlib import Path
from typing import Any

import duckdb
import pytest
import sqlglot.errors

from gpf.pheno.browser import PhenoBrowser
from gpf.pheno.common import MeasureType

AGE_MALE_ASC = [
    "i1.m3", "i1.m10", "i1.m8", "i1.m7", "i1.m4", "i1.m1", "i1.m2",
]
NVIQ_FEMALE_DESC = [
    "i1.m8", "i1.m4", "i1.m1", "i1.m7", "i1.m10", "i1.m2", "i1.m3",
]


def _ids(rows: list[dict[str, Any]]) -> list[str]:
    return [row["measure_id"] for row in rows]


def _search(browser: PhenoBrowser, **kwargs: Any) -> list[dict[str, Any]]:
    return list(browser.search_measures(**kwargs))


def _measure(measure_id: str, **extra: Any) -> dict[str, Any]:
    instrument_name, measure_name = measure_id.split(".")
    return {
        "measure_id": measure_id,
        "instrument_name": instrument_name,
        "measure_name": measure_name,
        "measure_type": MeasureType.continuous.value,
        **extra,
    }


def _legacy_browser(tmp_path: Path) -> PhenoBrowser:
    dbfile = str(tmp_path / "legacy.db")
    writer = PhenoBrowser(dbfile, read_only=False)
    writer.save(_measure(
        "ins.m1",
        instrument_description="instrument desc",
        description="measure desc",
    ))
    writer.connection.execute("DROP TABLE measure_descriptions")
    writer.close()
    return PhenoBrowser(dbfile)


# --- default order -------------------------------------------------------


def test_no_sort_by_orders_by_measure_id_ascending(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    ids = _ids(_search(fake_pheno_browser))

    assert len(ids) > 1
    assert ids == sorted(ids)


@pytest.mark.parametrize("sort_by", [None, ""])
def test_order_by_desc_without_sort_by_has_no_effect(
    fake_pheno_browser: PhenoBrowser, sort_by: str | None,
) -> None:
    ids = _ids(_search(fake_pheno_browser, sort_by=sort_by, order_by="desc"))

    assert ids == sorted(ids)


# --- named sort columns --------------------------------------------------


def test_sort_by_instrument_sorts_by_measure_id(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    ids = _ids(_search(
        fake_pheno_browser, sort_by="instrument", order_by="desc"))

    assert ids == sorted(ids, reverse=True)


def test_sort_by_measure_sorts_by_measure_name(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    rows = _search(fake_pheno_browser, sort_by="measure")
    names = [row["measure_name"] for row in rows]

    assert names == sorted(names)
    assert names != sorted(names, reverse=True)


def test_sort_by_measure_type_desc_sorts_by_measure_type(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    rows = _search(fake_pheno_browser, sort_by="measure_type", order_by="desc")
    types = [row["measure_type"].value for row in rows]

    assert types == sorted(types, reverse=True)
    assert len(set(types)) > 1


def test_order_by_upper_case_desc_sorts_ascending(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    ids = _ids(_search(
        fake_pheno_browser, sort_by="instrument", order_by="DESC"))

    assert ids == sorted(ids)


# --- regression sort columns ---------------------------------------------


def test_sort_by_regression_male_ascending_puts_none_last(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    rows = _search(fake_pheno_browser, sort_by="age.male")

    assert _ids(rows)[:7] == AGE_MALE_ASC
    assert [r["age_pvalue_regression_male"] for r in rows[7:]] == [None] * 8


def test_sort_by_regression_male_descending_puts_none_last(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    rows = _search(fake_pheno_browser, sort_by="age.male", order_by="desc")

    assert _ids(rows)[:7] == AGE_MALE_ASC[::-1]
    assert [r["age_pvalue_regression_male"] for r in rows[7:]] == [None] * 8


def test_sort_by_regression_female_descending(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    rows = _search(fake_pheno_browser, sort_by="nviq.female", order_by="desc")

    assert _ids(rows)[:7] == NVIQ_FEMALE_DESC
    assert [r["nviq_pvalue_regression_female"] for r in rows[7:]] == [None] * 8


@pytest.mark.parametrize("sort_by", ["a.b.c", "nodot", "age.other"])
def test_invalid_sort_by_raises_value_error_at_first_next(
    fake_pheno_browser: PhenoBrowser, sort_by: str,
) -> None:
    result = fake_pheno_browser.search_measures(sort_by=sort_by)

    with pytest.raises(ValueError, match=f"{sort_by} is an invalid sort"):
        next(result)


@pytest.mark.parametrize("sort_by", ["a.b.c", "nodot", "age.other"])
def test_build_measures_query_raises_on_invalid_sort_by(
    fake_pheno_browser: PhenoBrowser, sort_by: str,
) -> None:
    with pytest.raises(ValueError, match=f"{sort_by} is an invalid sort"):
        fake_pheno_browser._build_measures_query(sort_by=sort_by)


def test_sort_by_unknown_regression_fails_when_the_query_runs(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    query, _ = fake_pheno_browser._build_measures_query(sort_by="nosuch.male")

    assert query is not None
    with pytest.raises(duckdb.BinderException):
        next(fake_pheno_browser.search_measures(sort_by="nosuch.male"))


# --- keyword and instrument filters --------------------------------------


def test_keyword_and_instrument_name_filter_together(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    ids = _ids(_search(fake_pheno_browser, keyword="m1", instrument_name="i1"))

    assert ids == ["i1.m1", "i1.m10"]


def test_keyword_does_not_match_instrument_name_under_instrument_filter(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    rows = _search(fake_pheno_browser, keyword="i2", instrument_name="i1")

    assert not rows


def test_keyword_matches_measure_id_under_instrument_filter(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    rows = _search(fake_pheno_browser, keyword="i1", instrument_name="i1")

    assert len(rows) == 12
    assert {row["instrument_name"] for row in rows} == {"i1"}


def test_instrument_name_alone_filters_by_instrument(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    all_rows = _search(fake_pheno_browser)
    rows = _search(fake_pheno_browser, instrument_name="i1")

    assert len(rows) == 12
    assert len(all_rows) > len(rows)


def test_empty_keyword_and_instrument_name_add_no_filter(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    all_ids = _ids(_search(fake_pheno_browser))

    ids = _ids(_search(fake_pheno_browser, keyword="", instrument_name=""))

    assert ids == all_ids


def test_quote_in_instrument_name_raises_token_error(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    with pytest.raises(sqlglot.errors.TokenError):
        next(fake_pheno_browser.search_measures(instrument_name="i'1"))


# --- descriptions --------------------------------------------------------


def test_non_legacy_browser_returns_descriptions(tmp_path: Path) -> None:
    browser = PhenoBrowser(str(tmp_path / "b.db"), read_only=False)
    browser.save(_measure(
        "ins.m1",
        instrument_description="instrument desc",
        description="measure desc",
    ))

    rows = _search(browser)

    assert not browser.is_legacy
    assert rows[0]["instrument_description"] == "instrument desc"
    assert rows[0]["description"] == "measure desc"


def test_legacy_browser_returns_none_descriptions(tmp_path: Path) -> None:
    browser = _legacy_browser(tmp_path)

    rows = _search(browser)

    assert browser.is_legacy
    assert _ids(rows) == ["ins.m1"]
    assert rows[0]["instrument_description"] is None
    assert rows[0]["description"] is None


# --- regression columns --------------------------------------------------


def test_regression_columns_follow_the_regression_ids(
    fake_pheno_browser: PhenoBrowser,
) -> None:
    _, reg_cols = fake_pheno_browser._build_measures_query()

    assert fake_pheno_browser.regression_ids == ["age", "nviq"]
    assert [col.alias for col in reg_cols] == [
        "age_figure_regression",
        "age_figure_regression_small",
        "age_pvalue_regression_male",
        "age_pvalue_regression_female",
        "nviq_figure_regression",
        "nviq_figure_regression_small",
        "nviq_pvalue_regression_male",
        "nviq_pvalue_regression_female",
    ]


def test_dashed_regression_id_gives_values_and_none(tmp_path: Path) -> None:
    browser = PhenoBrowser(str(tmp_path / "b.db"), read_only=False)
    browser.save(_measure("ins.m1"))
    browser.save(_measure("ins.m2"))
    browser.save_regression({
        "regression_id": "r-1",
        "instrument_name": "ins",
        "measure_name": "age",
        "display_name": "Age",
    })
    browser.save_regression_values({
        "regression_id": "r-1",
        "measure_id": "ins.m1",
        "figure_regression": "fig.png",
        "figure_regression_small": "fig_small.png",
        "pvalue_regression_male": 0.1,
        "pvalue_regression_female": 0.2,
    })

    rows = _search(browser)

    assert list(rows[0])[9:] == [
        "r-1_figure_regression",
        "r-1_figure_regression_small",
        "r-1_pvalue_regression_male",
        "r-1_pvalue_regression_female",
    ]
    assert list(rows[0].values())[9:] == [
        "fig.png", "fig_small.png", 0.1, 0.2,
    ]
    assert _ids(rows) == ["ins.m1", "ins.m2"]
    assert list(rows[1].values())[9:] == [None, None, None, None]


def test_regression_ids_are_read_at_each_call(tmp_path: Path) -> None:
    browser = PhenoBrowser(str(tmp_path / "b.db"), read_only=False)
    browser.save(_measure("ins.m1"))
    _, before = browser._build_measures_query()
    browser.save_regression({
        "regression_id": "r1",
        "instrument_name": "ins",
        "measure_name": "age",
        "display_name": "Age",
    })

    _, after = browser._build_measures_query()

    assert not before
    assert len(after) == 4
