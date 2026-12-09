# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import pathlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from threading import Event
from types import SimpleNamespace
from typing import Any, cast

import pytest
from gain.genomic_resources.testing import setup_denovo, setup_pedigree

from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
)
from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.inmemory_storage.inmemory_genotype_storage import (
    InmemoryGenotypeStorage,
)
from gpf.query_variants.base_query_variants import QueryVariantsBase
from gpf.query_variants.query_runners import QueryRunner
from gpf.testing.foobar_import import foobar_gpf
from gpf.testing.import_helpers import denovo_study
from gpf.variants.variant import SummaryAllele, SummaryVariant

REGISTRY_LOGGER = "gpf.genotype_storage.genotype_storage_registry"


class ListQueryRunner(QueryRunner):
    """A runner that puts a fixed list of items in the result queue.

    Unlike `RawVariantsQueryRunner`, it puts `None` items in the queue too.
    """

    def __init__(self, items: Iterable[Any]) -> None:
        super().__init__()
        self.items = items

    def run(self) -> None:
        for item in self.items:
            if self.is_closed():
                break
            self._raw_rows_read += 1
            self.put_value_in_result_queue(self.deserializer(item))
        with self._status_lock:
            self._done = True


class FakeBackend:
    """A backend that builds a fresh runner over fresh items on each call."""

    def __init__(
        self, make_items: Callable[[], list[Any]] | None,
        after: "FakeBackend | None",
    ) -> None:
        self.make_items = make_items
        self.after = after
        self.emitted = Event()
        self.options: dict[str, Any] = {}

    def _emit(self, items: list[Any]) -> Iterator[Any]:
        if self.after is None or self.after.emitted.wait(timeout=5):
            yield from items
        self.emitted.set()

    def _build(self) -> QueryRunner | None:
        if self.make_items is None:
            return None
        return ListQueryRunner(self._emit(self.make_items()))

    def build_family_variants_query_runner(
        self, **kwargs: Any,
    ) -> QueryRunner | None:
        self.options = kwargs
        return self._build()

    def build_summary_variants_query_runner(
        self, **kwargs: Any,
    ) -> QueryRunner | None:
        self.options = kwargs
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
    make_items: Callable[[], list[Any]] | None, *,
    after: FakeBackend | None = None,
) -> FakeBackend:
    backend = FakeBackend(make_items, after)
    storage.loaded_variants[study_id] = cast(
        QueryVariantsBase, backend)
    storage.study_configs[study_id] = {"name": study_id}
    return backend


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


def test_query_variants_flag_in_later_kwargs_dedupes_across_studies(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    s1: str,
) -> None:
    add_study(storage, "s2", family_stream("b", "c"))

    result = registry.query_variants([
        (s1, {"limit": None}),
        ("s2", {"limit": None, "unique_family_variants": True}),
    ])

    assert sorted(fvuids(result)) == ["a", "b", "c"]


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


@pytest.mark.parametrize(("fallback", "override"), [(2, {}), (1, {"limit": 2})])
def test_single_family_study_gets_supported_backend_limit(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
    monkeypatch: pytest.MonkeyPatch, fallback: int, override: dict[str, int],
) -> None:
    monkeypatch.setattr(storage, "MAX_FAMILY_QUERY_LIMIT", 100)
    backend = add_study(storage, "s1", family_stream("a", "a", "b"))

    result = list(registry.query_variants(
        [("s1", override)], limit=fallback))

    assert backend.options["limit"] == 2
    assert fvuids(result) == ["a", "a"]


