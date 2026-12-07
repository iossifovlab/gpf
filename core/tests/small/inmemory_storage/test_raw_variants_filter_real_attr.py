# pylint: disable=C0114,C0116,W0621
import math
from io import StringIO
from typing import Any

import numpy as np
import pytest

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.pedigrees.family import Family
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants.variant import SummaryAllele

from .test_raw_variants_filter_allele import PED1, make_allele

# The range forms of a filter: no bound, only a max, only a min, both.
NO_BOUND = (None, None)
ONLY_MAX = (None, 1)
ONLY_MIN = (1, None)
BOTH_BOUNDS = (0, 1)
RANGE_FORMS = [NO_BOUND, ONLY_MAX, ONLY_MIN, BOTH_BOUNDS]


@pytest.fixture
def trio() -> Family:
    families = FamiliesLoader(StringIO(PED1), ped_sep=",").load()
    return families["f1"]


def summary_allele(attributes: dict[str, Any]) -> SummaryAllele:
    return SummaryAllele(
        "chr1", 10, "A", "T", summary_index=0, allele_index=1,
        attributes=attributes)


def filter_real_attr(
    allele: SummaryAllele,
    real_attr_filter: list[tuple[str, tuple[Any, Any]]], *,
    is_frequency: bool = False,
) -> bool:
    return RawFamilyVariants.filter_real_attr(
        allele, real_attr_filter, is_frequency=is_frequency)


def test_empty_filter_accepts_the_allele() -> None:
    assert filter_real_attr(summary_allele({"k": 5}), []) is True


@pytest.mark.parametrize("ranges", RANGE_FORMS)
def test_missing_key_rejects_the_allele(ranges: tuple[Any, Any]) -> None:
    allele = summary_allele({"other": 0.5})

    assert filter_real_attr(allele, [("k", ranges)]) is False


@pytest.fixture(params=[None, math.nan, np.float32("nan")])
def null_value(request: pytest.FixtureRequest) -> Any:
    return request.param


@pytest.fixture(params=["summary", "family"])
def allele_with_null_attribute(
    request: pytest.FixtureRequest, trio: Family, null_value: Any,
) -> SummaryAllele:
    attributes = {"k": null_value}
    if request.param == "family":
        return make_allele(trio, attributes=attributes)
    return summary_allele(attributes)


@pytest.mark.parametrize("ranges", [NO_BOUND, ONLY_MAX])
@pytest.mark.parametrize(("is_frequency", "expected"), [
    (False, False),
    (True, True),
])
def test_null_value_without_lower_bound_requires_a_frequency_filter(
    allele_with_null_attribute: SummaryAllele, ranges: tuple[Any, Any],
    is_frequency: bool, expected: bool,
) -> None:
    result = filter_real_attr(
        allele_with_null_attribute, [("k", ranges)],
        is_frequency=is_frequency)

    assert result is expected


@pytest.mark.parametrize("ranges", [ONLY_MIN, BOTH_BOUNDS])
def test_frequency_filter_with_lower_bound_rejects_null_value(
    allele_with_null_attribute: SummaryAllele, ranges: tuple[Any, Any],
) -> None:
    result = filter_real_attr(
        allele_with_null_attribute, [("k", ranges)], is_frequency=True)

    assert result is False


@pytest.mark.parametrize(("val", "expected"), [
    (0, True),
    (1.5, True),
    ("x", True),
])
def test_no_bound_accepts_non_null_values(
    val: Any, expected: bool,
) -> None:
    allele = summary_allele({"k": val})

    assert filter_real_attr(allele, [("k", NO_BOUND)]) is expected


@pytest.mark.parametrize(("val", "expected"), [
    (-1, True),
    (0, True),
    (1, False),
    (math.nan, False),
])
def test_only_max_accepts_non_null_values_up_to_the_max(
    val: Any, expected: bool,
) -> None:
    allele = summary_allele({"k": val})

    assert filter_real_attr(allele, [("k", (None, 0))]) is expected


@pytest.mark.parametrize(("val", "expected"), [
    (None, False),
    (0, False),
    (1, True),
    (2, True),
    (math.nan, False),
])
def test_only_min_rejects_none_and_values_below_the_min(
    val: Any, expected: bool,
) -> None:
    allele = summary_allele({"k": val})

    assert filter_real_attr(allele, [("k", ONLY_MIN)]) is expected


