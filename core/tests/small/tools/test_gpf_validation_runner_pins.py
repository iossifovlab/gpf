# pylint: disable=redefined-outer-name,C0114,C0116,protected-access
import pathlib
import sys
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
import pytest_mock
from gain.utils.regions import Region

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.tools import gpf_validation_runner

EXPECTATION = {
    "file": "expectations/study1.yaml",
    "study": "study1",
    "target": "genotype_browser",
}


def _result(
    status: gpf_validation_runner.TestStatus,
    message: str | None = None,
) -> gpf_validation_runner.TestResult:
    result = gpf_validation_runner.TestResult(
        expectation=EXPECTATION,
        case={"name": "case one"},
        test_for="count",
        params={},
    )
    result.status = status
    result.message = message
    return result


@pytest.fixture
def runner() -> gpf_validation_runner.GenotypeBrowserRunner:
    return gpf_validation_runner.GenotypeBrowserRunner(
        {}, cast(GPFInstance, object()),
        detailed_reporting=False, skip_columns=set(),
    )


# TestResult.__str__


@pytest.mark.parametrize("status,message,expected", [
    (gpf_validation_runner.TestStatus.PASSED, None,
     "expectations/study1.yaml: case one: count PASSED"),
    (gpf_validation_runner.TestStatus.FAIL, "bad count",
     "expectations/study1.yaml: case one: count FAILED: bad count,"),
    (gpf_validation_runner.TestStatus.ERROR, "boom",
     "expectations/study1.yaml: case one: count ERROR: boom,"),
    (gpf_validation_runner.TestStatus.NOTSET, "ignored",
     "expectations/study1.yaml: case one: count "),
])
def test_str_formats_each_status(
    status: gpf_validation_runner.TestStatus,
    message: str | None,
    expected: str,
) -> None:
    result = _result(status, message)

    assert str(result) == expected


@pytest.mark.parametrize("missing", ["case", "expectation"])
def test_str_missing_field_raises(missing: str) -> None:
    result = _result(gpf_validation_runner.TestStatus.PASSED)
    setattr(result, missing, None)

    with pytest.raises(AssertionError):
        str(result)


# AbstractRunner.counter


def test_counter_without_suites_is_zero(
    runner: gpf_validation_runner.GenotypeBrowserRunner,
) -> None:
    assert runner.counter(gpf_validation_runner.TestStatus.PASSED) == 0


def test_counter_with_empty_suite_is_zero(
    runner: gpf_validation_runner.GenotypeBrowserRunner,
) -> None:
    runner.test_suites.append(
        gpf_validation_runner.TestSuite("study1", "genotype_browser", "s"))

    assert runner.counter(gpf_validation_runner.TestStatus.PASSED) == 0


def test_counter_counts_matching_cases_across_suites(
    runner: gpf_validation_runner.GenotypeBrowserRunner,
) -> None:
    status = gpf_validation_runner.TestStatus
    first = gpf_validation_runner.TestSuite("study1", "genotype_browser", "a")
    first.append(_result(status.PASSED))
    first.append(_result(status.FAIL))
    second = gpf_validation_runner.TestSuite("study1", "genotype_browser", "b")
    second.append(_result(status.PASSED))
    second.append(_result(status.ERROR))
    runner.test_suites.extend([first, second])

    assert runner.counter(status.PASSED) == 2
    assert runner.counter(status.FAIL) == 1
    assert runner.counter(status.ERROR) == 1
    assert runner.counter(status.NOTSET) == 0


# BaseGenotypeBrowserRunner._parse_regions


def test_parse_regions_none_returns_none(
    runner: gpf_validation_runner.GenotypeBrowserRunner,
) -> None:
    assert runner._parse_regions(cast(dict[str, Any], None)) is None


def test_parse_regions_without_key_returns_same_object(
    runner: gpf_validation_runner.GenotypeBrowserRunner,
) -> None:
    params: dict[str, Any] = {"genes": ["A"]}

    result = runner._parse_regions(params)

    assert result is params
    assert result == {"genes": ["A"]}