def test_large_family_query_yields_before_backend_finishes(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    large_download_limit = 1_000_000_000
    monkeypatch.setattr(storage, "MAX_FAMILY_QUERY_LIMIT", (2**63 - 1) // 10)
    backend = add_study(storage, "s1", family_stream("a", "b"))
    allow_remaining_rows = Event()
    backend_finished = Event()

    def stream() -> Iterator[Any]:
        first, second = family_stream("a", "b")()
        yield first
        allow_remaining_rows.wait(timeout=5)
        yield second
        backend_finished.set()

    monkeypatch.setattr(
        backend, "build_family_variants_query_runner",
        lambda **_: ListQueryRunner(stream()),
    )

    with closing(iter(registry.query_variants(
        [("s1", {})], limit=large_download_limit,
    ))) as result:
        try:
            first = next(result)

            assert first.fvuid == "a"
            assert not backend_finished.is_set()
        finally:
            allow_remaining_rows.set()


def test_family_query_fills_limit_after_backend_filters_rows(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(storage, "MAX_FAMILY_QUERY_LIMIT", 100)
    make_items = family_stream("a", *([None] * 19), "b", "c")
    backend = add_study(storage, "s1", make_items)

    def build_capped_runner(*, limit: int | None, **_: Any) -> QueryRunner:
        runner = ListQueryRunner(make_items()[:20 if limit else None])
        runner.raw_row_limit = 20 if limit else None
        return runner

    monkeypatch.setattr(
        backend, "build_family_variants_query_runner", build_capped_runner)

    result = list(registry.query_variants([("s1", {"limit": 2})]))

    assert fvuids(result) == ["a", "b"]


@pytest.mark.parametrize(("fallback", "override"), [(2, {}), (1, {"limit": 2})])
def test_query_variants_resolves_output_limit_and_preserves_backend_filters(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
    fallback: int, override: dict[str, int],
) -> None:
    first = add_study(storage, "s1", family_stream("a", "a", None, "b"))
    second = add_study(storage, "s2", family_stream("c"), after=first)

    result = fvuids(registry.query_variants([
        ("s1", {"genes": ["gene1"]}),
        ("s2", {"genes": ["gene2"], **override}),
    ], limit=fallback))

    assert result == ["a", "a"]
    assert (first.options["limit"], first.options["genes"]) == (None, ["gene1"])
    assert (second.options["limit"], second.options["genes"]) == (
        None, ["gene2"])


@pytest.mark.parametrize(("option", "left", "right"), [
    ("limit", 1, 2),
    ("unique_family_variants", False, True),
])
@pytest.mark.parametrize("reverse", [False, True])
def test_query_variants_rejects_conflicting_options_before_building_runners(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    option: str, left: Any, right: Any, reverse: bool,
) -> None:
    def unexpected_runner() -> list[Any]:
        pytest.fail("Conflicting options reached the backend")

    add_study(storage, "s1", unexpected_runner)
    add_study(storage, "s2", unexpected_runner)
    studies = [("s1", {option: left}), ("s2", {option: right})]
    if reverse:
        studies.reverse()

    with pytest.raises(ValueError, match=option):
        list(registry.query_variants(studies))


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
    (2, ["a", "b"]),
    (3, ["a", "b", "c"]),
])
def test_query_variants_limit_counts_distinct_family_rows(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
    limit: int, expected: list[str],
) -> None:
    add_study(storage, "s1", family_stream("a", "a", None, "b", "c"))

    result = registry.query_variants(
        [("s1", {"limit": limit, "unique_family_variants": True})])

    assert fvuids(result) == expected


@pytest.mark.parametrize("limit", [None, 0, -1])
def test_query_variants_unlimited_values_agree(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage, s1: str, limit: int | None,
) -> None:
    add_study(storage, "s2", family_stream("d"))

    result = registry.query_variants([
        (s1, {"limit": limit}), ("s2", {"limit": None}),
    ], limit=1)

    assert sorted(fvuids(result)) == ["a", "a", "b", "c", "d"]


def test_query_variants_skips_none_items(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "sn", family_stream(None, "a", None, "b", "c"))

    result = registry.query_variants([("sn", {"limit": None})])

    assert fvuids(result) == ["a", "b", "c"]


def test_query_variants_none_items_do_not_count_toward_the_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "sn", family_stream(None, "a", None, "b", "c"))

    result = registry.query_variants([("sn", {"limit": 3})])

    assert fvuids(result) == ["a", "b", "c"]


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


