# pylint: disable=W0621,C0114,C0116,W0212,W0613
from collections import defaultdict
from typing import Any

import pytest

from gpf.pedigrees.families_data import FamiliesData
from gpf.person_sets import (
    PersonSetCollection,
    parse_person_set_collection_config,
)
from gpf.person_sets.person_sets import PersonSetConfig


def _build_psc(
    families: FamiliesData,
    config: dict[str, Any],
    **kwargs: Any,
) -> PersonSetCollection:
    psc_config = parse_person_set_collection_config(config)
    return PersonSetCollection.from_families(psc_config, families, **kwargs)


def _pheno_fetcher(
    sources: list[str], person_ids: list[str],
) -> list[dict[str, str]]:
    return [dict.fromkeys(sources, "1")] if person_ids else []


@pytest.fixture
def family_id_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(families_fixture, {
        "id": "fam",
        "name": "Family",
        "sources": [{"from": "pedigree", "source": "family_id"}],
        "domain": [
            {"id": "f1", "name": "F1", "values": ["f1"], "color": "#111"},
        ],
        "default": {"id": "unknown", "name": "unknown", "color": "#ccc"},
    })


@pytest.fixture
def prb_only_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(families_fixture, {
        "id": "role",
        "name": "Role",
        "sources": [{"from": "pedigree", "source": "role"}],
        "domain": [
            {"id": "p", "name": "P", "values": ["prb"], "color": "#111"},
        ],
        "default": {"id": "unknown", "name": "unknown", "color": "#ccc"},
    })


@pytest.fixture
def phenodb_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(families_fixture, {
        "id": "pheno",
        "name": "Pheno",
        "sources": [{"from": "phenodb", "source": "m"}],
        "domain": [
            {"id": "a", "name": "A", "values": ["1"], "color": "#111"},
        ],
        "default": {"id": "unknown", "name": "unknown", "color": "#ccc"},
    }, pheno_fetcher=_pheno_fetcher)


def test_all_values_of_single_source_collection(
    status_psc: PersonSetCollection,
) -> None:
    result = status_psc._pedigree_query_all_values()

    assert isinstance(result, defaultdict)
    assert result == {"status": ["affected", "unaffected", "unspecified"]}


def test_all_values_of_two_source_collection(
    status_sex_psc: PersonSetCollection,
) -> None:
    result = status_sex_psc._pedigree_query_all_values()

    assert result == {
        "status": ["affected", "affected", "unaffected", "unaffected"],
        "sex": ["M", "F", "M", "F"],
    }


def test_all_values_of_family_id_collection(
    family_id_psc: PersonSetCollection,
) -> None:
    assert family_id_psc._pedigree_query_all_values() == {"family_id": ["f1"]}


def test_all_values_zip_is_strict(status_psc: PersonSetCollection) -> None:
    status_psc.config.domain.append(PersonSetConfig(
        id="two", name="two", values=("affected", "M"), color="#000"))

    with pytest.raises(ValueError, match="zip"):
        status_psc._pedigree_query_all_values()


def test_config_json_of_collection_with_empty_default(
    status_psc: PersonSetCollection,
) -> None:
    assert "unknown" not in status_psc.person_sets

    result = status_psc.config_json()

    assert result == {
        "id": "status",
        "name": "Affected Status",
        "sources": [{"from": "pedigree", "source": "status"}],
        "domain": [
            {"id": "affected", "name": "affected",
             "values": ("affected",), "color": "#ff2121"},
            {"id": "unaffected", "name": "unaffected",
             "values": ("unaffected",), "color": "#ffffff"},
            {"id": "unspecified", "name": "unspecified",
             "values": ("unspecified",), "color": "#aaaaaa"},
        ],
        "default": {"id": "unknown", "name": "unknown", "color": "#cccccc"},
    }


def test_config_json_values_are_tuples(
    status_psc: PersonSetCollection,
) -> None:
    result = status_psc.config_json()

    assert all(isinstance(d["values"], tuple) for d in result["domain"])


def test_config_json_skips_default_that_holds_persons(
    prb_only_psc: PersonSetCollection,
) -> None:
    assert set(prb_only_psc.person_sets) == {"p", "unknown"}
    assert len(prb_only_psc.person_sets["unknown"]) > 0

    result = prb_only_psc.config_json()

    assert [d["id"] for d in result["domain"]] == ["p"]
    assert result["default"] == {
        "id": "unknown", "name": "unknown", "color": "#ccc"}


def test_config_json_is_stable_across_calls(
    status_sex_psc: PersonSetCollection,
) -> None:
    assert status_sex_psc.config_json() == status_sex_psc.config_json()


def test_config_json_lists_phenodb_sources(
    phenodb_psc: PersonSetCollection,
) -> None:
    assert not phenodb_psc.is_pedigree_only()

    result = phenodb_psc.config_json()

    assert result["sources"] == [{"from": "phenodb", "source": "m"}]
