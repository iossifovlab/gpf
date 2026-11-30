# pylint: disable=C0114,C0116
from typing import Any

import pytest
from gain.genomic_resources.histogram import (
    CategoricalHistogram,
    CategoricalHistogramConfig,
    NullHistogram,
    NumberHistogram,
    NumberHistogramConfig,
)

from gpf.pheno.common import MeasureHistogramConfigs, MeasureType
from gpf.pheno.pheno_import import MeasureReport, merge_histogram_configs
from gpf.pheno.prepare.measure_classifier import InferenceReport


def _report(
    histogram_type: type,
    instrument: str = "i1",
    measure: str = "m1",
) -> MeasureReport:
    inference_report = InferenceReport.model_validate({
        "value_type": str,
        "histogram_type": histogram_type,
        "min_individuals": 0,
        "count_total": 0,
        "count_with_values": 0,
        "count_without_values": 0,
        "count_unique_values": 0,
        "min_value": 0,
        "max_value": 0,
        "values_domain": "",
    })
    return MeasureReport.model_validate({
        "measure_name": measure,
        "instrument_name": instrument,
        "inference_report": inference_report,
        "db_name": "",
        "measure_type": MeasureType.continuous,
    })


def _configs(
    number: dict[str, Any] | None = None,
    categorical: dict[str, Any] | None = None,
) -> MeasureHistogramConfigs:
    return MeasureHistogramConfigs.model_validate({
        "number_config": number or {},
        "categorical_config": categorical or {},
    })


def test_number_later_keys_win_in_order_of_specificity() -> None:
    configs = _configs(number={
        "*.*": {"number_of_bins": 1, "x_log_scale": True},
        "i1.*": {"number_of_bins": 2},
        "*.m1": {"number_of_bins": 3},
        "i1.m1": {"number_of_bins": 4},
    })

    result = merge_histogram_configs(configs, _report(NumberHistogram))

    assert isinstance(result, NumberHistogramConfig)
    assert result.number_of_bins == 4
    assert result.x_log_scale is True


def test_measure_key_wins_over_instrument_key() -> None:
    configs = _configs(number={
        "*.m1": {"number_of_bins": 3},
        "i1.*": {"number_of_bins": 2},
    })

    result = merge_histogram_configs(configs, _report(NumberHistogram))

    assert isinstance(result, NumberHistogramConfig)
    assert result.number_of_bins == 3


def test_instrument_key_wins_over_star_star_key() -> None:
    configs = _configs(number={
        "i1.*": {"number_of_bins": 2},
        "*.*": {"number_of_bins": 1},
    })

    result = merge_histogram_configs(configs, _report(NumberHistogram))

    assert isinstance(result, NumberHistogramConfig)
    assert result.number_of_bins == 2


def test_only_exact_key_starts_from_default_config() -> None:
    configs = _configs(number={"i1.m1": {"number_of_bins": 4}})

    result = merge_histogram_configs(configs, _report(NumberHistogram))

    expected = NumberHistogramConfig.default_config(None).to_dict()
    expected["number_of_bins"] = 4
    assert result == NumberHistogramConfig.from_dict(expected)


def test_number_with_none_configs_returns_none() -> None:
    assert merge_histogram_configs(None, _report(NumberHistogram)) is None


def test_categorical_with_none_configs_returns_none() -> None:
    assert merge_histogram_configs(
        None, _report(CategoricalHistogram)) is None


def test_null_histogram_returns_none() -> None:
    configs = _configs(
        number={"*.*": {"number_of_bins": 1}},
        categorical={"*.*": {"label_rotation": 1}},
    )

    assert merge_histogram_configs(configs, _report(NullHistogram)) is None


def test_empty_configs_returns_none_for_number_report() -> None:
    result = merge_histogram_configs(
        MeasureHistogramConfigs(), _report(NumberHistogram))

    assert result is None


def test_no_matching_key_returns_none() -> None:
    configs = _configs(number={
        "i2.*": {"number_of_bins": 2},
        "*.m2": {"number_of_bins": 3},
        "i2.m1": {"number_of_bins": 4},
    })

    assert merge_histogram_configs(configs, _report(NumberHistogram)) is None


def test_only_categorical_config_gives_none_for_number_report() -> None:
    configs = _configs(categorical={"*.*": {"label_rotation": 1}})

    assert merge_histogram_configs(configs, _report(NumberHistogram)) is None


def test_empty_mapping_matches_and_gives_default_config() -> None:
    configs = _configs(number={"*.*": {}})

    result = merge_histogram_configs(configs, _report(NumberHistogram))

    assert result == NumberHistogramConfig.default_config(None)


def test_unknown_key_in_entry_is_ignored() -> None:
    configs = _configs(number={"*.*": {"bogus": 1}})

    result = merge_histogram_configs(configs, _report(NumberHistogram))

    assert result == NumberHistogramConfig.default_config(None)


def test_categorical_type_for_number_report_raises_type_error() -> None:
    configs = _configs(number={"*.*": {"type": "categorical"}})

    with pytest.raises(TypeError):
        merge_histogram_configs(configs, _report(NumberHistogram))


def test_categorical_result_comes_from_from_dict() -> None:
    configs = _configs(categorical={"*.m1": {"label_rotation": 45}})

    result = merge_histogram_configs(configs, _report(CategoricalHistogram))

    assert isinstance(result, CategoricalHistogramConfig)
    assert result.label_rotation == 45
    assert result.enforce_type is True
    assert CategoricalHistogramConfig.default_config().enforce_type is False


def test_categorical_report_ignores_number_config() -> None:
    configs = _configs(number={"*.*": {"number_of_bins": 1}})

    assert merge_histogram_configs(
        configs, _report(CategoricalHistogram)) is None


def test_key_match_is_a_plain_string_compare() -> None:
    configs = _configs(number={"a.b.c": {"number_of_bins": 7}})

    result = merge_histogram_configs(
        configs, _report(NumberHistogram, instrument="a.b", measure="c"))

    assert isinstance(result, NumberHistogramConfig)
    assert result.number_of_bins == 7
