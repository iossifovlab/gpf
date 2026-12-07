# pylint: disable=C0114,C0116
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from gpf.duckdb_storage import duckdb_genotype_storage
from gpf.duckdb_storage.duckdb_genotype_storage import DuckDbS3Storage
from gpf.duckdb_storage.duckdb_storage_config import DuckDbS3Conf


@pytest.fixture(name="s3_connection")
def fixture_s3_connection(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[DuckDbS3Storage, MagicMock]:
    config = DuckDbS3Conf.model_validate({
        "id": "test_storage",
        "storage_type": "duckdb_s3",
        "bucket_url": "s3://test-bucket/studies",
        "db": "storage.duckdb",
    })
    storage = DuckDbS3Storage(config)
    connection = mocker.patch.object(
        duckdb_genotype_storage, "create_memory_connection").return_value
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "TEST_KEY_ID")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "TEST_SECRET")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    return storage, connection


def test_s3_start_creates_secret_before_read_only_attach(
    s3_connection: tuple[DuckDbS3Storage, MagicMock],
) -> None:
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
    storage, connection = s3_connection
    failure = RuntimeError("attach failed")
    connection.sql.side_effect = [None, failure]

    with caplog.at_level("INFO"), pytest.raises(RuntimeError) as caught:
        storage.connect()

    assert caught.value is failure
    assert "TEST_KEY_ID" not in caplog.text
    assert "TEST_SECRET" not in caplog.text


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="S3 attach failure propagates without an error log for the database",
)
def test_s3_start_logs_the_database_when_attach_fails(
    s3_connection: tuple[DuckDbS3Storage, MagicMock],
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage, connection = s3_connection
    connection.sql.side_effect = [None, RuntimeError("attach failed")]

    with pytest.raises(RuntimeError, match="attach failed"):
        storage.connect()

    errors = [
        record for record in caplog.records if record.levelname == "ERROR"
    ]
    assert len(errors) == 1
    assert "s3://test-bucket/studies/storage.duckdb" in errors[0].getMessage()
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[0] is RuntimeError
