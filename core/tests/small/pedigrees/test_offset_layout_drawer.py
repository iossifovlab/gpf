# pylint: disable=C0114,C0116,W0212
from collections.abc import Iterator

import matplotlib.pyplot as plt
import pytest
from matplotlib.figure import Figure
from matplotlib.table import Table

from gpf.pedigrees.drawing import OffsetLayoutDrawer
from gpf.pedigrees.family import Family, Person
from gpf.pedigrees.layout import Layout


@pytest.fixture(autouse=True)
def close_figures() -> Iterator[None]:
    plt.close("all")
    yield
    plt.close("all")


def _person(
    person_id: str, sex: int, *,
    mom_id: str = "0", dad_id: str = "0",
    status: int = 1, role: str = "unknown", family_id: str = "f",
) -> Person:
    return Person(
        family_id=family_id, person_id=person_id,
        mom_id=mom_id, dad_id=dad_id,
        sex=sex, status=status, role=role,
    )


def _trio_layouts() -> list[Layout]:
    family = Family.from_persons([
        _person("m", 2, role="mom"),
        _person("d", 1, role="dad"),
        _person("c", 1, mom_id="m", dad_id="d", status=2, role="prb"),
    ])
    return Layout.from_family(family)


def test_draw_without_arguments_makes_a_pyplot_figure_with_one_axes() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts())

    figure = drawer.draw()

    assert plt.get_fignums() == [figure.number]
    assert tuple(figure.get_size_inches()) == (7.0, 10.0)
    assert len(figure.axes) == 1
    assert figure.axes[0].get_position().bounds == pytest.approx(
        (0.1, 0.3, 0.8, 0.6))


def _family_table(figure: Figure) -> Table:
    return figure.axes[1].tables[0]


def _table_rows(figure: Figure) -> list[list[str]]:
    cells = _family_table(figure).get_celld()
    row_count = 1 + max(row for row, _ in cells)
    return [
        [cells[row, col].get_text().get_text() for col in range(10)]
        for row in range(row_count)
    ]


def test_draw_without_arguments_draws_the_members_with_the_axis_off() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts())

    figure = drawer.draw()

    ax_pedigree = figure.axes[0]
    assert not ax_pedigree.axison
    assert [text.get_text() for text in ax_pedigree.texts] == ["d", "m", "c"]
    assert len(ax_pedigree.patches) == 4
    assert len(ax_pedigree.lines) == 3
    assert figure.texts == []


def test_constructor_defaults_hide_the_family_table() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts())

    assert drawer.show_family is False
    assert drawer.figsize == (7, 10)


@pytest.mark.parametrize("tags", [None, set()])
@pytest.mark.parametrize("title", [None, ""])
def test_falsy_tags_and_title_add_no_text(
    tags: set[str] | None, title: str | None,
) -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts())

    figure = drawer.draw(title=title, tags=tags)

    assert len(figure.axes) == 1
    assert [text.get_text() for text in figure.axes[0].texts] == [
        "d", "m", "c"]
    assert figure.texts == []


def test_tags_go_sorted_into_a_box_at_the_bottom_right() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts())

    figure = drawer.draw(tags={"b", "a"})

    ax_pedigree = figure.axes[0]
    tag_text = ax_pedigree.texts[-1]
    assert tag_text.get_text() == "a\nb"
    assert tag_text.get_position() == (0.99, 0.01)
    assert tag_text.get_transform() is ax_pedigree.transAxes
    assert tag_text.get_fontsize() == 5
    assert tag_text.get_verticalalignment() == "bottom"
    assert tag_text.get_horizontalalignment() == "right"
    bbox = tag_text.get_bbox_patch()
    assert bbox is not None
    assert bbox.get_facecolor() == pytest.approx(
        (0.96, 0.87, 0.70, 0.5), abs=0.01)


def test_title_is_a_centered_figure_text() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts())

    figure = drawer.draw(title="T")

    assert [
        (text.get_text(), text.get_position(),
         text.get_horizontalalignment())
        for text in figure.texts
    ] == [("T", (0.5, 0.9), "center")]


def test_show_family_moves_the_pedigree_and_adds_a_family_axes() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts(), show_family=True)

    figure = drawer.draw()

    ax_pedigree, ax_family = figure.axes
    assert ax_pedigree.get_position().bounds == pytest.approx(
        (0.1, 0.35, 0.8, 0.55))
    assert ax_family.get_position().bounds == pytest.approx(
        (0.1, 0.1, 0.8, 0.3))
    assert not ax_family.axison
    assert len(ax_family.tables) == 1


