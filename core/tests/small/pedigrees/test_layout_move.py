# pylint: disable=C0114,C0116,W0212
import pytest

from gpf.pedigrees.family import Person
from gpf.pedigrees.layout import IndividualWithCoordinates, Layout
from gpf.pedigrees.pedigrees import Individual


def _individual(person_id: str) -> Individual:
    return Individual(member=Person(
        person_id=person_id,
        family_id="fam",
        mom_id="0",
        dad_id="0",
        sex="1",
        status="1",
        role="unknown",
        generated=False,
    ))


class _Levels:
    """A hand-made layout with fixed x values on each level."""

    def __init__(self, *levels: list[tuple[str, float]]) -> None:
        self.by_id: dict[str, Individual] = {}
        self.layout = Layout()
        for positions in levels:
            level = []
            for person_id, x in positions:
                individual = _individual(person_id)
                self.by_id[person_id] = individual
                self.layout._id_to_position[individual] = (
                    IndividualWithCoordinates(individual, x, 0.0))
                level.append(individual)
            self.layout._individuals_by_rank.append(level)

    def pos(self, person_id: str) -> IndividualWithCoordinates:
        return self.layout._id_to_position[self.by_id[person_id]]

    def move(
        self, person_ids: list[str], offset: float,
        already_moved: set[str] | None = None,
        **kwargs: float,
    ) -> int:
        moved = None
        if already_moved is not None:
            moved = {self.pos(p) for p in already_moved}
        return self.layout._move(
            [self.pos(p) for p in person_ids], offset, moved, **kwargs)

    def xs(self, *person_ids: str) -> list[float]:
        return [self.pos(p).x for p in person_ids]


def _abcd() -> _Levels:
    return _Levels([("a", 0.0), ("b", 30.0), ("c", 60.0), ("d", 90.0)])


@pytest.mark.parametrize("offset", [9e-6, -9e-6])
def test_offset_below_threshold_moves_nothing(offset: float) -> None:
    levels = _abcd()

    moved = levels.move(["d"], offset)

    assert moved == 0
    assert levels.xs("a", "b", "c", "d") == [0.0, 30.0, 60.0, 90.0]


def test_offset_at_threshold_moves() -> None:
    levels = _abcd()

    moved = levels.move(["d"], 1e-5)

    assert moved == 1
    assert levels.xs("d") == [90.0 + 1e-5]


def test_last_moves_right_alone() -> None:
    levels = _abcd()

    moved = levels.move(["d"], 10.0)

    assert moved == 1
    assert levels.xs("a", "b", "c", "d") == [0.0, 30.0, 60.0, 100.0]


def test_move_right_short_of_the_next_position() -> None:
    # d at 90 is past the new end 70, so d stays.
    levels = _abcd()

    moved = levels.move(["c"], 10.0)

    assert moved == 1
    assert levels.xs("c", "d") == [70.0, 90.0]


def test_move_right_pushes_the_chain() -> None:
    # b moves by 40 - 30 + 16 + 21 = 47, and so on down the chain.
    levels = _abcd()

    moved = levels.move(["a"], 40.0)

    assert moved == 4
    assert levels.xs("a", "b", "c", "d") == [40.0, 77.0, 114.0, 151.0]


def test_move_right_just_short_of_a_blocker() -> None:
    levels = _abcd()

    moved = levels.move(["a"], 29.9)

    assert moved == 1
    assert levels.xs("a", "b") == [29.9, 30.0]


def test_blocker_range_is_closed_at_the_new_end() -> None:
    levels = _abcd()

    moved = levels.move(["a"], 30.0)

    assert moved == 4
    assert levels.xs("a", "b", "c", "d") == [30.0, 67.0, 104.0, 141.0]


def test_first_moves_left_alone() -> None:
    levels = _abcd()

    moved = levels.move(["a"], -10.0)

    assert moved == 1
    assert levels.xs("a") == [-10.0]


def test_move_left_short_of_the_previous_position() -> None:
    levels = _abcd()

    moved = levels.move(["b"], -10.0)

    assert moved == 1
    assert levels.xs("a", "b") == [0.0, 20.0]


def test_move_left_pushes_the_chain() -> None:
    levels = _abcd()

    moved = levels.move(["d"], -40.0)

    assert moved == 4
    assert levels.xs("a", "b", "c", "d") == [-61.0, -24.0, 13.0, 50.0]


def test_blocker_range_is_closed_at_the_new_start() -> None:
    # a moves by 0 - 0 - 16 - 21 = -37.
    levels = _abcd()

    moved = levels.move(["b"], -30.0)

    assert moved == 2
    assert levels.xs("a", "b") == [-37.0, 0.0]


def test_move_takes_the_whole_slice_of_the_level() -> None:
    levels = _abcd()

    moved = levels.move(["a", "c"], 5.0)

    assert moved == 3
    assert levels.xs("a", "b", "c", "d") == [5.0, 35.0, 65.0, 90.0]


