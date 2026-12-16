# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
import textwrap
import time
from pathlib import Path

import duckdb
import pytest
from gain.genomic_resources.testing import (
    setup_directories,
    setup_pedigree,
)
from sqlglot.expressions import table_

from gpf.pheno.common import (
    DestinationConfig,
    InstrumentConfig,
    MeasureDescriptionsConfig,
    PhenoImportConfig,
)
from gpf.pheno.pheno_data import PhenotypeData, PhenotypeStudy
from gpf.pheno.pheno_import import (
    ImportInstrument,
    ImportManifest,
    collect_instruments,
    import_pheno_data,
    load_measure_descriptions,
    main,
)
from tests.duckdb_storage_version import (
    DUCKDB_1_STORAGE_VERSION,
    storage_version,
)


@pytest.fixture
def import_data_fixture(
        tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Path, Path, Path]:
    root_path = tmp_path_factory.mktemp("pheno_import")
    ped_path = setup_pedigree(
        root_path / "pedigree.ped",
        """
        familyId	personId	dadId	momId	sex	status	role	layout	test_col
        fam1	fam1.mom	0	0	2	1	mom	1:53.5,50.0	test1
        fam1	fam1.dad	0	0	1	1	dad	1:10.0,50.0	test2
        fam1	fam1.prb	fam1.dad	fam1.mom	2	2	prb	2:31.75,80.0	test3
        fam2	fam2.mom	0	0	2	1	mom	1:53.5,50.0	test4
        fam2	fam2.dad	0	0	1	1	dad	1:10.0,50.0	test5
        fam2	fam2.prb	fam2.dad	fam2.mom	2	2	prb	2:31.75,80.0	test6
        fam3	fam3.mom	0	0	2	1	mom	1:53.5,50.0	test7
        fam3	fam3.dad	0	0	1	1	dad	1:10.0,50.0	test8
        fam3	fam3.prb	fam3.dad	fam3.mom	2	2	prb	2:31.75,80.0	test9
        fam4	fam4.mom	0	0	2	1	mom	1:53.5,50.0	test10
        fam4	fam4.dad	0	0	1	1	dad	1:10.0,50.0	test11
        fam4	fam4.prb	fam4.dad	fam4.mom	2	2	prb	2:31.75,80.0	test12
        """)  # ruff: ignore[line-too-long]
    setup_directories(root_path, {
        "instruments": {
            "instr1.csv": textwrap.dedent("""
                person_id,m1,m2,m3
                fam1.mom,1,8,3
                fam1.dad,3,1,3
                fam1.prb,4,0,3
                fam2.mom,9,4,3
                fam2.dad,10,,3
                fam2.prb,23,asdf,3
            """),
        },
    })
    instruments_dir = root_path / "instruments"
    out_dir = root_path / "out"
    tasks_dir = root_path / "tasks"
    return ped_path, instruments_dir, out_dir, tasks_dir


def test_simple_import(
    import_data_fixture: tuple[Path, Path, Path, Path],
) -> None:
    ped_path, instruments_dir, out_dir, tasks_dir = import_data_fixture

    argv = [
        "-p",
        str(ped_path.absolute()),
        "-i",
        str(instruments_dir.absolute()),
        "-j",
        "1",
        "-o",
        str(out_dir.absolute()),
        "-d",
        str(tasks_dir.absolute()),
        "--pheno-id",
        "test",
    ]
    main(argv)
    study = PhenotypeStudy("test", str(out_dir / "test.db"))
    assert set(study.measures.keys()) == {
        "instr1.m1",
        "instr1.m2",
        "instr1.m3",
        "pheno_common.test_col",
    }


def test_import_no_pheno_common(
    import_data_fixture: tuple[Path, Path, Path, Path],
) -> None:
    ped_path, instruments_dir, out_dir, tasks_dir = import_data_fixture

    argv = [
        "-p",
        str(ped_path.absolute()),
        "-i",
        str(instruments_dir.absolute()),
        "-j",
        "1",
        "-o",
        str(out_dir.absolute()),
        "-d",
        str(tasks_dir.absolute()),
        "--pheno-id",
        "test",
        "--skip-pheno-common",
    ]
    main(argv)

    study = PhenotypeStudy("test", str(out_dir / "test.db"))
    assert set(study.measures.keys()) == {
        "instr1.m1",
        "instr1.m2",
        "instr1.m3",
    }


