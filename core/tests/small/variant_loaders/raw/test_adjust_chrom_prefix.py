# pylint: disable=C0114,C0116
import io

import pytest

from gpf.variants_loaders.raw.flexible_variant_loader import (
    adjust_chrom_prefix,
    flexible_variant_loader,
)


@pytest.mark.parametrize("chrom, expected", [
    ("1", "chr1"),
    ("X", "chrX"),
    ("chr1", "chr1"),
    # `in`, not `startswith`: a prefix anywhere in the name blocks the add.
    ("1_chrUn", "1_chrUn"),
])
def test_add_chrom_prefix(chrom: str, expected: str) -> None:
    transformer = adjust_chrom_prefix(add_chrom_prefix="chr")

    result = transformer({"chrom": chrom})

    assert result["chrom"] == expected


@pytest.mark.parametrize("chrom, expected", [
    ("chr1", "1"),
    ("chrX", "X"),
    ("1", "1"),
    # The cut takes the first characters even when the prefix is not first.
    ("Un_chr1", "chr1"),
    ("1_chrUn", "hrUn"),
])
def test_del_chrom_prefix(chrom: str, expected: str) -> None:
    transformer = adjust_chrom_prefix(del_chrom_prefix="chr")

    result = transformer({"chrom": chrom})

    assert result["chrom"] == expected


@pytest.mark.parametrize("chrom", ["1", "chr1"])
def test_no_prefix_arguments_return_the_record_as_it_is(chrom: str) -> None:
    transformer = adjust_chrom_prefix()
    record = {"chrom": chrom, "pos": "10"}

    result = transformer(record)

    assert result is record
    assert result == {"chrom": chrom, "pos": "10"}


@pytest.mark.parametrize("chrom", ["1", "chr1"])
def test_add_wins_over_del_when_both_are_set(chrom: str) -> None:
    transformer = adjust_chrom_prefix(
        add_chrom_prefix="chr", del_chrom_prefix="chr")

    result = transformer({"chrom": chrom})

    assert result["chrom"] == "chr1"


@pytest.mark.parametrize("kwargs", [
    {"add_chrom_prefix": ""},
    {"del_chrom_prefix": ""},
])
@pytest.mark.parametrize("chrom", ["1", "chr1"])
def test_empty_prefix_leaves_the_name_as_it_is(
    kwargs: dict[str, str], chrom: str,
) -> None:
    transformer = adjust_chrom_prefix(**kwargs)

    result = transformer({"chrom": chrom})

    assert result["chrom"] == chrom


@pytest.mark.parametrize("kwargs, chrom, expected", [
    ({"add_chrom_prefix": "chr"}, "1", "chr1"),
    ({"del_chrom_prefix": "chr"}, "chr1", "1"),
])
def test_transformer_mutates_and_returns_the_same_record(
    kwargs: dict[str, str], chrom: str, expected: str,
) -> None:
    transformer = adjust_chrom_prefix(**kwargs)
    record = {"chrom": chrom}

    result = transformer(record)

    assert result is record
    assert record["chrom"] == expected


def test_flexible_variant_loader_applies_the_transformer() -> None:
    infile = io.StringIO("1\t10\nchr2\t20\n")

    records = list(flexible_variant_loader(
        infile,
        ["chrom", "pos"],
        lambda line: line.strip("\n").split("\t"),
        [adjust_chrom_prefix(add_chrom_prefix="chr")],
        [],
    ))

    assert records == [
        {"chrom": "chr1", "pos": "10"},
        {"chrom": "chr2", "pos": "20"},
    ]
