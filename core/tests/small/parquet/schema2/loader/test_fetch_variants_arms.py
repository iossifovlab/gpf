# pylint: disable=W0621,C0114,C0116,W0212,W0613
"""Pin the behavior of the two fetch generators of the schema2 loader."""
import gc
import pathlib
import shutil
from collections.abc import Generator, Iterable
from typing import Any, ClassVar

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
from gain.utils.regions import Region

import gpf.parquet.schema2.loader
from gpf.parquet.schema2.loader import MultiReader, ParquetLoader

SvKey = tuple[str, int]


def _copy_study(study_dir: str, tmp_path: pathlib.Path) -> pathlib.Path:
    """Copy a module-scoped fixture study, so that a test can change it."""
    copy = tmp_path / "study"
    shutil.copytree(study_dir, copy)
    return copy


def _summary_keys(
    loader: ParquetLoader, region: Region | None = None,
) -> list[SvKey]:
    return [
        (sv.chromosome, sv.position)
        for sv in loader.fetch_summary_variants(region)
    ]


def _variant_keys(
    loader: ParquetLoader, region: Region | None = None,
) -> list[tuple[SvKey, list[str]]]:
    return [
        ((sv.chromosome, sv.position), sorted(fv.family_id for fv in fvs))
        for sv, fvs in loader.fetch_variants(region)
    ]


class _SpyMultiReader(MultiReader):
    """Record each open and each close of a reader, in order."""

    events: ClassVar[list[tuple[str, int, str, int]]] = []
    instances: ClassVar[list["_SpyMultiReader"]] = []

    def __init__(
        self,
        dirs: Iterable[str],
        columns: Iterable[str],
        batch_size: int = 1000,
    ):
        dirs = list(dirs)
        columns = list(columns)
        self.kind = "family" if "family_id" in columns else "summary"
        # A serial number, not id(): CPython reuses the id of a freed reader.
        self.serial = sum(1 for e in self.events if e[0] == "open")
        super().__init__(dirs, columns, batch_size=batch_size)
        self.events.append(("open", self.serial, self.kind, len(dirs)))
        self.instances.append(self)

    def close(self) -> None:
        self.events.append(("close", self.serial, self.kind, 0))
        super().close()


@pytest.fixture
def spy_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[type[_SpyMultiReader], None, None]:
    _SpyMultiReader.events = []
    _SpyMultiReader.instances = []
    monkeypatch.setattr(
        gpf.parquet.schema2.loader, "MultiReader", _SpyMultiReader)
    yield _SpyMultiReader
    _SpyMultiReader.instances.clear()
    gc.collect()


def _first_events(events: list[tuple[str, int, str, int]]) -> list[Any]:
    """Keep each open and the first close for group-order assertions."""
    closed: set[int] = set()
    result: list[Any] = []
    for action, reader_id, kind, n_files in events:
        if action == "open":
            result.append(("open", kind, n_files))
        elif reader_id not in closed:
            closed.add(reader_id)
            result.append(("close", kind))
    return result


def test_fetch_variants_nonpartitioned(
    t4c8_study_nonpartitioned: str,
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_nonpartitioned)

    result = _variant_keys(loader)

    assert result == [
        (("chr1", 54), ["f1.1"]),
        (("chr1", 119), ["f1.1", "f1.3"]),
        (("chr1", 122), ["f1.1"]),
    ]


def test_fetch_variants_keeps_one_family_variant_per_family(
    t4c8_study_nonpartitioned: str,
) -> None:
    family_rows = pq.read_table(
        f"{t4c8_study_nonpartitioned}/family/merged.parquet",
        columns=["summary_index", "family_id"],
    ).to_pylist()
    assert family_rows.count(
        {"summary_index": 1, "family_id": "f1.3"}) == 2
    loader = ParquetLoader.load_from_dir(t4c8_study_nonpartitioned)

    result = [
        [fv.family_id for fv in fvs]
        for sv, fvs in loader.fetch_variants()
        if sv.position == 119
    ]

    assert len(result) == 1
    assert sorted(result[0]) == ["f1.1", "f1.3"]


def test_fetch_summary_variants_nonpartitioned(
    t4c8_study_nonpartitioned: str,
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_nonpartitioned)

    result = _summary_keys(loader)

    assert result == [("chr1", 54), ("chr1", 119), ("chr1", 122)]


def test_fetch_variants_partitioned(
    t4c8_study_partitioned: str,
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)

    result = _variant_keys(loader)

    assert result == [
        (("chr1", pos), ["f1.1", "f1.3"])
        for pos in [4, 54, 90, 100, 119, 122]
    ]


@pytest.mark.parametrize("region, positions", [
    (Region("chr1", 119, 119), [119]),
    (Region("chr1", 119, None), [119, 122]),
    (Region("chr1", None, 60), [4, 54]),
    (Region("chr1"), [4, 54, 90, 100, 119, 122]),
])
def test_both_fetches_agree_on_a_region(
    t4c8_study_partitioned: str,
    region: Region,
    positions: list[int],
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)

    variants = [key for key, _ in _variant_keys(loader, region)]
    summary_variants = _summary_keys(loader, region)

    expected = [("chr1", pos) for pos in positions]
    assert variants == expected
    assert summary_variants == expected


