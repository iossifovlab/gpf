# pylint: disable=C0114,C0116
import math

import pytest
from gain.genomic_resources.histogram import (
    NullHistogram,
    NumberHistogram,
)
from pydantic import ValidationError

from gpf.pheno.common import InferenceConfig
from gpf.pheno.prepare.measure_classifier import (
    determine_histogram_type,
    inference_reference_impl,
)


def test_forced_value_type_uses_force_type_inference() -> None:
    config = InferenceConfig(value_type="str")

    values, report = inference_reference_impl(["1", "2"], config)

    assert values == ["1", "2"]
    assert report.value_type is str
    assert report.values_domain == "1, 2"


def test_none_values_stay_none_and_are_counted_without() -> None:
    values, report = inference_reference_impl(
        ["1", None, "2"], InferenceConfig())

    assert values == [1, None, 2]
    assert report.value_type is int
    assert report.count_total == 3
    assert report.count_with_values == 2
    assert report.count_without_values == 1
    assert report.values_domain == "1, 2"
    assert report.histogram_type is NullHistogram


def test_int_values_stay_int() -> None:
    values, report = inference_reference_impl(["3", "1", "2"],
                                              InferenceConfig())

    assert values == [3, 1, 2]
    assert all(isinstance(v, int) for v in values)
    assert report.min_value == 1
    assert report.max_value == 3
    assert report.count_unique_values == 3


@pytest.mark.parametrize(
    "raw_values, expected_values, minimum, maximum, domain",
    [
        (["1", "2.5"], [1.0, 2.5], 1.0, 2.5, "1.0, 2.5"),
        (["5", "0.5"], [5.0, 0.5], 0.5, 5.0, "0.5, 5.0"),
    ],
)
def test_switch_to_float_converts_bounds(
    raw_values: list[str | None], expected_values: list[float],
    minimum: float, maximum: float, domain: str,
) -> None:
    values, report = inference_reference_impl(raw_values, InferenceConfig())

    assert values == expected_values
    assert all(isinstance(v, float) for v in values)
    assert report.value_type is float
    assert report.min_value == minimum
    assert isinstance(report.min_value, float)
    assert report.max_value == maximum
    assert isinstance(report.max_value, float)
    assert report.values_domain == domain


def test_int_string_after_the_switch_becomes_float() -> None:
    values, report = inference_reference_impl(
        ["5", "1.5", "7"], InferenceConfig())

    assert values == [5.0, 1.5, 7.0]
    assert report.min_value == 1.5
    assert report.max_value == 7.0
    assert isinstance(report.max_value, float)


def test_switch_to_float_maps_earlier_none_values() -> None:
    values, _ = inference_reference_impl(
        [None, "1", "2.5"], InferenceConfig())

    assert values == [None, 1.0, 2.5]


def test_non_numeric_after_float_becomes_none() -> None:
    values, report = inference_reference_impl(
        ["1.5", "2", "x"], InferenceConfig(non_numeric_cutoff=0.5))

    assert values == [1.5, 2.0, None]
    assert report.value_type is float
    assert report.count_with_values == 2
    assert report.count_without_values == 1


def test_non_numeric_while_int_becomes_none() -> None:
    values: list[str | None] = [*(str(i) for i in range(16)), "x"]

    result, report = inference_reference_impl(values, InferenceConfig())

    assert result == [*range(16), None]
    assert report.value_type is int
    assert report.count_with_values == 16
    assert report.count_without_values == 1
    assert report.count_unique_values == 16
    assert report.values_domain == "0, 15"
    assert determine_histogram_type(report, InferenceConfig()) \
        is NumberHistogram


def test_share_above_cutoff_gives_str() -> None:
    values: list[str | None] = [*(str(i) for i in range(15)), "x"]

    result, report = inference_reference_impl(values, InferenceConfig())

    assert result is values
    assert report.value_type is str
    assert report.min_value is None
    assert report.max_value is None
    assert report.count_unique_values == 16
    assert report.values_domain.startswith("0, 1, 10, 11, ")


def test_share_equal_to_cutoff_stays_numeric() -> None:
    values, report = inference_reference_impl(
        ["1", "x"], InferenceConfig(non_numeric_cutoff=0.5))

    assert values == [1, None]
    assert report.value_type is int


def test_share_divides_by_the_count_of_values_that_are_not_none() -> None:
    # share 1/2 = 0.5 > 0.4 gives str; 1/4 = 0.25 would stay numeric
    values: list[str | None] = ["1", "x", None, None]

    _, report = inference_reference_impl(
        values, InferenceConfig(non_numeric_cutoff=0.4))

    assert report.value_type is str


def test_str_path_counts_none_values_without() -> None:
    values: list[str | None] = ["a", None, "b", None]

    result, report = inference_reference_impl(values, InferenceConfig())

    assert result is values
    assert report.count_with_values == 2
    assert report.count_without_values == 2


