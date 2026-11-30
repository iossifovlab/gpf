# pylint: disable=C0114,C0116
"""Pin the behavior of ``Allele.__init__``."""
from typing import Any

import numpy as np
import pytest

from gpf.variants.core import Allele


def test_stores_given_values() -> None:
    allele = Allele("1", 5, pos_end=7, ref="AC", alt="AT")

    assert (allele.chrom, allele.position, allele.end_position) == \
        ("1", 5, 7)
    assert (allele.reference, allele.alternative) == ("AC", "AT")


@pytest.mark.parametrize("args,kwargs", [
    ((1, 5), {}),
    (("1", "5"), {}),
    (("1", 5.0), {}),
    (("1", np.int64(5)), {}),
    (("1", 5), {"pos_end": "9"}),
    (("1", 5), {"alt": 1}),
    (("1", 5), {"ref": 1}),
])
def test_bad_argument_types_raise_assertion_error(
    args: tuple, kwargs: dict[str, Any],
) -> None:
    with pytest.raises(AssertionError):
        Allele(*args, **kwargs)


def test_bool_position_passes_the_int_assert() -> None:
    allele = Allele("1", True)  # ruff: ignore[boolean-positional-value-in-call]

    assert allele.allele_type == Allele.Type.position


def test_given_allele_type_is_kept_as_it_is() -> None:
    allele = Allele("1", 5, ref="A", alt="T",
                    allele_type=Allele.Type.complex)

    assert allele.allele_type == Allele.Type.complex
    assert allele.end_position is None


def test_given_allele_type_keeps_missing_pos_end() -> None:
    allele = Allele("1", 5, allele_type=Allele.Type.large_deletion)

    assert allele.end_position is None


def test_given_allele_type_keeps_given_pos_end() -> None:
    allele = Allele("1", 5, pos_end=100,
                    allele_type=Allele.Type.large_duplication)

    assert allele.end_position == 100


@pytest.mark.parametrize("allele_type", ["sub", 0, 1.5])
def test_given_allele_type_not_a_type_raises_value_error(
    allele_type: Any,
) -> None:
    with pytest.raises(
        ValueError,
        match=r"Can not determine the type of variant: 1:5 A->T",
    ):
        Allele("1", 5, ref="A", alt="T", allele_type=allele_type)


@pytest.mark.parametrize("kwargs", [
    {},
    {"pos_end": 0},
    {"ref": "", "alt": ""},
    {"ref": "A"},
    {"ref": "A", "alt": ""},
    {"ref": "AC", "pos_end": 9},
])
def test_position_allele_is_inferred(kwargs: dict[str, Any]) -> None:
    allele = Allele("1", 5, **kwargs)

    assert allele.allele_type == Allele.Type.position
    assert allele.end_position == 5


@pytest.mark.parametrize("kwargs", [
    {"pos_end": 9},
    {"alt": "T"},
    {"ref": "", "alt": "T"},
    {"pos_end": 9, "alt": "T"},
])
def test_no_inferred_type_raises_attribute_error(
    kwargs: dict[str, Any],
) -> None:
    with pytest.raises(AttributeError, match="_allele_type"):
        Allele("1", 5, **kwargs)


@pytest.mark.parametrize("ref,alt,allele_type,end_position", [
    ("A", "T", Allele.Type.substitution, 5),
    ("A", "A", Allele.Type.substitution, 5),
    ("AC", "AT", Allele.Type.substitution, 6),
    ("A", "AT", Allele.Type.small_insertion, 5),
    ("GA", "GAT", Allele.Type.small_insertion, 6),
    ("AT", "A", Allele.Type.small_deletion, 6),
    ("GAT", "GA", Allele.Type.small_deletion, 7),
    ("AC", "GT", Allele.Type.complex, 6),
    ("A", "TG", Allele.Type.complex, 5),
    ("TG", "A", Allele.Type.complex, 6),
    ("ACG", "TTA", Allele.Type.complex, 7),
])
def test_ref_and_alt_classify_the_trimmed_pair(
    ref: str, alt: str, allele_type: Allele.Type, end_position: int,
) -> None:
    allele = Allele("1", 5, ref=ref, alt=alt)

    assert allele.allele_type == allele_type
    assert allele.end_position == end_position


def test_trim_keeps_untrimmed_values() -> None:
    allele = Allele("1", 5, ref="AC", alt="AT")

    assert allele.position == 5
    assert allele.reference == "AC"
    assert allele.alternative == "AT"


def test_given_truthy_pos_end_wins_over_computed_end() -> None:
    allele = Allele("1", 5, ref="AC", alt="AT", pos_end=20)

    assert allele.allele_type == Allele.Type.substitution
    assert allele.end_position == 20


def test_pos_end_zero_is_replaced_by_computed_end() -> None:
    allele = Allele("1", 5, ref="ACG", alt="A", pos_end=0)

    assert allele.allele_type == Allele.Type.small_deletion
    assert allele.end_position == 7