@pytest.mark.parametrize(
    "fetch", ["fetch_variants", "fetch_summary_variants"])
def test_unknown_chromosome_without_region_bins_gives_nothing(
    t4c8_study_nonpartitioned: str,
    fetch: str,
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_nonpartitioned)

    result = list(getattr(loader, fetch)(Region("chr2", 1, 200)))

    assert not result


@pytest.mark.parametrize(
    "fetch", ["fetch_variants", "fetch_summary_variants"])
def test_unknown_chromosome_with_region_bins_gives_nothing(
    t4c8_study_partitioned: str,
    fetch: str,
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)

    result = list(getattr(loader, fetch)(Region("chr2", 1, 200)))

    assert result == []


@pytest.mark.parametrize(
    "fetch", ["fetch_variants", "fetch_summary_variants"])
def test_fetch_opens_no_reader_at_the_call(
    t4c8_study_partitioned: str,
    spy_reader: type[_SpyMultiReader],
    fetch: str,
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)

    getattr(loader, fetch)()

    assert spy_reader.events == []


def test_fetch_variants_opens_summary_then_family_reader_at_first_next(
    t4c8_study_partitioned: str,
    spy_reader: type[_SpyMultiReader],
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)
    iterator = loader.fetch_variants()

    next(iterator)

    assert _first_events(spy_reader.events) == [
        ("open", "summary", 4),
        ("open", "family", 7),
    ]


def test_fetch_variants_closes_each_group_before_the_next(
    t4c8_study_partitioned: str,
    spy_reader: type[_SpyMultiReader],
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)

    list(loader.fetch_variants())

    assert _first_events(spy_reader.events) == [
        ("open", "summary", 4),
        ("open", "family", 7),
        ("close", "summary"),
        ("close", "family"),
        ("open", "summary", 2),
        ("open", "family", 3),
        ("close", "summary"),
        ("close", "family"),
    ]


def test_fetch_summary_variants_closes_each_group_before_the_next(
    t4c8_study_partitioned: str,
    spy_reader: type[_SpyMultiReader],
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)

    list(loader.fetch_summary_variants())

    assert _first_events(spy_reader.events) == [
        ("open", "summary", 4),
        ("close", "summary"),
        ("open", "summary", 2),
        ("close", "summary"),
    ]


def test_fetch_variants_full_run_closes_each_reader_once(
    t4c8_study_partitioned: str,
    spy_reader: type[_SpyMultiReader],
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)

    list(loader.fetch_variants())

    expected_events = [
        ("open", 0, "summary", 4),
        ("open", 1, "family", 7),
        ("close", 0, "summary", 0),
        ("close", 1, "family", 0),
        ("open", 2, "summary", 2),
        ("open", 3, "family", 3),
        ("close", 2, "summary", 0),
        ("close", 3, "family", 0),
    ]
    assert spy_reader.events == expected_events
    assert all(
        reader.pq_file.closed
        for multi_reader in spy_reader.instances
        for reader in multi_reader.readers
    )

    spy_reader.instances.clear()
    gc.collect()

    assert spy_reader.events == expected_events


def test_fetch_variants_closed_early_closes_files_immediately(
    t4c8_study_partitioned: str,
    spy_reader: type[_SpyMultiReader],
) -> None:
    loader = ParquetLoader.load_from_dir(t4c8_study_partitioned)
    iterator = loader.fetch_variants()
    next(iterator)
    summary_reader, family_reader = spy_reader.instances
    summary_files = [reader.pq_file for reader in summary_reader.readers]
    family_files = [reader.pq_file for reader in family_reader.readers]
    assert len(summary_files) == 4
    assert len(family_files) == 7
    files = summary_files + family_files
    assert all(not pq_file.closed for pq_file in files)

    iterator.close()

    assert sorted(
        (e[1], e[2]) for e in spy_reader.events if e[0] == "close"
    ) == [(0, "summary"), (1, "family")]
    assert all(pq_file.closed for pq_file in files)


def test_fetch_variants_without_family_directory(
    t4c8_study_nonpartitioned: str,
    tmp_path: pathlib.Path,
) -> None:
    study = _copy_study(t4c8_study_nonpartitioned, tmp_path)
    shutil.rmtree(study / "family")
    loader = ParquetLoader.load_from_dir(str(study))

    result = _variant_keys(loader)

    assert result == [
        (("chr1", 54), []),
        (("chr1", 119), []),
        (("chr1", 122), []),
    ]


@pytest.mark.parametrize(
    "fetch", ["fetch_variants", "fetch_summary_variants"])
