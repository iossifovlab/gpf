# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest

from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
)
from gpf.inmemory_storage.inmemory_genotype_storage import (
    InmemoryGenotypeStorage,
)
from gpf.query_variants.base_query_variants import QueryVariantsBase
from gpf.query_variants.query_runners import QueryRunner
from gpf.variants.variant import SummaryAllele, SummaryVariant

REGISTRY_LOGGER = "gpf.genotype_storage.genotype_storage_registry"


class ListQueryRunner(QueryRunner):
    """A runner that puts a fixed list of items in the result queue.

    Unlike `RawVariantsQueryRunner`, it puts `None` items in the queue too.
    """

    def __init__(self, items: list[Any]) -> None:
        super().__init__()
        self.items = items

    def run(self) -> None:
        for item in self.items:
            if self.is_closed():
                break
            self.put_value_in_result_queue(self.deserializer(item))
        with self._status_lock:
            self._done = True


class FakeBackend:
    """A backend that builds a fresh runner over fresh items on each call."""

    def __init__(self, make_items: Callable[[], list[Any]] | None) -> None:
        self.make_items = make_items

    def _build(self) -> QueryRunner | None:
        if self.make_items is None:
            return None
        return ListQueryRunner(self.make_items())

    def build_family_variants_query_runner(
        self, **_kwargs: Any,
    ) -> QueryRunner | None:
        return self._build()

    def build_summary_variants_query_runner(
        self, **_kwargs: Any,
    ) -> QueryRunner | None:
        return self._build()


class FakeSummaryVariant:
    """A summary variant with one alternative allele."""

    def __init__(
        self, label: str, svuid: str,
        count: int | None, status: int, denovo: Any,
    ) -> None:
        self.label = label
        self.svuid = svuid
        self.attributes: dict[str, Any] = {
            "family_variants_count": count,
            "seen_in_status": status,
            "seen_as_denovo": denovo,
        }

    def get_attribute(self, name: str) -> list[Any]:
        return [self.attributes[name]]

    def update_attributes(self, atts: dict[str, list[Any]]) -> None:
        for key, values in atts.items():
            self.attributes[key] = values[0]

    def values(self) -> tuple[str, Any, Any, Any]:
        return (
            self.label,
            self.attributes["family_variants_count"],
            self.attributes["seen_in_status"],
            self.attributes["seen_as_denovo"],
        )


def fv(fvuid: str) -> SimpleNamespace:
    return SimpleNamespace(fvuid=fvuid, alleles=[])


def sv(
    label: str, count: int | None = 1, status: int = 1, *,
    denovo: Any = False,
) -> FakeSummaryVariant:
    return FakeSummaryVariant(
        label, label.split("#")[0], count, status, denovo)


@pytest.fixture
def storage(tmp_path: pathlib.Path) -> InmemoryGenotypeStorage:
    return InmemoryGenotypeStorage({
        "id": "mem",
        "storage_type": "inmemory",
        "dir": str(tmp_path),
    })


@pytest.fixture
def registry(
    storage: InmemoryGenotypeStorage,
) -> Iterator[GenotypeStorageRegistry]:
    result = GenotypeStorageRegistry()
    result.register_genotype_storage(storage)
    yield result
    result.executor.shutdown()


def add_study(
    storage: InmemoryGenotypeStorage,
    study_id: str,
    make_items: Callable[[], list[Any]] | None,
) -> None:
    storage.loaded_variants[study_id] = cast(
        QueryVariantsBase, FakeBackend(make_items))
    storage.study_configs[study_id] = {"name": study_id}


def family_stream(*items: str | None) -> Callable[[], list[Any]]:
    return lambda: [None if i is None else fv(i) for i in items]


def fvuids(variants: Any) -> list[str]:
    return [v.fvuid for v in variants]


def records_starting_with(
    caplog: pytest.LogCaptureFixture, prefix: str,
) -> list[logging.LogRecord]:
    return [
        r for r in caplog.records if r.getMessage().startswith(prefix)]


@pytest.fixture
def s1(storage: InmemoryGenotypeStorage) -> str:
    add_study(storage, "s1", family_stream("a", "a", "b", "c"))
    return "s1"


# query_variants


def test_query_variants_empty_study_kwargs_gives_nothing_and_logs_nothing(
    registry: GenotypeStorageRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger=REGISTRY_LOGGER):
        result = list(registry.query_variants([]))

    assert fvuids(result) == []
    assert not records_starting_with(caplog, "query variants elapsed")


