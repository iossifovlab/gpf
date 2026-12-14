# pylint: disable=W0621,C0114,C0116,W0212
"""Pin VcfFamiliesGenotypes._collect_family_genotype with direct tests."""
from types import SimpleNamespace
from typing import Any, cast

import pytest

from gpf.pedigrees.family import Family, Person
from gpf.variants_loaders.vcf.loader import VcfFamiliesGenotypes


def _person(
    person_id: str, role: str, sex: str, *,
    sample_id: str | None = None,
    mom_id: str = "0", dad_id: str = "0",
) -> Person:
    return Person(
        person_id=person_id,
        sample_id=sample_id if sample_id is not None else person_id,
        family_id="f1",
        sex=sex,
        status="affected" if role == "prb" else "unaffected",
        role=role,
        mom_id=mom_id,
        dad_id=dad_id,
    )


@pytest.fixture
def family() -> Family:
    return Family.from_persons([
        _person("mom", "mom", "F"),
        _person("dad", "dad", "M"),
        _person("ch", "prb", "M", mom_id="mom", dad_id="dad"),
    ])


def _collect(
    family: Any,
    all_genotypes: dict[str, Any],
    *,
    independent: frozenset[str] = frozenset({"mom", "dad"}),
    fill_value: int = -1,
) -> tuple[
        list[tuple[int, int]],
        list[tuple[int, int]],
        tuple[bool, bool, bool]]:
    loader = SimpleNamespace(independent_persons=set(independent))
    fg = VcfFamiliesGenotypes(cast(Any, loader), all_genotypes)
    return fg._collect_family_genotype(family, fill_value)


def test_all_reference_family(family: Family) -> None:
    gts = {"mom": (0, 0), "dad": (0, 0), "ch": (0, 0)}

    genotypes, independent, flags = _collect(family, gts)

    assert genotypes == [(0, 0), (0, 0), (0, 0)]
    assert independent == [(0, 0), (0, 0)]
    assert flags == (True, False, False)


def test_child_variant_is_not_all_reference(family: Family) -> None:
    gts = {"mom": (0, 0), "dad": (0, 0), "ch": (0, 1)}

    genotypes, independent, flags = _collect(family, gts)

    assert genotypes == [(0, 0), (0, 0), (0, 1)]
    assert independent == [(0, 0), (0, 0)]
    assert flags == (False, False, False)


def test_all_none_calls_become_unknown(family: Family) -> None:
    gts = {"mom": (None, None), "dad": (None, None), "ch": (None, None)}

    genotypes, _, flags = _collect(family, gts)

    assert genotypes == [(-1, -1), (-1, -1), (-1, -1)]
    assert flags == (False, True, True)


def test_half_none_call_sets_has_unknown(family: Family) -> None:
    gts = {"mom": (0, None), "dad": (0, 0), "ch": (0, 0)}

    genotypes, _, flags = _collect(family, gts)

    assert genotypes[0] == (0, -1)
    assert flags == (False, False, True)


def test_missing_samples_get_fill_value_minus_one(family: Family) -> None:
    genotypes, independent, flags = _collect(family, {}, fill_value=-1)

    assert genotypes == [(-1, -1), (-1, -1), (-1, -1)]
    assert independent == [(-1, -1), (-1, -1)]
    assert flags == (False, True, True)


def test_missing_samples_get_fill_value_zero(family: Family) -> None:
    genotypes, _, flags = _collect(family, {}, fill_value=0)

    assert genotypes == [(0, 0), (0, 0), (0, 0)]
    assert flags == (True, False, False)


@pytest.mark.parametrize("empty", [(), None])
def test_empty_or_none_genotype_gets_fill_value(
    family: Family, empty: Any,
) -> None:
    gts = {"mom": empty, "dad": (0, 0), "ch": (0, 0)}

    genotypes, _, _ = _collect(family, gts, fill_value=-1)

    assert genotypes[0] == (-1, -1)


@pytest.mark.parametrize(
    ("mom_call", "expected_mom"),
    [((0,), (0, -2)), ((0, 0), (0, 0))],
)
def test_haploid_reference_is_all_reference(
    family: Family, mom_call: tuple[int, ...], expected_mom: tuple[int, int],
) -> None:
    gts = {"mom": mom_call, "dad": (0,), "ch": (0,)}

    genotypes, _, flags = _collect(family, gts)

    assert genotypes == [expected_mom, (0, -2), (0, -2)]
    assert flags == (True, False, False)


@pytest.mark.parametrize(
    ("mom_call", "expected_mom"),
    [
        ((None,), (-1, -2)),
        ((None, None), (-1, -1)),
        ((-1, -1), (-1, -1)),
    ],
)
@pytest.mark.parametrize("child_call", [(None,), (-1,)])
def test_haploid_missing_is_all_unknown(
    family: Family, mom_call: tuple[Any, ...], child_call: tuple[Any, ...],
    expected_mom: tuple[int, int],
) -> None:
    gts = {"mom": mom_call, "dad": (None,), "ch": child_call}

    genotypes, _, flags = _collect(family, gts)

    assert genotypes == [expected_mom, (-1, -2), (-1, -2)]
    assert flags == (False, True, True)


