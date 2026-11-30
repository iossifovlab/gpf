# pylint: disable=W0621,C0114,C0116,W0212
# The header is the one of the other tests in this directory. W0621: the
# fixtures redefine outer names. W0212: a helper reads `_id_to_position`.
from collections.abc import Callable

import pytest

from gpf.pedigrees.family import Person
from gpf.pedigrees.layout import IndividualWithCoordinates, Layout, Line
from gpf.pedigrees.pedigrees import Individual


@pytest.fixture
def person_a(member1: Person) -> IndividualWithCoordinates:
    return IndividualWithCoordinates(
        Individual(member=member1), x=10.0, y=20.0, size=21.0)


@pytest.fixture
def person_b(member2: Person) -> IndividualWithCoordinates:
    return IndividualWithCoordinates(
        Individual(member=member2), x=30.0, y=40.0, size=10.0)


@pytest.fixture
def straight_line() -> Line:
    return Line(1.0, 2.0, 3.0, 4.0)


@pytest.fixture
def curved_line() -> Line:
    return Line(5.0, 6.0, 7.0, 8.0, curve_base_height=9.0)


@pytest.fixture
def filled_layout(
    person_a: IndividualWithCoordinates,
    person_b: IndividualWithCoordinates,
    straight_line: Line,
    curved_line: Line,
) -> Layout:
    layout = Layout()
    layout.positions = [[person_a], [], [person_b]]
    layout.lines = [straight_line, curved_line]
    return layout


def _individual_coords(layout: Layout) -> list[list[tuple[float, ...]]]:
    return [
        [(i.x, i.y, i.size) for i in generation]
        for generation in layout.positions
    ]


def _line_coords(layout: Layout) -> list[tuple[float | None, ...]]:
    return [
        (line.x1, line.y1, line.x2, line.y2, line.curve_base_height)
        for line in layout.lines
    ]


def _id_to_position_coords(
    layout: Layout,
) -> dict[Individual, tuple[float, float, float]]:
    return {
        key: (i.x, i.y, i.size)
        for key, i in layout._id_to_position.items()
    }


_FILLED_INDIVIDUALS = [
    [(10.0, 20.0, 21.0)],
    [],
    [(30.0, 40.0, 10.0)],
]
_FILLED_LINES = [
    (1.0, 2.0, 3.0, 4.0, None),
    (5.0, 6.0, 7.0, 8.0, 9.0),
]


def test_translate_moves_each_individual(filled_layout: Layout) -> None:
    filled_layout.translate(x_offset=2.5, y_offset=-4.0)

    assert _individual_coords(filled_layout) == [
        [(12.5, 16.0, 21.0)],
        [],
        [(32.5, 36.0, 10.0)],
    ]


def test_translate_moves_each_line(filled_layout: Layout) -> None:
    filled_layout.translate(x_offset=2.5, y_offset=-4.0)

    assert _line_coords(filled_layout) == [
        (3.5, -2.0, 5.5, 0.0, None),
        (7.5, 2.0, 9.5, 4.0, 9.0),
    ]


def test_translate_returns_none(filled_layout: Layout) -> None:
    translate: Callable[[float, float], object] = filled_layout.translate

    assert translate(1.0, 1.0) is None


def test_translate_defaults_change_nothing(filled_layout: Layout) -> None:
    filled_layout.translate()

    assert _individual_coords(filled_layout) == _FILLED_INDIVIDUALS
    assert _line_coords(filled_layout) == _FILLED_LINES


def test_translate_empty_layout_does_nothing() -> None:
    layout = Layout()

    layout.translate(x_offset=3.0, y_offset=4.0)

    assert not layout.positions
    assert not layout.lines


def test_translate_moves_individuals_of_id_to_position(
    layout_from_family2: list[Layout],
) -> None:
    layout = layout_from_family2[0]
    before = _id_to_position_coords(layout)

    layout.translate(x_offset=100.0, y_offset=50.0)

    assert before
    assert _id_to_position_coords(layout) == {
        key: (x + 100.0, y + 50.0, size)
        for key, (x, y, size) in before.items()
    }


def test_scale_multiplies_each_individual(filled_layout: Layout) -> None:
    filled_layout.scale(2.0)

    assert _individual_coords(filled_layout) == [
        [(20.0, 40.0, 42.0)],
        [],
        [(60.0, 80.0, 20.0)],
    ]


def test_scale_multiplies_each_line_but_not_curve_base_height(
    filled_layout: Layout,
) -> None:
    filled_layout.scale(2.0)

    assert _line_coords(filled_layout) == [
        (2.0, 4.0, 6.0, 8.0, None),
        (10.0, 12.0, 14.0, 16.0, 9.0),
    ]


def test_scale_returns_none(filled_layout: Layout) -> None:
    scale: Callable[[float], object] = filled_layout.scale

    assert scale(2.0) is None


def test_scale_default_changes_nothing(filled_layout: Layout) -> None:
    filled_layout.scale()

    assert _individual_coords(filled_layout) == _FILLED_INDIVIDUALS
    assert _line_coords(filled_layout) == _FILLED_LINES


def test_scale_empty_layout_does_nothing() -> None:
    layout = Layout()

    layout.scale(3.0)

    assert not layout.positions
    assert not layout.lines


def test_scale_multiplies_individuals_of_id_to_position(
    layout_from_family2: list[Layout],
) -> None:
    layout = layout_from_family2[0]
    before = _id_to_position_coords(layout)

    layout.scale(2.0)

    assert before
    assert _id_to_position_coords(layout) == {
        key: (x * 2.0, y * 2.0, size * 2.0)
        for key, (x, y, size) in before.items()
    }
