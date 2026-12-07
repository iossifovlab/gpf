# pylint: disable=C0114,C0116
# pylint: disable=protected-access
import logging
import queue
import sys
from collections.abc import Callable
from typing import Any

import duckdb
import pytest
from pytest_mock import MockerFixture

from gpf.duckdb_storage.duckdb2_variants import DuckDb2Runner

LOGGER_NAME = "gpf.duckdb_storage.duckdb2_variants"

Q3 = (
    "SELECT * FROM (VALUES (1, 'a'), (2, 'b'), (3, 'c')) t(x, y) "
    "ORDER BY x"
)
Q2 = "SELECT * FROM (VALUES (10, 'j'), (20, 'k')) t(x, y) ORDER BY x"


def build_runner(
    query: Any,
    deserializer: Callable[[Any], Any] | None = None,
    limit: int | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> tuple[DuckDb2Runner, queue.Queue]:
    runner = DuckDb2Runner(
        connection_factory=(
            duckdb.connect() if connection is None else connection),
        query=query,
        deserializer=deserializer,
        limit=limit,
    )
    runner.set_study_id("s1")
    result_queue: queue.Queue = queue.Queue()
    runner.set_result_queue(result_queue)
    return runner, result_queue


def drain(result_queue: queue.Queue) -> list[Any]:
    values = []
    while True:
        try:
            values.append(result_queue.get_nowait())
        except queue.Empty:
            return values


def test_run_puts_all_rows_of_all_queries_in_order() -> None:
    runner, result_queue = build_runner([Q3, Q2])

    runner.run()

    assert drain(result_queue) == [
        (1, "a"), (2, "b"), (3, "c"), (10, "j"), (20, "k")]
    assert runner._counter == 5
    assert runner.limit == sys.maxsize
    assert runner.is_done()


def test_run_on_a_runner_closed_before_the_call_runs_no_query(
    caplog: pytest.LogCaptureFixture,
) -> None:
    runner, result_queue = build_runner([Q3, Q2])
    runner.close()

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        runner.run()

    assert not drain(result_queue)
    assert runner._counter == 0
    assert runner.is_done()
    assert "runner (s1) closed before execution" in caplog.messages


def test_run_skips_and_does_not_count_none_values() -> None:
    runner, result_queue = build_runner(
        [Q3, Q2],
        deserializer=lambda r: None if r[0] % 2 == 0 else r,
    )

    runner.run()

    assert drain(result_queue) == [(1, "a"), (3, "c")]
    assert runner._counter == 2


@pytest.mark.parametrize("limit", [0, 1, 3])
def test_run_limit_stops_within_the_current_query(
    limit: int,
) -> None:
    runner, result_queue = build_runner([Q3, Q2], limit=limit)

    runner.run()

    assert drain(result_queue) == [(1, "a"), (2, "b"), (3, "c")][:limit]


def test_run_limit_above_first_query_runs_the_next_query() -> None:
    runner, result_queue = build_runner([Q3, Q2], limit=4)

    runner.run()

    assert drain(result_queue) == [
        (1, "a"), (2, "b"), (3, "c"), (10, "j")]


def test_run_limit_is_never_reached_when_every_value_is_none() -> None:
    seen: list[Any] = []

    def deserializer(record: Any) -> None:
        seen.append(record)

    runner, result_queue = build_runner(
        [Q3, Q2], deserializer=deserializer, limit=1)

    runner.run()

    assert not drain(result_queue)
    assert seen == [(1, "a"), (2, "b"), (3, "c"), (10, "j"), (20, "k")]
    assert runner._counter == 0


def test_run_close_while_iterating_keeps_the_row_and_stops() -> None:
    holder: list[DuckDb2Runner] = []

    def deserializer(record: Any) -> Any:
        if record[0] == 2:
            holder[0].close()
        return record

    runner, result_queue = build_runner([Q3, Q2], deserializer=deserializer)
    holder.append(runner)

    runner.run()

    assert drain(result_queue) == [(1, "a"), (2, "b")]
    assert runner._counter == 2
    assert runner.is_done()


def test_run_close_at_a_none_value_stops_before_the_next_row() -> None:
    holder: list[DuckDb2Runner] = []

    def deserializer(record: Any) -> Any:
        if record[0] == 2:
            holder[0].close()
            return None
        return record

    runner, result_queue = build_runner([Q3, Q2], deserializer=deserializer)
    holder.append(runner)

    runner.run()

    assert drain(result_queue) == [(1, "a")]


def test_cancellation_stops_fetching_from_the_cursor(
    mocker: MockerFixture,
) -> None:
    connection = mocker.MagicMock(spec=duckdb.DuckDBPyConnection)
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(1,), (2,), None]
    cursor.execute.return_value.fetchall.return_value = [(1,), (2,)]

    def cancel_after_first_row(_record: tuple[int]) -> None:
        runner.close()

    runner, _ = build_runner(
        [Q3], deserializer=cancel_after_first_row, connection=connection)

    runner.run()

    cursor.fetchone.assert_called_once_with()
    cursor.fetchall.assert_not_called()
    cursor.execute.return_value.fetchall.assert_not_called()