def test_query_summary_variants_stored_count_none_propagates(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [
        sv("z", None, 1, denovo=False), sv("z#2", 5, 2, denovo=True),
    ])

    result = registry.query_summary_variants(["s1"], {"limit": None})

    assert summary_values(result) == [("z#2", None, 3, True)]


def test_query_summary_variants_new_count_none_propagates(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("z", 4), sv("z#2", None)])

    result = registry.query_summary_variants(["s1"], {"limit": None})

    assert summary_values(result) == [("z#2", None, 1, False)]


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


def test_single_summary_study_gets_supported_backend_limit(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(storage, "MAX_UNIQUE_SUMMARY_LIMIT", 100)
    backend = add_study(storage, "s1", lambda: [sv("a"), sv("b")])

    result = list(registry.query_summary_variants(["s1"], {"limit": 1}))

    assert backend.options["limit"] == 1
    assert [variant.svuid for variant in result] == ["a"]


@pytest.mark.parametrize(("fallback", "override"), [(1, {}), (2, {"limit": 1})])
def test_query_summary_variants_merges_contributions_after_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    fallback: int, override: dict[str, int],
) -> None:
    first = add_study(storage, "s1", lambda: [sv("q", 2), sv("w")])
    second = add_study(storage, "s2", lambda: [sv("q#b", 7)], after=first)

    result = summary_values(registry.query_summary_variants(
        ["s1", "s2"], {"genes": ["gene1"], **override}, limit=fallback))

    assert result == [("q#b", 9, 1, False)]
    assert first.options == second.options == {
        "limit": None, "genes": ["gene1"]}


def test_query_summary_variants_duplicates_do_not_count_toward_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("q#b"), sv("w")])

    result = registry.query_summary_variants(["s1"], {"limit": 2})

    assert summary_values(result) == [("q#b", 2, 1, False), ("w", 1, 1, False)]


@pytest.mark.parametrize("limit", [None, 0, -1])
def test_query_summary_variants_unlimited_option_overrides_argument(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    limit: int | None,
) -> None:
    add_study(storage, "s1", lambda: [sv("q"), sv("w"), sv("e")])

    result = registry.query_summary_variants(
        ["s1"], {"limit": limit}, limit=2)

    assert labels(result) == ["q", "w", "e"]


def test_query_summary_variants_skips_none_items(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [None, sv("x")])

    result = registry.query_summary_variants(["s1"], {"limit": None})

    assert labels(result) == ["x"]


def test_query_summary_variants_none_items_do_not_count_toward_the_limit(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
) -> None:
    add_study(storage, "s1", lambda: [None, sv("x")])

    result = registry.query_summary_variants(["s1"], {"limit": 1})

    assert labels(result) == ["x"]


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


def multi_allele_variant(
    counts: list[int | None], status: list[int], denovo: list[bool],
) -> SummaryVariant:
    alleles = [SummaryAllele("1", 10, "A", allele_index=0)]
    for index, (alt, count) in enumerate(zip("CG", counts, strict=True)):
        alleles.append(SummaryAllele(
            "1", 10, "A", alt, allele_index=index + 1,
            attributes={
                "family_variants_count": count,
                "seen_in_status": status[index],
                "seen_as_denovo": denovo[index],
            }))
    return SummaryVariant(alleles)


@pytest.fixture
def gpf_instance(
    tmp_path: pathlib.Path,
    storage: InmemoryGenotypeStorage,
) -> Iterator[GPFInstance]:
    instance = foobar_gpf(tmp_path, storage)
    try:
        yield instance
    finally:
        instance.shutdown()


