# pylint: disable=C0114,C0116
import logging
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_mock
from gain.utils.regions import Region

from gpf.gene_profile.generate_gene_profile import build_partitions


def _gene_models(
    mocker: pytest_mock.MockFixture,
    genes: dict[str, list[str]],
    gm_chromosomes: set[str],
) -> Any:
    gene_models = mocker.Mock()
    gene_models.gene_models = {
        gene: [SimpleNamespace(chrom=chrom) for chrom in chroms]
        for gene, chroms in genes.items()
    }
    gene_models.has_chromosome = lambda chrom: chrom in gm_chromosomes
    return gene_models


def _reference_genome(
    mocker: pytest_mock.MockFixture,
    chromosomes: list[str],
) -> Any:
    reference_genome = mocker.Mock()
    reference_genome.chromosomes = chromosomes
    return reference_genome


def test_no_split_returns_single_none_partition(
    mocker: pytest_mock.MockFixture,
) -> None:
    reference_genome = _reference_genome(mocker, ["chr1", "chr2"])
    gene_models = _gene_models(mocker, {"g1": ["chr1"]}, {"chr1"})

    partitions = build_partitions(
        reference_genome, gene_models,
        gene_symbols={"g1"}, split_by_chromosome=False,
    )

    assert partitions == [None]


def test_missing_split_key_means_split(
    mocker: pytest_mock.MockFixture,
) -> None:
    reference_genome = _reference_genome(mocker, ["chr2", "chr1"])
    gene_models = _gene_models(mocker, {}, set())

    partitions = build_partitions(reference_genome, gene_models)

    assert partitions == [[Region("chr1")], [Region("chr2")]]


def test_main_chromosomes_get_own_partitions_in_fixed_order(
    mocker: pytest_mock.MockFixture,
) -> None:
    chromosomes = ["X", "chrX", "chr22", "chr10", "chr2", "chr1"]
    reference_genome = _reference_genome(mocker, chromosomes)
    gene_models = _gene_models(mocker, {}, set())

    partitions = build_partitions(
        reference_genome, gene_models, split_by_chromosome=True)

    assert partitions == [
        [Region("chr1")], [Region("chr2")], [Region("chr10")],
        [Region("chr22")], [Region("chrX")], [Region("X")],
    ]


def test_other_chromosomes_go_into_one_last_partition(
    mocker: pytest_mock.MockFixture,
) -> None:
    reference_genome = _reference_genome(
        mocker, ["chr1", "1", "chrY", "GL1"])
    gene_models = _gene_models(mocker, {}, {"chr1", "1", "chrY", "GL1"})

    partitions = build_partitions(
        reference_genome, gene_models, split_by_chromosome=True)

    assert len(partitions) == 2
    assert partitions[0] == [Region("chr1")]
    last = partitions[1]
    assert last is not None
    assert {r.chrom for r in last} == {"1", "chrY", "GL1"}


def test_other_chromosome_missing_from_gene_models_is_dropped(
    mocker: pytest_mock.MockFixture,
) -> None:
    reference_genome = _reference_genome(mocker, ["chr1", "chrY", "GL1"])
    gene_models = _gene_models(mocker, {}, {"chr1", "chrY"})

    partitions = build_partitions(
        reference_genome, gene_models, split_by_chromosome=True)

    assert partitions == [[Region("chr1")], [Region("chrY")]]


def test_empty_last_partition_is_left_out(
    mocker: pytest_mock.MockFixture,
) -> None:
    reference_genome = _reference_genome(mocker, ["chr1", "GL1", "GL2"])
    gene_models = _gene_models(mocker, {}, {"chr1"})

    partitions = build_partitions(
        reference_genome, gene_models, split_by_chromosome=True)

    assert partitions == [[Region("chr1")]]


def test_gene_symbols_take_chromosomes_from_transcripts(
    mocker: pytest_mock.MockFixture,
) -> None:
    reference_genome = mocker.Mock(spec=[])
    gene_models = _gene_models(
        mocker,
        {"g1": ["chr2", "chr1"], "g2": ["chrX"], "g3": ["chr5"]},
        {"chr1", "chr2", "chrX", "chr5"},
    )

    partitions = build_partitions(
        reference_genome, gene_models,
        gene_symbols={"g1", "g2"}, split_by_chromosome=True,
    )

    assert partitions == [
        [Region("chr1")], [Region("chr2")], [Region("chrX")],
    ]


def test_unknown_gene_symbol_is_skipped_with_a_warning(
    mocker: pytest_mock.MockFixture,
    caplog: pytest.LogCaptureFixture,
) -> None:
    reference_genome = mocker.Mock(spec=[])
    gene_models = _gene_models(mocker, {"g1": ["chr3"]}, {"chr3"})

    with caplog.at_level(logging.WARNING, logger="generate_gene_profile"):
        partitions = build_partitions(
            reference_genome, gene_models,
            gene_symbols={"g1", "missing"}, split_by_chromosome=True,
        )

    assert partitions == [[Region("chr3")]]
    assert "Gene symbol missing not found in gene models" in caplog.text


def test_empty_gene_symbols_returns_no_partitions(
    mocker: pytest_mock.MockFixture,
) -> None:
    reference_genome = _reference_genome(mocker, ["chr1"])
    gene_models = _gene_models(mocker, {"g1": ["chr1"]}, {"chr1"})

    partitions = build_partitions(
        reference_genome, gene_models,
        gene_symbols=set(), split_by_chromosome=True,
    )

    assert partitions == []
