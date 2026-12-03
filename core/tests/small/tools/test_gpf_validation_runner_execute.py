# pylint: disable=redefined-outer-name,C0114,C0116,protected-access
import logging
import pathlib
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from gain.utils.regions import Region

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeData
from gpf.tools import gpf_validation_runner
from gpf.tools.gpf_validation_runner import (
    GenotypeBrowserRunner,
    MainRunner,
)

Status = gpf_validation_runner.TestStatus
NO_STUDY = cast(GenotypeData, None)


def _runner(tmp_path: pathlib.Path) -> GenotypeBrowserRunner:
    expectations = {
        "file": str(tmp_path / "expectations" / "study1.yaml"),
        "study": "study1",
        "target": "genotype_browser",
        "name": "study1 tests",
    }
    return GenotypeBrowserRunner(
        expectations, cast(GPFInstance, object()),
        detailed_reporting=False, skip_columns=set(),
    )


def _case(
    params: dict[str, Any] | None = None, count: int = 0,
) -> dict[str, Any]:
    return {
        "name": "case one",
        "id": "case_one",
        "params": params,
        "expected": {"count": count},
    }


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> GenotypeBrowserRunner:
    return _runner(tmp_path)


# GenotypeBrowserRunner._execute_test_case: the study is missing


def test_execute_missing_study_returns_one_error_result(
    runner: GenotypeBrowserRunner,
) -> None:
    results = runner._execute_test_case(_case(), NO_STUDY)

    assert len(results) == 1
    result = results[0]
    assert result.status == Status.ERROR
    assert result.test_for == "count"
    assert result.params == {}
    assert result.message == ("can't find study study1",)


def test_execute_missing_study_str_and_xml_show_tuple_message(
    runner: GenotypeBrowserRunner,
) -> None:
    result = runner._execute_test_case(_case(), NO_STUDY)[0]

    assert str(result).endswith(
        "count ERROR: (\"can't find study study1\",),")
    error = result.to_xml_element().find("error")
    assert error is not None
    assert error.get("message") == "(\"can't find study study1\",)"


def test_execute_missing_params_key_raises_before_try(
    runner: GenotypeBrowserRunner,
) -> None:
    case = _case()
    del case["params"]

    with pytest.raises(KeyError, match="params"):
        runner._execute_test_case(case, NO_STUDY)


def test_execute_empty_frequency_raises_before_try(
    runner: GenotypeBrowserRunner,
) -> None:
    case = _case(params={"frequency": {}})

    with pytest.raises(AssertionError):
        runner._execute_test_case(case, NO_STUDY)


# GenotypeBrowserRunner._execute_test_case: the study answers


def _study(variants: list[Any] | None = None) -> MagicMock:
    study = MagicMock()
    study.query_variants.return_value = iter(variants or [])
    return study


def test_execute_count_matches_without_variants_file(
    runner: GenotypeBrowserRunner, tmp_path: pathlib.Path,
) -> None:
    study = _study()

    count_result, variants_result = runner._execute_test_case(
        _case(count=0), cast(GenotypeData, study))

    assert count_result.status == Status.PASSED
    assert count_result.message == "PASSED"
    assert count_result.test_for == "count"
    assert variants_result is None
    study.query_variants.assert_called_once_with()
    assert (tmp_path / "expectations" / "study1").is_dir()


def test_execute_count_mismatch_fails(
    runner: GenotypeBrowserRunner,
) -> None:
    count_result, variants_result = runner._execute_test_case(
        _case(count=3), cast(GenotypeData, _study()))

    assert count_result.status == Status.FAIL
    assert count_result.message == "FAILED: expected 3; got 0 variants"
    assert variants_result is None


def test_execute_with_empty_variants_file_passes_both(
    runner: GenotypeBrowserRunner, tmp_path: pathlib.Path,
) -> None:
    case_dir = tmp_path / "expectations" / "study1"
    case_dir.mkdir(parents=True)
    (case_dir / "case_one.tsv").write_text("")

    count_result, variants_result = runner._execute_test_case(
        _case(count=0), cast(GenotypeData, _study()))

    assert count_result.status == Status.PASSED
    assert variants_result is not None
    assert variants_result.status == Status.PASSED
    assert variants_result.test_for == "variants"


