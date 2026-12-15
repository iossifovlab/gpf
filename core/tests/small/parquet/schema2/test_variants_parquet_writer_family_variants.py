# pylint: disable=W0621,C0114,C0116,W0212,W0613,R0917
import json
import pathlib
from itertools import starmap
from typing import Any

import pyarrow.parquet as pq
import pytest
import pytest_mock
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import setup_pedigree, setup_vcf

from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.parquet.schema2.serializers import JsonVariantsDataSerializer
from gpf.parquet.schema2.variants_parquet_writer import (
    ContinuousParquetFileWriter,
    VariantsParquetWriter,
)
from gpf.pedigrees.loader import FamiliesLoader
from gpf.query_variants.base_query_variants import QueryVariantsBase
from gpf.query_variants.query_runners import QueryRunner
from gpf.variants.family_variant import FamilyAllele, FamilyVariant
from gpf.variants.variant import SummaryVariant
from gpf.variants_loaders.raw.loader import FullVariant
from gpf.variants_loaders.vcf.loader import VcfLoader

# Positions of the VCF below, one summary variant each:
# 1: f1 all reference, f2 an inherited alternative
# 2: f1 and f2 all reference
# 3: f1 child unknown (./.), f2 a de novo alternative
# 4: f1 a de novo reference in the child, f2 a de novo alternative
# 5: f1 a de novo alternative, f2 an inherited alternative
ALL_REF_AND_INHERITED = 0
BOTH_ALL_REF = 1
UNKNOWN_CHILD = 2
DENOVO_REFERENCE = 3
DENOVO_FIRST_FAMILY = 4


