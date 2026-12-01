# pylint: disable=W0621,C0114,C0116
import pathlib
import textwrap
from collections.abc import Generator
from dataclasses import dataclass

import pytest
from gain.genomic_resources.testing import (
    setup_denovo,
    setup_pedigree,
)

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeData, GenotypeDataGroup
from gpf.testing.acgt_import import acgt_gpf
from gpf.testing.import_helpers import (
    denovo_study,
    setup_dataset,
)


@dataclass
class StudiesSetup:
    gpf_instance: GPFInstance
    study1: GenotypeData
    study2: GenotypeData
    study3: GenotypeData
    ds1: GenotypeDataGroup


def _build_study(
    root_path: pathlib.Path,
    gpf_instance: GPFInstance,
    index: int,
) -> GenotypeData:
    study_id = f"study_{index}"
    var_path = setup_denovo(
        root_path / study_id / "in.tsv",
        f"""
chrom  pos  ref  alt  person_id
chr1   {index}    A    C    ch{index}
        """)
    ped_path = setup_pedigree(
        root_path / study_id / "in.ped", textwrap.dedent(f"""
familyId personId dadId momId sex status role
f{index}       mom{index}     0     0     2   1      mom
f{index}       dad{index}     0     0     1   1      dad
f{index}       ch{index}      dad{index}  mom{index}  2   2      prb
        """))
    return denovo_study(
        root_path, study_id, ped_path, [var_path],
        gpf_instance=gpf_instance)


@pytest.fixture
def studies(
    tmp_path: pathlib.Path,
) -> Generator[StudiesSetup, None, None]:
    gpf_instance = acgt_gpf(tmp_path)
    study1 = _build_study(tmp_path, gpf_instance, 1)
    study2 = _build_study(tmp_path, gpf_instance, 2)
    study3 = _build_study(tmp_path, gpf_instance, 3)
    ds1 = setup_dataset("ds1", gpf_instance, study1, study2)
    yield StudiesSetup(gpf_instance, study1, study2, study3, ds1)
    gpf_instance.shutdown()


@pytest.fixture
def outer(studies: StudiesSetup) -> GenotypeDataGroup:
    """Build a group of two depths: ``outer`` holds ``ds1`` and ``study_3``."""
    return setup_dataset(
        "outer", studies.gpf_instance, studies.ds1, studies.study3)


@pytest.fixture
def overlap(studies: StudiesSetup) -> GenotypeDataGroup:
    """Build a group whose third child is also a leaf of its first child."""
    return setup_dataset(
        "overlap", studies.gpf_instance,
        studies.ds1, studies.study3, studies.study1)


@pytest.fixture
def repeated(studies: StudiesSetup) -> GenotypeDataGroup:
    """Build a flat group that holds ``study_1`` two times."""
    return setup_dataset(
        "repeated", studies.gpf_instance,
        studies.study1, studies.study2, studies.study1)


def test_studies_ids_of_flat_group_with_leaves(
    studies: StudiesSetup,
) -> None:
    assert studies.ds1.get_studies_ids() == ["ds1", "study_1", "study_2"]


def test_studies_ids_of_flat_group_without_leaves(
    studies: StudiesSetup,
) -> None:
    assert studies.ds1.get_studies_ids(leaves=False) == [
        "ds1", "study_1", "study_2"]


def test_children_ids_of_flat_group_with_leaves(
    studies: StudiesSetup,
) -> None:
    assert studies.ds1.get_children_ids() == ["study_1", "study_2"]


def test_children_ids_of_flat_group_without_leaves(
    studies: StudiesSetup,
) -> None:
    assert studies.ds1.get_children_ids(leaves=False) == [
        "study_1", "study_2"]


def test_studies_ids_of_nested_group_hold_each_depth(
    outer: GenotypeDataGroup,
) -> None:
    assert outer.get_studies_ids() == [
        "outer", "ds1", "study_1", "study_2", "study_3"]


def test_studies_ids_of_nested_group_without_leaves_hold_direct_children(
    outer: GenotypeDataGroup,
) -> None:
    assert outer.get_studies_ids(leaves=False) == [
        "outer", "ds1", "study_3"]


