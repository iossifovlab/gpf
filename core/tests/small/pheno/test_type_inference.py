# pylint: disable=W0621,C0114,C0116,W0212,W0613
import textwrap

import pytest
import yaml
from gain.genomic_resources.histogram import (
    NumberHistogram,
    NumberHistogramConfig,
)
from pydantic import ValidationError

from gpf.pheno.common import (
    InferenceConfig,
    MeasureHistogramConfigs,
    MeasureType,
)
from gpf.pheno.pheno_import import (
    MeasureReport,
    merge_histogram_configs,
    merge_inference_configs,
)
from gpf.pheno.prepare.measure_classifier import (
    InferenceReport,
    force_type_inference,
)


@pytest.mark.parametrize(
    "raw_values, expected_values",
    [
        (["nan", "1"], [None, 1.0]),
        (["1", "nan"], [1.0, None]),
    ],
)
def test_forced_float_treats_nan_as_missing(
    raw_values: list[str | None], expected_values: list[float | None],
) -> None:
    config = InferenceConfig(value_type="float")

    values, report = force_type_inference(raw_values, config)

    assert values == expected_values
    assert report.value_type is float
    assert report.min_value == 1.0
    assert isinstance(report.min_value, float)
    assert report.max_value == 1.0
    assert isinstance(report.max_value, float)
    assert report.count_total == 2
    assert report.count_with_values == 1
    assert report.count_without_values == 1
    assert report.count_unique_values == 2
    assert report.values_domain == "1.0, 1.0"


@pytest.mark.parametrize("value_type", [int, float])
@pytest.mark.parametrize(
    "raw_values, unique_count",
    [
        ([], 0),
        ([None, None], 1),
        (["x", "y", "x"], 2),
        (["nan", "NaN", None, "x"], 4),
    ],
)
def test_forced_numeric_without_valid_values_has_empty_bounds(
    value_type: type, raw_values: list[str | None], unique_count: int,
) -> None:
    config = InferenceConfig(value_type=value_type.__name__)

    values, report = force_type_inference(raw_values, config)

    assert values == [None] * len(raw_values)
    assert report.value_type is value_type
    assert report.count_total == len(raw_values)
    assert report.count_with_values == 0
    assert report.count_without_values == len(raw_values)
    assert report.count_unique_values == unique_count
    assert report.min_value is None
    assert report.max_value is None
    assert report.values_domain == "None, None"


def test_valid_config_loads() -> None:

    config = yaml.safe_load(textwrap.dedent(
        """
        categorical:
          max_rank: 14
          min_rank: 1
        continuous:
          max_rank: null
          min_rank: 10
        min_individuals: 1
        non_numeric_cutoff: 0.06
        ordinal:
          max_rank: null
          min_rank: 1
        skip: false
        value_max_len: 32
        histogram_type: categorical
        """,
    ))

    assert InferenceConfig.model_validate(config) is not None


def test_config_with_unknown_keys_errors() -> None:
    config = yaml.safe_load(textwrap.dedent(
        """
        categorical:
          max_rank: 14
          min_rank: 1
        continuous:
          max_rank: null
          min_rank: 10
        min_individuals: 1
        non_numeric_cutoff: 0.06
        ordinal:
          max_rank: null
          min_rank: 1
        skip: false
        value_max_len: 32
        histogram_type: categorical
        some_key: asdf
        another_key: dkfhjldfjh
        """,
    ))
    with pytest.raises(ValidationError):
        InferenceConfig.model_validate(config)


def test_merge() -> None:
    configs = yaml.safe_load(textwrap.dedent(
        """
        "*.*":
          categorical:
            max_rank: 14
            min_rank: 1
          continuous:
            max_rank: null
            min_rank: 10
          min_individuals: 1
          non_numeric_cutoff: 0.06
          skip: false
          value_max_len: 32

        "some_instrument.*":
          categorical:
            max_rank: 16
            min_rank: 2

        "*.some_measure":
          histogram_type: categorical

        "another_instrument.some_measure":
          skip: true
        """,
    ))

    config = merge_inference_configs(
        configs,
        "some_instrument",
        "another_measure",
    )

    assert config.categorical.max_rank == 16
    assert config.categorical.min_rank == 2
    assert config.histogram_type is None
    assert config.skip is False

    config = merge_inference_configs(
        configs,
        "some_instrument",
        "some_measure",
    )

    assert config.categorical.max_rank == 16
    assert config.categorical.min_rank == 2
    assert config.histogram_type == "categorical"
    assert config.skip is False

    config = merge_inference_configs(
        configs,
        "asdf",
        "ghjk",
    )

    assert config.categorical.max_rank == 14
    assert config.categorical.min_rank == 1
    assert config.histogram_type is None
    assert config.skip is False

    config = merge_inference_configs(
        configs,
        "another_instrument",
        "some_measure",
    )

    assert config.categorical.max_rank == 14
    assert config.categorical.min_rank == 1
    assert config.histogram_type == "categorical"
    assert config.skip is True


def test_merge_config_histograms() -> None:

    inference_report = InferenceReport.model_validate({
        "value_type": str,
        "histogram_type": NumberHistogram,
        "min_individuals": 0,
        "count_total": 0,
        "count_with_values": 0,
        "count_without_values": 0,
        "count_unique_values": 0,
        "min_value": 0,
        "max_value": 0,
        "values_domain": "",
    })

    configs = MeasureHistogramConfigs.model_validate(
        yaml.safe_load(textwrap.dedent(
          """
          number_config:
            "some_instrument.*":
              number_of_bins: 5
            "*.some_measure":
              number_of_bins: 10
            "another_instrument.some_measure":
              number_of_bins: 15
          """,
      )),
    )

    config = merge_histogram_configs(
        configs,
        MeasureReport.model_validate({
            "measure_name": "some_other_measure",
            "instrument_name": "some_instrument",
            "instrument_description": "instrument description",
            "inference_report": inference_report,
            "db_name": "",
            "measure_type": MeasureType.continuous,
        }),
    )

    assert isinstance(config, NumberHistogramConfig)
    assert config.number_of_bins == 5

    config = merge_histogram_configs(
        configs,
        MeasureReport.model_validate({
            "measure_name": "some_measure",
            "instrument_name": "some_instrument",
            "instrument_description": "instrument description",
            "inference_report": inference_report,
            "db_name": "",
            "measure_type": MeasureType.continuous,
        }),
    )

    assert isinstance(config, NumberHistogramConfig)
    assert config.number_of_bins == 10

    config = merge_histogram_configs(
        configs,
        MeasureReport.model_validate({
            "measure_name": "some_measure",
            "instrument_name": "another_instrument",
            "instrument_description": "instrument description",
            "inference_report": inference_report,
            "db_name": "",
            "measure_type": MeasureType.continuous,
        }),
    )

    assert isinstance(config, NumberHistogramConfig)
    assert config.number_of_bins == 15
