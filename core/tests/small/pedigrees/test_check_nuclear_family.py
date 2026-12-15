# pylint: disable=C0114,C0116
from gpf.pedigrees.family import Family, Person
from gpf.pedigrees.family_tag_builder import (
    _nuclear_parents,
    check_nuclear_family,
    check_quad_family,
    check_trio_family,
)
from gpf.pedigrees.testing import build_family


def test_quad_is_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       p1       d1    m1    1   2      prb
            f1       s1       d1    m1    2   1      sib
        """)

    assert check_nuclear_family(fam) is True


def test_trio_is_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       p1       d1    m1    1   2      prb
        """)

    assert check_nuclear_family(fam) is True


def test_family_of_two_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       p1       0     m1    1   2      prb
        """)

    assert len(fam) == 2
    assert check_nuclear_family(fam) is False


def test_family_without_mom_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       d1       0     0     1   1      dad
            f1       p1       d1    0     1   2      prb
            f1       s1       d1    0     2   1      sib
        """)

    assert check_nuclear_family(fam) is False


def test_family_without_dad_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       p1       0     m1    1   2      prb
            f1       s1       0     m1    2   1      sib
        """)

    assert check_nuclear_family(fam) is False


def test_family_without_children_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       p1       0     0     1   2      prb
        """)

    assert check_nuclear_family(fam) is False


def test_family_with_only_child_role_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       c1       d1    m1    1   2      child
        """)

    assert check_nuclear_family(fam) is False


def test_family_with_sib_and_no_prb_is_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       s1       d1    m1    2   1      sib
        """)

    assert check_nuclear_family(fam) is True


def test_family_with_grandparent_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       p1       d1    m1    1   2      prb
            f1       g1       0     0     2   1      maternal_grandmother
        """)

    assert len(fam) == 4
    assert check_nuclear_family(fam) is False


def test_family_with_second_mom_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       p1       d1    m1    1   2      prb
            f1       m2       0     0     2   1      mom
        """)

    assert check_nuclear_family(fam) is False


def test_family_with_swapped_parent_roles_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      dad
            f1       d1       0     0     1   1      mom
            f1       p1       d1    m1    1   2      prb
        """)

    assert check_nuclear_family(fam) is False


def test_family_with_child_of_children_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role
            f1       m1       0     0     2   1      mom
            f1       d1       0     0     1   1      dad
            f1       p1       d1    m1    1   2      prb
            f1       s1       d1    m1    1   1      sib
            f1       c1       s1    m1    1   1      child
        """)

    assert len(fam) == 5
    assert check_nuclear_family(fam) is False


def test_generated_sib_without_parents_keeps_trio_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role generated
            f1       m1       0     0     2   1      mom  0
            f1       d1       0     0     1   1      dad  0
            f1       p1       d1    m1    1   2      prb  0
            f1       x1       0     0     2   1      sib  1
        """)

    assert len(fam) == 3
    assert check_nuclear_family(fam) is True
    assert check_trio_family(fam) is True
    assert check_quad_family(fam) is False


def test_generated_sib_with_parents_keeps_trio_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role generated
            f1       m1       0     0     2   1      mom  0
            f1       d1       0     0     1   1      dad  0
            f1       p1       d1    m1    1   2      prb  0
            f1       x1       d1    m1    2   1      sib  1
        """)

    assert len(fam) == 3
    assert check_nuclear_family(fam) is True
    assert check_trio_family(fam) is True
    assert check_quad_family(fam) is False


def test_generated_mom_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role generated
            f1       m1       0     0     2   1      mom  1
            f1       d1       0     0     1   1      dad  0
            f1       p1       d1    m1    1   2      prb  0
            f1       s1       d1    m1    2   1      sib  0
        """)

    assert len(fam) == 3
    assert _nuclear_parents(fam) is None
    assert check_nuclear_family(fam) is False


def test_generated_dad_is_not_nuclear() -> None:
    fam = build_family(
        """
            familyId personId dadId momId sex status role generated
            f1       m1       0     0     2   1      mom  0
            f1       d1       0     0     1   1      dad  1
            f1       p1       d1    m1    1   2      prb  0
            f1       s1       d1    m1    2   1      sib  0
        """)

    assert len(fam) == 3
    assert _nuclear_parents(fam) is None
    assert check_nuclear_family(fam) is False


def _person(
    person_id: str, mom_id: str, dad_id: str, sex: str, role: str,
) -> Person:
    return Person(
        family_id="f1", person_id=person_id, mom_id=mom_id, dad_id=dad_id,
        sex=sex, status="unaffected", role=role)


def test_from_persons_quad_is_nuclear() -> None:
    fam = Family.from_persons([
        _person("m1", "0", "0", "F", "mom"),
        _person("d1", "0", "0", "M", "dad"),
        _person("p1", "m1", "d1", "M", "prb"),
        _person("s1", "m1", "d1", "F", "sib"),
    ])

    assert check_nuclear_family(fam) is True


def test_from_persons_family_with_unknown_parent_is_not_nuclear() -> None:
    fam = Family.from_persons([
        _person("m1", "0", "0", "F", "mom"),
        _person("d1", "0", "0", "M", "dad"),
        _person("p1", "m1", "d1", "M", "prb"),
        _person("s1", "m9", "d1", "F", "sib"),
    ])

    assert check_nuclear_family(fam) is False
