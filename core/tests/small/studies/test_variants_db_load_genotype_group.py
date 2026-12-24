# The same header as test_variants_db.py. The test functions take pytest
# fixtures by name (W0621) and carry no docstrings (C0114, C0116). The tests
# call the private method VariantsDb._load_genotype_group directly (W0212).
# pylint: disable=W0621,C0114,C0116,W0212
import logging
import pathlib
import textwrap
from collections.abc import Generator
from dataclasses import dataclass

import pytest
from box import Box, BoxKeyError
from gain.genomic_resources.testing import (
    setup_denovo,
    setup_pedigree,
)

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeData
from gpf.studies.variants_db import VariantsDb
from gpf.testing.acgt_import import acgt_gpf
from gpf.testing.import_helpers import (
    denovo_study,
    setup_dataset,
    setup_dataset_config,
    update_study_config,
)

LOGGER_NAME = "gpf.studies.variants_db"


@dataclass
class LoadSetup:
    gpf_instance: GPFInstance
    variants_db: VariantsDb
    study_1: GenotypeData
    study_2: GenotypeData


def _import_study(
    root_path: pathlib.Path,
    gpf_instance: GPFInstance,
    index: int,
) -> None:
    study_id = f"study_{index}"
    var_path = setup_denovo(
        root_path / study_id / "in.tsv",
        f"""
chrom  pos  ref  alt  person_id
chr1   {index}    A    C    ch{index}
        """)
    ped_path = setup_pedigree(
        root_path / study_id / "in.ped", textwrap.dedent(f"""
familyId personId dadId momId sex status role
f{index}       mom{index}     0     0     2   1      mom
f{index}       dad{index}     0     0     1   1      dad
f{index}       ch{index}      dad{index}  mom{index}  2   2      prb
        """))
    denovo_study(
        root_path, study_id, ped_path, [var_path],
        gpf_instance=gpf_instance)


@pytest.fixture
def setup(tmp_path: pathlib.Path) -> Generator[LoadSetup, None, None]:
    gpf_instance = acgt_gpf(tmp_path)
    _import_study(tmp_path, gpf_instance, 1)
    _import_study(tmp_path, gpf_instance, 2)
    (pathlib.Path(gpf_instance.dae_dir) / "datasets").mkdir(exist_ok=True)
    variants_db = gpf_instance._variants_db
    # denovo_study reloads the instance: read the studies after the last import
    study_1 = variants_db.get_genotype_study("study_1")
    study_2 = variants_db.get_genotype_study("study_2")
    assert study_1 is not None
    assert study_2 is not None
    yield LoadSetup(gpf_instance, variants_db, study_1, study_2)
    gpf_instance.shutdown()


def _group_config(group_id: str, studies: list[str]) -> Box:
    return Box({"id": group_id, "studies": studies}, default_box=True)


def _records(
    caplog: pytest.LogCaptureFixture, level: int,
) -> list[logging.LogRecord]:
    return [
        record for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == level
    ]


def _messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    return [record.getMessage() for record in _records(caplog, level)]


def _exc_type(record: logging.LogRecord) -> type[BaseException] | None:
    assert record.exc_info is not None
    return record.exc_info[0]


def test_load_group_of_studies_keeps_child_order(setup: LoadSetup) -> None:
    variants_db = setup.variants_db

    group = variants_db._load_genotype_group(
        _group_config("grp", ["study_2", "study_1"]))

    assert group is not None
    assert [child.study_id for child in group.studies] == [
        "study_2", "study_1",
    ]
    assert group.studies[0] is setup.study_2
    assert group.studies[1] is setup.study_1
    assert variants_db.get_genotype_group("grp") is group


def test_load_group_with_registered_group_child(setup: LoadSetup) -> None:
    ds1 = setup_dataset("ds1", setup.gpf_instance, setup.study_1)

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["ds1", "study_2"]))

    assert group is not None
    assert group.studies[0] is ds1
    assert group.studies[1] is setup.study_2


def test_load_group_loads_child_group_from_disk(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    setup_dataset_config(setup.gpf_instance, "inner", ["study_1"])

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["inner", "study_2"]))

    assert group is not None
    inner = setup.variants_db.get_genotype_group("inner")
    assert inner is not None
    assert [child.study_id for child in group.studies] == [
        "inner", "study_2",
    ]
    assert group.studies[0] is inner
    assert (
        "child genotype data inner not found; trying to create it..."
        in _messages(caplog, logging.INFO)
    )


def test_load_group_logs_creation_and_each_child(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    setup.variants_db._load_genotype_group(
        _group_config("grp", ["study_2", "study_1"]))

    assert _messages(caplog, logging.INFO) == [
        "creating genotype group: grp",
        "looking for a child: study_2",
        "looking for a child: study_1",
    ]


def test_load_group_with_unknown_child_fails_whole_group(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["study_1", "nope"]))

    assert group is None
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert errors[0].getMessage() == "unable to create genotype data group grp"
    assert _exc_type(errors[0]) is KeyError
    assert setup.variants_db.get_genotype_group("grp") is None