def test_int_and_float_spelling_count_as_one_unique_value() -> None:
    values, report = inference_reference_impl(
        ["1", "1.0", "1"], InferenceConfig())

    assert values == [1.0, 1.0, 1.0]
    assert report.count_unique_values == 1
    assert report.values_domain == "1.0, 1.0"


def test_python_number_syntax_is_accepted() -> None:
    values, report = inference_reference_impl(
        ["1_000", " 3 ", "1e3"], InferenceConfig())

    assert values == [1000.0, 3.0, 1000.0]
    assert report.values_domain == "3.0, 1000.0"


@pytest.mark.parametrize(
    "raw_values, expected_values",
    [
        (["nan", "1"], [None, 1.0]),
        (["1", "nan"], [1.0, None]),
    ],
)
def test_nan_is_missing_in_numeric_output(
    raw_values: list[str | None], expected_values: list[float | None],
) -> None:
    values, report = inference_reference_impl(raw_values, InferenceConfig())

    assert values == expected_values
    assert report.value_type is float
    assert report.min_value == 1.0
    assert isinstance(report.min_value, float)
    assert report.max_value == 1.0
    assert isinstance(report.max_value, float)
    assert report.values_domain == "1.0, 1.0"
    assert report.count_total == 2
    assert report.count_with_values == 1
    assert report.count_without_values == 1
    assert report.count_unique_values == 1


def test_nan_is_excluded_from_the_nonnumeric_numerator() -> None:
    raw_values: list[str | None] = ["nan", "1", "x", None]
    config = InferenceConfig(non_numeric_cutoff=0.5)

    values, report = inference_reference_impl(raw_values, config)

    assert values == [None, 1.0, None, None]
    assert report.value_type is float
    assert report.count_with_values == 1
    assert report.count_without_values == 3
    assert report.count_unique_values == 1


def test_nan_is_excluded_from_the_nonnumeric_denominator() -> None:
    raw_values: list[str | None] = ["nan", "1", "x", None]
    config = InferenceConfig(non_numeric_cutoff=0.4)

    values, report = inference_reference_impl(raw_values, config)

    assert values == raw_values
    assert report.value_type is str
    assert report.count_with_values == 3
    assert report.count_without_values == 1
    assert report.count_unique_values == 3
    assert report.min_value is None
    assert report.max_value is None
    assert report.values_domain == "1, nan, x"


def test_only_nan_values_have_empty_numeric_bounds() -> None:
    values, report = inference_reference_impl(
        ["nan", " NaN ", None], InferenceConfig())

    assert values == [None, None, None]
    assert report.value_type is float
    assert report.count_total == 3
    assert report.count_with_values == 0
    assert report.count_without_values == 3
    assert report.count_unique_values == 0
    assert report.min_value is None
    assert report.max_value is None
    assert report.values_domain == "None, None"


def test_infinity_strings_are_numbers() -> None:
    _, report = inference_reference_impl(
        ["inf", "-inf", "2"], InferenceConfig())

    assert report.value_type is float
    assert report.min_value == -math.inf
    assert report.max_value == math.inf


def test_empty_list() -> None:
    values, report = inference_reference_impl([], InferenceConfig())

    assert values == []
    assert report.value_type is int
    assert report.count_total == 0
    assert report.count_with_values == 0
    assert report.values_domain == "None, None"
    assert determine_histogram_type(report, InferenceConfig()) \
        is NullHistogram


def test_only_none_values_stay_numeric() -> None:
    values, report = inference_reference_impl(
        [None, None], InferenceConfig())

    assert values == [None, None]
    assert report.value_type is int
    assert report.count_with_values == 0


def test_str_domain_drops_blank_values_but_counts_them() -> None:
    _, report = inference_reference_impl(
        ["b", "a", " ", "a"], InferenceConfig())

    assert report.value_type is str
    assert report.count_unique_values == 3
    assert report.values_domain == "a, b"


def test_str_domain_keeps_the_first_20_in_string_order() -> None:
    values: list[str | None] = [f"v{i:02d}" for i in range(25, -1, -1)]

    _, report = inference_reference_impl(values, InferenceConfig())

    assert report.count_unique_values == 26
    assert report.values_domain == ", ".join(
        f"v{i:02d}" for i in range(20))


def test_str_domain_drops_blank_values_before_the_cut_at_20() -> None:
    values: list[str | None] = [" ", *(f"v{i:02d}" for i in range(25))]

    _, report = inference_reference_impl(values, InferenceConfig())

    assert report.values_domain == ", ".join(
        f"v{i:02d}" for i in range(20))


def test_true_string_is_str() -> None:
    _, report = inference_reference_impl(["True"], InferenceConfig())

    assert report.value_type is str
    assert report.values_domain == "True"


def test_min_individuals_goes_into_the_report() -> None:
    _, report = inference_reference_impl(
        ["1"], InferenceConfig(min_individuals=7))

    assert report.min_individuals == 7


def test_min_individuals_none_raises_validation_error() -> None:
    config = InferenceConfig().model_copy(update={"min_individuals": None})

    with pytest.raises(ValidationError):
        inference_reference_impl(["1"], config)
