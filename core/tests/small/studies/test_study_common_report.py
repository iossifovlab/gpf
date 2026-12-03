"""Pin the common report of a genotype study: build and get."""
# pylint: disable=W0621,C0114,C0116,W0212,W0613
import json
import logging
import pathlib
from collections.abc import Generator

import pytest
from gain.genomic_resources.testing import setup_pedigree

from gpf.common_reports.common_report import CommonReport
from gpf.import_tools.cli import run_with_project
from gpf.person_sets import PersonSet
from gpf.studies.study import GenotypeData
from gpf.testing.acgt_import import acgt_gpf
from gpf.testing.import_helpers import StudyInputLayout, setup_import_project


def _families_groups(report: CommonReport) -> list[str]:
    return list(report.families_report.families_counters.keys())


def _people_groups(report: CommonReport) -> list[str]:
    return [pc.group_name for pc in report.people_report.people_counters]


def _denovo_groups(report: CommonReport) -> list[str]:
    return [table.group_name for table in report.denovo_report.tables]


def _select(
    monkeypatch: pytest.MonkeyPatch,
    study: GenotypeData,
    key: str,
    value: list[str],
) -> None:
    monkeypatch.setitem(
        study.config.common_report.selected_person_set_collections,
        key, value)


@pytest.fixture(scope="module")
def children_study(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[GenotypeData, None, None]:
    root_path = tmp_path_factory.mktemp("study_common_report_children")
    gpf_instance = acgt_gpf(root_path)
    ped_path = setup_pedigree(
        root_path / "pedigree" / "in.ped",
        """
familyId personId dadId momId sex status role
f1       mom1     0     0     2   1      mom
f1       dad1     0     0     1   1      dad
f1       ch1      dad1  mom1  2   2      prb
f1       s1       dad1  mom1  1   1      sib
f1       c1       dad1  mom1  1   1      child
f2       p2       0     0     2   2      prb
f3       mom3     0     0     2   1      mom
f3       p3       0     mom3  1   2      prb
f3       s3       0     mom3  2   1      sib
        """)
    layout = StudyInputLayout(
        "children_study", ped_path, [], [], [], [])
    project = setup_import_project(root_path, layout, gpf_instance)
    run_with_project(project)

    gpf_instance.reload()
    yield gpf_instance.get_genotype_data(layout.study_id)
    gpf_instance.shutdown()


def test_build_report_base_values(t4c8_study_4: GenotypeData) -> None:
    report = t4c8_study_4.build_report()

    assert report.study_id == "t4c8_study_4"
    assert report.phenotype == ["affected", "unaffected"]
    assert report.study_type == "WE"
    assert report.number_of_probands == 3
    assert report.number_of_siblings == 2


def test_build_report_has_the_fifteen_keys(
    t4c8_study_4: GenotypeData,
) -> None:
    report = t4c8_study_4.build_report()

    assert set(report.to_dict().keys()) == {
        "id", "people_report", "families_report", "denovo_report",
        "study_name", "phenotype", "study_type", "study_year", "pub_med",
        "families", "number_of_probands", "number_of_siblings", "denovo",
        "transmitted", "study_description",
    }
    assert report.families == len(t4c8_study_4.families)


def test_build_report_default_takes_all_collections(
    t4c8_study_4: GenotypeData,
) -> None:
    report = t4c8_study_4.build_report()

    assert _families_groups(report) == ["Phenotype", "Affected Status"]
    assert _people_groups(report) == ["Phenotype", "Affected Status"]
    assert _denovo_groups(report) == ["Phenotype", "Affected Status"]


def test_build_report_selected_family_and_denovo_collections(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    _select(monkeypatch, t4c8_study_4, "family_report", ["status"])
    _select(monkeypatch, t4c8_study_4, "denovo_report", ["phenotype"])

    report = t4c8_study_4.build_report()

    assert _families_groups(report) == ["Affected Status"]
    assert _people_groups(report) == ["Affected Status"]
    assert _denovo_groups(report) == ["Phenotype"]


def test_build_report_empty_family_report_list_takes_all(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    _select(monkeypatch, t4c8_study_4, "family_report", [])

    report = t4c8_study_4.build_report()

    assert _families_groups(report) == ["Phenotype", "Affected Status"]
    assert _people_groups(report) == ["Phenotype", "Affected Status"]


@pytest.mark.parametrize("key", ["family_report", "denovo_report"])
def test_build_report_unknown_selected_collection_raises_key_error(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
    key: str,
) -> None:
    _select(monkeypatch, t4c8_study_4, key, ["nope"])

    with pytest.raises(KeyError, match="nope"):
        t4c8_study_4.build_report()


def test_build_report_phenotype_skips_an_empty_person_set(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    person_sets = t4c8_study_4.person_set_collections["phenotype"].person_sets
    monkeypatch.setitem(
        person_sets, "empty",
        PersonSet("empty", "Empty", ("zzz",), "#000", {}))

    report = t4c8_study_4.build_report()

    assert report.phenotype == ["affected", "unaffected"]


def test_build_report_phenotype_from_first_selected_collection(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    monkeypatch.setitem(
        t4c8_study_4.config.person_set_collections,
        "selected_person_set_collections", ["status"])

    report = t4c8_study_4.build_report()

    assert report.phenotype == ["affected", "unaffected"]


def test_build_report_unknown_phenotype_collection_bare_assert(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    monkeypatch.setitem(
        t4c8_study_4.config.person_set_collections,
        "selected_person_set_collections", ["nope"])

    with pytest.raises(AssertionError) as excinfo:
        t4c8_study_4.build_report()

    assert str(excinfo.value) == ""


@pytest.mark.parametrize("study_type, expected", [
    (None, None),
    ([], None),
    (["WE", "TG"], "WE,TG"),
])
def test_build_report_study_type(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
    study_type: list[str] | None,
    expected: str | None,
) -> None:
    monkeypatch.setitem(t4c8_study_4.config, "study_type", study_type)

    report = t4c8_study_4.build_report()

    assert report.study_type == expected


def test_build_report_disabled_raises_assertion_with_study_id(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    monkeypatch.setitem(
        t4c8_study_4.config.common_report, "enabled", value=False)

    with pytest.raises(AssertionError, match=r"^t4c8_study_4$"):
        t4c8_study_4.build_report()


def test_build_report_logs_the_build_times(
    caplog: pytest.LogCaptureFixture,
    t4c8_study_4: GenotypeData,
) -> None:
    with caplog.at_level(logging.INFO, logger="gpf.studies.study"):
        t4c8_study_4.build_report()

    messages = [
        r.getMessage() for r in caplog.records
        if r.name == "gpf.studies.study"
    ]
    assert any(
        m.startswith("COMMON REPORTS family report build in ")
        for m in messages)
    assert any(
        m.startswith("COMMON REPORTS denovo report build in ")
        for m in messages)


def test_build_report_counts_only_children_with_both_parents(
    children_study: GenotypeData,
) -> None:
    report = children_study.build_report()

    assert report.number_of_probands == 1
    assert report.number_of_siblings == 1
    assert report.families == 3
    assert report.study_type is None


def test_build_report_of_a_dataset(t4c8_dataset: GenotypeData) -> None:
    report = t4c8_dataset.build_report()

    assert report.families == 4
    assert report.number_of_probands == 5
    assert report.number_of_siblings == 2
    assert report.phenotype == ["autism", "affected", "unaffected"]


def test_get_common_report_disabled_returns_none(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    monkeypatch.setitem(
        t4c8_study_4.config.common_report, "enabled", value=False)

    assert t4c8_study_4.get_common_report() is None


def test_get_common_report_without_enabled_key_returns_none(
    monkeypatch: pytest.MonkeyPatch,
    t4c8_study_4: GenotypeData,
) -> None:
    monkeypatch.delitem(t4c8_study_4.config.common_report, "enabled")

    assert t4c8_study_4.get_common_report() is None


def test_get_common_report_builds_and_writes_missing_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    t4c8_study_4: GenotypeData,
) -> None:
    report_path = tmp_path / "reports" / "common_report.json"
    monkeypatch.setitem(
        t4c8_study_4.config.common_report, "file_path", str(report_path))

    report = t4c8_study_4.get_common_report()

    assert report is not None
    assert report.study_id == "t4c8_study_4"
    assert report_path.exists()


def test_get_common_report_reads_the_file_on_each_call(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    t4c8_study_4: GenotypeData,
) -> None:
    report_path = tmp_path / "common_report.json"
    monkeypatch.setitem(
        t4c8_study_4.config.common_report, "file_path", str(report_path))
    first = t4c8_study_4.get_common_report()
    data = json.loads(report_path.read_text(encoding="utf8"))
    data["study_name"] = "FROM_FILE"
    report_path.write_text(json.dumps(data), encoding="utf8")

    second = t4c8_study_4.get_common_report()

    assert second is not None
    assert second.study_name == "FROM_FILE"
    assert second is not first


def test_get_common_report_bad_file_raises_json_decode_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    t4c8_study_4: GenotypeData,
) -> None:
    report_path = tmp_path / "common_report.json"
    report_path.write_text("{bad json", encoding="utf8")
    monkeypatch.setitem(
        t4c8_study_4.config.common_report, "file_path", str(report_path))

    with pytest.raises(json.JSONDecodeError):
        t4c8_study_4.get_common_report()


def test_build_and_save_rebuilds_a_bad_file(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: pathlib.Path,
    t4c8_study_4: GenotypeData,
) -> None:
    report_path = tmp_path / "common_report.json"
    report_path.write_text("{bad json", encoding="utf8")
    monkeypatch.setitem(
        t4c8_study_4.config.common_report, "file_path", str(report_path))

    with caplog.at_level(logging.WARNING, logger="gpf.studies.study"):
        report = t4c8_study_4.build_and_save()

    assert report is not None
    assert report.study_id == "t4c8_study_4"
    assert json.loads(report_path.read_text(encoding="utf8"))["id"] == \
        "t4c8_study_4"
    assert "unable to load common report for t4c8_study_4" in caplog.text