def test_write_and_read_manifest(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    tmp_dir = tmp_path_factory.mktemp("pheno_import_manifest")
    dbfile = tmp_dir / "db"
    connection = duckdb.connect(dbfile)
    table = table_("test")
    import_config = PhenoImportConfig(
        id="asdf",
        input_dir="test",
        work_dir="test1",
        instrument_files=["test"],
        pedigree="test",
        person_column="test",
    )
    ImportManifest.create_table(connection, table)
    start = time.time()
    ImportManifest.write_to_db(connection, table, import_config)
    end = time.time()

    manifest = ImportManifest.from_table(connection, table)[0]

    assert manifest is not None
    assert manifest.unix_timestamp > start
    assert manifest.unix_timestamp < end
    assert manifest.import_config == import_config


def test_empty_manifest_read(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    tmp_dir = tmp_path_factory.mktemp("pheno_import_manifest")
    dbfile = tmp_dir / "db"
    connection = duckdb.connect(dbfile)
    table = table_("test")
    out = ImportManifest.from_table(connection, table)
    assert len(out) == 0


def test_collect_instruments(tmp_path: pathlib.Path) -> None:
    setup_directories(tmp_path, {
        "instrument_1.csv": "asdf",
        "subdir_1": {
            "instrument_2.txt": "asdf",
        },
        "subdir_2": {
            "subsubdir": {
                "instrument_3.txt": "asdf",
            },
        },
        "instrument_special.csv": "asdf",
    })

    instrument_files: list[str | InstrumentConfig] = [
        "instrument_1.csv",
        "subdir_1",
        "subdir_2/**/*.txt",
        InstrumentConfig(
            path="instrument_special.csv",
            instrument="The Special Instrument",
            delimiter="\t",
            person_column="VIP_id",
        ),
        InstrumentConfig(
            path="instrument_not_so_special.csv",
        ),
    ]

    instruments = collect_instruments(
        PhenoImportConfig(
            id="test",
            input_dir=str(tmp_path),
            work_dir="N/A",
            instrument_files=instrument_files,
            pedigree="N/A",
            delimiter=",",
            person_column="person_id",
        ),
    )
    assert instruments == [
        ImportInstrument(
            [pathlib.Path(tmp_path, "instrument_1.csv")],
            "instrument_1",
            ",",
            "person_id",
        ),
        ImportInstrument(
            [pathlib.Path(tmp_path, "subdir_1", "instrument_2.txt")],
            "instrument_2",
            ",",
            "person_id",
        ),
        ImportInstrument(
            [pathlib.Path(tmp_path, "subdir_2", "subsubdir", "instrument_3.txt")],  # ruff: ignore[line-too-long]
            "instrument_3",
            ",",
            "person_id",
        ),
        ImportInstrument(
            [pathlib.Path(tmp_path, "instrument_special.csv")],
            "The Special Instrument",
            "\t",
            "VIP_id",
        ),
        ImportInstrument(
            [pathlib.Path(tmp_path, "instrument_not_so_special.csv")],
            "instrument_not_so_special",
            ",",
            "person_id",
        ),
    ]


def test_load_measure_descriptions_files(tmp_path: pathlib.Path) -> None:
    pathlib.Path(tmp_path, "i1_descriptions.tsv").write_text(
       "instrumentName\tmeasureName\tdescription\n"
       "testInstrument1\tmeasure1\tdescription one\n"
       "testInstrument1\tmeasure2\tdescription two"  # ruff: ignore[missing-trailing-comma]
    )

    pathlib.Path(tmp_path, "i2_descriptions.tsv").write_text(
      "instrumentName\tmeasureName\tdescription\n"
      "testInstrument2\tmeasure1\tdescription three"  # ruff: ignore[missing-trailing-comma]
    )

    config = MeasureDescriptionsConfig.model_validate({
        "files": [
            {"path": "i1_descriptions.tsv"},
            {"path": "i2_descriptions.tsv"},
        ],
    })

    assert load_measure_descriptions(str(tmp_path), config) == {
        "testInstrument1.measure1": "description one",
        "testInstrument1.measure2": "description two",
        "testInstrument2.measure1": "description three",
    }


def test_load_measure_descriptions_dictionary() -> None:
    config = MeasureDescriptionsConfig.model_validate({
        "dictionary": {
            "testInstrument1": {
                "measure1": "description one",
                "measure2": "description two",
            },
            "testInstrument2": {
                "measure1": "description three",
            },
        },
    })

    assert load_measure_descriptions("N/A", config) == {
        "testInstrument1.measure1": "description one",
        "testInstrument1.measure2": "description two",
        "testInstrument2.measure1": "description three",
    }


def test_load_measure_descriptions_mixed(tmp_path: pathlib.Path) -> None:
    pathlib.Path(tmp_path, "descriptions.tsv").write_text(
        "instrumentName\tmeasureName\tdescription\n"
        "testInstrument1\tmeasure1\tdescription one\n"
        "testInstrument1\tmeasure2\tdescription two\n"
        "testInstrument2\tmeasure1\tdescription three"  # ruff: ignore[missing-trailing-comma]
    )

    pathlib.Path(tmp_path, "i2_descriptions.tsv").write_text(
      "instrumentName\tmeasureName\tdescription\n"
      "testInstrument2\tmeasure2\tdescription four"  # ruff: ignore[missing-trailing-comma]
    )

    config = MeasureDescriptionsConfig.model_validate({
        "files": [
            {"path": "descriptions.tsv"},
            {"path": "i2_descriptions.tsv"},
        ],
        "dictionary": {
            "testInstrument1": {
                "measure1": "description one updated",
            },
        },
    })

    assert load_measure_descriptions(str(tmp_path), config) == {
        "testInstrument1.measure1": "description one updated",
        "testInstrument1.measure2": "description two",
        "testInstrument2.measure1": "description three",
        "testInstrument2.measure2": "description four",
    }


def test_load_measure_descriptions_file_with_overrides(
    tmp_path: pathlib.Path,
) -> None:
    pathlib.Path(tmp_path, "descriptions.tsv").write_text(
        "instrumentName,m_name,m_desc\n"
        "testInstrument1,measure1,description one\n"
        "testInstrument1,measure2,description two\n"
        "testInstrument2,measure1,description three"  # ruff: ignore[missing-trailing-comma]
    )

    config = MeasureDescriptionsConfig.model_validate({
        "files": [
            {
                "path": "descriptions.tsv",
                "delimiter": ",",
                "instrument": "theSpecialInstrument",
                "measure_column": "m_name",
                "description_column": "m_desc",
            },
        ],
    })

    assert load_measure_descriptions(str(tmp_path), config) == {
        "theSpecialInstrument.measure1": "description three",
        "theSpecialInstrument.measure2": "description two",
    }


def test_destination_storage_dir_option(
    import_data_fixture: tuple[Path, Path, Path, Path],
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    storage_dir = tmp_path_factory.mktemp("test_storage_dir")
    ped_path, instruments_dir, out_dir, _ = import_data_fixture
    import_config = PhenoImportConfig(
        id="test",
        input_dir=str(instruments_dir.parent),
        work_dir=str(out_dir),
        instrument_files=[str(instruments_dir)],
        pedigree=str(ped_path),
        person_column="person_id",
        destination=DestinationConfig(storage_dir=str(storage_dir)),
    )

    import_pheno_data(import_config)

    assert storage_dir.exists()
    assert (storage_dir / "test" / "test.yaml").exists()
    assert (storage_dir / "test" / "test.db").exists()


def _import_test_study(
    import_data_fixture: tuple[Path, Path, Path, Path],
    storage_dir: Path,
) -> Path:
    ped_path, instruments_dir, out_dir, _ = import_data_fixture
    import_pheno_data(PhenoImportConfig(
        id="test",
        input_dir=str(instruments_dir.parent),
        work_dir=str(out_dir),
        instrument_files=[str(instruments_dir)],
        pedigree=str(ped_path),
        person_column="person_id",
        destination=DestinationConfig(storage_dir=str(storage_dir)),
    ))
    return storage_dir / "test" / "test.db"


def test_import_writes_the_pheno_db_with_duckdb_1_storage(
    import_data_fixture: tuple[Path, Path, Path, Path],
    tmp_path: Path,
) -> None:
    dbfile = _import_test_study(import_data_fixture, tmp_path / "storage")

    assert storage_version(dbfile) == DUCKDB_1_STORAGE_VERSION


def test_import_writes_the_browser_db_with_duckdb_1_storage(
    import_data_fixture: tuple[Path, Path, Path, Path],
    tmp_path: Path,
) -> None:
    dbfile = _import_test_study(import_data_fixture, tmp_path / "storage")
    study = PhenotypeStudy("test", str(dbfile), cache_path=tmp_path)
    (tmp_path / "test").mkdir()

    PhenotypeData.create_browser(study, read_only=False).close()

    assert storage_version(tmp_path / "test" / "test_browser.db") == \
        DUCKDB_1_STORAGE_VERSION


def test_import_generates_necessary_pedigree_columns(
    import_data_fixture: tuple[Path, Path, Path, Path],
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    storage_dir = tmp_path_factory.mktemp("test_storage_dir")
    ped_path, instruments_dir, out_dir, _ = import_data_fixture
    import_config = PhenoImportConfig(
        id="test",
        input_dir=str(instruments_dir.parent),
        work_dir=str(out_dir),
        instrument_files=[str(instruments_dir)],
        pedigree=str(ped_path),
        person_column="person_id",
        destination=DestinationConfig(storage_dir=str(storage_dir)),
    )
    import_pheno_data(import_config)

    study = PhenotypeStudy("test", str(storage_dir / "test" / "test.db"))
    persons_df = study.get_persons_df()

    assert set(persons_df.columns).issuperset({
        "family_id",
        "person_id",
        "role",
        "status",
        "sex",
    })


def test_main_defaults_task_log_dir_under_work_dir(
    import_data_fixture: tuple[Path, Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Regression test for #869.

    When ``--task-log-dir`` is not passed, ``main()`` must anchor
    the log dir under ``work_dir`` (== ``-o``), not under the
    current working directory. Without this, parallel
    pytest-xdist workers race on a shared CWD-rooted ``.task-log``.
    """
    ped_path, instruments_dir, out_dir, tasks_dir = import_data_fixture
    cwd_isolated = tmp_path_factory.mktemp("cwd_isolated")
    monkeypatch.chdir(cwd_isolated)

    argv = [
        "-p", str(ped_path.absolute()),
        "-i", str(instruments_dir.absolute()),
        "-j", "1",
        "-o", str(out_dir.absolute()),
        "-d", str(tasks_dir.absolute()),
        "--pheno-id", "test",
    ]
    main(argv)

    assert not (cwd_isolated / ".task-log").exists()
    assert (out_dir / ".task-log" / "test").exists()


def test_main_defaults_task_status_dir_under_work_dir(
    import_data_fixture: tuple[Path, Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Regression test for #869, sibling of the task-log default.

    When ``-d``/``--task-status-dir`` is not passed, ``main()``
    must anchor the status dir under ``work_dir``, not under CWD.
    """
    ped_path, instruments_dir, out_dir, _ = import_data_fixture
    cwd_isolated = tmp_path_factory.mktemp("cwd_isolated_status")
    monkeypatch.chdir(cwd_isolated)

    argv = [
        "-p", str(ped_path.absolute()),
        "-i", str(instruments_dir.absolute()),
        "-j", "1",
        "-o", str(out_dir.absolute()),
        "--pheno-id", "test",
    ]
    main(argv)

    # The bug is "task-progress leaks into CWD". Gain only
    # materialises .task-progress on disk when a task actually writes
    # status (unlike .task-log, which ensure_log_dir creates eagerly),
    # so asserting on its work_dir-side presence would test gain's
    # internals rather than the regression. The negative-only check
    # is enough: as long as the dir is not CWD-rooted, the race
    # surface is gone.
    assert not (cwd_isolated / ".task-progress").exists()
