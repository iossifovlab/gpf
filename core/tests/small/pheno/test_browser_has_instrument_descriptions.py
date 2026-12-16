# pylint: disable=W0621,C0114,C0116,W0212,W0613
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import duckdb
import pytest

from gpf.pheno.browser import PhenoBrowser
from gpf.pheno.common import MeasureType


def _measure(index: int, **extra: Any) -> dict[str, Any]:
    measure: dict[str, Any] = {
        "measure_id": f"t.measure{index}",
        "instrument_name": "t",
        "measure_name": f"measure{index}",
        "measure_type": MeasureType.other.value,
    }
    measure.update(extra)
    return measure


@pytest.fixture
def browser_path(tmp_path: Path) -> str:
    return str(tmp_path / "browser.db")


def _write_legacy_file(path: str, *statements: str) -> None:
    conn = duckdb.connect(path)
    for statement in statements:
        conn.execute(statement)
    conn.close()


@pytest.fixture
def browser(browser_path: str) -> Iterator[PhenoBrowser]:
    result = PhenoBrowser(browser_path, read_only=False)
    yield result
    result.close()


def test_new_browser_without_measures_has_no_descriptions(
    browser: PhenoBrowser,
) -> None:
    assert not browser.is_legacy
    assert browser.has_instrument_descriptions is False
    assert browser.has_measure_descriptions is False


def test_real_description_counts(browser: PhenoBrowser) -> None:
    browser.save(_measure(1, instrument_description="real"))

    assert browser.has_instrument_descriptions is True


def test_only_null_descriptions_do_not_count(browser: PhenoBrowser) -> None:
    browser.save(_measure(1, instrument_description=None))

    assert browser.has_instrument_descriptions is False


@pytest.mark.parametrize("property_name", [
    "has_instrument_descriptions", "has_measure_descriptions",
])
def test_missing_description_keys_do_not_count(
    browser: PhenoBrowser,
    property_name: str,
) -> None:
    browser.save(_measure(1))

    assert getattr(browser, property_name) is False


@pytest.mark.parametrize("description, expected", [
    (None, False),
    ("", False),
    ("real", True),
    (" \t", True),
])
def test_only_nonempty_descriptions_count(
    browser: PhenoBrowser,
    description: str | None,
    expected: bool,
) -> None:
    browser.save(_measure(
        1, instrument_description=description, description=description,
    ))

    assert browser.has_instrument_descriptions is expected
    assert browser.has_measure_descriptions is expected


def test_real_descriptions_count_among_empty_descriptions(
    browser: PhenoBrowser,
) -> None:
    browser.save(_measure(1, instrument_description="", description=""))
    browser.save(_measure(
        2, instrument_name="other", instrument_description="real",
        description="real",
    ))

    assert browser.has_instrument_descriptions is True
    assert browser.has_measure_descriptions is True


@pytest.mark.parametrize("description, expected", [
    ("", False),
    ("real", True),
])
def test_read_only_browser_gives_the_same_answer(
    browser_path: str,
    description: str,
    expected: bool,
) -> None:
    writer = PhenoBrowser(browser_path, read_only=False)
    writer.save(_measure(
        1, instrument_description=description, description=description,
    ))
    writer.close()

    reader = PhenoBrowser(browser_path)
    try:
        assert reader.has_instrument_descriptions is expected
        assert reader.has_measure_descriptions is expected
    finally:
        reader.close()


def test_legacy_browser_has_no_descriptions(browser_path: str) -> None:
    _write_legacy_file(
        browser_path, "CREATE TABLE variable_browser(measure_id VARCHAR)")

    browser = PhenoBrowser(browser_path)
    try:
        assert browser.is_legacy
        assert browser.has_instrument_descriptions is False
        assert browser.has_measure_descriptions is False
    finally:
        browser.close()


def test_legacy_browser_ignores_instrument_description_data(
    browser_path: str,
) -> None:
    _write_legacy_file(
        browser_path,
        "CREATE TABLE instrument_descriptions("
        "instrument_name VARCHAR, description VARCHAR)",
        "INSERT INTO instrument_descriptions VALUES ('a', 'd')",
    )

    browser = PhenoBrowser(browser_path)
    try:
        assert browser.is_legacy
        assert browser.has_instrument_descriptions is False
        assert browser.has_measure_descriptions is False
    finally:
        browser.close()


@pytest.mark.parametrize(
    "row, expected",
    [
        (None, False),
        ((0,), False),
        ((5,), True),
    ],
)
def test_fake_cursor_row(
    browser: PhenoBrowser,
    monkeypatch: pytest.MonkeyPatch,
    row: tuple[int] | None,
    expected: bool,
) -> None:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.execute.return_value.fetchone.return_value = row
    monkeypatch.setattr(browser, "connection", conn)

    assert browser.has_instrument_descriptions is expected


def test_closed_browser_raises(browser_path: str) -> None:
    browser = PhenoBrowser(browser_path, read_only=False)
    browser.close()

    with pytest.raises(duckdb.ConnectionException):
        _ = browser.has_instrument_descriptions
