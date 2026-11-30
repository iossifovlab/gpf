# pylint: disable=W0621,C0114,C0116,W0212,W0613
from pathlib import Path

import yaml

from gpf.person_sets.person_sets import PersonSetCollection
from gpf.pheno.pheno_data import (
    PhenotypeData,
    PhenotypeGroup,
    PhenotypeStudy,
)
from gpf.pheno.registry import PhenoRegistry


def _set_sizes(pheno: PhenotypeData) -> dict[str, dict[str, int]]:
    return {
        collection_id: {
            set_id: len(person_set)
            for set_id, person_set in collection.person_sets.items()
        }
        for collection_id, collection in pheno.person_set_collections.items()
    }


def _set_persons(
    collection: PersonSetCollection,
) -> dict[str, set[tuple[str, str]]]:
    return {
        set_id: set(person_set.persons)
        for set_id, person_set in collection.person_sets.items()
    }


def test_group_has_the_union_of_the_collection_ids_of_its_children(
    fake_phenotype_group: PhenotypeGroup,
) -> None:
    collections = fake_phenotype_group.person_set_collections

    assert set(collections) == {"phenotype", "status"}


def test_group_collection_combines_only_the_children_with_the_id(
    fake_phenotype_group: PhenotypeGroup,
) -> None:
    sizes = _set_sizes(fake_phenotype_group)

    assert sizes == {
        "phenotype": {"autism": 66, "unaffected": 129},
        "status": {"affected": 66, "unaffected": 129},
    }


def test_group_collection_keeps_the_persons_of_the_child_with_the_id(
    fake_phenotype_group: PhenotypeGroup,
    fake_phenotype_data: PhenotypeStudy,
) -> None:
    combined = fake_phenotype_group.person_set_collections["phenotype"]
    child = fake_phenotype_data.person_set_collections["phenotype"]

    assert _set_persons(combined) == _set_persons(child)


def test_group_collection_uses_the_families_of_the_group(
    fake_phenotype_group: PhenotypeGroup,
) -> None:
    combined = fake_phenotype_group.person_set_collections["phenotype"]

    assert combined.families is fake_phenotype_group.families


def test_group_collection_combines_every_child_with_the_id(
    fake_pheno_db_dir: Path,
    fake_phenotype_data_config: str,
) -> None:
    config = yaml.safe_load(Path(fake_phenotype_data_config).read_text())
    first = PhenotypeStudy(
        "first", str(fake_pheno_db_dir / "fake" / "fake.db"), config=config,
    )
    second = PhenotypeStudy(
        "second", str(fake_pheno_db_dir / "fake2" / "fake2.db"), config=config,
    )
    # The first child holds no unaffected person, so only the second
    # child can place the unaffected persons into the "unaffected" set.
    first.person_set_collections["phenotype"] \
        .person_sets["unaffected"].persons.clear()
    group = PhenotypeGroup(
        "shared_id_group", None, [first, second], add_to_parents=False,
    )

    sizes = _set_sizes(group)

    assert sizes == {
        "phenotype": {"autism": 66, "unaffected": 129},
    }


def test_subgroup_of_a_study_without_config_has_the_default_status(
    fake_pheno_db: PhenoRegistry,
) -> None:
    subgroup = fake_pheno_db.get_phenotype_data("fake_subgroup")

    assert _set_sizes(subgroup) == {
        "status": {"affected": 66, "unaffected": 129},
    }


def test_group_person_set_collections_is_cached(
    fake_phenotype_group: PhenotypeGroup,
) -> None:
    first = fake_phenotype_group.person_set_collections

    second = fake_phenotype_group.person_set_collections

    assert second is first


def test_group_of_children_without_collections_has_no_collections(
    fake_pheno_db_dir: Path,
) -> None:
    study = PhenotypeStudy(
        "fake2", str(fake_pheno_db_dir / "fake2" / "fake2.db"), config=None,
    )
    group = PhenotypeGroup("bare_group", None, [study], add_to_parents=False)

    assert group.person_set_collections == {}


def test_group_with_no_children_has_no_collections() -> None:
    group = PhenotypeGroup("empty_group", None, [], add_to_parents=False)

    assert group.person_set_collections == {}