def test_execute_passes_parsed_params_to_query_variants(
    runner: GenotypeBrowserRunner,
) -> None:
    params = {"frequency": {"min": 1, "max": 2}, "regions": ["1:1-10"]}
    case = _case(params=params)
    study = _study()

    runner._execute_test_case(case, cast(GenotypeData, study))

    study.query_variants.assert_called_once_with(
        regions=[Region("1", 1, 10)],
        frequency_filter=[("af_allele_freq", (1, 2))],
    )
    assert case["params"] == {
        "frequency": {"min": 1, "max": 2}, "regions": ["1:1-10"],
    }


# GenotypeBrowserRunner._execute_test_case: the except arm


def test_execute_query_error_returns_error_and_logs(
    runner: GenotypeBrowserRunner, caplog: pytest.LogCaptureFixture,
) -> None:
    study = MagicMock()
    study.query_variants.side_effect = RuntimeError("boom")
    params = {"regions": ["1:1-10"]}

    with caplog.at_level(logging.ERROR, logger="gpf_validation_runner"):
        result, second = runner._execute_test_case(
            _case(params=params), cast(GenotypeData, study))

    assert result.status == Status.ERROR
    assert result.message == "unexpected error study1: boom"
    assert result.test_for == "count/variants"
    assert result.params == {"regions": [Region("1", 1, 10)]}
    assert second is None
    record = caplog.records[-1]
    assert record.getMessage() == "unexpected error in study1:"
    assert record.exc_info is not None


def test_execute_expected_without_count_is_unexpected_error(
    runner: GenotypeBrowserRunner,
) -> None:
    case = _case()
    case["expected"] = {}

    result, second = runner._execute_test_case(
        case, cast(GenotypeData, _study()))

    assert result.status == Status.ERROR
    assert result.message == "unexpected error study1: "
    assert second is None


# MainRunner.store_junit_results

EMPTY_JUNIT = "<?xml version='1.0' encoding='utf8'?>\n<testsuites />"


def _runner_with_suites(
    tmp_path: pathlib.Path, *suites: gpf_validation_runner.TestSuite,
) -> GenotypeBrowserRunner:
    runner = _runner(tmp_path)
    runner.test_suites.extend(suites)
    return runner


def test_store_junit_without_runners_writes_empty_testsuites(
    tmp_path: pathlib.Path,
) -> None:
    out = tmp_path / "junit.xml"

    MainRunner.store_junit_results([], str(out))

    assert out.read_text() == EMPTY_JUNIT


def test_store_junit_runner_without_suites_writes_empty_testsuites(
    tmp_path: pathlib.Path,
) -> None:
    out = tmp_path / "junit.xml"

    MainRunner.store_junit_results(
        [_runner(tmp_path)], str(out))

    assert out.read_text() == EMPTY_JUNIT


def test_store_junit_writes_suites_in_runner_order(
    tmp_path: pathlib.Path,
) -> None:
    runner = _runner(tmp_path)
    first = gpf_validation_runner.TestSuite(
        "study1", "genotype_browser", "first")
    first.append(runner._execute_test_case(_case(), NO_STUDY)[0])
    second = gpf_validation_runner.TestSuite(
        "study2", "genotype_browser", "second")
    out = tmp_path / "junit.xml"
    out.write_text("old content")

    MainRunner.store_junit_results(
        [_runner_with_suites(tmp_path, first),
         _runner_with_suites(tmp_path, second)],
        str(out))

    expectations_file = tmp_path / "expectations" / "study1.yaml"
    assert out.read_text() == (
        "<?xml version='1.0' encoding='utf8'?>\n"
        "<testsuites>"
        '<testsuite name="study1 genotype_browser: first"'
        ' tests="1" failures="0">'
        '<testcase name="Case case one: count" time="None"'
        f' filename="{expectations_file}"'
        ' classname="study1:genotype_browser:Case case one: count">'
        "<error message=\"(&quot;can't find study study1&quot;,)\" />"
        "</testcase>"
        "</testsuite>"
        '<testsuite name="study2 genotype_browser: second"'
        ' tests="0" failures="0" />'
        "</testsuites>"
    )


def test_store_junit_missing_directory_raises(
    tmp_path: pathlib.Path,
) -> None:
    out = tmp_path / "missing" / "junit.xml"

    with pytest.raises(FileNotFoundError):
        MainRunner.store_junit_results([], str(out))
