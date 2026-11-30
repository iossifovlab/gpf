# pylint: disable=W0621,C0114,C0116
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, call

import pytest
import pytest_mock

from gpf.pheno import build_pheno_browser as tool


@pytest.fixture
def browser(tmp_path: Path) -> MagicMock:
    result = MagicMock()
    result.dbfile = str(tmp_path / "fake_browser.db")
    return result


@pytest.fixture
def new_browser(tmp_path: Path) -> MagicMock:
    result = MagicMock()
    result.dbfile = str(tmp_path / "fake_browser_new.db")
    Path(result.dbfile).write_text("new browser content")
    return result


@pytest.fixture
def create_browser(
    mocker: pytest_mock.MockerFixture,
    browser: MagicMock,
    new_browser: MagicMock,
) -> MagicMock:
    return mocker.patch.object(
        tool.PhenotypeData, "create_browser",
        side_effect=[browser, new_browser],
    )


@pytest.fixture
def prep_cls(mocker: pytest_mock.MockerFixture) -> MagicMock:
    return mocker.patch.object(tool, "PreparePhenoBrowserBase")


def make_pheno_data(*, outdated: bool) -> MagicMock:
    pheno_data = MagicMock()
    pheno_data.is_browser_outdated.return_value = outdated
    return pheno_data


def run_build(pheno_data: MagicMock, **kwargs: Any) -> None:
    tool.build_pheno_browser(
        Path("/pheno_db"),
        MagicMock(name="storage_registry"),
        pheno_data,
        Path("/cache"),
        Path("/images"),
        **kwargs,
    )


@pytest.mark.usefixtures("create_browser", "prep_cls")
def test_outdated_browser_is_rebuilt_into_the_old_dbfile(
    browser: MagicMock,
    new_browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=True)

    run_build(pheno_data, force=False, dry_run=False)

    assert Path(browser.dbfile).read_text() == "new browser content"
    assert not Path(new_browser.dbfile).exists()


@pytest.mark.usefixtures("create_browser", "prep_cls")
def test_outdated_check_receives_the_current_browser(
    browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=False)

    run_build(pheno_data, force=False, dry_run=False)

    pheno_data.is_browser_outdated.assert_called_once_with(browser)


@pytest.mark.usefixtures("prep_cls")
def test_rebuild_opens_the_current_and_the_new_browser(
    create_browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=True)

    run_build(pheno_data, force=False, dry_run=False)

    assert create_browser.call_args_list == [
        call(pheno_data, read_only=False),
        call(pheno_data, read_only=False, suffix="browser_new"),
    ]


@pytest.mark.usefixtures("create_browser")
def test_rebuild_constructs_prepare_with_the_new_browser(
    prep_cls: MagicMock,
    new_browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=True)
    storage_registry = MagicMock(name="storage_registry")
    regressions = MagicMock(name="regressions")
    kwargs: dict[str, Any] = {"force": False, "dry_run": False}

    tool.build_pheno_browser(
        Path("/pheno_db"), storage_registry, pheno_data,
        Path("/cache"), Path("/images"),
        pheno_regressions=regressions,
        **kwargs,
    )

    prep_cls.assert_called_once_with(
        Path("/pheno_db"), storage_registry, pheno_data, new_browser,
        cache_dir=Path("/cache"), images_dir=Path("/images"),
        pheno_regressions=regressions,
    )


@pytest.mark.usefixtures("create_browser")
def test_rebuild_without_regressions_passes_none(
    prep_cls: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=True)

    run_build(pheno_data, force=False, dry_run=False)

    assert prep_cls.call_args.kwargs["pheno_regressions"] is None


@pytest.mark.usefixtures("create_browser")
def test_rebuild_passes_all_kwargs_to_prepare_run(
    prep_cls: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=True)

    run_build(pheno_data, force=False, dry_run=False, jobs=3)

    prep_cls.return_value.run.assert_called_once_with(
        force=False, dry_run=False, jobs=3)


@pytest.mark.usefixtures("create_browser", "prep_cls")
def test_rebuild_closes_both_browsers(
    browser: MagicMock,
    new_browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=True)

    run_build(pheno_data, force=False, dry_run=False)

    browser.close.assert_called_once_with()
    new_browser.close.assert_called_once_with()