def test_load_group_skips_child_group_that_fails_to_load(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    setup_dataset_config(setup.gpf_instance, "inner", ["nope"])

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["inner", "study_1"]))

    assert group is not None
    assert [child.study_id for child in group.studies] == ["study_1"]
    assert _messages(caplog, logging.ERROR) == [
        "unable to create genotype data group inner",
    ]
    assert _messages(caplog, logging.WARNING) == ["unable to load inner"]
    assert setup.variants_db.get_genotype_group("inner") is None


def test_load_group_with_only_failing_child_group_fails(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    setup_dataset_config(setup.gpf_instance, "inner", ["nope"])

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["inner"]))

    assert group is None
    errors = _records(caplog, logging.ERROR)
    assert [record.getMessage() for record in errors] == [
        "unable to create genotype data group inner",
        "unable to create genotype data group grp",
    ]
    assert _exc_type(errors[-1]) is AssertionError
    assert setup.variants_db.get_genotype_group("grp") is None


def test_load_group_with_empty_studies_fails(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    group = setup.variants_db._load_genotype_group(_group_config("grp", []))

    assert group is None
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert _exc_type(errors[0]) is AssertionError
    assert setup.variants_db.get_genotype_group("grp") is None


def test_load_group_of_none_returns_none_and_logs_nothing(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)

    # The parameter is typed `Box`, but the function checks for `None`.
    # The test passes `None` on purpose to reach that arm.
    group = setup.variants_db._load_genotype_group(
        None)  # type: ignore[arg-type]

    assert group is None
    assert [r for r in caplog.records if r.name == LOGGER_NAME] == []


def test_load_group_of_plain_box_without_studies_fails(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    group = setup.variants_db._load_genotype_group(Box({"id": "grp"}))

    assert group is None
    assert _messages(caplog, logging.INFO) == ["creating genotype group: grp"]
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert _exc_type(errors[0]) is BoxKeyError


def test_load_group_of_default_box_without_studies_fails(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    group = setup.variants_db._load_genotype_group(
        Box({"id": "grp"}, default_box=True))

    assert group is None
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert _exc_type(errors[0]) is AssertionError


def test_load_group_with_disabled_child_group_fails(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    setup_dataset_config(
        setup.gpf_instance, "inner", ["study_1"],
        dataset_config_update="enabled: false")

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["inner", "study_2"]))

    assert group is None
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert _exc_type(errors[0]) is KeyError
    assert setup.variants_db.get_genotype_group("inner") is None


def test_load_group_when_group_constructor_raises(
    setup: LoadSetup,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    def _raise(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(
        "gpf.studies.variants_db.GenotypeDataGroup", _raise)

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["study_1"]))

    assert group is None
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert _exc_type(errors[0]) is RuntimeError
    assert "grp" not in setup.variants_db.get_all_genotype_group_ids()


def test_load_group_keeps_loaded_child_group_when_parent_fails(
    setup: LoadSetup,
) -> None:
    setup_dataset_config(setup.gpf_instance, "inner", ["study_1"])

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["inner", "nope"]))

    assert group is None
    assert setup.variants_db.get_genotype_group("inner") is not None
    assert setup.variants_db.get_genotype_group("grp") is None


def test_load_group_again_replaces_cached_group(setup: LoadSetup) -> None:
    variants_db = setup.variants_db
    first = variants_db._load_genotype_group(
        _group_config("grp", ["study_1"]))

    second = variants_db._load_genotype_group(
        _group_config("grp", ["study_2"]))

    assert first is not None
    assert second is not None
    assert second is not first
    assert variants_db.get_genotype_group("grp") is second


def test_load_group_with_repeated_child_adds_it_twice(
    setup: LoadSetup,
) -> None:
    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["study_1", "study_1"]))

    assert group is not None
    assert len(group.studies) == 2
    assert group.studies[0] is setup.study_1
    assert group.studies[1] is setup.study_1


def test_load_group_prefers_study_cache_over_group_cache(
    setup: LoadSetup,
) -> None:
    shadow = setup_dataset("study_1", setup.gpf_instance, setup.study_2)
    assert setup.variants_db.get_genotype_group("study_1") is shadow

    group = setup.variants_db._load_genotype_group(
        _group_config("grp", ["study_1"]))

    assert group is not None
    assert len(group.studies) == 1
    assert group.studies[0] is setup.study_1


def test_reload_skips_study_with_unknown_storage_id_and_its_group(
    setup: LoadSetup, caplog: pytest.LogCaptureFixture,
) -> None:
    setup_dataset_config(setup.gpf_instance, "good_group", ["study_1"])
    setup_dataset_config(
        setup.gpf_instance, "mixed_group", ["study_1", "study_2"])
    update_study_config(
        setup.gpf_instance, "study_2", {"genotype_storage": {"id": "nope"}})

    setup.variants_db.reload()

    assert setup.variants_db.get_all_genotype_study_ids() == ["study_1"]
    assert setup.variants_db.get_all_genotype_group_ids() == ["good_group"]
    errors = _messages(caplog, logging.ERROR)
    assert len(errors) == 2
    assert errors[0].startswith("unknown genotype storage id: nope;")
    assert errors[1] == "unable to create genotype data group mixed_group"