def test_children_ids_of_nested_group_hold_only_leaf_studies(
    outer: GenotypeDataGroup,
) -> None:
    assert outer.get_children_ids() == ["study_1", "study_2", "study_3"]


def test_children_ids_of_nested_group_without_leaves_hold_direct_children(
    outer: GenotypeDataGroup,
) -> None:
    assert outer.get_children_ids(leaves=False) == ["ds1", "study_3"]


def test_studies_ids_repeat_direct_child_that_is_earlier_leaf(
    overlap: GenotypeDataGroup,
) -> None:
    assert overlap.get_studies_ids() == [
        "overlap", "ds1", "study_1", "study_2", "study_3", "study_1"]


def test_studies_ids_without_leaves_keep_overlap_child(
    overlap: GenotypeDataGroup,
) -> None:
    assert overlap.get_studies_ids(leaves=False) == [
        "overlap", "ds1", "study_3", "study_1"]


def test_children_ids_filter_leaf_that_is_already_listed(
    overlap: GenotypeDataGroup,
) -> None:
    assert overlap.get_children_ids() == ["study_1", "study_2", "study_3"]


def test_children_ids_without_leaves_keep_repeated_child(
    repeated: GenotypeDataGroup,
) -> None:
    assert repeated.get_children_ids(leaves=False) == [
        "study_1", "study_2", "study_1"]


def test_studies_ids_without_leaves_keep_repeated_child(
    repeated: GenotypeDataGroup,
) -> None:
    assert repeated.get_studies_ids(leaves=False) == [
        "repeated", "study_1", "study_2", "study_1"]


def test_children_ids_with_leaves_drop_repeated_child(
    repeated: GenotypeDataGroup,
) -> None:
    assert repeated.get_children_ids() == ["study_1", "study_2"]


def _leaf_ids(group: GenotypeData) -> list[str]:
    return [leaf.study_id for leaf in group.get_leaf_children()]


def test_leaf_children_of_study_is_empty(
    studies: StudiesSetup,
) -> None:
    assert studies.study1.get_leaf_children() == []


def test_leaf_children_of_flat_group_follow_studies_order(
    studies: StudiesSetup,
) -> None:
    assert _leaf_ids(studies.ds1) == ["study_1", "study_2"]


def test_leaf_children_of_nested_group_are_depth_first(
    outer: GenotypeDataGroup,
) -> None:
    assert _leaf_ids(outer) == ["study_1", "study_2", "study_3"]


def test_leaf_children_drop_leaf_after_group_that_holds_it(
    overlap: GenotypeDataGroup,
) -> None:
    assert _leaf_ids(overlap) == ["study_1", "study_2", "study_3"]


def test_leaf_children_drop_group_leaf_seen_before_group(
    studies: StudiesSetup,
) -> None:
    group = setup_dataset(
        "leaf_first", studies.gpf_instance, studies.study2, studies.ds1)

    assert _leaf_ids(group) == ["study_2", "study_1"]


def test_leaf_children_drop_repeated_leaf(
    repeated: GenotypeDataGroup,
) -> None:
    assert _leaf_ids(repeated) == ["study_1", "study_2"]


def test_leaf_children_add_repeated_group_one_time(
    studies: StudiesSetup,
) -> None:
    group = setup_dataset(
        "group_twice", studies.gpf_instance, studies.ds1, studies.ds1)

    assert _leaf_ids(group) == ["study_1", "study_2"]


def test_leaf_children_of_group_of_one_study(
    studies: StudiesSetup,
) -> None:
    group = setup_dataset("single", studies.gpf_instance, studies.study3)

    assert _leaf_ids(group) == ["study_3"]


def test_leaf_children_of_three_levels_hold_deepest_leaves(
    studies: StudiesSetup,
    outer: GenotypeDataGroup,
) -> None:
    top = setup_dataset("top", studies.gpf_instance, outer)

    assert _leaf_ids(top) == ["study_1", "study_2", "study_3"]


def test_leaf_children_return_new_list_of_same_objects(
    studies: StudiesSetup,
) -> None:
    first = studies.ds1.get_leaf_children()
    second = studies.ds1.get_leaf_children()

    assert first is not second
    assert first[0] is studies.study1
    assert second[0] is studies.study1
