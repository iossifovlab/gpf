# pylint: disable=C0114,C0116,W0621
from io import StringIO

import pytest
from gain.effect_annotation.effect import AlleleEffects

from gpf.inmemory_storage.raw_variants import RawFamilyVariants
from gpf.pedigrees.family import Family
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants.family_variant import FamilyAllele
from gpf.variants.variant import SummaryAllele

from .test_raw_variants_filter_allele import PED1, make_allele

G1_G2_MISSENSE = "missense!g1:missense|g2:missense!tx1:g1:missense:p.X"
G1_MISSENSE_G2_SYNONYMOUS = \
    "missense!g1:missense|g2:synonymous!tx1:g1:missense:p.X"

filter_gene_effects = RawFamilyVariants.filter_gene_effects


@pytest.fixture
def trio() -> Family:
    families = FamiliesLoader(StringIO(PED1), ped_sep=",").load()
    return families["f1"]


def make_summary_allele(effect: str | None) -> SummaryAllele:
    return SummaryAllele(
        "chr1", 10, "A", "T", summary_index=0, allele_index=1,
        effect=effect)


def matched(allele: SummaryAllele) -> list[str]:
    return [str(ge) for ge in allele.matched_gene_effects]


def set_old_matched_gene_effects(allele: SummaryAllele) -> list[str]:
    effects = AlleleEffects.from_string(
        "nonsense!g9:nonsense!tx9:g9:nonsense:p.Q")
    assert effects is not None
    allele.matched_gene_effects = effects.genes
    return matched(allele)


# no filter

def test_no_effect_types_and_no_genes_raises_an_assertion() -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)

    with pytest.raises(AssertionError):
        filter_gene_effects(allele, None, None)


def test_no_filter_raises_an_assertion_for_an_allele_without_effects(
) -> None:
    allele = make_summary_allele(None)

    with pytest.raises(AssertionError):
        filter_gene_effects(allele, None, None)


# allele without effects

def test_allele_without_effects_is_rejected() -> None:
    allele = make_summary_allele(None)

    assert filter_gene_effects(allele, None, ["g1"]) is False
    assert not allele.matched_gene_effects


def test_allele_without_effects_keeps_old_matched_gene_effects() -> None:
    allele = make_summary_allele(None)
    old = set_old_matched_gene_effects(allele)

    assert filter_gene_effects(allele, ["missense"], ["g1"]) is False
    assert matched(allele) == old


# genes only

def test_genes_only_matches_by_symbol() -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)

    result = filter_gene_effects(allele, None, ["g1"])

    assert result is True
    assert matched(allele) == ["g1:missense"]


def test_genes_only_keeps_the_order_of_the_gene_effects() -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)

    assert filter_gene_effects(allele, None, ["g2", "g1"]) is True
    assert matched(allele) == ["g1:missense", "g2:missense"]


@pytest.mark.parametrize("genes", [["g3"], []])
def test_genes_only_without_a_match_keeps_old_matched_gene_effects(
    genes: list[str],
) -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)
    old = set_old_matched_gene_effects(allele)

    assert filter_gene_effects(allele, None, genes) is False
    assert matched(allele) == old


# effect types only

def test_effect_types_only_matches_by_effect() -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)

    assert filter_gene_effects(allele, ["missense"], None) is True
    assert matched(allele) == ["g1:missense", "g2:missense"]


@pytest.mark.parametrize("effect_types", [["x"], []])
def test_effect_types_only_without_a_match_keeps_old_matched_gene_effects(
    effect_types: list[str],
) -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)
    old = set_old_matched_gene_effects(allele)

    assert filter_gene_effects(allele, effect_types, None) is False
    assert matched(allele) == old


# both

def test_both_match_on_the_same_gene_effect() -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)

    assert filter_gene_effects(allele, ["missense"], ["g2"]) is True
    assert matched(allele) == ["g2:missense"]


@pytest.mark.parametrize("effect_types, genes", [
    (["synonymous"], ["g2"]),
    (["missense"], ["g3"]),
    ([], []),
    (["missense"], []),
    ([], ["g1"]),
])
def test_both_without_a_match_keeps_old_matched_gene_effects(
    effect_types: list[str], genes: list[str],
) -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)
    old = set_old_matched_gene_effects(allele)

    assert filter_gene_effects(allele, effect_types, genes) is False
    assert matched(allele) == old


def test_both_need_the_effect_and_the_symbol_on_one_gene_effect() -> None:
    allele = make_summary_allele(G1_MISSENSE_G2_SYNONYMOUS)

    assert filter_gene_effects(allele, ["missense"], ["g2"]) is False
    assert not allele.matched_gene_effects


def test_both_match_each_gene_effect_with_both() -> None:
    allele = make_summary_allele(G1_MISSENSE_G2_SYNONYMOUS)

    result = filter_gene_effects(
        allele, ["missense", "synonymous"], ["g1", "g2"])

    assert result is True
    assert matched(allele) == ["g1:missense", "g2:synonymous"]


# result types

def test_match_stores_a_new_list() -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)
    old_list = allele.matched_gene_effects

    filter_gene_effects(allele, ["missense"], None)

    assert isinstance(allele.matched_gene_effects, list)
    assert allele.matched_gene_effects is not old_list


def test_match_replaces_old_matched_gene_effects() -> None:
    allele = make_summary_allele(G1_G2_MISSENSE)
    set_old_matched_gene_effects(allele)

    assert filter_gene_effects(allele, None, ["g2"]) is True
    assert matched(allele) == ["g2:missense"]


# family allele

def test_family_allele_matches_by_symbol(trio: Family) -> None:
    allele: FamilyAllele = make_allele(trio, effect=G1_G2_MISSENSE)

    assert filter_gene_effects(allele, None, ["g2"]) is True
    assert matched(allele) == ["g2:missense"]


def test_family_allele_matches_by_effect_and_symbol(trio: Family) -> None:
    allele = make_allele(trio, effect=G1_MISSENSE_G2_SYNONYMOUS)

    assert filter_gene_effects(allele, ["synonymous"], ["g2"]) is True
    assert matched(allele) == ["g2:synonymous"]


def test_family_allele_without_a_match_is_rejected(trio: Family) -> None:
    allele = make_allele(trio, effect=G1_MISSENSE_G2_SYNONYMOUS)

    assert filter_gene_effects(allele, ["synonymous"], ["g1"]) is False
    assert not allele.matched_gene_effects