def test_empty_summary_group_gives_nothing(
    t4c8_study_nonpartitioned: str,
    tmp_path: pathlib.Path,
    fetch: str,
) -> None:
    study = _copy_study(t4c8_study_nonpartitioned, tmp_path)
    (study / "summary" / "merged.parquet").unlink()
    loader = ParquetLoader.load_from_dir(str(study))
    assert list(loader.get_summary_pq_filepaths()) == [[]]

    result = list(getattr(loader, fetch)())

    assert not result


@pytest.fixture(params=[False, True], ids=[
    "single-bucket", "shared-index-across-buckets",
])
def study_with_repeated_summary_index(
    t4c8_study_nonpartitioned: str,
    tmp_path: pathlib.Path,
    request: pytest.FixtureRequest,
) -> str:
    """Repeat a key, optionally with another bucket reusing its index."""
    study = _copy_study(t4c8_study_nonpartitioned, tmp_path)
    if request.param:
        for kind in ("summary", "family"):
            path = study / kind / "merged.parquet"
            table = pq.read_table(path)
            last_variant = pc.equal(table["summary_index"], 2)
            table = table.set_column(
                table.schema.get_field_index("bucket_index"), "bucket_index",
                pc.if_else(last_variant,
                           pc.add(table["bucket_index"], 1),
                           table["bucket_index"]),
            )
            table = table.set_column(
                table.schema.get_field_index("summary_index"), "summary_index",
                pc.if_else(last_variant, 0, table["summary_index"]),
            )
            pq.write_table(table, path)
    path = study / "summary" / "merged.parquet"
    table = pq.read_table(path)
    pq.write_table(pa.concat_tables([table, table.slice(0, 1)]), path)
    return str(study)


def test_fetch_summary_variants_yields_a_repeated_index_once(
    study_with_repeated_summary_index: str,
) -> None:
    loader = ParquetLoader.load_from_dir(study_with_repeated_summary_index)

    result = _summary_keys(loader)

    assert result == [("chr1", 54), ("chr1", 119), ("chr1", 122)]


def test_fetch_variants_yields_a_repeated_index_once_with_families(
    study_with_repeated_summary_index: str,
) -> None:
    loader = ParquetLoader.load_from_dir(study_with_repeated_summary_index)

    result = _variant_keys(loader)
    summaries = _summary_keys(loader)

    assert summaries == [("chr1", 54), ("chr1", 119), ("chr1", 122)]
    assert result == [
        (("chr1", 54), ["f1.1"]),
        (("chr1", 119), ["f1.1", "f1.3"]),
        (("chr1", 122), ["f1.1"]),
    ]


@pytest.mark.parametrize("dropped_index, expected", [
    (0, [
        (54, {}),
        (119, {"f1.1": ["C"], "f1.3": ["G", "C"]}),
        (122, {"f1.1": ["C"]}),
    ]),
    (1, [
        (54, {"f1.1": ["C"]}),
        (119, {}),
        (122, {"f1.1": ["C"]}),
    ]),
    (2, [
        (54, {"f1.1": ["C"]}),
        (119, {"f1.1": ["C"], "f1.3": ["G", "C"]}),
        (122, {}),
    ]),
])
def test_fetch_variants_keeps_family_rows_at_their_summary_index(
    t4c8_study_nonpartitioned: str,
    tmp_path: pathlib.Path,
    dropped_index: int,
    expected: list[tuple[int, dict[str, list[str]]]],
) -> None:
    study = _copy_study(t4c8_study_nonpartitioned, tmp_path)
    path = study / "family" / "merged.parquet"
    table = pq.read_table(path)
    pq.write_table(
        table.filter(pc.field("summary_index") != dropped_index), path)
    loader = ParquetLoader.load_from_dir(str(study))

    variants = list(loader.fetch_variants())

    assert [
        (sv.position, {
            fv.family_id: [fa.alternative for fa in fv.family_alt_alleles]
            for fv in fvs
        })
        for sv, fvs in variants
    ] == expected
    assert all(
        fv.summary_variant is sv for sv, fvs in variants for fv in fvs)


def test_empty_family_partition_preserves_later_family_rows(
    t4c8_study_nonpartitioned: str,
    tmp_path: pathlib.Path,
) -> None:
    study = _copy_study(t4c8_study_nonpartitioned, tmp_path)
    path = study / "family" / "merged.parquet"
    table = pq.read_table(path)
    pq.write_table(table.filter(pc.field("summary_index") != 0), path)
    pq.write_table(table.slice(0, 0), study / "family" / "empty.parquet")
    loader = ParquetLoader.load_from_dir(str(study))

    variants = list(loader.fetch_variants())

    assert [
        (sv.position, {
            fv.family_id: [fa.alternative for fa in fv.family_alt_alleles]
            for fv in fvs
        })
        for sv, fvs in variants
    ] == [
        (54, {}),
        (119, {"f1.1": ["C"], "f1.3": ["G", "C"]}),
        (122, {"f1.1": ["C"]}),
    ]