def test_parse_regions_replaces_strings_in_place(
    runner: gpf_validation_runner.GenotypeBrowserRunner,
) -> None:
    params: dict[str, Any] = {"regions": ["1:10-20", "2"], "genes": ["A"]}

    result = runner._parse_regions(params)

    assert result is params
    assert result == {
        "regions": [Region("1", 10, 20), Region("2")],
        "genes": ["A"],
    }


def test_parse_regions_empty_list_gives_empty_list(
    runner: gpf_validation_runner.GenotypeBrowserRunner,
) -> None:
    params: dict[str, Any] = {"regions": []}

    assert runner._parse_regions(params) == {"regions": []}


# GenotypeBrowserRunner._validate_genotype_browser


def _browser_runner(
    cases: list[dict[str, Any]],
) -> tuple[gpf_validation_runner.GenotypeBrowserRunner, MagicMock]:
    gpf_instance = MagicMock()
    expectations = {
        **EXPECTATION,
        "name": "suite one",
        "cases": cases,
    }
    browser_runner = gpf_validation_runner.GenotypeBrowserRunner(
        expectations, cast(GPFInstance, gpf_instance),
        detailed_reporting=False, skip_columns=set(),
    )
    return browser_runner, gpf_instance


def test_validate_genotype_browser_appends_results_and_prints(
    mocker: pytest_mock.MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    status = gpf_validation_runner.TestStatus
    case_one = {"name": "case one"}
    case_two = {"name": "case two"}
    browser_runner, gpf_instance = _browser_runner([case_one, case_two])
    passed = _result(status.PASSED)
    failed = _result(status.FAIL, "bad count")
    errored = _result(status.ERROR, "boom")
    execute = mocker.patch.object(
        browser_runner, "_execute_test_case",
        side_effect=[(passed, failed), (errored, None)])

    browser_runner._validate_genotype_browser()

    study = gpf_instance.get_genotype_data.return_value
    gpf_instance.get_genotype_data.assert_called_once_with("study1")
    assert execute.call_args_list == [
        mocker.call(case_one, study), mocker.call(case_two, study)]
    assert len(browser_runner.test_suites) == 1
    suite = browser_runner.test_suites[0]
    assert (suite.study, suite.target, suite.name) == (
        "study1", "genotype_browser", "suite one")
    assert suite.cases == [passed, failed, errored]
    assert capsys.readouterr().out == (
        "\t expectations/study1.yaml: case one: count PASSED\n"
        "\t expectations/study1.yaml: case one: count FAILED: bad count,\n"
        "\t expectations/study1.yaml: case one: count ERROR: boom,\n"
    )


def test_validate_genotype_browser_without_cases_leaves_empty_suite(
    mocker: pytest_mock.MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    browser_runner, _ = _browser_runner([])
    execute = mocker.patch.object(browser_runner, "_execute_test_case")

    browser_runner._validate_genotype_browser()

    execute.assert_not_called()
    assert len(browser_runner.test_suites) == 1
    assert browser_runner.test_suites[0].cases == []
    assert capsys.readouterr().out == ""


def test_validate_genotype_browser_study_error_leaves_empty_suite(
    mocker: pytest_mock.MockerFixture,
) -> None:
    browser_runner, gpf_instance = _browser_runner([{"name": "case one"}])
    gpf_instance.get_genotype_data.side_effect = ValueError("no study")
    execute = mocker.patch.object(browser_runner, "_execute_test_case")

    with pytest.raises(ValueError, match="no study"):
        browser_runner._validate_genotype_browser()

    execute.assert_not_called()
    assert len(browser_runner.test_suites) == 1
    assert browser_runner.test_suites[0].cases == []


# main


@pytest.fixture
def patched_main(
    mocker: pytest_mock.MockerFixture,
) -> tuple[MagicMock, MagicMock]:
    build = mocker.patch.object(gpf_validation_runner.GPFInstance, "build")
    main_runner_cls = mocker.patch.object(
        gpf_validation_runner, "MainRunner")
    return build, main_runner_cls


def test_main_runs_and_summarizes_by_default(
    patched_main: tuple[MagicMock, MagicMock],
    capsys: pytest.CaptureFixture[str],
) -> None:
    build, main_runner_cls = patched_main

    # pylint: disable-next=assignment-from-no-return
    result = gpf_validation_runner.main(  # type: ignore[func-returns-value]
        ["exp/*.yaml"])

    assert result is None
    build.assert_called_once_with()
    main_runner_cls.assert_called_once_with(
        build.return_value, "validation-result.xml",
        detailed_reporting=False, skip_columns=[])
    main_runner_cls.collect_expectations.assert_called_once_with(
        "exp/*.yaml")
    main_runner = main_runner_cls.return_value
    main_runner.main.assert_called_once_with(
        main_runner_cls.collect_expectations.return_value)
    main_runner.summary.assert_called_once_with()
    main_runner.store_results.assert_not_called()
    assert "skipping columns: []" in capsys.readouterr().out


def test_main_passes_output_detailed_reporting_and_skip_columns(
    patched_main: tuple[MagicMock, MagicMock],
    capsys: pytest.CaptureFixture[str],
) -> None:
    build, main_runner_cls = patched_main

    gpf_validation_runner.main([
        "exp.yaml", "-o", "out.xml", "--dr",
        "--skip-columns", " a , b,c "])

    main_runner_cls.assert_called_once_with(
        build.return_value, "out.xml",
        detailed_reporting=True, skip_columns=["a", "b", "c"])
    assert "skipping columns: ['a', 'b', 'c']" in capsys.readouterr().out


def test_main_empty_skip_columns_gives_one_empty_name(
    patched_main: tuple[MagicMock, MagicMock],
) -> None:
    build, main_runner_cls = patched_main

    gpf_validation_runner.main(["exp.yaml", "--skip-columns", ""])

    main_runner_cls.assert_called_once_with(
        build.return_value, "validation-result.xml",
        detailed_reporting=False, skip_columns=[""])


def test_main_store_results_creates_dir_and_skips_summary(
    patched_main: tuple[MagicMock, MagicMock],
    tmp_path: pathlib.Path,
) -> None:
    _, main_runner_cls = patched_main
    store_dir = tmp_path / "nested" / "results"

    gpf_validation_runner.main(
        ["exp.yaml", "--store-results", str(store_dir)])

    assert store_dir.is_dir()
    main_runner = main_runner_cls.return_value
    main_runner.store_results.assert_called_once_with(
        main_runner_cls.collect_expectations.return_value, str(store_dir))
    main_runner.main.assert_not_called()
    main_runner.summary.assert_not_called()


def test_main_store_results_existing_dir_is_kept(
    patched_main: tuple[MagicMock, MagicMock],
    tmp_path: pathlib.Path,
) -> None:
    _, main_runner_cls = patched_main

    gpf_validation_runner.main(
        ["exp.yaml", "--store-results", str(tmp_path)])

    assert tmp_path.is_dir()
    main_runner_cls.return_value.store_results.assert_called_once_with(
        main_runner_cls.collect_expectations.return_value, str(tmp_path))


@pytest.mark.parametrize("argv", [None, []])
def test_main_reads_sys_argv_for_none_and_empty_list(
    patched_main: tuple[MagicMock, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str] | None,
) -> None:
    _, main_runner_cls = patched_main
    monkeypatch.setattr(
        sys, "argv", ["gpf_validation_runner", "from-sys-argv.yaml"])

    gpf_validation_runner.main(argv)

    main_runner_cls.collect_expectations.assert_called_once_with(
        "from-sys-argv.yaml")