def test_family_table_lists_the_members_in_position_order() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts(), show_family=True)

    figure = drawer.draw()

    rows = _table_rows(figure)
    assert rows[0] == [
        "familyId", "individualId", "father", "mother", "sex",
        "status", "role", "layout", "generated", "not_sequenced",
    ]
    assert rows[1:] == [
        ["f", "d", "", "", "M", "unaffected", "dad", "", "", ""],
        ["f", "m", "", "", "F", "unaffected", "mom", "", "", ""],
        ["f", "c", "d", "m", "M", "affected", "prb", "", "", ""],
    ]


def test_family_axes_keep_a_callable_table_method() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts(), show_family=True)

    figure = drawer.draw()

    assert callable(figure.axes[1].table)


def test_family_table_lists_the_members_layout_by_layout() -> None:
    first = Family.from_persons([
        _person("m1", 2, role="mom"),
        _person("d1", 1, role="dad"),
        _person("c1", 1, mom_id="m1", dad_id="d1", status=2, role="prb"),
    ])
    second = Family.from_persons([
        _person("m2", 2, family_id="g"),
        _person("d2", 1, family_id="g"),
        _person("c2", 1, mom_id="m2", dad_id="d2", family_id="g"),
    ])
    layouts = Layout.from_family(first) + Layout.from_family(second)
    drawer = OffsetLayoutDrawer(layouts, show_family=True)

    figure = drawer.draw()

    assert len(layouts) == 2
    assert [row[1] for row in _table_rows(figure)[1:]] == [
        "d1", "m1", "c1", "d2", "m2", "c2"]


def test_family_table_marks_missing_parents_generated() -> None:
    family = Family.from_persons([
        _person("c", 1, mom_id="m", dad_id="d", status=2, role="prb"),
    ])
    drawer = OffsetLayoutDrawer(
        Layout.from_family(family), show_family=True)

    figure = drawer.draw()

    assert _table_rows(figure)[1:] == [
        ["f", "d", "", "", "M", "unspecified", "unknown", "", "G", "N"],
        ["f", "m", "", "", "F", "unspecified", "unknown", "", "G", "N"],
        ["f", "c", "d", "m", "M", "affected", "prb", "", "", ""],
    ]


def test_family_without_parents_draws_no_line() -> None:
    family = Family.from_persons([_person("a", 1), _person("b", 2)])
    layouts = Layout.from_family(family)
    drawer = OffsetLayoutDrawer(layouts, show_family=True)

    figure = drawer.draw()

    assert len(layouts) == 1
    assert len(figure.axes[0].lines) == 0
    assert [row[1] for row in _table_rows(figure)[1:]] == ["a", "b"]


def test_given_figure_is_returned_and_keeps_its_size() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts())
    given = Figure(figsize=(3, 4))

    figure = drawer.draw(figure=given)

    assert figure is given
    assert tuple(figure.get_size_inches()) == (3.0, 4.0)
    assert len(figure.axes) == 1
    assert plt.get_fignums() == []


def test_second_draw_adds_axes_over_the_old_axes() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts(), show_family=True)
    figure = drawer.draw(title="A")

    again = drawer.draw(figure=figure, title="B")

    assert again is figure
    assert len(figure.axes) == 4
    assert [text.get_text() for text in figure.texts] == ["A", "B"]


def test_family_table_stays_on_the_given_unmanaged_figure() -> None:
    drawer = OffsetLayoutDrawer(_trio_layouts(), show_family=True)
    given = Figure()

    figure = drawer.draw(figure=given)

    assert figure is given
    assert [len(axes.tables) for axes in figure.axes] == [0, 1]
    assert plt.get_fignums() == []


def test_family_table_stays_on_the_given_noncurrent_pyplot_figure() -> None:
    first = plt.figure()
    current = plt.figure()
    current_axes = current.add_subplot()
    drawer = OffsetLayoutDrawer(_trio_layouts(), show_family=True)

    drawer.draw(figure=first)

    assert [len(axes.tables) for axes in first.axes] == [0, 1]
    assert current.axes == [current_axes]
    assert len(current_axes.tables) == 0
    assert plt.get_fignums() == [first.number, current.number]
    assert plt.gcf() is current


def test_draw_leaves_the_given_layouts_unchanged() -> None:
    def coordinates() -> list[tuple[float, float]]:
        return [
            (ind.x, ind.y)
            for layout in layouts
            for level in layout.positions
            for ind in level
        ]

    layouts = _trio_layouts()
    before = coordinates()
    drawer = OffsetLayoutDrawer(layouts)

    drawer.draw()

    assert coordinates() == before


def test_empty_layouts_raise_value_error() -> None:
    with pytest.raises(
        ValueError, match=r"max\(\) iterable argument is empty",
    ):
        OffsetLayoutDrawer([])