def test_haploid_alt_call(family: Family) -> None:
    gts = {"mom": (0, 0), "dad": (1,), "ch": (0, 0)}

    genotypes, _, flags = _collect(family, gts)

    assert genotypes[1] == (1, -2)
    assert flags == (False, False, False)


@pytest.mark.parametrize("included", [False, True])
@pytest.mark.parametrize(
    ("mom_call", "haploid_call", "flag"),
    [
        ((0,), (0,), "include_reference_genotypes"),
        ((0, 0), (0,), "include_reference_genotypes"),
        ((None,), (None,), "include_unknown_family_genotypes"),
        ((None, None), (None,), "include_unknown_family_genotypes"),
        ((None,), (None,), "include_unknown_person_genotypes"),
        ((None, None), (None,), "include_unknown_person_genotypes"),
    ],
)
def test_haploid_families_respect_iterator_filters(
    family: Family, mom_call: tuple[Any, ...],
    haploid_call: tuple[Any, ...], flag: str, *, included: bool,
) -> None:
    loader = SimpleNamespace(
        families={family.family_id: family},
        independent_persons={"mom", "dad"},
        _fill_missing_value=-1,
        include_reference_genotypes=True,
        include_unknown_family_genotypes=True,
        include_unknown_person_genotypes=True,
    )
    setattr(loader, flag, included)
    fg = VcfFamiliesGenotypes(cast(Any, loader), {
        "mom": mom_call, "dad": haploid_call, "ch": haploid_call,
    })

    result = list(fg.family_genotype_iterator())

    assert len(result) == int(included)


def test_iterator_preserves_haploid_padding_in_mixed_family(
    family: Family,
) -> None:
    loader = SimpleNamespace(
        families={family.family_id: family},
        independent_persons={"mom", "dad"},
        _fill_missing_value=-1,
        include_reference_genotypes=False,
        include_unknown_family_genotypes=False,
        include_unknown_person_genotypes=True,
    )
    fg = VcfFamiliesGenotypes(cast(Any, loader), {
        "mom": (0, 1), "dad": (0,), "ch": (None,),
    })

    [(result_family, genotype, best_state)] = list(
        fg.family_genotype_iterator(),
    )

    assert result_family is family
    assert genotype.tolist() == [[0, 0, -1], [1, -2, -2]]
    assert best_state is None


def test_triploid_genotype_reports_family_and_person(family: Family) -> None:
    gts = {"mom": (0, 0, 1), "dad": (0, 0), "ch": (0, 0)}

    with pytest.raises(ValueError, match=(
        r"^Unsupported VCF genotype ploidy for family 'f1', "
        r"person 'mom': \(0, 0, 1\)$"
    )):
        _collect(family, gts)


def test_list_genotypes_become_tuples(family: Family) -> None:
    gts = {"mom": [0, 0], "dad": [0, 0], "ch": [0, 0]}

    genotypes, _, flags = _collect(family, gts)

    assert genotypes == [(0, 0), (0, 0), (0, 0)]
    assert all(isinstance(gt, tuple) for gt in genotypes)
    assert flags == (True, False, False)


@pytest.mark.parametrize(
    ("call", "expected_flags"),
    [
        ((-2, -2), (False, False, False)),
        ((0, -2), (False, False, False)),
        ((-1, -2), (False, False, True)),
    ],
)
def test_given_minus_two_is_an_observed_allele(
    family: Family, call: tuple[int, int],
    expected_flags: tuple[bool, bool, bool],
) -> None:
    gts = {"mom": call, "dad": call, "ch": call}

    _, _, flags = _collect(family, gts)

    assert flags == expected_flags


@pytest.mark.parametrize("mom_gt", [(-1, 0), (0, -1)])
def test_given_minus_one_half_sets_has_unknown(
    family: Family, mom_gt: tuple[int, int],
) -> None:
    gts = {"mom": mom_gt, "dad": (0, 0), "ch": (0, 0)}

    _, _, flags = _collect(family, gts)

    assert flags == (False, False, True)


def test_independent_genotypes_follow_independent_persons(
    family: Family,
) -> None:
    gts = {"mom": (0, 0), "dad": (0, 0), "ch": (0, 1)}

    _, independent, _ = _collect(
        family, gts, independent=frozenset({"ch"}))

    assert independent == [(0, 1)]


def test_lookup_uses_sample_id_and_independence_uses_person_id() -> None:
    fam = Family.from_persons([
        _person("mom", "mom", "F", sample_id="S_MOM"),
        _person("dad", "dad", "M"),
    ])
    gts = {"S_MOM": (0, 1), "mom": (1, 1), "dad": (0, 0)}

    genotypes, independent, _ = _collect(
        fam, gts, independent=frozenset({"S_MOM"}))

    assert genotypes == [(0, 1), (0, 0)]
    assert not independent


def test_family_with_no_members_is_all_reference_and_all_unknown() -> None:
    fam = SimpleNamespace(members_in_order=[])

    result = _collect(fam, {"mom": (0, 0)})

    assert result == ([], [], (True, True, False))