def test_query_summary_variants_preserves_study_counts(
    tmp_path: pathlib.Path,
    gpf_instance: GPFInstance,
) -> None:
    pedigree = setup_pedigree(tmp_path / "input" / "trios.ped", """
        familyId personId dadId momId sex status role
        f1       m1       0     0     2   1      mom
        f1       d1       0     0     1   1      dad
        f1       p1       d1    m1    1   2      prb
        f2       m2       0     0     2   1      mom
        f2       d2       0     0     1   1      dad
        f2       p2       d2    m2    1   2      prb
    """)
    first_denovos = setup_denovo(tmp_path / "input" / "s1.tsv", """
        chrom pos ref alt person_id
        foo   3   A   C   p1
    """)
    second_denovos = setup_denovo(tmp_path / "input" / "s2.tsv", """
        chrom pos ref alt person_id
        foo   3   A   C   p1
        foo   3   A   C   p2
    """)
    denovo_study(
        tmp_path, "s1", pedigree, [first_denovos], gpf_instance=gpf_instance)
    denovo_study(
        tmp_path, "s2", pedigree, [second_denovos], gpf_instance=gpf_instance)
    first_study = gpf_instance.get_genotype_data("s1")
    second_study = gpf_instance.get_genotype_data("s2")
    first_variant, = first_study.query_variants(family_ids=["f1"])
    second_variant, = second_study.query_variants(family_ids=["f1"])
    first_allele, = first_variant.alt_alleles
    second_allele, = second_variant.alt_alleles
    registry = gpf_instance.genotype_storages
    study_ids = ["s1", "s2"]

    merged, = registry.query_summary_variants(study_ids, {})

    assert merged.get_attribute("family_variants_count") == [3]
    assert first_allele.get_attribute("family_variants_count") == 1
    assert second_allele.get_attribute("family_variants_count") == 2

    repeated, = registry.query_summary_variants(study_ids, {})

    assert repeated.get_attribute("family_variants_count") == [3]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(("second_count", "expected_counts"), [
    (None, [3, None]),
    (9, [3, 16]),
])
def test_query_summary_variants_merge_each_alt_allele(
    registry: GenotypeStorageRegistry,
    storage: InmemoryGenotypeStorage,
    reverse: bool,
    second_count: int | None, expected_counts: list[int | None],
) -> None:
    first = multi_allele_variant([1, 7], [1, 4], [False, True])
    second = multi_allele_variant([2, second_count], [2, 8], [False, False])
    assert first.svuid == second.svuid
    earlier, later = (second, first) if reverse else (first, second)
    backend = add_study(storage, "s1", lambda: [earlier])
    add_study(storage, "s2", lambda: [later], after=backend)

    result = list(registry.query_summary_variants(["s1", "s2"], {}))

    assert len(result) == 1
    assert result[0].get_attribute("family_variants_count") == expected_counts
    assert result[0].get_attribute("seen_in_status") == [3, 12]
    assert result[0].get_attribute("seen_as_denovo") == [False, True]


def test_query_summary_variants_merges_duplicate_reference_only_summaries(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
) -> None:
    def reference_only() -> list[SummaryVariant]:
        return [SummaryVariant([SummaryAllele("1", 10, "A", allele_index=0)])]

    first = add_study(storage, "s1", reference_only)
    second = add_study(storage, "s2", reference_only)

    result = list(registry.query_summary_variants(
        ["s1", "s2"], {"return_reference": True}))

    assert [variant.svuid for variant in result] == [reference_only()[0].svuid]
    assert result[0].alt_alleles == []
    assert first.options.get("return_reference") is True
    assert second.options.get("return_reference") is True


@pytest.mark.parametrize("reverse", [False, True])
def test_query_summary_variants_merges_missing_status(
    registry: GenotypeStorageRegistry, storage: InmemoryGenotypeStorage,
    reverse: bool,
) -> None:
    reference = SummaryAllele("1", 10, "A", allele_index=0)
    unknown = SummaryVariant([
        reference, SummaryAllele("1", 10, "A", "C", allele_index=1),
    ])
    known = SummaryVariant([
        reference, SummaryAllele(
            "1", 10, "A", "C", allele_index=1,
            attributes={"family_variants_count": 2, "seen_in_status": 1}),
    ])
    earlier, later = (known, unknown) if reverse else (unknown, known)
    backend = add_study(storage, "s1", lambda: [earlier])
    add_study(storage, "s2", lambda: [later], after=backend)

    merged, = registry.query_summary_variants(["s1", "s2"], {})

    assert merged.get_attribute("family_variants_count") == [None]
    assert merged.get_attribute("seen_in_status") == [1]