def test_query_variants_no_runner_gives_nothing_and_logs_elapsed(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    add_study(storage, "s0", None)

    with caplog.at_level(logging.DEBUG, logger=REGISTRY_LOGGER):
        result = list(registry.query_variants([("s0", {"limit": None})]))

    assert fvuids(result) == []
    elapsed = records_starting_with(caplog, "query variants elapsed")
    assert len(elapsed) == 1
    assert elapsed[0].levelno == logging.DEBUG


def test_query_variants_without_flag_keeps_duplicates(
    registry: GenotypeStorageRegistry, s1: str,
) -> None:
    result = registry.query_variants([(s1, {"limit": None})])

    assert fvuids(result) == ["a", "a", "b", "c"]


def test_query_variants_unique_flag_drops_duplicates(
    registry: GenotypeStorageRegistry, s1: str,
) -> None:
    result = registry.query_variants(
        [(s1, {"limit": None, "unique_family_variants": True})])

    assert fvuids(result) == ["a", "b", "c"]


def test_query_variants_flag_in_later_kwargs_does_nothing(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    s1: str,
) -> None:
    add_study(storage, "s2", family_stream("b", "c"))

    result = registry.query_variants([
        (s1, {"limit": None}),
        ("s2", {"limit": None, "unique_family_variants": True}),
    ])

    assert sorted(fvuids(result)) == ["a", "a", "b", "b", "c", "c"]


def test_query_variants_flag_in_first_kwargs_dedupes_across_studies(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    s1: str,
) -> None:
    add_study(storage, "s2", family_stream("b", "c"))

    result = registry.query_variants([
        (s1, {"limit": None, "unique_family_variants": True}),
        ("s2", {"limit": None}),
    ])

    assert sorted(fvuids(result)) == ["a", "b", "c"]


def test_query_variants_limit_argument(
    registry: GenotypeStorageRegistry, s1: str,
) -> None:
    result = registry.query_variants([(s1, {})], limit=2)

    assert fvuids(result) == ["a", "a"]


def test_query_variants_limit_key_of_none_overrides_argument(
    registry: GenotypeStorageRegistry, s1: str,
) -> None:
    result = registry.query_variants([(s1, {"limit": None})], limit=2)

    assert fvuids(result) == ["a", "a", "b", "c"]


def test_query_variants_limit_key_overrides_argument(
    registry: GenotypeStorageRegistry, s1: str,
) -> None:
    result = registry.query_variants([(s1, {"limit": 3})], limit=1)

    assert fvuids(result) == ["a", "a", "b"]


@pytest.mark.parametrize("limit, expected", [
    (2, ["a"]),
    (3, ["a", "b"]),
])
def test_query_variants_duplicates_cost_a_place_of_the_limit(
    registry: GenotypeStorageRegistry, s1: str,
    limit: int, expected: list[str],
) -> None:
    result = registry.query_variants(
        [(s1, {"limit": limit, "unique_family_variants": True})])

    assert fvuids(result) == expected


def test_query_variants_limit_zero_means_no_limit(
    registry: GenotypeStorageRegistry, s1: str,
) -> None:
    results = [
        fvuids(registry.query_variants([(s1, {"limit": 0})]))
        for _ in range(3)
    ]

    assert results == [["a", "a", "b", "c"]] * 3


def test_query_variants_negative_limit_gives_nothing(
    registry: GenotypeStorageRegistry, s1: str,
) -> None:
    result = registry.query_variants([(s1, {"limit": -1})])

    assert fvuids(result) == []


def test_query_variants_skips_none_items(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "sn", family_stream(None, "a", None, "b", "c"))

    result = registry.query_variants([("sn", {"limit": None})])

    assert fvuids(result) == ["a", "b", "c"]


def test_query_variants_none_items_count_toward_the_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "sn", family_stream(None, "a", None, "b", "c"))

    result = registry.query_variants([("sn", {"limit": 3})])

    assert fvuids(result) == ["a"]


def test_query_variants_unknown_study_raises_at_first_next(
    registry: GenotypeStorageRegistry,
) -> None:
    result = registry.query_variants([("nope", {"limit": None})])

    with pytest.raises(ValueError, match="nope not found in registry!"):
        next(iter(result))