@pytest.fixture(scope="module")
def full_variants_paths(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[pathlib.Path, pathlib.Path]:
    root_path = tmp_path_factory.mktemp("write_family_variants")
    ped_path = setup_pedigree(root_path / "in.ped", """
    familyId	personId	dadId	momId	sex	status	role
    f1		    mom1		0	    0	    2	1	    mom
    f1		    dad1		0	    0	    1	1	    dad
    f1		    ch1		    dad1	mom1	1	2	    prb
    f2		    mom2		0	    0	    2	1	    mom
    f2		    dad2		0	    0	    1	1	    dad
    f2		    ch2		    dad2	mom2	1	2	    prb
    """)
    vcf_path = setup_vcf(root_path / "in.vcf", """
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr1>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT mom1 dad1 ch1 mom2 dad2 ch2
    chr1   1   .  A   T   .    .      .    GT     0/0  0/0  0/0 0/1  0/0  0/1
    chr1   2   .  C   T   .    .      .    GT     0/0  0/0  0/0 0/0  0/0  0/0
    chr1   3   .  G   T   .    .      .    GT     0/1  0/0  ./. 0/0  0/0  0/1
    chr1   4   .  T   A   .    .      .    GT     1/1  1/1  1/0 0/0  0/0  0/1
    chr1   5   .  A   C   .    .      .    GT     0/0  0/0  0/1 0/1  0/0  0/1
    """)
    return ped_path, vcf_path


@pytest.fixture
def full_variants(
    full_variants_paths: tuple[pathlib.Path, pathlib.Path],
    acgt_genome_38: ReferenceGenome,
) -> list[FullVariant]:
    ped_path, vcf_path = full_variants_paths
    families = FamiliesLoader.load_pedigree_file(str(ped_path))
    loader = VcfLoader(
        families,
        [str(vcf_path)],
        acgt_genome_38,
        params={
            "vcf_include_reference_genotypes": True,
            "vcf_include_unknown_family_genotypes": True,
            "vcf_include_unknown_person_genotypes": True,
            "vcf_denovo_mode": "denovo",
        },
    )
    result = list(starmap(FullVariant, loader.full_variants_iterator()))
    assert len(result) == 5
    return result


def _writer(
    tmp_path: pathlib.Path, *,
    include_reference: bool = False,
) -> VariantsParquetWriter:
    return VariantsParquetWriter(
        tmp_path / "out",
        annotation_schema=[],
        partition_descriptor=PartitionDescriptor(rare_boundary=5.0),
        include_reference=include_reference,
    )


def _spy_bin_writer_calls(
    mocker: pytest_mock.MockerFixture,
    writer: VariantsParquetWriter,
) -> list[tuple[str, int, bool]]:
    calls: list[tuple[str, int, bool]] = []
    original = writer._get_bin_writer_family

    def spy(
        allele: FamilyAllele, *, seen_as_denovo: bool,
    ) -> ContinuousParquetFileWriter:
        calls.append(
            (allele.family_id, allele.allele_index, seen_as_denovo))
        return original(allele, seen_as_denovo=seen_as_denovo)

    mocker.patch.object(writer, "_get_bin_writer_family", side_effect=spy)
    return calls


def _write(
    writer: VariantsParquetWriter,
    variant: FullVariant,
    family_index: int,
) -> tuple[int, int]:
    return writer._write_family_variants(
        family_index, 7, 1000,
        variant.summary_variant, variant.family_variants,
    )


def _family_variant(variant: FullVariant, family_id: str) -> FamilyVariant:
    return next(
        fv for fv in variant.family_variants if fv.family_id == family_id)


def _summary_attributes(sv: SummaryVariant) -> dict[str, Any]:
    keys = [
        "seen_in_status", "seen_as_denovo", "family_variants_count",
        "family_alleles_count", "bucket_index",
    ]
    return {key: sv.get_attribute(key) for key in keys}


def test_skips_all_reference_family_variant(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path)
    calls = _spy_bin_writer_calls(mocker, writer)
    variant = full_variants[ALL_REF_AND_INHERITED]

    result = _write(writer, variant, 0)

    assert result == (2, 1)
    assert calls == [("f2", 1, False)]
    f1 = _family_variant(variant, "f1")
    assert f1.family_index is None
    assert all(not fa.family_attributes for fa in f1.family_alleles)
    f2 = _family_variant(variant, "f2")
    assert f2.family_index == 2
    assert f2.summary_index == 7


def test_skipped_family_variant_keeps_old_family_index(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
) -> None:
    writer = _writer(tmp_path)
    variant = full_variants[ALL_REF_AND_INHERITED]
    f1 = _family_variant(variant, "f1")
    f1.family_index = 42

    _write(writer, variant, 0)

    assert f1.family_index == 42


def test_all_family_variants_skipped(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path)
    calls = _spy_bin_writer_calls(mocker, writer)
    variant = full_variants[BOTH_ALL_REF]

    result = _write(writer, variant, 2)

    assert result == (4, 0)
    assert not calls
    assert _summary_attributes(variant.summary_variant) == {
        "seen_in_status": [None],
        "seen_as_denovo": [None],
        "family_variants_count": [None],
        "family_alleles_count": [None],
        "bucket_index": [None],
    }
    assert variant.summary_variant.ref_allele.get_attribute(
        "bucket_index") is None


def test_write_skips_summary_but_advances_summary_index(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path)
    summary_spy = mocker.spy(writer, "write_summary_variant")

    writer.write(full_variants[BOTH_ALL_REF])

    assert summary_spy.call_count == 0
    assert writer.summary_index == 1
    assert writer.family_index == 2


def test_unknown_genotype_writes_reference_counted_twice(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path)
    calls = _spy_bin_writer_calls(mocker, writer)
    variant = full_variants[UNKNOWN_CHILD]

    result = _write(writer, variant, 4)

    assert result == (6, 4)
    assert calls == [("f1", 0, False), ("f1", 1, False), ("f2", 1, True)]


def test_denovo_reference_writes_reference_as_denovo(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path)
    calls = _spy_bin_writer_calls(mocker, writer)
    variant = full_variants[DENOVO_REFERENCE]

    result = _write(writer, variant, 6)

    assert result == (8, 3)
    assert calls == [("f1", 0, True), ("f1", 1, False), ("f2", 1, True)]


def test_summary_attributes_collect_all_families(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
) -> None:
    writer = _writer(tmp_path)
    variant = full_variants[DENOVO_REFERENCE]
    sv = variant.summary_variant

    _write(writer, variant, 6)

    assert sv.summary_index == 7
    assert sv.ref_allele.get_attribute("bucket_index") == 1
    attributes = _summary_attributes(sv)
    assert attributes["seen_as_denovo"] == [True]
    assert attributes["family_variants_count"] == [2]
    assert attributes["family_alleles_count"] == [2]
    assert attributes["bucket_index"] == [1]
    # unaffected parents of f1 (1) OR the affected children (2)
    assert attributes["seen_in_status"] == [3]


def test_summary_seen_as_denovo_keeps_flag_of_earlier_family(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path)
    calls = _spy_bin_writer_calls(mocker, writer)
    variant = full_variants[DENOVO_FIRST_FAMILY]

    _write(writer, variant, 8)

    assert calls == [("f1", 1, True), ("f2", 1, False)]
    assert _summary_attributes(variant.summary_variant)[
        "seen_as_denovo"] == [True]


def test_include_reference_writes_all_reference(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path, include_reference=True)
    calls = _spy_bin_writer_calls(mocker, writer)
    variant = full_variants[BOTH_ALL_REF]

    result = _write(writer, variant, 2)

    assert result == (4, 4)
    assert calls == [("f1", 0, False), ("f2", 0, False)]
    assert _summary_attributes(variant.summary_variant) == {
        "seen_in_status": [0],
        "seen_as_denovo": [False],
        "family_variants_count": [0],
        "family_alleles_count": [0],
        "bucket_index": [1],
    }
    assert _family_variant(variant, "f1").family_index == 3
    assert _family_variant(variant, "f2").family_index == 4


def test_include_reference_writes_reference_of_alt_family(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path, include_reference=True)
    calls = _spy_bin_writer_calls(mocker, writer)
    variant = full_variants[ALL_REF_AND_INHERITED]

    result = _write(writer, variant, 0)

    assert result == (2, 4)
    assert calls == [("f1", 0, False), ("f2", 0, False), ("f2", 1, False)]


def test_sets_allele_attributes_before_blob(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
    mocker: pytest_mock.MockerFixture,
) -> None:
    writer = _writer(tmp_path)
    blobs: list[bytes] = []
    original = ContinuousParquetFileWriter.append_allele

    def append_spy(
        self: ContinuousParquetFileWriter,
        allele: FamilyAllele,
        variant_blob: bytes,
    ) -> None:
        blobs.append(variant_blob)
        original(self, allele, variant_blob)

    mocker.patch.object(
        ContinuousParquetFileWriter, "append_allele", append_spy)
    variant = full_variants[ALL_REF_AND_INHERITED]

    _write(writer, variant, 0)

    assert len(blobs) == 1
    record = json.loads(blobs[0])
    assert record["family_id"] == "f2"
    assert record["family_index"] == 2
    assert record["summary_index"] == 7
    assert record["family_variant_attributes"] == [{
        "bucket_index": 1,
        "family_index": 2,
        "sj_index": 1001,
    }]
    f2 = _family_variant(variant, "f2")
    assert f2.family_alleles[0].family_attributes == {
        "bucket_index": 1,
        "family_index": 2,
        "sj_index": 1000,
    }


def test_duplicate_allele_index_raises(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
) -> None:
    writer = _writer(tmp_path)
    variant = full_variants[ALL_REF_AND_INHERITED]
    f2 = _family_variant(variant, "f2")
    f2.alleles.append(f2.alleles[1])

    with pytest.raises(AssertionError):
        _write(writer, variant, 0)


def test_denovo_allele_goes_to_denovo_bin(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
) -> None:
    writer = _writer(tmp_path)

    writer.write(full_variants[UNKNOWN_CHILD])
    writer.close()

    assert (tmp_path / "out" / "family" / "frequency_bin=0").exists()


def _summary_rows(out_path: pathlib.Path) -> list[dict[str, Any]]:
    table = pq.ParquetDataset(
        str(out_path / "summary"), partitioning="hive").read()
    return table.select(
        ["allele_index", "summary_variant_data"]).to_pylist()


def test_summary_without_denovo_reference_has_no_reference_row(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
) -> None:
    writer = _writer(tmp_path)

    writer.write(full_variants[DENOVO_FIRST_FAMILY])
    writer.close()

    rows = _summary_rows(tmp_path / "out")
    assert [row["allele_index"] for row in rows] == [1]


def test_summary_with_denovo_reference_stores_reference_row(
    full_variants: list[FullVariant],
    tmp_path: pathlib.Path,
) -> None:
    writer = _writer(tmp_path)

    writer.write(full_variants[DENOVO_REFERENCE])
    writer.close()

    rows = _summary_rows(tmp_path / "out")
    reference_rows = [row for row in rows if row["allele_index"] == 0]
    assert len(reference_rows) == 1
    blob = json.loads(reference_rows[0]["summary_variant_data"])
    reference_records = [
        record for record in blob if record["allele_index"] == 0]
    assert len(reference_records) == 1
    assert reference_records[0]["seen_as_denovo"] is True


def _family_variant_with_read_counts(variant: FullVariant) -> FamilyVariant:
    fv = _family_variant(variant, "f2")
    fv.family_alleles[0].update_attributes({"read_counts": "ref counts"})
    fv.family_alleles[1].update_attributes({"read_counts": "alt counts"})
    return fv


def test_serialize_family_with_include_reference_stores_reference(
    full_variants: list[FullVariant],
) -> None:
    fv = _family_variant_with_read_counts(
        full_variants[ALL_REF_AND_INHERITED])

    blob = JsonVariantsDataSerializer().serialize_family(
        fv, include_reference=True)

    record = json.loads(blob)
    assert record["family_reference_attributes"] == {
        "read_counts": "ref counts",
    }
    assert record["family_variant_attributes"] == [{
        "read_counts": "alt counts",
    }]


def test_serialize_family_by_default_stores_no_reference(
    full_variants: list[FullVariant],
) -> None:
    fv = _family_variant_with_read_counts(
        full_variants[ALL_REF_AND_INHERITED])

    blob = JsonVariantsDataSerializer().serialize_family(fv)

    record = json.loads(blob)
    assert "family_reference_attributes" not in record
    assert record["family_variant_attributes"] == [{
        "read_counts": "alt counts",
    }]


class _BlobQueryVariants(QueryVariantsBase):
    """Decode blobs only. The query runners are not needed."""

    def build_summary_variants_query_runner(
        self, **kwargs: Any,
    ) -> QueryRunner | None:
        raise NotImplementedError

    def build_family_variants_query_runner(
        self, **kwargs: Any,
    ) -> QueryRunner | None:
        raise NotImplementedError


def _round_trip(
    variant: FullVariant,
    pedigree_path: pathlib.Path,
    *,
    include_reference: bool,
) -> FamilyVariant:
    fv = _family_variant_with_read_counts(variant)
    serializer = JsonVariantsDataSerializer()
    sv_blob = serializer.serialize_summary(
        variant.summary_variant, include_reference=include_reference)
    fv_blob = serializer.serialize_family(
        fv, include_reference=include_reference)
    families = FamiliesLoader.load_pedigree_file(str(pedigree_path))

    result = _BlobQueryVariants(families).deserialize_family_variant(
        sv_blob, fv_blob)
    assert result is not None
    return result


def test_deserialize_family_record_without_reference_attributes(
    full_variants: list[FullVariant],
    full_variants_paths: tuple[pathlib.Path, pathlib.Path],
) -> None:
    result = _round_trip(
        full_variants[ALL_REF_AND_INHERITED], full_variants_paths[0],
        include_reference=False)

    assert [
        fa.get_attribute("read_counts") for fa in result.family_alt_alleles
    ] == ["alt counts"]
    assert result.family_alleles[0].family_attributes == {}


def test_deserialize_family_record_with_reference_attributes(
    full_variants: list[FullVariant],
    full_variants_paths: tuple[pathlib.Path, pathlib.Path],
) -> None:
    result = _round_trip(
        full_variants[ALL_REF_AND_INHERITED], full_variants_paths[0],
        include_reference=True)

    assert result.ref_allele.get_attribute("read_counts") == "ref counts"
    assert [
        fa.get_attribute("read_counts") for fa in result.family_alt_alleles
    ] == ["alt counts"]
