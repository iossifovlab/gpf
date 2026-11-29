# pylint: disable=W0621,C0114,C0116,W0212,W0613
import re

import pytest

from gpf.variants.core import Allele
from gpf.variants.variant import allele_type_from_cshl_variant


@pytest.mark.parametrize(
    "variant, expected",
    [
        ("sub(A->T)", Allele.Type.substitution),
        ("ins(AAC)", Allele.Type.small_insertion),
        ("del(3)", Allele.Type.small_deletion),
        ("comp(TC->A)", Allele.Type.complex),
        ("TR(3x4)", Allele.Type.tandem_repeat),
        ("CNV+", Allele.Type.large_duplication),
    ],
)
def test_allele_type_from_cshl_variant_maps_known_variant(
    variant: str, expected: Allele.Type,
) -> None:
    assert allele_type_from_cshl_variant(variant) is expected


def test_allele_type_from_cshl_variant_maps_cnv_minus_to_duplication() -> None:
    assert (
        allele_type_from_cshl_variant("CNV-")
        is Allele.Type.large_duplication
    )


def test_allele_type_from_cshl_variant_returns_none_for_none() -> None:
    # The parameter is typed `str`, but the body has a `None` branch that
    # the DAE loader can reach. The ignore lets the test pass `None` to pin
    # that branch without a change to the signature.
    assert allele_type_from_cshl_variant(None) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "variant, expected",
    [
        ("su", Allele.Type.substitution),
        ("inv", Allele.Type.small_insertion),
    ],
)
def test_allele_type_from_cshl_variant_reads_only_two_prefix_characters(
    variant: str, expected: Allele.Type,
) -> None:
    assert allele_type_from_cshl_variant(variant) is expected


@pytest.mark.parametrize(
    "variant",
    [
        "Sub(A->T)",
        "tr(3)",
        "cnv+",
        "CNV",
        "CNV+ ",
        " sub(A->T)",
        "",
        "s",
    ],
)
def test_allele_type_from_cshl_variant_rejects_unknown_variant(
    variant: str,
) -> None:
    with pytest.raises(
        ValueError,
        match=f"^{re.escape(f'unexpected variant type: {variant}')}$",
    ):
        allele_type_from_cshl_variant(variant)
