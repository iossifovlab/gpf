# pylint: disable=W0621,C0114,C0116
import copy
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import pytest
import yaml

from gpf.common_reports.common_report import CommonReport
from gpf.person_sets.person_sets import PersonSet
from gpf.pheno.pheno_data import PhenotypeStudy

StudyFactory = Callable[[dict[str, Any]], PhenotypeStudy]


@pytest.fixture(scope="module")
def fake_config(fake_pheno_db_dir: Path) -> dict[str, Any]:
    config_path = fake_pheno_db_dir / "fake" / "fake.yaml"
    return yaml.safe_load(config_path.read_text())


@pytest.fixture
def config(fake_config: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(fake_config)


@pytest.fixture
def make_study(
    fake_pheno_db_dir: Path,
) -> Generator[StudyFactory, None, None]:
    studies: list[PhenotypeStudy] = []

    def build(config: dict[str, Any]) -> PhenotypeStudy:
        study = PhenotypeStudy(
            "fake", str(fake_pheno_db_dir / "fake" / "fake.db"), config)
        studies.append(study)
        return study

    yield build

    for study in studies:
        study.close()


def _group_names(report: CommonReport) -> list[str]:
    return [
        group["group_name"] for group in report.families_report.to_dict()
    ]


def _add_phenotype2(config: dict[str, Any], *, first: bool) -> None:
    """Add a copy of the collection `phenotype` with a reversed domain."""
    person_set_collections = config["person_set_collections"]
    collection = copy.deepcopy(person_set_collections["phenotype"])
    collection["id"] = "phenotype2"
    collection["name"] = "Phenotype 2"
    collection["domain"] = list(reversed(collection["domain"]))
    person_set_collections["phenotype2"] = collection
    selected = person_set_collections["selected_person_set_collections"]
    if first:
        selected.insert(0, "phenotype2")
    else:
        selected.append("phenotype2")


def test_build_report_without_selection_reports_all_collections(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    del config["common_report"]["selected_person_set_collections"]
    _add_phenotype2(config, first=False)
    study = make_study(config)

    report = study.build_report()

    assert _group_names(report) == [
        "Phenotype", "Phenotype 2",
    ]
    assert report.phenotype == ["affected", "unaffected"]
    assert report.families == 39
    assert report.number_of_probands == 39
    assert report.number_of_siblings == 78


def test_build_report_empty_family_report_reports_all_collections(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    config["common_report"]["selected_person_set_collections"][
        "family_report"] = []
    _add_phenotype2(config, first=False)
    study = make_study(config)

    report = study.build_report()

    assert _group_names(report) == [
        "Phenotype", "Phenotype 2",
    ]


def test_build_report_phenotype_comes_from_first_selected_collection(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    del config["common_report"]["selected_person_set_collections"]
    _add_phenotype2(config, first=True)
    study = make_study(config)

    report = study.build_report()

    assert _group_names(report) == [
        "Phenotype 2", "Phenotype",
    ]
    assert report.phenotype == ["unaffected", "affected"]


def test_build_report_phenotype_ignores_family_report_selection(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    _add_phenotype2(config, first=True)
    study = make_study(config)

    report = study.build_report()

    assert _group_names(report) == ["Phenotype"]
    assert report.phenotype == ["unaffected", "affected"]


def test_build_report_family_report_selects_only_listed_collections(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    _add_phenotype2(config, first=False)
    study = make_study(config)

    report = study.build_report()

    assert _group_names(report) == ["Phenotype"]


def test_build_report_skips_values_of_an_empty_person_set(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    study = make_study(config)
    study.person_set_collections["phenotype"].person_sets["nobody"] = \
        PersonSet("nobody", "nobody", ("ghost",), "#000000", {})

    report = study.build_report()

    assert report.phenotype == ["affected", "unaffected"]


def test_build_report_default_person_set_adds_no_phenotype(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    collection = config["person_set_collections"]["phenotype"]
    collection["domain"] = [
        domain for domain in collection["domain"]
        if domain["id"] != "unaffected"
    ]
    study = make_study(config)
    person_sets = study.person_set_collections["phenotype"].person_sets
    assert len(person_sets["unspecified"].persons) == 129

    report = study.build_report()

    assert report.phenotype == ["affected"]


def test_build_report_disabled_common_report_raises_assertion_error(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    config["common_report"]["enabled"] = False
    study = make_study(config)

    with pytest.raises(AssertionError, match=r"^fake$"):
        study.build_report()


def test_build_report_unknown_family_report_id_raises_key_error(
    config: dict[str, Any], make_study: StudyFactory,
) -> None:
    config["common_report"]["selected_person_set_collections"][
        "family_report"] = ["nope"]
    study = make_study(config)

    with pytest.raises(KeyError, match=r"^'nope'$"):
        study.build_report()
