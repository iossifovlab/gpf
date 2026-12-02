# pylint: disable=W0621,C0114,C0116,W0212,W0613,too-many-lines
import pathlib
from collections.abc import Generator, Sequence
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd
import pytest

from gpf.pheno.graphs import draw_categorical_violin_distribution
from gpf.pheno.pheno_data import Measure
from gpf.pheno.prepare_data import PreparePhenoBrowserBase
from gpf.variants.attributes import Role, Sex, Status


@pytest.fixture(autouse=True)
def close_figures() -> Generator[None, None, None]:
    plt.close("all")
    yield
    plt.close("all")


def make_df(
    values: Sequence[Any],
    *,
    roles: Sequence[Role] | None = None,
    sexes: Sequence[Sex] | None = None,
    statuses: Sequence[Status] | None = None,
) -> pd.DataFrame:
    count = len(values)
    if roles is None:
        roles = [Role.prb] * count
    if sexes is None:
        sexes = [
            Sex.male if index % 2 == 0 else Sex.female
            for index in range(count)
        ]
    if statuses is None:
        statuses = [Status.affected] * count
    return pd.DataFrame({
        "m": list(values),
        "role": list(roles),
        "sex": list(sexes),
        "status": list(statuses),
    })


def ytick_labels() -> list[str]:
    return [label.get_text() for label in plt.gca().get_yticklabels()]


def xtick_labels() -> list[str]:
    return [label.get_text() for label in plt.gca().get_xticklabels()]


def test_empty_frame_returns_false_and_opens_a_figure() -> None:
    df = make_df([])

    drawn = draw_categorical_violin_distribution(df, "m")

    assert drawn is False
    assert len(plt.get_fignums()) == 1


def test_empty_frame_with_given_ax_opens_no_new_figure() -> None:
    _, ax = plt.subplots()
    df = make_df([])

    drawn = draw_categorical_violin_distribution(df, "m", ax=ax)

    assert drawn is False
    assert len(plt.get_fignums()) == 1


def test_no_column_with_three_people_returns_false() -> None:
    df = make_df(["a", "b"])

    drawn = draw_categorical_violin_distribution(df, "m")

    assert drawn is False
    assert len(plt.get_fignums()) == 1


def test_draws_categories_ordered_by_count() -> None:
    df = make_df(["a", "b", "b", "c", "c", "c"])

    drawn = draw_categorical_violin_distribution(df, "m")

    assert drawn is True
    assert len(plt.get_fignums()) == 2
    assert ytick_labels() == ["c", "b", "a"]


def test_draws_the_column_label_limits_bars_and_legend() -> None:
    df = make_df(["a", "b", "b", "c", "c", "c"])

    draw_categorical_violin_distribution(df, "m")

    ax = plt.gca()
    assert xtick_labels() == [
        "probands\n$\\it{affected}$\nall:   6\nM:    3\nF:    3",
    ]
    assert ax.get_xlim() == (-4.0, 4.0)
    assert ax.get_ylim() == (-1.0, 3.0)
    assert len(ax.patches) == 6
    legend = ax.get_legend()
    assert legend is not None
    assert legend.get_title().get_text() == "Sex"


def test_draws_the_axis_labels() -> None:
    df = make_df(["a", "b", "b", "c", "c", "c"])

    draw_categorical_violin_distribution(df, "m")

    assert plt.gca().get_ylabel() == "m"
    assert plt.gca().get_xlabel() == "role"


def test_writes_male_and_female_counts_for_each_category() -> None:
    df = make_df(["a", "b", "b", "c", "c", "c"])

    draw_categorical_violin_distribution(df, "m")

    texts = [text.get_text() for text in plt.gca().texts]
    # Male and female count of c, then b, then a.
    assert texts == ["1", "2", "1", "1", "1", "0"]


def test_equal_counts_keep_the_order_of_first_appearance() -> None:
    df = make_df(["b", "a", "b", "a"])

    draw_categorical_violin_distribution(df, "m")

    assert ytick_labels() == ["b", "a"]


def test_given_roles_definition_names_the_column() -> None:
    df = make_df(
        ["a", "a", "a"], roles=[Role.prb, Role.sib, Role.sib],
    )

    drawn = draw_categorical_violin_distribution(
        df, "m", roles_definition={"pp": [Role.prb, Role.sib]},
    )

    assert drawn is True
    assert xtick_labels()[0].split("\n")[0] == "pp"


def test_empty_roles_definition_returns_false() -> None:
    df = make_df(["a", "a", "a"])

    drawn = draw_categorical_violin_distribution(
        df, "m", roles_definition={},
    )

    assert drawn is False


def test_empty_role_name_joins_the_role_names() -> None:
    df = make_df(
        ["a", "a", "a"], roles=[Role.prb, Role.sib, Role.sib],
    )

    drawn = draw_categorical_violin_distribution(
        df, "m", roles_definition={"": [Role.prb, Role.sib]},
    )

    assert drawn is True
    assert xtick_labels()[0].split("\n")[0] == "prb, sib"


def test_given_ax_is_ignored_and_a_new_figure_is_drawn() -> None:
    _, given_ax = plt.subplots()
    df = make_df(["a", "a", "a"])

    drawn = draw_categorical_violin_distribution(df, "m", ax=given_ax)

    assert drawn is True
    assert len(given_ax.patches) == 0
    assert len(plt.get_fignums()) == 2
    assert plt.gca() is not given_ax