def test_run_query_error_puts_the_exception_after_earlier_rows(
    caplog: pytest.LogCaptureFixture,
) -> None:
    runner, result_queue = build_runner([Q2, "SELEC broken", Q3])

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        runner.run()

    values = drain(result_queue)
    assert values[:2] == [(10, "j"), (20, "k")]
    assert len(values) == 3
    assert isinstance(values[2], duckdb.ParserException)
    assert runner.is_done()
    assert "exception in runner (s1)" in caplog.messages


def test_run_deserializer_error_puts_the_exception() -> None:
    def deserializer(record: Any) -> Any:
        if record[0] == 2:
            raise ValueError("boom")
        return record

    runner, result_queue = build_runner([Q3, Q2], deserializer=deserializer)

    runner.run()

    values = drain(result_queue)
    assert values[0] == (1, "a")
    assert len(values) == 2
    assert isinstance(values[1], ValueError)
    assert str(values[1]) == "boom"
    assert runner._counter == 1
    assert runner.is_done()


def test_run_with_no_queries_finishes_with_an_empty_queue() -> None:
    runner, result_queue = build_runner([])

    runner.run()

    assert not drain(result_queue)
    assert runner.is_done()


def test_run_empty_query_result_moves_on_to_the_next_query() -> None:
    runner, result_queue = build_runner(["SELECT 1 AS x WHERE false", Q2])

    runner.run()

    assert drain(result_queue) == [(10, "j"), (20, "k")]


def test_run_leaves_the_connection_open() -> None:
    connection = duckdb.connect()
    runner, _ = build_runner([Q2], connection=connection)

    runner.run()

    assert connection.execute("SELECT 42").fetchone() == (42,)


def test_second_run_does_not_reset_the_counter() -> None:
    runner, result_queue = build_runner([Q2], limit=2)
    runner.run()
    assert drain(result_queue) == [(10, "j"), (20, "k")]
    assert runner._counter == 2

    runner.run()

    assert not drain(result_queue)
    assert runner._counter == 2


def test_run_on_a_closed_connection_puts_a_connection_exception() -> None:
    connection = duckdb.connect()
    connection.close()
    runner, result_queue = build_runner([Q2], connection=connection)

    runner.run()

    values = drain(result_queue)
    assert len(values) == 1
    assert isinstance(values[0], duckdb.ConnectionException)
    assert "Connection already closed!" in str(values[0])
    assert runner.is_done()


def test_run_without_a_result_queue_raises_and_is_not_done() -> None:
    runner = DuckDb2Runner(connection_factory=duckdb.connect(), query=[Q2])
    runner.set_study_id("s1")

    with pytest.raises(AssertionError):
        runner.run()

    assert not runner.is_done()


def test_run_with_a_str_query_runs_one_character_at_a_time() -> None:
    runner, result_queue = build_runner(Q2)

    runner.run()

    values = drain(result_queue)
    assert len(values) == 1
    assert isinstance(values[0], duckdb.ParserException)


def test_run_puts_rows_with_null_values() -> None:
    runner, result_queue = build_runner(
        ["SELECT NULL AS x UNION ALL SELECT 5 ORDER BY x NULLS FIRST"])

    runner.run()

    assert drain(result_queue) == [(None,), (5,)]


def test_run_applies_the_adapter_and_drops_none() -> None:
    runner, result_queue = build_runner([Q3])
    runner.adapt(lambda v: None if v[0] == 1 else v[1])

    runner.run()

    assert drain(result_queue) == ["b", "c"]


class _FakeCursor:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = iter(rows)

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, _query: str) -> None:
        return None

    def fetchone(self) -> Any:
        return next(self._rows, None)


class _FakeConnection:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._rows)


def test_run_stops_a_query_at_an_empty_row() -> None:
    connection: Any = _FakeConnection([(1,), (), (2,)])
    runner, result_queue = build_runner(["q"], connection=connection)

    runner.run()

    assert drain(result_queue) == [(1,)]
    assert runner.is_done()
