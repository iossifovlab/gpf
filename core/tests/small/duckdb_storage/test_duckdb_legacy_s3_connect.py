# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
from typing import Any
from unittest.mock import MagicMock

import pytest
import pytest_mock

from gpf.duckdb_storage import duckdb_legacy_genotype_storage
from gpf.duckdb_storage.duckdb_legacy_genotype_storage import (
    DuckDbLegacyStorage,
)

MODULE = duckdb_legacy_genotype_storage.__name__
DB = "/s3_storage/s3_storage.duckdb"


def _storage(**extra: Any) -> DuckDbLegacyStorage:
    return DuckDbLegacyStorage({
        "id": "s3_storage",
        "storage_type": "duckdb_legacy",
        **extra,
    })


@pytest.fixture
def connection(mocker: pytest_mock.MockerFixture) -> MagicMock:
    conn = MagicMock()
    mocker.patch(f"{MODULE}._duckdb_global_connect", return_value=conn)
    return conn


@pytest.fixture
def sleep(mocker: pytest_mock.MockerFixture) -> MagicMock:
    return mocker.patch(f"{MODULE}.time.sleep")


def _queries(conn: MagicMock) -> list[str]:
    return [c.args[0] for c in conn.sql.call_args_list]


def test_s3_connect_without_db_sets_default_memory_limit(
    connection: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = _storage()

    with caplog.at_level(logging.INFO, logger=MODULE):
        result = storage._s3_connect()

    assert result is connection
    assert _queries(connection) == [
        "INSTALL httpfs;",
        "LOAD httpfs;",
        storage._s3_secret_clause(),
        "SET memory_limit='16GB'",
    ]
    assert "memory limit: SET memory_limit='16GB'" in caplog.messages


def test_s3_connect_with_empty_memory_limit_skips_memory_limit(
    connection: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = _storage(memory_limit="")

    with caplog.at_level(logging.INFO, logger=MODULE):
        result = storage._s3_connect()

    assert result is connection
    assert _queries(connection) == [
        "INSTALL httpfs;",
        "LOAD httpfs;",
        storage._s3_secret_clause(),
    ]
    assert not [m for m in caplog.messages if m.startswith("memory limit")]


def test_s3_connect_read_only_with_db_sleeps_then_attaches(
    connection: MagicMock,
    sleep: MagicMock,
) -> None:
    storage = _storage(db=DB)
    queries_at_sleep: list[list[str]] = []
    sleep.side_effect = lambda _: queries_at_sleep.append(
        _queries(connection))

    result = storage._s3_connect(read_only=True)

    assert result is connection
    attach = storage._s3_attach_db_clause()
    assert f"ATTACH DATABASE '{DB}' (type duckdb, read_only);" in attach
    assert _queries(connection) == [
        "INSTALL httpfs;",
        "LOAD httpfs;",
        storage._s3_secret_clause(),
        attach,
        "SET memory_limit='16GB'",
    ]
    sleep.assert_called_once_with(5.0)
    assert attach not in queries_at_sleep[0]


@pytest.fixture
def s3_filesystem(mocker: pytest_mock.MockerFixture) -> MagicMock:
    s3_fs = MagicMock()
    s3_fs.info.return_value = {"name": DB, "size": 42}
    mocker.patch.object(
        DuckDbLegacyStorage, "_s3_filesystem", return_value=s3_fs)
    return s3_fs


def test_s3_connect_with_db_and_default_read_only_fails_assert(
    connection: MagicMock,
    sleep: MagicMock,
    s3_filesystem: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = _storage(db=DB)

    with caplog.at_level(logging.INFO, logger=MODULE), \
            pytest.raises(AssertionError):
        storage._s3_connect()

    assert _queries(connection) == [
        "INSTALL httpfs;",
        "LOAD httpfs;",
        storage._s3_secret_clause(),
    ]
    sleep.assert_not_called()
    s3_filesystem.info.assert_called_once_with(DB)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    message = errors[0].getMessage()
    assert message == (
        "duckdb s3 connection error: attach: ; "
        f"info: {s3_filesystem.info.return_value}")
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[0] is AssertionError


@pytest.mark.usefixtures("sleep")
def test_s3_connect_attach_failure_logs_attach_clause_and_reraises(
    connection: MagicMock,
    s3_filesystem: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = _storage(db=DB)
    attach = storage._s3_attach_db_clause()
    failure = RuntimeError("attach failed")

    def fail_on_attach(query: str) -> None:
        if query == attach:
            raise failure

    connection.sql.side_effect = fail_on_attach

    with caplog.at_level(logging.INFO, logger=MODULE), \
            pytest.raises(RuntimeError) as exc_info:
        storage._s3_connect(read_only=True)

    assert exc_info.value is failure
    assert "SET memory_limit='16GB'" not in _queries(connection)
    s3_filesystem.info.assert_called_once_with(DB)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert f"attach: {attach}; " in errors[0].getMessage()


def _fail_on_memory_limit(failure: Exception) -> Any:
    def side_effect(query: str) -> None:
        if query.startswith("SET memory_limit"):
            raise failure
    return side_effect


def test_s3_connect_failure_without_db_raises_db_value_error(
    connection: MagicMock,
    s3_filesystem: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = _storage()
    failure = RuntimeError("memory limit failed")
    connection.sql.side_effect = _fail_on_memory_limit(failure)

    with caplog.at_level(logging.INFO, logger=MODULE), \
            pytest.raises(
                ValueError, match="db configuration should be set",
            ) as exc_info:
        storage._s3_connect()

    assert exc_info.value.__context__ is failure
    s3_filesystem.info.assert_not_called()
    assert not [r for r in caplog.records if r.levelno == logging.ERROR]


@pytest.mark.usefixtures("sleep")
def test_s3_connect_failure_of_info_replaces_original_error(
    connection: MagicMock,
    s3_filesystem: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = _storage(db=DB)
    failure = RuntimeError("memory limit failed")
    info_failure = FileNotFoundError(DB)
    connection.sql.side_effect = _fail_on_memory_limit(failure)
    s3_filesystem.info.side_effect = info_failure

    with caplog.at_level(logging.INFO, logger=MODULE), \
            pytest.raises(FileNotFoundError) as exc_info:
        storage._s3_connect(read_only=True)

    assert exc_info.value is info_failure
    assert exc_info.value.__context__ is failure
    assert not [r for r in caplog.records if r.levelno == logging.ERROR]


@pytest.fixture
def fake_credentials(monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "TEST_KEY_ID")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "TEST_SECRET")
    return "TEST_KEY_ID", "TEST_SECRET"


@pytest.mark.usefixtures("sleep")
def test_s3_connect_failure_log_holds_no_credentials(
    connection: MagicMock,
    s3_filesystem: MagicMock,
    fake_credentials: tuple[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = _storage(db=DB)
    attach = storage._s3_attach_db_clause()

    def fail_on_attach(query: str) -> None:
        if query == attach:
            raise RuntimeError("attach failed")

    connection.sql.side_effect = fail_on_attach

    with caplog.at_level(logging.INFO, logger=MODULE), \
            pytest.raises(RuntimeError):
        storage._s3_connect(read_only=True)

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    message = errors[0].getMessage()
    formatted = logging.Formatter().format(errors[0])
    for value in fake_credentials:
        assert value not in message
        assert value not in formatted
    assert f"attach: {attach}; " in message
    assert f"info: {s3_filesystem.info.return_value}" in message
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[0] is RuntimeError


def test_s3_connect_secret_query_keeps_credentials(
    connection: MagicMock,
    fake_credentials: tuple[str, str],
) -> None:
    storage = _storage()

    storage._s3_connect()

    secret_queries = [
        q for q in _queries(connection) if "create secret" in q]
    assert len(secret_queries) == 1
    key_id, secret = fake_credentials
    assert f"key_id '{key_id}'" in secret_queries[0]
    assert f"secret '{secret}'" in secret_queries[0]