def test_numerical_categories_sort_values_as_numbers() -> None:
    df = make_df(["10", "2", "2", "1"])

    draw_categorical_violin_distribution(df, "m", numerical_categories=True)

    assert ytick_labels() == ["1", "2", "10"]


def test_without_numerical_categories_numbers_sort_by_count() -> None:
    df = make_df(["10", "2", "2", "1"])

    draw_categorical_violin_distribution(df, "m")

    assert ytick_labels() == ["2", "10", "1"]


def test_numerical_categories_reject_a_value_that_is_not_a_number() -> None:
    df = make_df(["a", "b", "c"])

    with pytest.raises(
        ValueError, match="could not convert string to float: 'a'",
    ):
        draw_categorical_violin_distribution(
            df, "m", numerical_categories=True,
        )


def test_max_categories_drops_the_least_frequent_values() -> None:
    df = make_df(["a", "a", "a", "b", "b", "c"])

    draw_categorical_violin_distribution(df, "m", max_categories=2)

    assert ytick_labels() == ["a", "b"]
    assert len(plt.gca().patches) == 4


def test_max_categories_of_one_draws_one_category() -> None:
    df = make_df(["a", "a", "a", "b", "b", "c"])

    draw_categorical_violin_distribution(df, "m", max_categories=1)

    assert ytick_labels() == ["a"]
    assert plt.gca().get_ylim() == (-1.0, 1.0)


def test_max_categories_of_zero_raises_value_error() -> None:
    df = make_df(["a", "a", "a"])

    with pytest.raises(
        ValueError,
        match="zero-size array to reduction operation minimum "
        "which has no identity",
    ):
        draw_categorical_violin_distribution(df, "m", max_categories=0)


def test_default_max_categories_draws_twelve_values() -> None:
    values = [f"v{index:02d}" for index in range(12) for _ in range(2)]
    values.append("v12")
    df = make_df(values)

    draw_categorical_violin_distribution(df, "m")

    labels = ytick_labels()
    assert len(labels) == 12
    assert "v12" not in labels
    assert len(plt.gca().patches) == 24


@pytest.mark.filterwarnings(
    "ignore:invalid value encountered in scalar divide:RuntimeWarning",
)
def test_column_with_no_male_and_no_female_raises_value_error() -> None:
    df = make_df(["a", "a", "a"], sexes=[Sex.unspecified] * 3)

    with pytest.raises(ValueError, match="arange: cannot compute length"):
        draw_categorical_violin_distribution(df, "m")


def test_unspecified_sex_counts_in_all_but_in_no_bar() -> None:
    df = make_df(
        ["a", "a", "a"],
        sexes=[Sex.male, Sex.unspecified, Sex.unspecified],
    )

    drawn = draw_categorical_violin_distribution(df, "m")

    assert drawn is True
    lines = xtick_labels()[0].split("\n")
    assert lines[2:] == ["all:   3", "M:    1", "F:    0"]


def test_affected_and_unaffected_make_two_columns() -> None:
    df = make_df(
        ["a"] * 6,
        statuses=[Status.affected] * 3 + [Status.unaffected] * 3,
    )

    drawn = draw_categorical_violin_distribution(df, "m")

    assert drawn is True
    assert len(xtick_labels()) == 2
    assert plt.gca().get_xlim() == (-4.0, 8.0)


def test_unspecified_status_makes_no_column() -> None:
    df = make_df(["a"] * 4, statuses=[Status.unspecified] * 4)

    drawn = draw_categorical_violin_distribution(df, "m")

    assert drawn is False


def test_none_value_shows_as_nan() -> None:
    df = make_df([None, None, "a"])

    draw_categorical_violin_distribution(df, "m")

    assert ytick_labels() == ["nan", "a"]


def test_long_value_wraps_at_twenty_characters() -> None:
    value = "x" * 45
    df = make_df([value] * 3)

    draw_categorical_violin_distribution(df, "m")

    assert ytick_labels() == ["x" * 20 + "\n" + "x" * 20 + "\n" + "x" * 5]


def test_input_frame_is_unchanged() -> None:
    df = make_df(["a", "b", "b", "c", "c", "c"])
    expected = df.copy()

    draw_categorical_violin_distribution(df, "m")

    assert "m_numerical" not in df.columns
    pd.testing.assert_frame_equal(df, expected)


def test_build_values_categorical_distribution_leaves_one_figure_open(
    tmp_path: pathlib.Path,
) -> None:
    measure = Measure("i1.m", "m")
    measure.instrument_name = "i1"
    df = make_df(["a", "a", "a"]).rename(columns={"m": "i1.m"})

    result = PreparePhenoBrowserBase.build_values_categorical_distribution(
        "pheno", str(tmp_path), df, measure,
    )

    assert result == {
        "figure_distribution_small": "pheno/i1/i1.m.distribution_small.png",
        "figure_distribution": "pheno/i1/i1.m.distribution.png",
    }
    assert (tmp_path / "pheno/i1/i1.m.distribution_small.png").exists()
    assert (tmp_path / "pheno/i1/i1.m.distribution.png").exists()
    assert len(plt.get_fignums()) == 1
