# pylint: disable=C0116
"""Test summary alleles built from caller-owned records."""
from typing import Any

import pytest

from gpf.variants.attributes import TransmissionType
from gpf.variants.core import Allele
from gpf.variants.variant import SummaryVariantFactory


def make_record(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "chrom": "1",
        "position": 10,
        "reference": "A",
        "alternative": "C",
        "summary_index": 3,
        "allele_index": 1,
    }
    record.update(overrides)
    return record


def test_plain_record_gives_transmitted_substitution() -> None:
    record = make_record()

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.allele_type == Allele.Type.substitution
    assert allele.transmission_type == TransmissionType.transmitted
    assert allele.summary_index == 3
    assert "transmission_type" not in record


@pytest.mark.parametrize("overrides", [
    {}, {"transmission_type": TransmissionType.transmitted},
])
def test_transmission_override_preserves_record(
    overrides: dict[str, Any],
) -> None:
    record = make_record(**overrides)
    original = record.copy()

    allele = SummaryVariantFactory.summary_allele_from_record(
        record, transmission_type=TransmissionType.denovo)

    assert allele.transmission_type == TransmissionType.denovo
    assert allele.attributes["transmission_type"] == TransmissionType.denovo
    assert record == original


def test_transmission_type_argument_wins_over_record() -> None:
    record = make_record(transmission_type=TransmissionType.transmitted)

    allele = SummaryVariantFactory.summary_allele_from_record(
        record, transmission_type=TransmissionType.denovo)

    assert allele.transmission_type == TransmissionType.denovo


def test_int_transmission_type_stays_int_in_attributes() -> None:
    record = make_record(transmission_type=2)

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.transmission_type is TransmissionType.denovo
    assert allele.attributes["transmission_type"] == 2
    assert not isinstance(
        allele.attributes["transmission_type"], TransmissionType)


def test_attr_filter_drops_named_keys() -> None:
    record = make_record(extra="x", af=0.5)

    allele = SummaryVariantFactory.summary_allele_from_record(
        record, attr_filter={"extra", "nope"})

    assert "extra" not in allele.attributes
    assert allele.attributes["af"] == 0.5


def test_attr_filter_cannot_drop_keys_that_summary_allele_adds() -> None:
    record = make_record(af=0.5)

    allele = SummaryVariantFactory.summary_allele_from_record(
        record, attr_filter={"chrom", "allele_index", "af"})

    assert "chrom" not in allele.attributes
    assert "af" not in allele.attributes
    assert allele.attributes["allele_index"] == 1
    assert "transmission_type" in allele.attributes


def test_empty_attr_filter_filters_nothing() -> None:
    record = make_record(extra="x")

    allele = SummaryVariantFactory.summary_allele_from_record(
        record, attr_filter=set())

    assert allele.attributes["extra"] == "x"
    assert allele.attributes["chrom"] == "1"


def test_missing_summary_index_raises_assertion_error() -> None:
    record = make_record()
    del record["summary_index"]

    with pytest.raises(AssertionError):
        SummaryVariantFactory.summary_allele_from_record(record)


def test_summary_index_none_is_kept() -> None:
    record = make_record(summary_index=None)

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.summary_index is None


def test_missing_alternative_builds_position_allele() -> None:
    record = make_record()
    del record["alternative"]

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.alternative is None
    assert allele.allele_type == Allele.Type.position


def test_missing_chrom_raises_key_error() -> None:
    record = make_record()
    del record["chrom"]

    with pytest.raises(KeyError, match="chrom"):
        SummaryVariantFactory.summary_allele_from_record(record)


def test_no_ref_no_alt_with_end_position_takes_position_arm() -> None:
    record = make_record(reference=None, alternative=None, end_position=20)

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.allele_type == Allele.Type.position
    assert allele.end_position == 20


def test_no_ref_no_alt_without_end_position_infers_position() -> None:
    record = make_record(reference=None, alternative=None)

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.allele_type == Allele.Type.position
    assert allele.end_position == 10


def test_ref_without_alt_ignores_end_position() -> None:
    record = make_record(alternative=None, end_position=20)

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.allele_type == Allele.Type.position
    assert allele.end_position == 10


@pytest.mark.parametrize("variant_type", [
    Allele.Type.large_deletion.value,
    Allele.Type.large_deletion,
])
def test_variant_type_value_or_member_sets_allele_type(
    variant_type: Any,
) -> None:
    record = make_record(
        reference=None, alternative=None, end_position=20,
        variant_type=variant_type)

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.allele_type == Allele.Type.large_deletion
    assert allele.end_position == 20


def test_substitution_variant_type_value_gives_no_end_position() -> None:
    record = make_record(variant_type=Allele.Type.substitution.value)

    allele = SummaryVariantFactory.summary_allele_from_record(record)

    assert allele.allele_type == Allele.Type.substitution
    assert allele.end_position is None


@pytest.mark.parametrize("variant_type", ["substitution", 999])
def test_invalid_variant_type_raises_value_error(variant_type: Any) -> None:
    record = make_record(variant_type=variant_type)

    with pytest.raises(ValueError, match=r"is not a valid Allele\.Type"):
        SummaryVariantFactory.summary_allele_from_record(record)


def test_position_none_raises_assertion_error() -> None:
    record = make_record(position=None)

    with pytest.raises(AssertionError):
        SummaryVariantFactory.summary_allele_from_record(record)
