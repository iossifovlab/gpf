# pylint: disable=W0621,C0114,C0115,C0116,W0212,W0613
from __future__ import annotations

import pathlib

import pyarrow.parquet as pq
import pytest
import pytest_mock
from gain.annotation.annotation_pipeline import AnnotationPipeline
from gain.genomic_resources.repository import GenomicResourceRepo

from gpf.parquet.partition_descriptor import (
    PartitionDescriptor,
)
from gpf.parquet.schema2.parquet_io import VariantsParquetWriterDeprecated
from gpf.parquet.schema2.processing_pipeline import (
    VariantsLoaderBatchSource,
    VariantsLoaderSource,
)
from gpf.parquet.schema2.serializers import JsonVariantsDataSerializer
from gpf.parquet.schema2.variants_parquet_writer import (
    Schema2VariantBatchConsumer,
    Schema2VariantConsumer,
    VariantsParquetWriter,
)
from gpf.variants.variant import SummaryVariant, SummaryVariantFactory
from gpf.variants_loaders.raw.loader import (
    VariantsGenotypesLoader,
)


class PrefixSummarySerializer(JsonVariantsDataSerializer):
    """Wrap the JSON summary blob and skip the base initializer."""

    def __init__(self) -> None:  # pylint: disable=super-init-not-called
        self.prefix = b" "

    def serialize_summary(
        self, variant: SummaryVariant, *, include_reference: bool = False,
    ) -> bytes:
        return self.prefix + super().serialize_summary(
            variant, include_reference=include_reference)