def test_min_gap_zero_without_blocker() -> None:
    levels = _abcd()

    moved = levels.move(["c"], 10.0, min_gap=0.0)

    assert moved == 1
    assert levels.xs("c") == [70.0]


def test_recursive_push_right_keeps_min_gap() -> None:
    levels = _abcd()

    moved = levels.move(["b"], 40.0, min_gap=0.0)

    assert moved == 3
    assert levels.xs("a", "b", "c", "d") == [0.0, 70.0, 91.0, 112.0]


def test_recursive_push_left_keeps_min_gap() -> None:
    levels = _abcd()

    moved = levels.move(["c"], -40.0, min_gap=0.0)

    assert moved == 3
    assert levels.xs("a", "b", "c", "d") == [-22.0, -1.0, 20.0, 90.0]


def test_already_moved_is_not_a_blocker() -> None:
    levels = _abcd()

    moved = levels.move(["c"], 40.0, already_moved={"d"})

    assert moved == 1
    assert levels.xs("c", "d") == [100.0, 90.0]


def test_already_moved_blocker_out_of_range() -> None:
    levels = _abcd()

    moved = levels.move(["c"], 10.0, already_moved={"d"})

    assert moved == 1
    assert levels.xs("c", "d") == [70.0, 90.0]


def test_already_moved_is_not_a_blocker_to_the_left() -> None:
    levels = _abcd()

    moved = levels.move(["b"], -40.0, already_moved={"a"})

    assert moved == 1
    assert levels.xs("a", "b") == [0.0, -10.0]


def test_already_moved_input_is_dropped() -> None:
    levels = _abcd()

    moved = levels.move(["b", "c"], 10.0, already_moved={"b"})

    assert moved == 1
    assert levels.xs("b", "c") == [30.0, 70.0]


def test_all_inputs_already_moved_raise_type_error() -> None:
    levels = _abcd()

    with pytest.raises(TypeError, match="reduce"):
        levels.move(["b"], 10.0, already_moved={"b"})


def test_all_inputs_already_moved_below_threshold_return_zero() -> None:
    levels = _abcd()

    moved = levels.move(["b"], 1e-6, already_moved={"b"})

    assert moved == 0


@pytest.mark.parametrize("offset", [10.0, 1e-6])
def test_empty_input_raises_assertion_error(offset: float) -> None:
    levels = _abcd()

    with pytest.raises(AssertionError):
        levels.layout._move([], offset)


def test_duplicate_input_moves_once() -> None:
    levels = _abcd()

    moved = levels.move(["b", "b"], 10.0)

    assert moved == 1
    assert levels.xs("b") == [40.0]


def _reversed_level() -> _Levels:
    return _Levels([("h", 60.0), ("w2", 30.0), ("w1", 0.0)])


def test_level_order_against_x_order_gives_empty_slice() -> None:
    levels = _reversed_level()

    moved = levels.move(["w1", "h"], 10.0)

    assert moved == 0
    assert levels.xs("h", "w2", "w1") == [60.0, 30.0, 0.0]


def test_reversed_level_single_input_moves() -> None:
    levels = _reversed_level()

    moved = levels.move(["w1"], 10.0)

    assert moved == 1
    assert levels.xs("w1") == [10.0]


def test_blocker_is_found_by_x_not_by_level_order() -> None:
    levels = _reversed_level()

    moved = levels.move(["w2"], 40.0)

    assert moved == 2
    assert levels.xs("w2", "h") == [70.0, 107.0]


def _two_levels() -> _Levels:
    return _Levels(
        [("a", 0.0), ("b", 30.0)],
        [("c", 35.0), ("e", 70.0)])


def test_move_stays_on_the_level_of_the_inputs() -> None:
    levels = _two_levels()

    moved = levels.move(["a"], 40.0)

    assert moved == 2
    assert levels.xs("a", "b", "c", "e") == [40.0, 77.0, 35.0, 70.0]


def test_inputs_from_two_levels_raise_value_error() -> None:
    levels = _two_levels()

    with pytest.raises(ValueError, match="not in list"):
        levels.move(["a", "e"], 5.0)


def test_position_on_no_level_raises_assertion_error() -> None:
    levels = _abcd()
    stray = _individual("z")
    position = IndividualWithCoordinates(stray, 10.0, 0.0)

    with pytest.raises(AssertionError):
        levels.layout._move([position], 5.0)


def test_already_moved_set_is_not_changed() -> None:
    levels = _abcd()
    already_moved = {levels.pos("d")}

    levels.layout._move([levels.pos("a")], 40.0, already_moved)

    assert already_moved == {levels.pos("d")}


def test_small_gap_to_the_next_position_is_kept_small() -> None:
    # c at 35 is 5 right of the new end of b, which is less than min_gap.
    levels = _Levels([("a", 0.0), ("b", 20.0), ("c", 35.0)])

    moved = levels.move(["b"], 10.0)

    assert moved == 1
    assert levels.xs("b", "c") == [30.0, 35.0]
