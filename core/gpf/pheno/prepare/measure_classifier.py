import enum
import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import numpy as np
from gain.genomic_resources.histogram import (
    CategoricalHistogram,
    Histogram,
    NullHistogram,
    NumberHistogram,
)
from pydantic import BaseModel

from gpf.pheno.common import InferenceConfig
from gpf.pheno.utils.commons import remove_annoying_characters


def is_nan(val: Any) -> bool:
    """Check if the passed value is a NaN."""
    if val is None:
        return True
    if isinstance(val, str) and val.strip() == "":
        return True

    return bool(type(val) in {float, np.float64, np.float32} and np.isnan(val))


class Convertible(enum.Enum):
    # pylint: disable=invalid-name
    nan = 0
    numeric = 1
    non_numeric = 2


def is_convertible_to_numeric(val: Any) -> Convertible:
    """Check if the passed string is convertible to number."""
    if val is None:
        return Convertible.nan
    if isinstance(val, str):
        val = val.strip()
        if val == "":
            return Convertible.nan
    if isinstance(val, float) and np.isnan(val):
        return Convertible.nan

    if isinstance(val, bool):
        return Convertible.non_numeric
    if isinstance(val, np.bool_):
        return Convertible.non_numeric

    try:
        val = float(val)
    except ValueError:
        pass
    else:
        return Convertible.numeric

    return Convertible.non_numeric


def convert_to_numeric(val: Any) -> float | np.float64:
    """Convert passed value to float."""
    if is_convertible_to_numeric(val) == Convertible.numeric:
        return float(val)
    return np.nan


def convert_to_string(val: Any) -> str | None:
    """Convert passed value to string."""
    if is_nan(val):
        return None

    if isinstance(val, str):
        return str(remove_annoying_characters(val))

    return str(val)


class InferenceReport(BaseModel):
    """Inference results report."""
    value_type: type
    histogram_type: type[Histogram]
    min_individuals: int
    count_total: int
    count_with_values: int
    count_without_values: int
    count_unique_values: int
    min_value: float | int | None
    max_value: float | int | None
    values_domain: str


def convert_to_float(value: int | float | str | None) -> float | None:
    try:
        if value is not None:
            return float(value)
    except ValueError:
        return None
    return value


def convert_to_int(value: int | float | str | None) -> int | None:
    try:
        if value is not None:
            return int(value)
    except ValueError:
        return None
    return value


def determine_histogram_type(
    report: InferenceReport, config: InferenceConfig,
) -> type[Histogram]:
    """Given an inference report and a configuration, return histogram type."""
    if config.histogram_type is not None:
        return _forced_histogram_type(config.histogram_type)

    if (
        config.min_individuals is not None and
        report.count_with_values < config.min_individuals
    ):
        return NullHistogram

    if report.value_type is not str:
        return _numeric_histogram_type(report, config)
    return _categorical_histogram_type(report, config)


def _forced_histogram_type(histogram_type: str) -> type[Histogram]:
    """Map a forced histogram type name to a histogram type."""
    if histogram_type == "number":
        return NumberHistogram
    if histogram_type == "categorical":
        return CategoricalHistogram
    return NullHistogram


def _numeric_histogram_type(
    report: InferenceReport, config: InferenceConfig,
) -> type[Histogram]:
    """Pick the histogram type of a numeric report by its rank."""
    if (
        config.continuous.min_rank is not None and
        report.count_unique_values >= config.continuous.min_rank
    ):
        return NumberHistogram
    if (
        config.ordinal.min_rank is not None and
        report.count_unique_values >= config.ordinal.min_rank
    ):
        return CategoricalHistogram
    return NullHistogram


def _categorical_histogram_type(
    report: InferenceReport, config: InferenceConfig,
) -> type[Histogram]:
    """Pick the histogram type of a string report by its rank."""
    if (
        report.count_unique_values is not None
        and config.categorical.min_rank is not None
        and config.categorical.max_rank is not None
        and report.count_unique_values >= config.categorical.min_rank
        and report.count_unique_values <= config.categorical.max_rank
    ):
        return CategoricalHistogram
    return NullHistogram


TransformedValuesType = \
    list[float | None] | list[int | None] | list[str | None]


def inference_reference_impl(
    values: list[str | None], config: InferenceConfig,
) -> tuple[
    TransformedValuesType,
    InferenceReport,
]:
    """Infer value and histogram type for a list of values."""
    if config.value_type is not None:
        return force_type_inference(values, config)

    scan = _scan_values(values)
    min_value = scan.min_value
    max_value = scan.max_value
    count_total = len(values)
    none_count = scan.none_count

    value_type: type[int] | type[float] | type[str] = scan.value_type
    total_with_values = count_total - none_count
    non_numeric_count = total_with_values - scan.numeric_count

    if total_with_values == 0:
        non_numeric = 0.0
    else:
        non_numeric = (
            1.0 * non_numeric_count / total_with_values
        )

    transformed_values: (
        Sequence[float | None] | Sequence[int | None] | Sequence[str | None]
    )

    if non_numeric > config.non_numeric_cutoff:
        value_type = str
        # String reports count raw values, including textual NaN.
        none_count = values.count(None)
        total_with_values = count_total - none_count
        min_value = None
        max_value = None
        values_domain = _str_values_domain(scan.unique_values)
        count_unique_values = len(scan.unique_values)
        transformed_values = values
    else:
        none_count = count_total - scan.numeric_count
        total_with_values = scan.numeric_count
        values_domain = f"{min_value}, {max_value}"
        count_unique_values = len(scan.unique_numeric_values)
        transformed_values = scan.numeric_values

    report = InferenceReport.model_validate({
        "value_type": value_type,
        "histogram_type": NullHistogram,
        "min_individuals": config.min_individuals,
        "count_total": count_total,
        "count_with_values": total_with_values,
        "count_without_values": none_count,
        "count_unique_values": count_unique_values,
        "min_value": min_value,
        "max_value": max_value,
        "values_domain": values_domain,
    })

    return transformed_values, report


