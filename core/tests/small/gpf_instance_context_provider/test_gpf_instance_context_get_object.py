# pylint: disable=W0621,C0114,C0116,W0212,W0613,protected-access
import logging
import pathlib
from collections.abc import Callable, Generator

import pytest
from gain.annotation.annotation_pipeline import AnnotationPipeline
from gain.genomic_resources.gene_models.gene_models import GeneModels
from gain.genomic_resources.genomic_context_base import (
    GC_ANNOTATION_PIPELINE_KEY,
    GC_GENE_MODELS_KEY,
    GC_GRR_KEY,
    GC_REFERENCE_GENOME_KEY,
    GenomicContext,
    PriorityGenomicContext,
)
from gain.genomic_resources.reference_genome import ReferenceGenome

from gpf.genotype_storage import genotype_storage_genomic_context_cli
from gpf.genotype_storage.genotype_storage_genomic_context_cli import (
    get_context_genotype_storages,
)
from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
)
from gpf.gpf_instance import GPFInstance
from gpf.gpf_instance_plugin.gpf_instance_context_plugin import (
    GC_GENOTYPE_STORAGES_KEY,
    GC_GPF_INSTANCE_KEY,
    GPFInstanceGenomicContext,
)
from gpf.testing.t4c8_import import t4c8_gpf

_LOGGER_NAME = "gpf.gpf_instance_plugin.gpf_instance_context_plugin"


@pytest.fixture
def context(
    t4c8_instance: GPFInstance,
    gpf_instance_genomic_context_fixture: Callable[[GPFInstance], GenomicContext],  # ruff: ignore[line-too-long]
) -> GenomicContext:
    return gpf_instance_genomic_context_fixture(t4c8_instance)


@pytest.fixture
def fresh_instance(
    tmp_path: pathlib.Path,
) -> Generator[GPFInstance, None, None]:
    instance = t4c8_gpf(tmp_path)
    yield instance
    instance.shutdown()


def test_gene_models_key_returns_instance_gene_models(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    result = context.get_context_object(GC_GENE_MODELS_KEY)

    assert isinstance(result, GeneModels)
    assert result is t4c8_instance.gene_models
    assert result.resource.resource_id == "t4c8_genes"


def test_reference_genome_key_returns_instance_reference_genome(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    result = context.get_context_object(GC_REFERENCE_GENOME_KEY)

    assert isinstance(result, ReferenceGenome)
    assert result is t4c8_instance.reference_genome
    assert result.resource.resource_id == "t4c8_genome"


def test_grr_key_returns_instance_grr(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    result = context.get_context_object(GC_GRR_KEY)

    assert result is not None
    assert result is t4c8_instance.grr


def test_annotation_pipeline_key_returns_instance_pipeline(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    result = context.get_context_object(GC_ANNOTATION_PIPELINE_KEY)

    assert isinstance(result, AnnotationPipeline)
    assert result is t4c8_instance.get_annotation_pipeline()
    assert [a.get_info().type for a in result.annotators] == [
        "effect_annotator",
    ]


def test_genotype_storages_key_returns_instance_registry(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    result = context.get_context_object(GC_GENOTYPE_STORAGES_KEY)

    assert isinstance(result, GenotypeStorageRegistry)
    assert result is t4c8_instance.genotype_storages


def test_gpf_instance_key_returns_the_instance_itself(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    result = context.get_context_object(GC_GPF_INSTANCE_KEY)

    assert result is t4c8_instance


@pytest.mark.parametrize("key", [
    GC_GENE_MODELS_KEY,
    GC_REFERENCE_GENOME_KEY,
    GC_GRR_KEY,
    GC_ANNOTATION_PIPELINE_KEY,
    GC_GENOTYPE_STORAGES_KEY,
    GC_GPF_INSTANCE_KEY,
])
def test_two_requests_for_a_key_return_the_same_object(
    context: GenomicContext,
    key: str,
) -> None:
    first = context.get_context_object(key)

    second = context.get_context_object(key)

    assert first is not None
    assert second is first


@pytest.mark.parametrize("key", [
    "unknown",
    "",
    "GENE_MODELS",
    "gene_models ",
    None,
    "genomic_scores",
    "gpf",
])
def test_unknown_key_returns_none_and_logs_info(
    context: GenomicContext,
    caplog: pytest.LogCaptureFixture,
    key: str | None,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
        result = context.get_context_object(key)  # type: ignore[arg-type]

    assert result is None
    records = [r for r in caplog.records if r.name == _LOGGER_NAME]
    assert [(r.levelno, r.getMessage()) for r in records] == [
        (logging.INFO, f"can't find {key} in GPF instance genomic context"),
    ]


def test_unknown_key_touches_no_lazy_attribute(
    fresh_instance: GPFInstance,
) -> None:
    context = GPFInstanceGenomicContext(fresh_instance)
    assert fresh_instance._annotation_pipeline is None
    assert "genotype_storages" not in fresh_instance.__dict__

    result = context.get_context_object("unknown")

    assert result is None
    assert fresh_instance._annotation_pipeline is None
    assert "genotype_storages" not in fresh_instance.__dict__


def test_annotation_pipeline_key_builds_pipeline_on_first_request(
    fresh_instance: GPFInstance,
) -> None:
    context = GPFInstanceGenomicContext(fresh_instance)
    assert fresh_instance._annotation_pipeline is None

    result = context.get_context_object(GC_ANNOTATION_PIPELINE_KEY)

    assert result is not None
    assert fresh_instance._annotation_pipeline is result


def test_genotype_storages_key_builds_registry_on_first_request(
    fresh_instance: GPFInstance,
) -> None:
    context = GPFInstanceGenomicContext(fresh_instance)
    assert "genotype_storages" not in fresh_instance.__dict__

    result = context.get_context_object(GC_GENOTYPE_STORAGES_KEY)

    assert isinstance(result, GenotypeStorageRegistry)
    assert fresh_instance.__dict__["genotype_storages"] is result
    assert result.get_default_genotype_storage().storage_id == "internal"


def test_typed_accessors_return_instance_attributes(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    assert context.get_genomic_resources_repository() is t4c8_instance.grr
    assert context.get_reference_genome() is t4c8_instance.reference_genome
    assert context.get_gene_models() is t4c8_instance.gene_models


def test_get_context_genotype_storages_reads_the_context(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    result = get_context_genotype_storages(context)

    assert result is t4c8_instance.genotype_storages


def test_priority_context_returns_the_instance(
    t4c8_instance: GPFInstance,
    context: GenomicContext,
) -> None:
    priority = PriorityGenomicContext([context])

    result = priority.get_context_object(GC_GPF_INSTANCE_KEY)

    assert result is t4c8_instance


def test_genotype_storages_key_matches_the_cli_module() -> None:
    assert GC_GENOTYPE_STORAGES_KEY == "genotype_storages"
    assert GC_GENOTYPE_STORAGES_KEY == \
        genotype_storage_genomic_context_cli.GC_GENOTYPE_STORAGES_KEY
