# pylint: disable=W0621,C0114,C0115,C0116,W0212,W0613
"""Pin the behavior of ``main`` of ``gpf.tools.generate_common_report``."""
import logging
import re
import sys
import time
from collections.abc import Callable
from typing import Any, cast
from unittest.mock import Mock, call

import pytest

from gpf.gpf_instance import GPFInstance
from gpf.pheno.pheno_data import (
    PhenotypeData,
    PhenotypeGroup,
    PhenotypeStudy,
    RestrictedPhenotypeGroup,
)
from gpf.tools import generate_common_report
from gpf.tools.generate_common_report import main

LOGGER = "generate_common_reports"


def _genotype(study_id: str, *, is_remote: bool = False) -> Mock:
    study = Mock()
    study.study_id = study_id
    study.is_remote = is_remote
    return study


class FakeInstance:
    """The four methods of ``GPFInstance`` that ``main`` reads."""

    def __init__(
        self,
        genotypes: list[Mock] | None = None,
        phenos: dict[str, Any] | None = None,
    ) -> None:
        self.genotypes = genotypes or []
        self.phenos = phenos or {}
        self.calls: list[str] = []

    def get_genotype_data_ids(self) -> list[str]:
        self.calls.append("get_genotype_data_ids")
        return [g.study_id for g in self.genotypes]

    def get_phenotype_data_ids(self) -> list[str]:
        self.calls.append("get_phenotype_data_ids")
        return list(self.phenos)

    def get_genotype_data(self, study_id: str) -> Mock:
        self.calls.append(f"get_genotype_data:{study_id}")
        return next(g for g in self.genotypes if g.study_id == study_id)

    def get_phenotype_data(self, study_id: str) -> Any:
        self.calls.append(f"get_phenotype_data:{study_id}")
        return self.phenos[study_id]


def _run(argv: list[str] | None, fake: FakeInstance) -> None:
    main(argv, gpf_instance=cast(GPFInstance, fake))


@pytest.fixture
def g1() -> Mock:
    return _genotype("g1")


@pytest.fixture
def g2() -> Mock:
    return _genotype("g2")


@pytest.fixture
def p1() -> Mock:
    return Mock(spec=PhenotypeStudy)


@pytest.fixture
def fake(g1: Mock, g2: Mock, p1: Mock) -> FakeInstance:
    return FakeInstance([g1, g2], {"p1": p1})


def _run_exit_code(argv: list[str], fake: FakeInstance) -> object:
    with pytest.raises(SystemExit) as excinfo:
        _run(argv, fake)
    return excinfo.value.code


def _messages(
    caplog: pytest.LogCaptureFixture, level: int,
) -> list[str]:
    return [
        r.getMessage() for r in caplog.records
        if r.name == LOGGER and r.levelno == level
    ]


# --show-studies