def test_query_variants_close_after_first_variant_logs_elapsed(
    registry: GenotypeStorageRegistry, s1: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    gen = cast(
        Any, registry.query_variants([(s1, {"limit": None})]))
    first = next(gen)

    with caplog.at_level(logging.DEBUG, logger=REGISTRY_LOGGER):
        gen.close()

    assert first.fvuid == "a"
    elapsed = records_starting_with(caplog, "query variants elapsed")
    assert len(elapsed) == 1
    assert elapsed[0].levelno == logging.DEBUG


# query_summary_variants


def labels(variants: Any) -> list[str]:
    return [v.label for v in variants]


def summary_values(variants: Any) -> list[tuple[str, Any, Any, Any]]:
    return [v.values() for v in variants]


def test_query_summary_variants_empty_study_ids_gives_nothing(
    registry: GenotypeStorageRegistry,
) -> None:
    result = registry.query_summary_variants([], {"limit": None})

    assert labels(result) == []


def test_query_summary_variants_no_runner_gives_nothing(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s0", None)

    result = registry.query_summary_variants(["s0"], {"limit": None})

    assert labels(result) == []


def test_query_summary_variants_merges_duplicates_in_place_of_first(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [
        sv("x#1", 2, 1, denovo=False),
        sv("y", 1, 1, denovo=False),
        sv("x#2", 3, 2, denovo=True),
    ])

    result = registry.query_summary_variants(["s1"], {"limit": None})

    assert summary_values(result) == [
        ("x#2", 5, 3, True),
        ("y", 1, 1, False),
    ]


def test_query_summary_variants_stored_count_none_drops_duplicates(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [
        sv("z", None, 1, denovo=False), sv("z#2", 5, 2, denovo=True),
    ])

    result = registry.query_summary_variants(["s1"], {"limit": None})

    assert summary_values(result) == [("z", None, 1, False)]


def test_query_summary_variants_dropped_duplicate_counts_toward_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    # QueryResult stops after two raw items, so "w" never arrives.
    # The skip of the limit check after a dropped duplicate is not
    # observable: the dict size does not change between two checks.
    add_study(storage, "s1", lambda: [
        sv("z", None), sv("z#2"), sv("w"),
    ])

    result = registry.query_summary_variants(["s1"], {"limit": 2})

    assert labels(result) == ["z"]


def test_query_summary_variants_new_count_none_raises_type_error(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("z", 4), sv("z#2", None)])

    result = registry.query_summary_variants(["s1"], {"limit": None})

    with pytest.raises(TypeError, match=r"unsupported operand type"):
        list(result)


def test_query_summary_variants_merges_across_studies(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("x#1", 2, 1, denovo=False)])
    add_study(storage, "s2", lambda: [sv("x#2", 3, 2, denovo=True)])

    result = summary_values(
        registry.query_summary_variants(["s1", "s2"], {"limit": None}))

    assert len(result) == 1
    assert result[0][1:] == (5, 3, True)


def test_query_summary_variants_denovo_merges_with_or(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [
        sv("d#1", 1, 1, denovo=None), sv("d#2", 1, 1, denovo=0),
    ])

    result = summary_values(
        registry.query_summary_variants(["s1"], {"limit": None}))

    denovo = result[0][3]
    assert denovo == 0
    assert denovo is not None


def test_query_summary_variants_limit_counts_distinct_variants(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("w"), sv("q#b")])

    result = registry.query_summary_variants(["s1"], {"limit": 2})

    assert labels(result) == ["q", "w"]


def test_query_summary_variants_duplicates_cost_a_place_of_the_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("q#b"), sv("w")])

    result = registry.query_summary_variants(["s1"], {"limit": 2})

    assert summary_values(result) == [("q#b", 2, 1, False)]


def test_query_summary_variants_limit_key_of_none_overrides_argument(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("w"), sv("e")])

    result = registry.query_summary_variants(
        ["s1"], {"limit": None}, limit=2)

    assert labels(result) == ["q", "w", "e"]


def test_query_summary_variants_negative_limit_gives_first_variant(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("w"), sv("e")])

    result = registry.query_summary_variants(["s1"], {"limit": -1})

    assert labels(result) == ["q"]


def test_query_summary_variants_limit_zero_means_no_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("w"), sv("e")])

    result = registry.query_summary_variants(["s1"], {"limit": 0})

    assert labels(result) == ["q", "w", "e"]


def test_query_summary_variants_skips_none_items(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [None, sv("x")])

    result = registry.query_summary_variants(["s1"], {"limit": None})

    assert labels(result) == ["x"]


def test_query_summary_variants_none_items_count_toward_the_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [None, sv("x")])

    result = registry.query_summary_variants(["s1"], {"limit": 1})

    assert labels(result) == []


def test_query_summary_variants_unknown_study_raises_at_first_next(
    registry: GenotypeStorageRegistry,
) -> None:
    result = registry.query_summary_variants(["nope"], {"limit": None})

    with pytest.raises(ValueError, match="nope not found in registry!"):
        next(iter(result))


def test_query_summary_variants_logs_once_before_first_yield(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("w")])
    gen = iter(registry.query_summary_variants(["s1"], {"limit": None}))

    with caplog.at_level(logging.INFO, logger=REGISTRY_LOGGER):
        first = next(gen)
        logged_before_rest = records_starting_with(
            caplog, "processing studies ['s1'] elapsed")
        rest = list(gen)

    assert labels([first]) == ["q"]
    assert labels(rest) == ["w"]
    assert len(logged_before_rest) == 1
    assert logged_before_rest[0].levelno == logging.INFO
    assert len(records_starting_with(caplog, "processing studies")) == 1


def multi_allele_variant(counts: list[int]) -> SummaryVariant:
    alleles = [SummaryAllele("1", 10, "A", allele_index=0)]
    for index, (alt, count) in enumerate(zip("CG", counts, strict=True)):
        alleles.append(SummaryAllele(
            "1", 10, "A", alt, allele_index=index + 1,
            attributes={
                "family_variants_count": count,
                "seen_in_status": 1,
                "seen_as_denovo": False,
            }))
    return SummaryVariant(alleles)


def test_query_summary_variants_merge_reads_first_alt_allele_only(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [
        multi_allele_variant([1, 7]), multi_allele_variant([2, 9]),
    ])

    result = list(
        registry.query_summary_variants(["s1"], {"limit": None}))

    assert len(result) == 1
    assert result[0].get_attribute("family_variants_count") == [3, 3]
