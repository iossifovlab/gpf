# pylint: disable=C0116
"""Pin the output of ``VariantDesc.to_cshl_full`` for each variant type."""
import pytest

from gpf.variants.core import Allele
from gpf.variants.variant import SummaryAllele, VariantDesc, VariantDetails


def test_tandem_repeat_prints_tr_fields() -> None:
    desc = VariantDesc(
        Allele.Type.tandem_repeat, 10,
        tr_ref=9, tr_unit="A", tr_alt=10, ref="X", alt="Y")

    assert desc.to_cshl_full() == "TR(9xA->10)"


def test_tandem_repeat_ins_gives_tr_while_short_form_gives_ins() -> None:
    desc = VariantDesc(
        Allele.Type.tandem_repeat_ins, 10,
        tr_ref=9, tr_unit="A", tr_alt=10, alt="A")

    assert desc.to_cshl_full() == "TR(9xA->10)"
    assert desc.to_cshl_short() == "ins(A)"


@pytest.mark.parametrize("variant_type", [
    Allele.Type.tandem_repeat,
    Allele.Type.tandem_repeat_ins,
    Allele.Type.tandem_repeat_del,
])
def test_tandem_repeat_with_missing_alternate_count_prints_question_mark(
    variant_type: Allele.Type,
) -> None:
    desc = VariantDesc(variant_type, 10)

    assert desc.to_cshl_full() == "TR(NonexNone->?)"


@pytest.mark.parametrize("variant_type,expected", [
    (Allele.Type.substitution, "sub(None->None)"),
    (Allele.Type.small_insertion, "ins(None)"),
    (Allele.Type.small_deletion, "del(None)"),
    (Allele.Type.complex, "comp(None->None)"),
])
def test_small_type_with_missing_fields_prints_none(
    variant_type: Allele.Type, expected: str,
) -> None:
    desc = VariantDesc(variant_type, 10)

    assert desc.to_cshl_full() == expected


def test_substitution_prints_ref_and_alt() -> None:
    desc = VariantDesc(Allele.Type.substitution, 10, ref="A", alt="G")

    assert desc.to_cshl_full() == "sub(A->G)"


def test_small_insertion_prints_alt() -> None:
    desc = VariantDesc(
        Allele.Type.small_insertion, 10, alt="CC", length=2)

    assert desc.to_cshl_full() == "ins(CC)"


def test_small_deletion_prints_length_not_ref() -> None:
    desc = VariantDesc(
        Allele.Type.small_deletion, 10, ref="AC", length=2)

    assert desc.to_cshl_full() == "del(2)"


def test_complex_prints_ref_and_alt() -> None:
    desc = VariantDesc(Allele.Type.complex, 10, ref="AC", alt="G")

    assert desc.to_cshl_full() == "comp(AC->G)"


@pytest.mark.parametrize("end_position", [None, 20])
def test_large_duplication_prints_cnv_plus_without_positions(
    end_position: int | None,
) -> None:
    desc = VariantDesc(
        Allele.Type.large_duplication, 10, end_position=end_position)

    assert desc.to_cshl_full() == "CNV+"


@pytest.mark.parametrize("end_position", [None, 20])
def test_large_deletion_prints_cnv_minus_without_positions(
    end_position: int | None,
) -> None:
    desc = VariantDesc(
        Allele.Type.large_deletion, 10, end_position=end_position)

    assert desc.to_cshl_full() == "CNV-"


def test_cnv_type_with_both_bits_takes_large_duplication() -> None:
    desc = VariantDesc(Allele.Type.cnv, 10)

    assert desc.to_cshl_full() == "CNV+"


def test_indel_type_with_three_bits_takes_small_insertion() -> None:
    desc = VariantDesc(Allele.Type.indel, 10, alt="X", length=3)

    assert desc.to_cshl_full() == "ins(X)"


def test_position_type_displays_as_position_in_both_forms() -> None:
    desc = VariantDesc(Allele.Type.position, 10)

    short, full = desc.to_cshl_short(), desc.to_cshl_full()

    assert (short, full) == ("position", "position")


def test_none_variant_type_raises_type_error() -> None:
    desc = VariantDesc(None, 10)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="'NoneType' and 'Type'"):
        desc.to_cshl_full()


def test_int_variant_type_raises_type_error() -> None:
    desc = VariantDesc(1, 10)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="'int' and 'Type'"):
        desc.to_cshl_full()


@pytest.mark.parametrize("ref,alt,variant_type,short,full", [
    ("A", "G", Allele.Type.substitution, "sub(A->G)", "sub(A->G)"),
    ("A", "AC", Allele.Type.small_insertion, "ins(C)", "ins(C)"),
    ("AC", "A", Allele.Type.small_deletion, "del(1)", "del(1)"),
    ("AC", "GT", Allele.Type.complex, "comp(AC->GT)", "comp(AC->GT)"),
    ("A" * 9, "A" * 10, Allele.Type.tandem_repeat_ins,
     "ins(A)", "TR(9xA->10)"),
    ("A" * 9, "A" * 8, Allele.Type.tandem_repeat_del,
     "del(1)", "TR(9xA->8)"),
    ("ACACAC", "ACACACAC", Allele.Type.tandem_repeat_ins,
     "ins(AC)", "TR(3xAC->4)"),
    ("ACACAC", "ACAC", Allele.Type.tandem_repeat_del,
     "del(2)", "TR(3xAC->2)"),
    ("AAAA", "AAAAA", Allele.Type.small_insertion, "ins(A)", "ins(A)"),
])
def test_from_vcf_sets_cshl_variant_full(
    ref: str, alt: str, variant_type: Allele.Type, short: str, full: str,
) -> None:
    details = VariantDetails.from_vcf("1", 100, ref, alt)

    assert details.variant_desc.variant_type == variant_type
    assert details.cshl_variant == short
    assert details.cshl_variant_full == full


@pytest.mark.parametrize("allele_type,expected", [
    (Allele.Type.large_duplication, "CNV+"),
    (Allele.Type.large_deletion, "CNV-"),
])
def test_summary_allele_cnv_details_sets_cshl_variant_full(
    allele_type: Allele.Type, expected: str,
) -> None:
    allele = SummaryAllele(
        "1", 100, None, None, end_position=200, allele_type=allele_type)

    details = allele.details

    assert details.cshl_variant == expected
    assert details.cshl_variant_full == expected
    assert details.cshl_location == "1:100-200"