def test_show_studies_logs_genotype_ids_then_pheno_ids_at_warning(
    fake: FakeInstance, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    _run(["--show-studies"], fake)

    assert _messages(caplog, logging.WARNING) == [
        "study: g1", "study: g2", "study: p1",
    ]
    assert _messages(caplog, logging.INFO) == []


def test_show_studies_builds_no_report(
    fake: FakeInstance, g1: Mock, g2: Mock, p1: Mock,
) -> None:
    _run(["--show-studies"], fake)

    assert g1.build_and_save.call_args_list == []
    assert g2.build_and_save.call_args_list == []
    assert p1.build_and_save.call_args_list == []


def test_show_studies_reads_both_lists_only(fake: FakeInstance) -> None:
    _run(["--show-studies"], fake)

    assert fake.calls == ["get_genotype_data_ids", "get_phenotype_data_ids"]


def test_show_studies_wins_over_studies_and_force(
    fake: FakeInstance, g1: Mock, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    _run(["--show-studies", "--studies", "g1", "--force"], fake)

    assert g1.build_and_save.call_args_list == []
    assert _messages(caplog, logging.WARNING) == [
        "study: g1", "study: g2", "study: p1",
    ]


def test_show_studies_keeps_skipped_studies_in_output(
    caplog: pytest.LogCaptureFixture,
) -> None:
    remote = _genotype("remote", is_remote=True)
    other = Mock(spec=PhenotypeData)
    caplog.set_level(logging.INFO, logger=LOGGER)

    _run(["--show-studies"], FakeInstance([remote], {"other": other}))

    assert _messages(caplog, logging.WARNING) == [
        "study: remote", "study: other",
    ]


def test_show_studies_on_t4c8_instance(
    t4c8_instance: GPFInstance, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    main(["--show-studies"], gpf_instance=t4c8_instance)

    genotype_ids = [
        s.study_id for s in t4c8_instance.get_all_genotype_data()
    ]
    pheno_ids = t4c8_instance.get_phenotype_data_ids()
    assert _messages(caplog, logging.WARNING) == [
        f"study: {sid}" for sid in genotype_ids + pheno_ids
    ]
    assert "t4c8_study_1" in genotype_ids
    assert "study_1_pheno" in pheno_ids


# selection of the study IDs


def test_no_studies_builds_all_with_force_false(
    fake: FakeInstance, g1: Mock, g2: Mock, p1: Mock,
) -> None:
    _run([], fake)

    assert g1.build_and_save.call_args_list == [call(force=False)]
    assert g2.build_and_save.call_args_list == [call(force=False)]
    assert p1.build_and_save.call_args_list == [call(force=False)]


def test_no_studies_logs_all_studies_at_info(
    fake: FakeInstance, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    _run([], fake)

    info = _messages(caplog, logging.INFO)
    assert len(info) == 2
    assert info[0].startswith("started common reports generation after ")
    assert info[0].endswith(" sec")
    assert info[1] == (
        "generating common reports for all studies: ['g1', 'g2', 'p1']"
    )


def test_empty_studies_selects_all_studies(
    fake: FakeInstance, g1: Mock, g2: Mock, p1: Mock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    _run(["--studies", ""], fake)

    assert g1.build_and_save.call_args_list == [call(force=False)]
    assert g2.build_and_save.call_args_list == [call(force=False)]
    assert p1.build_and_save.call_args_list == [call(force=False)]
    assert _messages(caplog, logging.INFO)[1] == (
        "generating common reports for all studies: ['g1', 'g2', 'p1']"
    )


def test_studies_logs_split_ids_at_info(
    fake: FakeInstance, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    _run(["--studies", "g2,p1"], fake)

    assert _messages(caplog, logging.INFO)[1] == (
        "generating common reports for: ['g2', 'p1']"
    )


def test_studies_builds_only_selected_in_given_order(
    fake: FakeInstance, g1: Mock, g2: Mock, p1: Mock,
) -> None:
    _run(["--studies", "p1,g2"], fake)

    assert g1.build_and_save.call_args_list == []
    assert g2.build_and_save.call_args_list == [call(force=False)]
    assert p1.build_and_save.call_args_list == [call(force=False)]
    assert fake.calls[2:] == [
        "get_phenotype_data:p1", "get_genotype_data:g2",
    ]


def test_spaces_around_studies_items_are_stripped(
    fake: FakeInstance, g1: Mock, g2: Mock, p1: Mock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    _run(["--studies", "g1 , g2, g1"], fake)

    assert g1.build_and_save.call_args_list == [call(force=False)]
    assert g2.build_and_save.call_args_list == [call(force=False)]
    assert p1.build_and_save.call_args_list == []
    assert _messages(caplog, logging.ERROR) == []


def test_spaces_only_studies_is_one_unknown_empty_id(
    fake: FakeInstance, g1: Mock, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    exit_code = _run_exit_code(["--studies", "  "], fake)

    assert exit_code == 1
    assert _messages(caplog, logging.ERROR) == [
        "study  not found! skipping...",
    ]
    assert g1.build_and_save.call_args_list == []


def test_repeated_id_is_built_once_and_empty_and_unknown_ids_exit_with_1(
    fake: FakeInstance, g1: Mock, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    exit_code = _run_exit_code(["--studies", "g1,,g1,nope"], fake)

    assert exit_code == 1
    assert g1.build_and_save.call_args_list == [call(force=False)]
    assert _messages(caplog, logging.ERROR) == [
        "study  not found! skipping...",
        "study nope not found! skipping...",
    ]


def test_known_id_after_unknown_id_is_built_before_exit_with_1(
    fake: FakeInstance, g1: Mock,
) -> None:
    exit_code = _run_exit_code(["--studies", "nope,g1"], fake)

    assert exit_code == 1
    assert g1.build_and_save.call_args_list == [call(force=False)]


def test_main_returns_none(fake: FakeInstance) -> None:
    run: Callable[..., object] = main

    assert run(
        ["--studies", "g1"], gpf_instance=cast(GPFInstance, fake),
    ) is None


def test_unknown_id_on_t4c8_instance_exits_with_1(
    t4c8_instance: GPFInstance, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)

    with pytest.raises(SystemExit) as excinfo:
        main(["--studies", "nope"], gpf_instance=t4c8_instance)

    assert excinfo.value.code == 1
    assert _messages(caplog, logging.ERROR) == [
        "study nope not found! skipping...",
    ]


def test_force_passes_force_true_as_keyword(
    fake: FakeInstance, p1: Mock,
) -> None:
    _run(["--studies", "p1", "--force"], fake)

    assert p1.build_and_save.call_args_list == [call(force=True)]


# the build of one study


def test_remote_genotype_study_is_skipped_with_no_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    remote = _genotype("remote", is_remote=True)
    caplog.set_level(logging.DEBUG, logger=LOGGER)

    _run([], FakeInstance([remote]))

    assert remote.build_and_save.call_args_list == []
    assert _messages(caplog, logging.WARNING) == []
    assert _messages(caplog, logging.ERROR) == []
    assert _messages(caplog, logging.INFO)[1] == (
        "generating common reports for all studies: ['remote']"
    )


def test_other_phenotype_data_is_skipped_with_no_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    other = Mock(spec=PhenotypeData)
    caplog.set_level(logging.DEBUG, logger=LOGGER)

    _run([], FakeInstance([], {"other": other}))

    assert other.build_and_save.call_args_list == []
    assert _messages(caplog, logging.WARNING) == []
    assert _messages(caplog, logging.ERROR) == []
    assert _messages(caplog, logging.INFO)[1] == (
        "generating common reports for all studies: ['other']"
    )


@pytest.mark.parametrize(
    "spec", [PhenotypeStudy, PhenotypeGroup, RestrictedPhenotypeGroup],
)
def test_phenotype_study_and_groups_are_built(spec: type) -> None:
    pheno = Mock(spec=spec)

    _run(["--studies", "ph"], FakeInstance([], {"ph": pheno}))

    assert pheno.build_and_save.call_args_list == [call(force=False)]


@pytest.mark.parametrize("argv", [[], ["--studies", "both"]])
def test_shared_id_builds_genotype_then_pheno_report(
    argv: list[str],
) -> None:
    geno = _genotype("both")
    pheno = Mock(spec=PhenotypeStudy)
    builds = Mock()
    builds.attach_mock(geno.build_and_save, "geno")
    builds.attach_mock(pheno.build_and_save, "pheno")

    _run(argv, FakeInstance([geno], {"both": pheno}))

    assert builds.mock_calls == [
        call.geno(force=False), call.pheno(force=False),
    ]


def test_shared_id_with_remote_genotype_builds_pheno_report_only() -> None:
    geno = _genotype("both", is_remote=True)
    pheno = Mock(spec=PhenotypeStudy)

    _run([], FakeInstance([geno], {"both": pheno}))

    assert geno.build_and_save.call_args_list == []
    assert pheno.build_and_save.call_args_list == [call(force=False)]


def test_shared_id_with_other_pheno_data_builds_genotype_report_only() -> None:
    geno = _genotype("both")
    pheno = Mock(spec=PhenotypeData)

    _run([], FakeInstance([geno], {"both": pheno}))

    assert geno.build_and_save.call_args_list == [call(force=False)]
    assert pheno.build_and_save.call_args_list == []


# the None arms and the order of the steps


def test_none_argv_reads_sys_argv(
    monkeypatch: pytest.MonkeyPatch, fake: FakeInstance, g1: Mock, g2: Mock,
) -> None:
    monkeypatch.setattr(sys, "argv", ["prog", "--studies", "g1"])

    _run(None, fake)

    assert g1.build_and_save.call_args_list == [call(force=False)]
    assert g2.build_and_save.call_args_list == []


def test_none_gpf_instance_calls_build_once(
    monkeypatch: pytest.MonkeyPatch, fake: FakeInstance, g1: Mock,
) -> None:
    build = Mock(return_value=fake)
    monkeypatch.setattr(
        generate_common_report.GPFInstance, "build", build)
    monkeypatch.setattr(sys, "argv", ["prog", "--studies", "g1"])

    main()

    assert build.call_args_list == [call()]
    assert g1.build_and_save.call_args_list == [call(force=False)]


def test_show_studies_still_builds_the_instance(
    monkeypatch: pytest.MonkeyPatch, fake: FakeInstance,
) -> None:
    build = Mock(return_value=fake)
    monkeypatch.setattr(
        generate_common_report.GPFInstance, "build", build)

    main(["--show-studies"])

    assert build.call_args_list == [call()]
    assert fake.calls == ["get_genotype_data_ids", "get_phenotype_data_ids"]


def test_bad_flag_exits_with_2_before_instance_build(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build = Mock()
    monkeypatch.setattr(
        generate_common_report.GPFInstance, "build", build)

    with pytest.raises(SystemExit) as excinfo:
        main(["--bogus"])

    assert excinfo.value.code == 2
    build.assert_not_called()


def test_started_log_includes_instance_build_time(
    monkeypatch: pytest.MonkeyPatch, fake: FakeInstance,
    caplog: pytest.LogCaptureFixture,
) -> None:
    build_seconds = 0.2

    def build() -> FakeInstance:
        time.sleep(build_seconds)
        return fake

    monkeypatch.setattr(
        generate_common_report.GPFInstance, "build", build)
    caplog.set_level(logging.INFO, logger=LOGGER)

    main(["--studies", "g1"])

    started = _messages(caplog, logging.INFO)[0]
    match = re.fullmatch(
        r"started common reports generation after (\d+\.\d\d) sec",
        started,
    )
    assert match is not None, started
    assert float(match.group(1)) >= build_seconds - 0.01
