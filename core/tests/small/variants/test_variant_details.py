# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pytest

from gpf.variants.variant import SummaryAllele, VariantDetails


def test_from_vcf_equal_tandem_repeat_error_identifies_input() -> None:
    with pytest.raises(ValueError, match="Equal tandem-repeat") as error:
        VariantDetails.from_vcf("1", 42, "ACACAC", "ACACAC")

    assert str(error.value) == (
        "Equal tandem-repeat alleles: "
        "position=42, reference='ACACAC', alternate='ACACAC'")


def test_explicit_empty_alternate_displays_deletion_length() -> None:
    allele = SummaryAllele("1", 42, "ACT", "", allele_index=1)

    description = allele.cshl_variant

    assert description == "del(3)"


@pytest.mark.parametrize(
    "variant,position",
    [
        ("1:1558774:G:A", 1558774),
        (
            "1:874816:CCCCCTCATCACCTCCCCAGCCACGGTGAGGACCCACCCTGGCATGATCT:C",
            874817,
        ),
        (
            ("1:874816:CCCCCTCATCACCTCCCCAGCCACGGTGAGGACCCACCCTGGCATGATCT:"
            "CTCCCCTCATCACCTCCCCAGCCACGGTGAGGACCCACCCTGGCATGATCT"),
            874817,
        ),
        (
            ("1:874816:CCCCCTCATCACCTCCCCAGCCACGGTGAGGACCCACCCTGGCATGATCT:"
            "CCCCCTCATCACCTCCCCAGCCACGGTGAGGACCCACCCTGGCATGATCT"
            "CCCCTCATCACCTCCCCAGCCACGGTGAGGACCCACCCTGGCATGATCT"),
            874817,
        ),
    ],
)
def test_variant_details(variant: str, position: int) -> None:
    [chrom, pos, ref, alt] = variant.split(":")
    detail = VariantDetails.from_vcf(chrom, int(pos), ref, alt)

    assert detail.cshl_position == position
