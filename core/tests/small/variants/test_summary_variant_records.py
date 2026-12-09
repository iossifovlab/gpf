"""Summary variant record compatibility tests."""
from typing import Any

from gpf.variants.variant import SummaryVariantFactory


def _alternate_record() -> dict[str, Any]:
    return {
        "chrom": "1",
        "position": 10,
        "reference": "A",
        "alternative": "C",
        "summary_index": 0,
        "allele_index": 1,
        "af_allele_freq": 25.0,
        "score": 0.75,
    }


def test_reference_attributes_survive_summary_record_round_trip() -> None:
    """Keep distinct reference and alternate frequencies and scores."""
    variant = SummaryVariantFactory.summary_variant_from_records([
        _alternate_record(),
    ])
    variant.ref_allele.update_attributes({
        "af_allele_freq": 75.0,
        "score": 0.25,
    })

    decoded = SummaryVariantFactory.summary_variant_from_records(
        variant.to_record(include_reference=True))

    assert [
        (allele.allele_index, allele.frequency, allele.get_attribute("score"))
        for allele in decoded.alleles
    ] == [(0, 75.0, 0.25), (1, 25.0, 0.75)]


def test_alternate_only_summary_record_restores_reference_allele() -> None:
    """Reconstruct the reference allele from an older summary record."""
    record = _alternate_record()

    decoded = SummaryVariantFactory.summary_variant_from_records([record])

    assert [
        (allele.allele_index, allele.alternative, allele.frequency)
        for allele in decoded.alleles
    ] == [(0, None, None), (1, "C", 25.0)]