@pytest.mark.usefixtures("create_browser", "prep_cls")
def test_rename_happens_after_new_and_before_current_browser_closes(
    browser: MagicMock,
    new_browser: MagicMock,
) -> None:
    renamed_at_new_close: list[bool] = []
    renamed_at_current_close: list[bool] = []
    new_browser.close.side_effect = lambda: renamed_at_new_close.append(
        Path(browser.dbfile).exists())
    browser.close.side_effect = lambda: renamed_at_current_close.append(
        Path(browser.dbfile).exists())
    pheno_data = make_pheno_data(outdated=True)

    run_build(pheno_data, force=False, dry_run=False)

    assert renamed_at_new_close == [False]
    assert renamed_at_current_close == [True]


@pytest.mark.usefixtures("create_browser")
def test_up_to_date_browser_with_force_is_rebuilt(
    prep_cls: MagicMock,
    browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=False)

    run_build(pheno_data, force=True, dry_run=False)

    prep_cls.return_value.run.assert_called_once_with(
        force=True, dry_run=False)
    assert Path(browser.dbfile).read_text() == "new browser content"


def test_up_to_date_browser_without_force_is_not_rebuilt(
    create_browser: MagicMock,
    prep_cls: MagicMock,
    browser: MagicMock,
    new_browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=False)

    run_build(pheno_data, force=False, dry_run=False)

    create_browser.assert_called_once_with(pheno_data, read_only=False)
    prep_cls.assert_not_called()
    browser.close.assert_called_once_with()
    assert Path(new_browser.dbfile).exists()
    assert not Path(browser.dbfile).exists()


@pytest.mark.parametrize(
    ("outdated", "force"),
    [(True, False), (False, True), (True, True)],
)
def test_dry_run_builds_nothing(
    create_browser: MagicMock,
    prep_cls: MagicMock,
    browser: MagicMock,
    outdated: bool,
    force: bool,
) -> None:
    pheno_data = make_pheno_data(outdated=outdated)

    run_build(pheno_data, force=force, dry_run=True)

    create_browser.assert_called_once_with(pheno_data, read_only=False)
    prep_cls.assert_not_called()
    browser.close.assert_called_once_with()


@pytest.mark.usefixtures("create_browser")
def test_outdated_browser_does_not_read_force(
    prep_cls: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=True)

    run_build(pheno_data, dry_run=False)

    prep_cls.return_value.run.assert_called_once_with(dry_run=False)


@pytest.mark.usefixtures("create_browser")
def test_up_to_date_browser_without_force_key_raises_key_error(
    prep_cls: MagicMock,
    browser: MagicMock,
) -> None:
    pheno_data = make_pheno_data(outdated=False)

    with pytest.raises(KeyError, match="force"):
        run_build(pheno_data, dry_run=False)

    prep_cls.assert_not_called()
    browser.close.assert_called_once_with()


@pytest.mark.usefixtures("create_browser")
@pytest.mark.parametrize("outdated", [True, False])
def test_missing_dry_run_key_raises_key_error(
    prep_cls: MagicMock,
    browser: MagicMock,
    outdated: bool,
) -> None:
    pheno_data = make_pheno_data(outdated=outdated)

    with pytest.raises(KeyError, match="dry_run"):
        run_build(pheno_data, force=True)

    prep_cls.assert_not_called()
    browser.close.assert_called_once_with()


@pytest.mark.usefixtures("create_browser")
def test_prepare_run_error_skips_the_rename(
    prep_cls: MagicMock,
    browser: MagicMock,
    new_browser: MagicMock,
) -> None:
    prep_cls.return_value.run.side_effect = RuntimeError("boom")
    pheno_data = make_pheno_data(outdated=True)

    with pytest.raises(RuntimeError, match="boom"):
        run_build(pheno_data, force=False, dry_run=False)

    assert Path(new_browser.dbfile).read_text() == "new browser content"
    assert not Path(browser.dbfile).exists()
    new_browser.close.assert_called_once_with()
    browser.close.assert_called_once_with()