@pytest.mark.parametrize(("val", "expected"), [
    (None, False),
    (-0.5, False),
    (0, True),
    (0.5, True),
    (1, True),
    (1.5, False),
    (math.nan, False),
])
def test_both_bounds_are_inclusive(
    val: Any, expected: bool,
) -> None:
    allele = summary_allele({"k": val})

    assert filter_real_attr(allele, [("k", BOTH_BOUNDS)]) is expected


def test_inverted_range_rejects_the_value_without_an_error() -> None:
    allele = summary_allele({"k": 1.5})

    assert filter_real_attr(allele, [("k", (2, 1))]) is False


@pytest.mark.parametrize("val", [
    0, 1, 2, 0.5, np.float32(1.0), np.int64(2)])
@pytest.mark.parametrize("rmin", [None, 0, 1, 2])
@pytest.mark.parametrize("rmax", [None, 0, 1, 2])
def test_frequency_and_real_attribute_filters_agree_for_non_null_values(
    val: Any, rmin: Any, rmax: Any,
) -> None:
    allele = summary_allele({"k": val})
    real_attr_filter = [("k", (rmin, rmax))]

    plain = filter_real_attr(allele, real_attr_filter)
    frequency = filter_real_attr(
        allele, real_attr_filter, is_frequency=True)

    assert plain is frequency


@pytest.mark.parametrize("ranges", [ONLY_MAX, ONLY_MIN, BOTH_BOUNDS])
def test_numpy_value_gives_a_python_bool(ranges: tuple[Any, Any]) -> None:
    allele = summary_allele({"k": np.float32(1.0)})

    result = filter_real_attr(allele, [("k", ranges)])

    assert isinstance(result, bool)


def test_failing_key_does_not_stop_the_loop() -> None:
    allele = summary_allele({"a": 5, "b": "x"})

    with pytest.raises(TypeError):
        filter_real_attr(allele, [("a", (0, 1)), ("b", (0, 1))])


def test_missing_later_key_rejects_after_a_failing_key() -> None:
    allele = summary_allele({"a": 5})

    assert filter_real_attr(
        allele, [("a", (0, 1)), ("b", (0, 1))]) is False


def test_missing_key_returns_before_the_loop_reaches_a_later_key() -> None:
    allele = summary_allele({"b": "x"})

    assert filter_real_attr(
        allele, [("a", (0, 1)), ("b", (0, 1))]) is False


def test_all_keys_must_pass() -> None:
    allele = summary_allele({"a": 0.5, "b": 2})

    assert filter_real_attr(
        allele, [("a", (0, 1)), ("b", (None, 3))]) is True
    assert filter_real_attr(
        allele, [("a", (0, 1)), ("b", (None, 1))]) is False


def test_range_of_three_values_raises_value_error() -> None:
    allele = summary_allele({"k": 0.5})

    with pytest.raises(ValueError, match="too many values to unpack"):
        filter_real_attr(allele, [("k", (0, 1, 2))])  # type: ignore[list-item]


# FamilyAllele, as _filter_allele_attributes passes it.

@pytest.mark.parametrize(("ranges", "val", "expected"), [
    (ONLY_MAX, 2, False),
    (ONLY_MIN, None, False),
    (ONLY_MIN, 1, True),
    (BOTH_BOUNDS, 0.5, True),
    (BOTH_BOUNDS, 1.5, False),
])
def test_family_allele_follows_the_same_range_checks(
    trio: Family, ranges: tuple[Any, Any], val: Any,
    expected: bool,
) -> None:
    allele = make_allele(trio, attributes={"k": val})

    assert filter_real_attr(allele, [("k", ranges)]) is expected


def test_family_allele_without_the_key_is_rejected(trio: Family) -> None:
    allele = make_allele(trio, attributes={"other": 0.5})

    assert filter_real_attr(allele, [("k", BOTH_BOUNDS)]) is False


@pytest.mark.parametrize(("count", "expected"), [
    (0, True),
    (1, True),
    (2, False),
])
def test_family_allele_ultra_rare_filter(
    trio: Family, count: int, expected: bool,
) -> None:
    allele = make_allele(trio, attributes={"af_allele_count": count})
    ultra_rare: list[tuple[str, tuple[Any, Any]]] = [
        ("af_allele_count", (None, 1))]

    assert filter_real_attr(
        allele, ultra_rare, is_frequency=True) is expected
