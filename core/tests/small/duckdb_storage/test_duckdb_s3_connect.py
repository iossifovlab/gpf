"""Tests for DuckDB connections to S3 storage."""
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from gpf.duckdb_storage import duckdb_genotype_storage
from gpf.duckdb_storage.duckdb_genotype_storage import DuckDbS3Storage
from gpf.duckdb_storage.duckdb_storage_config import DuckDbS3Conf


@pytest.fixture(name="s3_connection_factory")
def fixture_s3_connection_factory(
    mocker: MockerFixture,
) -> MagicMock:
    return mocker.patch.object(
        duckdb_genotype_storage, "create_memory_connection")


@pytest.fixture(name="s3_connection")
def fixture_s3_connection(
    s3_connection_factory: MagicMock,
    s3_storage: DuckDbS3Storage,
) -> tuple[DuckDbS3Storage, MagicMock]:
    return s3_storage, s3_connection_factory.return_value


@pytest.fixture(name="s3_storage")
def fixture_s3_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> DuckDbS3Storage:
    """Configure S3 storage with test credentials and a 1 GB limit."""
    config = DuckDbS3Conf.model_validate({
        "id": "test_storage",
        "storage_type": "duckdb_s3",
        "bucket_url": "s3://test-bucket/studies",
        "db": "storage.duckdb",
        "memory_limit": "1GB",
    })
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "TEST_KEY_ID")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "TEST_SECRET")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    return DuckDbS3Storage(config)


def test_s3_start_uses_configured_memory_limit(
    s3_storage: DuckDbS3Storage,
    mocker: MockerFixture,
) -> None:
    """Apply the configured limit to the live DuckDB connection."""
    create_connection = duckdb_genotype_storage.create_memory_connection
    factory = mocker.patch.object(
        duckdb_genotype_storage, "create_memory_connection",
    )

    def connect_locally(*, memory_limit: str | None) -> MagicMock:
        connection = MagicMock(wraps=create_connection(
            memory_limit=memory_limit))
        connection.sql.return_value = None
        return connection

    factory.side_effect = connect_locally
    connection = s3_storage.connect()
    try:
        result = connection.execute(
            "SELECT current_setting('memory_limit')").fetchone()
    finally:
        connection.close()

    assert result == ("953.6 MiB",)


def test_s3_start_creates_secret_before_read_only_attach(
    s3_connection: tuple[DuckDbS3Storage, MagicMock],
) -> None:
    """Set up the S3 secret before attaching the read-only database."""
    storage, connection = s3_connection

    result = storage.connect()

    assert result is connection
    secret, attach = [call.args[0] for call in connection.sql.call_args_list]
    assert "create secret" in secret
    assert "key_id 'TEST_KEY_ID'" in secret
    assert "secret 'TEST_SECRET'" in secret
    assert attach == (
        "ATTACH DATABASE 's3://test-bucket/studies/storage.duckdb' "
        "(type duckdb, read_only);"
    )


def test_s3_start_propagates_attach_failure_without_logging_secret(
    s3_connection: tuple[DuckDbS3Storage, MagicMock],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Propagate the attach error without exposing credentials."""
    storage, connection = s3_connection
    failure = RuntimeError("attach failed")
    connection.sql.side_effect = [None, failure]

    with caplog.at_level("INFO"), pytest.raises(RuntimeError) as caught:
        storage.connect()

    assert caught.value is failure
    assert "TEST_KEY_ID" not in caplog.text
    assert "TEST_SECRET" not in caplog.text


class MissingAttachErrorLog(AssertionError):
    """Signal the known absence of an S3 attach error log."""


@pytest.mark.xfail(
    strict=True,
    raises=MissingAttachErrorLog,
    reason="S3 attach failure propagates without an error log for the database",
)
def test_s3_start_logs_the_database_when_attach_fails(
    s3_connection: tuple[DuckDbS3Storage, MagicMock],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Include the database path in the attach error log."""
    storage, connection = s3_connection
    connection.sql.side_effect = [None, RuntimeError("attach failed")]

    with pytest.raises(RuntimeError, match="attach failed"):
        storage.connect()

    errors = [
        record for record in caplog.records if record.levelname == "ERROR"
    ]
    if not errors:
        raise MissingAttachErrorLog("S3 attach failure produced no error log")
    assert len(errors) == 1
    assert "s3://test-bucket/studies/storage.duckdb" in errors[0].getMessage()
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[0] is RuntimeError
