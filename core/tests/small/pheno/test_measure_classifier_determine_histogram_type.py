# pylint: disable=C0114,C0116
from typing import Any

import pytest
from gain.genomic_resources.histogram import (
    CategoricalHistogram,
    Histogram,
    NullHistogram,
    NumberHistogram,
)

from gpf.pheno.common import InferenceConfig, RankRange
from gpf.pheno.prepare.measure_classifier import (
    InferenceReport,
    determine_histogram_type,
    inference_reference_impl,
)


def _report(**kwargs: Any) -> InferenceReport:
    fields: dict[str, Any] = {
        "value_type": int,
        "histogram_type": NullHistogram,
        "min_individuals": 1,
        "count_total": 20,
        "count_with_values": 20,
        "count_without_values": 0,
        "count_unique_values": 5,
        "min_value": 0,
        "max_value": 4,
        "values_domain": "0, 4",
    }
    fields.update(kwargs)
    return InferenceReport(**fields)


@pytest.mark.parametrize(
    "forced, expected",
    [
        ("number", NumberHistogram),
        ("categorical", CategoricalHistogram),
        ("null", NullHistogram),
        ("", NullHistogram),
        ("something", NullHistogram),
    ],
)
def test_forced_histogram_type(
    forced: str, expected: type[Histogram],
) -> None:
    config = InferenceConfig(histogram_type=forced)

    result = determine_histogram_type(_report(value_type=str), config)

    assert result is expected


def test_forced_number_wins_over_min_individuals() -> None:
    config = InferenceConfig(histogram_type="number", min_individuals=5)
    report = _report(count_with_values=0, count_unique_values=0)

    assert determine_histogram_type(report, config) is NumberHistogram


def test_below_min_individuals_gives_null() -> None:
    config = InferenceConfig(min_individuals=21)

    result = determine_histogram_type(_report(count_unique_values=50), config)

    assert result is NullHistogram


@pytest.mark.parametrize("value_type", [None, "int", "float"])
@pytest.mark.parametrize(
    "min_individuals, expected",
    [(2, CategoricalHistogram), (3, NullHistogram)],
)
def test_min_individuals_counts_only_converted_numbers(
    value_type: str | None,
    min_individuals: int,
    expected: type[Histogram],
) -> None:
    config = InferenceConfig(
        value_type=value_type, min_individuals=min_individuals,
        non_numeric_cutoff=0.5,
    )

    _, report = inference_reference_impl(["1", "x", "2", None], config)
    result = determine_histogram_type(report, config)

    assert report.count_with_values == 2
    assert result is expected


def test_at_min_individuals_is_not_null() -> None:
    config = InferenceConfig(min_individuals=20)

    result = determine_histogram_type(_report(count_unique_values=50), config)

    assert result is NumberHistogram


def test_min_individuals_none_skips_the_check() -> None:
    config = InferenceConfig().model_copy(update={"min_individuals": None})
    report = _report(count_with_values=0, count_unique_values=50)

    assert determine_histogram_type(report, config) is NumberHistogram


@pytest.mark.parametrize("value_type", [int, float, bool])
def test_numeric_at_continuous_min_rank_gives_number(
    value_type: type,
) -> None:
    config = InferenceConfig()

    result = determine_histogram_type(
        _report(value_type=value_type, count_unique_values=10), config)

    assert result is NumberHistogram


def test_numeric_below_continuous_min_rank_gives_categorical() -> None:
    config = InferenceConfig()

    result = determine_histogram_type(_report(count_unique_values=9), config)

    assert result is CategoricalHistogram


def test_numeric_continuous_min_rank_none_falls_to_ordinal() -> None:
    config = InferenceConfig(continuous=RankRange(min_rank=None))

    result = determine_histogram_type(
        _report(count_unique_values=1000), config)

    assert result is CategoricalHistogram


def test_numeric_below_ordinal_min_rank_gives_null() -> None:
    config = InferenceConfig(ordinal=RankRange(min_rank=5))

    result = determine_histogram_type(_report(count_unique_values=4), config)

    assert result is NullHistogram


def test_numeric_at_ordinal_min_rank_gives_categorical() -> None:
    config = InferenceConfig(ordinal=RankRange(min_rank=5))

    result = determine_histogram_type(_report(count_unique_values=5), config)

    assert result is CategoricalHistogram


def test_numeric_ordinal_min_rank_none_gives_null() -> None:
    config = InferenceConfig(ordinal=RankRange(min_rank=None))

    result = determine_histogram_type(_report(count_unique_values=5), config)

    assert result is NullHistogram


def test_numeric_zero_unique_values_gives_null() -> None:
    config = InferenceConfig(min_individuals=0)

    result = determine_histogram_type(_report(count_unique_values=0), config)

    assert result is NullHistogram


def test_numeric_count_unique_values_none_raises_type_error() -> None:
    config = InferenceConfig()
    report = _report().model_copy(update={"count_unique_values": None})

    with pytest.raises(TypeError):
        determine_histogram_type(report, config)


@pytest.mark.parametrize("count_unique", [1, 7, 15])
def test_str_within_categorical_range_gives_categorical(
    count_unique: int,
) -> None:
    config = InferenceConfig()

    result = determine_histogram_type(
        _report(value_type=str, count_unique_values=count_unique), config)

    assert result is CategoricalHistogram


@pytest.mark.parametrize("count_unique", [0, 16])
def test_str_outside_categorical_range_gives_null(count_unique: int) -> None:
    config = InferenceConfig(min_individuals=0)

    result = determine_histogram_type(
        _report(value_type=str, count_unique_values=count_unique), config)

    assert result is NullHistogram


@pytest.mark.parametrize(
    "categorical",
    [
        RankRange(min_rank=None, max_rank=15),
        RankRange(min_rank=1, max_rank=None),
    ],
)
def test_str_categorical_bound_none_gives_null(
    categorical: RankRange,
) -> None:
    config = InferenceConfig(categorical=categorical)

    result = determine_histogram_type(
        _report(value_type=str, count_unique_values=5), config)

    assert result is NullHistogram


def test_str_count_unique_values_none_gives_null() -> None:
    config = InferenceConfig()
    report = _report(value_type=str).model_copy(
        update={"count_unique_values": None})

    assert determine_histogram_type(report, config) is NullHistogram


def test_str_ignores_continuous_and_ordinal_ranges() -> None:
    config = InferenceConfig(
        continuous=RankRange(min_rank=1),
        ordinal=RankRange(min_rank=1),
        categorical=RankRange(min_rank=100, max_rank=200),
    )

    result = determine_histogram_type(
        _report(value_type=str, count_unique_values=50), config)

    assert result is NullHistogram