@dataclass
class _ValuesScan:
    """The state of the scan of a list of values for numbers."""

    value_type: type[int] | type[float] = int
    numeric_values: list[int | float | None] = field(default_factory=list)
    unique_values: set[str] = field(default_factory=set)
    unique_numeric_values: set[int | float] = field(default_factory=set)
    min_value: int | float | None = None
    max_value: int | float | None = None
    numeric_count: int = 0
    none_count: int = 0

    def add_number(self, value: int | float) -> None:
        """Add one converted number to the scan."""
        self.numeric_values.append(value)
        self.numeric_count += 1
        self.unique_numeric_values.add(value)
        self.min_value, self.max_value = _update_min_max(
            self.min_value, self.max_value, value)

    def switch_to_float(self, value: str) -> float | None:
        """Convert a value that is not an int, and switch to float."""
        if self.value_type is not int:
            return None
        to_float = convert_to_float(value)
        if to_float is not None:
            self.value_type = float
            self.numeric_values = list(
                map(convert_to_float, self.numeric_values),
            )
            self.min_value = convert_to_float(self.min_value)
            self.max_value = convert_to_float(self.max_value)
        return to_float


def _update_min_max(
    min_value: int | float | None,
    max_value: int | float | None,
    value: int | float,
) -> tuple[int | float | None, int | float | None]:
    """Update the minimum and the maximum with one number."""
    if min_value is None or min_value > value:
        min_value = value
    if max_value is None or max_value < value:
        max_value = value
    return min_value, max_value


def _scan_values(values: list[str | None]) -> _ValuesScan:
    """Convert the values to numbers, starting with the type int."""
    scan = _ValuesScan()
    for val in values:
        if val is None:
            scan.none_count += 1
            scan.numeric_values.append(None)
            continue
        scan.unique_values.add(val)
        num_value: int | float | None
        try:
            num_value = scan.value_type(val)
        except ValueError:
            num_value = scan.switch_to_float(val)
        if num_value is None:
            scan.numeric_values.append(None)
        elif is_nan(num_value):
            scan.none_count += 1
            scan.numeric_values.append(None)
        else:
            scan.add_number(num_value)
    return scan


def _str_values_domain(unique_values: set[str]) -> str:
    """Join the first 20 values in string order, without blank values."""
    non_blank = [v for v in sorted(unique_values) if v.strip() != ""]
    return ", ".join(non_blank[:20])


def force_type_inference(
    values: list[str | None], config: InferenceConfig,
) -> tuple[TransformedValuesType, InferenceReport]:
    """Perform type inference when a type is forced."""
    count_total = len(values)
    transformed_values: TransformedValuesType = values
    value_type: type[int | float | str] = str
    if config.value_type == "str":
        value_type = str
    elif config.value_type == "int":
        value_type = int
        transformed_values = list(map(convert_to_int, values))
    elif config.value_type == "float":
        value_type = float
        transformed_values = [
            None if is_nan(value) else value
            for value in map(convert_to_float, values)
        ]
    else:
        raise ValueError("Invalid value type")

    unique_values = set(transformed_values)

    if value_type is str:
        domain_values = list(itertools.islice(
            [
                v for v in cast(set[str | None], unique_values)
                if v is not None and v.strip() != ""
            ],
            0,
            20,
        ))
        min_value = None
        max_value = None
        values_domain = ", ".join(sorted(domain_values))
    else:
        non_null_values = cast(list[float | int], list(
            filter(lambda x: x is not None, unique_values),
        ))
        min_value = min(non_null_values, default=None)
        max_value = max(non_null_values, default=None)
        values_domain = f"{min_value}, {max_value}"

    count_without_values = len(list(
        filter(lambda v: v is None, transformed_values),
    ))
    count_with_values = count_total - count_without_values
    count_unique_values = len(set(values))
    inference_report = InferenceReport.model_validate({
        "value_type": value_type,
        "histogram_type": NullHistogram,
        "min_individuals": config.min_individuals,
        "count_total": count_total,
        "count_with_values": count_with_values,
        "count_without_values": count_without_values,
        "count_unique_values": count_unique_values,
        "min_value": min_value,
        "max_value": max_value,
        "values_domain": values_domain,
    })
    return transformed_values, inference_report