@pytest.fixture(params=["current", "deprecated"])
def writer_backend(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture(params=[False, True], ids=["alternate-only", "reference"])
def include_reference(request: pytest.FixtureRequest) -> bool:
    return bool(request.param)


@pytest.fixture
def serializer_type() -> type[JsonVariantsDataSerializer]:
    return PrefixSummarySerializer


@pytest.fixture
def blob_serializer(
    serializer_type: type[JsonVariantsDataSerializer],
) -> JsonVariantsDataSerializer:
    return serializer_type()


@pytest.fixture
def writer_with_explicit_serializer(
    writer_backend: str,
    include_reference: bool,
    blob_serializer: JsonVariantsDataSerializer,
    tmp_path: pathlib.Path,
    t4c8_grr: GenomicResourceRepo,
) -> VariantsParquetWriter | VariantsParquetWriterDeprecated:
    partition_descriptor = PartitionDescriptor()
    if writer_backend == "deprecated":
        return VariantsParquetWriterDeprecated(
            str(tmp_path),
            AnnotationPipeline(t4c8_grr),
            partition_descriptor,
            blob_serializer=blob_serializer,
            include_reference=include_reference,
        )
    return VariantsParquetWriter(
        tmp_path,
        annotation_schema=[],
        partition_descriptor=partition_descriptor,
        blob_serializer=blob_serializer,
        include_reference=include_reference,
    )


def _saved_summary_blobs(tmp_path: pathlib.Path) -> dict[int, bytes]:
    saved = pq.read_table(
        tmp_path / "summary", columns=["allele_index", "summary_variant_data"])
    return dict(zip(
        saved["allele_index"].to_pylist(),
        saved["summary_variant_data"].to_pylist(),
        strict=True))


def test_writer_passes_include_reference_to_a_custom_serializer(
    writer_with_explicit_serializer: (
        VariantsParquetWriter | VariantsParquetWriterDeprecated
    ),
    sv: SummaryVariant,
    tmp_path: pathlib.Path,
    include_reference: bool,
) -> None:
    writer_with_explicit_serializer.write_summary_variant(sv)
    writer_with_explicit_serializer.close()

    blobs = _saved_summary_blobs(tmp_path)
    expected_indexes = [0, 1] if include_reference else [1]
    assert sorted(blobs) == expected_indexes
    for blob in blobs.values():
        assert blob.startswith(b" ")
        records = JsonVariantsDataSerializer().deserialize_summary_record(
            blob[1:])
        assert [r["allele_index"] for r in records] == expected_indexes


@pytest.mark.parametrize("include_reference", [True])
@pytest.mark.parametrize("serializer_type", [JsonVariantsDataSerializer])
def test_writer_stores_reference_record_through_a_spied_serializer(
    writer_with_explicit_serializer: (
        VariantsParquetWriter | VariantsParquetWriterDeprecated
    ),
    blob_serializer: JsonVariantsDataSerializer,
    sv: SummaryVariant,
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    spy = mocker.spy(blob_serializer, "serialize_summary")

    writer_with_explicit_serializer.write_summary_variant(sv)
    writer_with_explicit_serializer.close()

    spy.assert_called_once_with(sv, include_reference=True)
    for blob in _saved_summary_blobs(tmp_path).values():
        records = JsonVariantsDataSerializer().deserialize_summary_record(
            blob)
        assert [r["allele_index"] for r in records] == [0, 1]


@pytest.mark.parametrize("include_reference", [True])
@pytest.mark.parametrize("serializer_type", [JsonVariantsDataSerializer])
def test_reference_writer_uses_supplied_family_serializer(
    writer_with_explicit_serializer: (
        VariantsParquetWriter | VariantsParquetWriterDeprecated
    ),
    blob_serializer: JsonVariantsDataSerializer,
    study_1_loader: VariantsGenotypesLoader,
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    serialize_family = blob_serializer.serialize_family
    marker = b" "
    mocker.patch.object(
        blob_serializer, "serialize_family",
        side_effect=lambda variant: marker + serialize_family(variant),
    )
    variant = next(iter(VariantsLoaderSource(study_1_loader).fetch()))

    if isinstance(writer_with_explicit_serializer, VariantsParquetWriter):
        writer_with_explicit_serializer.write(variant)
        writer_with_explicit_serializer.close()
    else:
        writer_with_explicit_serializer.write_dataset([
            (variant.summary_variant, variant.family_variants),
        ])

    saved = pq.read_table(
        tmp_path / "family", columns=["family_variant_data"])
    blobs = saved["family_variant_data"].to_pylist()
    assert blobs
    assert all(blob.startswith(marker) for blob in blobs)


@pytest.mark.parametrize("include_reference", [True])
@pytest.mark.parametrize("serializer_type", [JsonVariantsDataSerializer])
def test_explicit_json_serializer_preserves_reference_attributes(
    writer_with_explicit_serializer: (
        VariantsParquetWriter | VariantsParquetWriterDeprecated
    ),
    sv: SummaryVariant,
    tmp_path: pathlib.Path,
) -> None:
    sv.ref_allele.update_attributes({
        "af_allele_freq": 75.0,
        "score": 0.25,
    })

    writer_with_explicit_serializer.write_summary_variant(sv)
    writer_with_explicit_serializer.close()
    saved = pq.read_table(
        tmp_path / "summary",
        columns=["summary_variant_data"],
        filters=[("allele_index", "=", 0)],
    )
    (blob,) = saved["summary_variant_data"].to_pylist()
    records = JsonVariantsDataSerializer().deserialize_summary_record(blob)
    decoded = SummaryVariantFactory.summary_variant_from_records(records)

    assert decoded.ref_allele.frequency == 75.0
    assert decoded.ref_allele.get_attribute("score") == 0.25


def test_variants_parquet_writer_simple(
    study_1_loader: VariantsGenotypesLoader,
    tmp_path: pathlib.Path,
) -> None:
    """Test the variants parquet writer."""
    variants_source = VariantsLoaderSource(study_1_loader)
    partition_descriptor = PartitionDescriptor()
    output_path = tmp_path / "output"
    variants_writer = VariantsParquetWriter(
        output_path,
        annotation_schema=[],
        partition_descriptor=partition_descriptor,
    )
    for variant in variants_source.fetch():
        variants_writer.write(variant)
    variants_writer.close()

    assert variants_writer.summary_index == 6
    assert variants_writer.family_index == 12

    assert output_path.exists()
    assert output_path.is_dir()
    assert (output_path / "family").exists()
    assert (output_path / "summary").exists()


@pytest.mark.parametrize(
    "row_group_size, expected_row_groups",
    [
        (1, 11),
        (2, 6),
        (3, 4),
        (4, 3),
        (5, 3),
        (6, 2),
        (7, 2),
        (500, 1),
    ],
)
def test_variants_parquet_writer_row_group_size(
    study_1_loader: VariantsGenotypesLoader,
    tmp_path: pathlib.Path,
    row_group_size: int,
    expected_row_groups: int,
) -> None:
    """Test the variants parquet writer."""

    variants_source = VariantsLoaderSource(study_1_loader)
    partition_descriptor = PartitionDescriptor()
    output_path = tmp_path / "output"
    variants_writer = VariantsParquetWriter(
        output_path,
        annotation_schema=[],
        partition_descriptor=partition_descriptor,
        row_group_size=row_group_size,
    )
    for variant in variants_source.fetch():
        variants_writer.write(variant)
    variants_writer.close()

    assert variants_writer.summary_index == 6
    assert variants_writer.family_index == 12

    assert output_path.exists()
    assert output_path.is_dir()
    assert (output_path / "summary").exists()
    summary_path = output_path / "summary"
    assert summary_path.exists()
    assert summary_path.is_dir()
    parquet_path = summary_path / "summary_bucket_index_000001.parquet"
    assert parquet_path.exists()
    assert parquet_path.is_file()

    pq_metadata = pq.read_metadata(parquet_path)
    assert pq_metadata.num_rows == 11
    assert pq_metadata.num_row_groups == expected_row_groups


def test_variants_parquet_writer_no_blob(
    study_1_loader: VariantsGenotypesLoader,
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    """Test the variants parquet writer."""

    mocker.patch(
        "gpf.parquet.schema2.serializers."
        "FamilyAlleleParquetSerializer.blob_column",
        return_value=None,
    )
    mocker.patch(
        "gpf.parquet.schema2.serializers."
        "SummaryAlleleParquetSerializer.blob_column",
        return_value=None,
    )
    variants_source = VariantsLoaderSource(study_1_loader)
    partition_descriptor = PartitionDescriptor()
    output_path = tmp_path / "output"

    with VariantsParquetWriter(
        output_path,
        annotation_schema=[],
        partition_descriptor=partition_descriptor,
    ) as variants_writer:
        for variant in variants_source.fetch():
            variants_writer.write(variant)

    assert variants_writer.summary_index == 6
    assert variants_writer.family_index == 12

    summary_path = output_path / "summary"
    parquet_path = summary_path / "summary_bucket_index_000001.parquet"

    pq_metadata = pq.read_metadata(parquet_path)
    assert pq_metadata.num_rows == 11
    assert pq_metadata.num_columns == 21
    assert pq_metadata.num_row_groups == 1
    blob_column = pq_metadata.row_group(0).column(20)
    assert blob_column.compression == "SNAPPY"


def test_variants_parquet_writer_default_blob(
    study_1_loader: VariantsGenotypesLoader,
    tmp_path: pathlib.Path,
) -> None:

    variants_source = VariantsLoaderSource(study_1_loader)
    partition_descriptor = PartitionDescriptor()
    output_path = tmp_path / "output"

    with VariantsParquetWriter(
        output_path,
        annotation_schema=[],
        partition_descriptor=partition_descriptor,
    ) as variants_writer:
        for variant in variants_source.fetch():
            variants_writer.write(variant)

    assert variants_writer.summary_index == 6
    assert variants_writer.family_index == 12

    summary_path = output_path / "summary"
    parquet_path = summary_path / "summary_bucket_index_000001.parquet"

    pq_metadata = pq.read_metadata(parquet_path)
    assert pq_metadata.num_rows == 11
    assert pq_metadata.num_columns == 21
    assert pq_metadata.num_row_groups == 1
    blob_column = pq_metadata.row_group(0).column(20)
    assert blob_column.compression == "ZSTD"


def test_schema2_summary_consumer(
    study_1_loader: VariantsGenotypesLoader,
    tmp_path: pathlib.Path,
) -> None:
    """Test the variants parquet writer."""
    variants_source = VariantsLoaderSource(study_1_loader)
    partition_descriptor = PartitionDescriptor()
    output_path = tmp_path / "output"
    consumer = Schema2VariantConsumer(
        VariantsParquetWriter(
            output_path,
            annotation_schema=[],
            partition_descriptor=partition_descriptor,
        ),
    )
    with consumer:
        for variant in variants_source.fetch():
            consumer.filter(variant)

    assert consumer.writer.summary_index == 6
    assert consumer.writer.family_index == 12

    assert output_path.exists()
    assert output_path.is_dir()
    assert (output_path / "family").exists()
    assert (output_path / "summary").exists()


@pytest.mark.parametrize(
    "batch_size",
    [
        1,
        2,
        3,
        4,
        5,
        6,
        7,
        500,
    ],
)
def test_schema2_summary_batch_consumer(
    study_1_loader: VariantsGenotypesLoader,
    tmp_path: pathlib.Path,
    batch_size: int,
) -> None:
    """Test the variants parquet writer."""
    variants_source = VariantsLoaderBatchSource(
        study_1_loader, batch_size=batch_size)
    partition_descriptor = PartitionDescriptor()
    output_path = tmp_path / "output"
    consumer = Schema2VariantBatchConsumer(
        VariantsParquetWriter(
            output_path,
            annotation_schema=[],
            partition_descriptor=partition_descriptor,
        ),
    )
    with consumer:
        for batch in variants_source.fetch():
            consumer.filter(batch)

    assert consumer.writer.summary_index == 6
    assert consumer.writer.family_index == 12

    assert output_path.exists()
    assert output_path.is_dir()
    assert (output_path / "family").exists()
    assert (output_path / "summary").exists()
