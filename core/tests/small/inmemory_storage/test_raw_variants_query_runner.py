# pylint: disable=C0114,C0116,protected-access
import logging
import queue
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from gpf.inmemory_storage.raw_variants import RawVariantsQueryRunner
from gpf.query_variants.query_runners import QueryResult


def make_runner(
    rows: Iterator[Any] | list[Any],
    deserializer: Callable | None = None,
) -> tuple[RawVariantsQueryRunner, queue.Queue]:
    runner = RawVariantsQueryRunner(
        variants_iterator=iter(rows), deserializer=deserializer)
    result_queue: queue.Queue = queue.Queue()
    runner.set_result_queue(result_queue)
    return runner, result_queue


def drain(result_queue: queue.Queue) -> list[Any]:
    result = []
    while not result_queue.empty():
        result.append(result_queue.get_nowait())
    return result


def test_run_puts_each_row_in_the_queue_in_order() -> None:
    runner, result_queue = make_runner([1, 2, 3])

    runner.run()

    assert drain(result_queue) == [1, 2, 3]


def test_run_closes_the_runner_and_sets_done() -> None:
    runner, _ = make_runner([1, 2])

    runner.run()

    assert runner.is_closed() is True
    assert runner.is_done() is True


def test_run_over_an_empty_iterator_sets_done() -> None:
    runner, result_queue = make_runner([])

    runner.run()

    assert result_queue.empty()
    assert runner.is_closed() is True
    assert runner.is_done() is True


def test_run_puts_the_deserialized_values() -> None:
    runner, result_queue = make_runner([1, 2, 3], lambda r: r * 10)

    runner.run()

    assert drain(result_queue) == [10, 20, 30]


def test_deserializer_result_of_none_skips_the_row() -> None:
    runner, result_queue = make_runner(
        [1, 2, 3, 4], lambda r: r if r % 2 else None)

    runner.run()

    assert drain(result_queue) == [1, 3]
    assert runner.is_done() is True


def test_row_of_none_stops_the_run_with_rows_left() -> None:
    rows = iter([1, None, 2])
    runner, result_queue = make_runner(rows)

    runner.run()

    assert drain(result_queue) == [1]
    assert next(rows) == 2
    assert runner.is_closed() is True
    assert runner.is_done() is True


def test_run_without_a_result_queue_raises_an_assertion() -> None:
    runner = RawVariantsQueryRunner(variants_iterator=iter([1]))

    with pytest.raises(AssertionError):
        runner.run()

    assert runner.is_closed() is False
    assert runner.is_done() is False


def test_runner_closed_before_run_reads_no_row() -> None:
    rows = iter([1, 2])
    runner, result_queue = make_runner(rows)
    runner.close()

    runner.run()

    assert result_queue.empty()
    assert next(rows) == 1
    assert runner.is_closed() is True
    assert runner.is_done() is False


def test_queue_full_from_put_repeats_the_put() -> None:
    runner, result_queue = make_runner([1, 2])
    original_put = runner.put_value_in_result_queue
    calls: list[Any] = []

    def put_full_once(val: Any) -> None:
        calls.append(val)
        if len(calls) == 1:
            raise queue.Full
        original_put(val)

    runner.put_value_in_result_queue = put_full_once  # type: ignore

    runner.run()

    assert calls == [1, 1, 2]
    assert drain(result_queue) == [1, 2]
    assert runner.is_done() is True


def test_queue_full_on_a_closed_runner_stops_the_run() -> None:
    rows = iter([1, 2])
    runner, result_queue = make_runner(rows)
    calls: list[Any] = []

    def put_full_and_close(val: Any) -> None:
        calls.append(val)
        runner.close()
        raise queue.Full

    runner.put_value_in_result_queue = put_full_and_close  # type: ignore

    runner.run()

    assert calls == [1]
    assert result_queue.empty()
    assert next(rows) == 2
    assert runner.is_done() is True


def test_deserializer_that_closes_the_runner_gets_its_value_in() -> None:
    rows = iter([1, 2, 3])
    holder: list[RawVariantsQueryRunner] = []

    def close_on_first(row: Any) -> Any:
        holder[0].close()
        return row

    runner, result_queue = make_runner(rows, close_on_first)
    holder.append(runner)

    runner.run()

    assert drain(result_queue) == [1]
    assert next(rows) == 2
    assert runner.is_done() is True


def test_iterator_exception_goes_in_the_queue() -> None:
    error = ValueError("boom")

    def rows() -> Iterator[int]:
        yield 1
        raise error

    runner, result_queue = make_runner(rows())

    runner.run()

    assert drain(result_queue) == [1, error]
    assert runner.is_closed() is True
    assert runner.is_done() is True


def test_exception_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    def fail(_row: Any) -> Any:
        raise ValueError("boom")

    runner, _ = make_runner([1], fail)

    with caplog.at_level(
            logging.ERROR, logger="gpf.inmemory_storage.raw_variants"):
        runner.run()

    assert [r.message for r in caplog.records] == ["exception in runner run"]
    assert caplog.records[0].exc_info is not None


def test_keyboard_interrupt_goes_in_the_queue_and_is_not_raised() -> None:
    interrupt = KeyboardInterrupt()

    def fail(_row: Any) -> Any:
        raise interrupt

    runner, result_queue = make_runner([1, 2], fail)

    runner.run()

    assert drain(result_queue) == [interrupt]
    assert runner.is_done() is True


def test_run_in_a_worker_thread_through_query_result() -> None:
    runner = RawVariantsQueryRunner(
        variants_iterator=iter(range(10)), deserializer=lambda r: r + 1)

    with ThreadPoolExecutor(max_workers=2) as executor:
        result = QueryResult(executor, [runner])
        result.start()
        values = [v for v in result if v is not None]

    assert values == list(range(1, 11))
    assert runner.is_done() is True
