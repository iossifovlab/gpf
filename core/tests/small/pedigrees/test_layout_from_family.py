# pylint: disable=C0114,C0116,W0212
import logging

import pytest

from gpf.pedigrees.family import Family
from gpf.pedigrees.layout import Layout
from gpf.pedigrees.testing import build_family

_HEADER = "familyId personId dadId momId sex status role\n"

_TRIO = (
    "f1 d1 0  0  1 1 dad\n"
    "f1 m1 0  0  2 1 mom\n"
    "f1 p1 d1 m1 1 2 prb\n"
)

_LONE = "f1 x1 0 0 1 1 sib\n"

_SECOND_TRIO = (
    "f1 d2 0  0  1 1 dad\n"
    "f1 m2 0  0  2 1 mom\n"
    "f1 p2 d2 m2 1 2 prb\n"
)

_MOM_AND_CHILD = (
    "f1 m1 0  0  2 1 mom\n"
    "f1 p1 d1 m1 1 2 prb\n"
)


def _family(*rows: str) -> Family:
    return build_family(_HEADER + "".join(rows))


def _xy(layout: Layout, person_id: str) -> tuple[float, float]:
    position = layout.id_to_position[person_id]
    return (position.x, position.y)


def _parents_x(layout: Layout, dad: str, mom: str) -> set[float]:
    return {_xy(layout, dad)[0], _xy(layout, mom)[0]}


def _lines(layout: Layout) -> list[tuple[float, float, float, float]]:
    return sorted((ln.x1, ln.y1, ln.x2, ln.y2) for ln in layout.lines)


def test_single_person_gets_one_broken_layout_without_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    family = _family("f1 p1 0 0 1 2 prb\n")

    with caplog.at_level(logging.DEBUG, logger="gpf.pedigrees.layout"):
        layouts = Layout.from_family(family)

    assert len(layouts) == 1
    assert layouts[0]._intervals is None
    assert _xy(layouts[0], "p1") == (20.0, 50.0)
    assert layouts[0].lines == []
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert "building layout" not in caplog.text


def test_two_unrelated_persons_get_one_broken_layout_without_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    family = _family("f1 p1 0 0 1 2 prb\n", "f1 p2 0 0 2 1 sib\n")

    with caplog.at_level(logging.DEBUG, logger="gpf.pedigrees.layout"):
        layouts = Layout.from_family(family)

    assert len(layouts) == 1
    assert _xy(layouts[0], "p1") == (20.0, 50.0)
    assert _xy(layouts[0], "p2") == (49.0, 50.0)
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_trio_gets_one_connected_layout(
    caplog: pytest.LogCaptureFixture,
) -> None:
    family = _family(_TRIO)

    with caplog.at_level(logging.DEBUG, logger="gpf.pedigrees.layout"):
        layouts = Layout.from_family(family)

    assert len(layouts) == 1
    layout = layouts[0]
    assert _parents_x(layout, "d1", "m1") == {10.0, 53.5}
    assert _xy(layout, "d1")[1] == 50.0
    assert _xy(layout, "m1")[1] == 50.0
    assert _xy(layout, "p1") == (31.75, 80.0)
    assert len(layout.lines) == 3
    assert (
        "gpf.pedigrees.layout",
        logging.DEBUG,
        "building layout for connected family: f1",
    ) in caplog.record_tuples


def test_trio_then_lone_person_gets_two_layouts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    family = _family(_TRIO, _LONE)

    with caplog.at_level(logging.DEBUG, logger="gpf.pedigrees.layout"):
        layouts = Layout.from_family(family)

    assert len(layouts) == 2
    trio, lone = layouts
    assert _parents_x(trio, "d1", "m1") == {10.0, 53.5}
    assert _xy(trio, "p1") == (31.75, 80.0)
    # 53.5 + 21.0 + 4.0 = 78.5, plus the 20.0 of the simple layout.
    assert _xy(lone, "x1") == (98.5, 50.0)
    warnings = [
        r.getMessage() for r in caplog.records
        if r.levelno == logging.WARNING
    ]
    assert warnings == ["missing family connections for family: f1"]
    assert "building layout for connected family" not in caplog.text


def test_lone_person_then_trio_moves_the_trio_and_its_lines() -> None:
    family = _family(_LONE, _TRIO)
    reference = Layout.from_family(_family(_TRIO))[0]

    layouts = Layout.from_family(family)

    assert len(layouts) == 2
    lone, trio = layouts
    assert _xy(lone, "x1") == (20.0, 50.0)
    assert _parents_x(trio, "d1", "m1") == {55.0, 98.5}
    assert _xy(trio, "p1") == (76.75, 80.0)
    assert _lines(trio) == sorted(
        (x1 + 45.0, y1, x2 + 45.0, y2)
        for x1, y1, x2, y2 in _lines(reference))


def test_lone_person_then_trio_applies_the_moved_layouts() -> None:
    family = _family(_LONE, _TRIO)
    layouts = Layout.from_family(family)

    for layout in layouts:
        layout.apply_to_family(family)

    assert family.persons["x1"].layout == "1:20.0,50.0"
    assert family.persons["p1"].layout == "2:76.75,80.0"


def test_translate_moves_the_shared_position_objects() -> None:
    layouts = Layout.from_family(_family(_LONE, _TRIO))

    trio = layouts[1]

    assert {id(p) for level in trio.positions for p in level} == {
        id(p) for p in trio.id_to_position.values()}


def test_second_trio_moves_right_of_the_first() -> None:
    layouts = Layout.from_family(_family(_TRIO, _SECOND_TRIO))

    assert len(layouts) == 2
    first, second = layouts
    assert _parents_x(first, "d1", "m1") == {10.0, 53.5}
    assert _parents_x(second, "d2", "m2") == {88.5, 132.0}
    assert _xy(second, "p2") == (110.25, 80.0)


def test_missing_father_is_added_to_the_family() -> None:
    family = _family(_MOM_AND_CHILD)

    layouts = Layout.from_family(family)

    assert len(layouts) == 1
    assert set(layouts[0].id_to_position) == {"d1", "m1", "p1"}
    father = family.persons["d1"]
    assert father.generated
    assert father.missing
    assert father.member_index == -1


def test_missing_father_without_add_missing_members_is_broken() -> None:
    family = _family(_MOM_AND_CHILD)

    layouts = Layout.from_family(family, add_missing_members=False)

    assert len(layouts) == 1
    assert _xy(layouts[0], "m1") == (20.0, 50.0)
    assert _xy(layouts[0], "p1") == (49.0, 50.0)
    assert set(family.persons) == {"m1", "p1"}


def test_components_ignore_add_missing_members_false() -> None:
    with_add = Layout.from_family(_family(_TRIO, _LONE))

    without_add = Layout.from_family(
        _family(_TRIO, _LONE), add_missing_members=False)

    assert len(without_add) == len(with_add) == 2
    assert _parents_x(without_add[0], "d1", "m1") == _parents_x(
        with_add[0], "d1", "m1")
    assert _xy(without_add[0], "p1") == _xy(with_add[0], "p1")
    assert _xy(without_add[1], "x1") == _xy(with_add[1], "x1")


def test_component_with_missing_father_adds_the_father() -> None:
    family = _family(
        _TRIO,
        "f1 m2 0  0  2 1 mom\n",
        "f1 p2 d2 m2 1 2 sib\n",
    )

    layouts = Layout.from_family(family)

    assert len(layouts) == 2
    assert "d2" in family.persons
    assert set(layouts[1].id_to_position) == {"d2", "m2", "p2"}


def test_components_preserve_original_member_indices() -> None:
    family = _family(_TRIO, _SECOND_TRIO)
    before = {p.person_id: p.member_index for p in family.full_members}

    layouts = Layout.from_family(family)
    for layout in layouts:
        layout.apply_to_family(family)

    assert {
        p.person_id: p.member_index for p in family.full_members
    } == before


def test_lone_person_preserves_original_member_index() -> None:
    family = _family(_TRIO, _LONE)
    before = family.persons["x1"].member_index

    Layout.from_family(family)

    assert family.persons["x1"].member_index == before == 3


@pytest.mark.parametrize("reverse_rows", [False, True])
@pytest.mark.parametrize("_build", range(8))
def test_mates_use_person_id_order_for_valid_orientation(
    *, reverse_rows: bool, _build: int,
) -> None:
    rows = [
        "f1 z_dad 0 0 1 1 dad\n",
        "f1 a_mom 0 0 2 1 mom\n",
        "f1 child z_dad a_mom 1 2 prb\n",
    ]
    family = _family(*(reversed(rows) if reverse_rows else rows))

    layout, = Layout.from_family(family)

    assert _xy(layout, "a_mom") == (10.0, 50.0)
    assert _xy(layout, "z_dad") == (53.5, 50.0)
    assert _xy(layout, "child") == (31.75, 80.0)
    assert len(layout.lines) == 3


@pytest.mark.parametrize("reverse_rows", [False, True])
def test_mate_connections_take_priority_over_person_id_order(
    *, reverse_rows: bool,
) -> None:
    rows = [
        "f1 z_dad 0 0 1 1 dad\n",
        "f1 a_mom 0 0 2 1 mom\n",
        "f1 b_mom 0 0 2 1 mom\n",
        "f1 child1 z_dad a_mom 1 2 prb\n",
        "f1 child2 z_dad b_mom 1 1 sib\n",
    ]
    family = _family(*(reversed(rows) if reverse_rows else rows))

    layout, = Layout.from_family(family)

    assert _xy(layout, "a_mom")[0] < _xy(layout, "z_dad")[0]
    assert _xy(layout, "z_dad")[0] < _xy(layout, "b_mom")[0]
    assert len(layout.lines) == 6
