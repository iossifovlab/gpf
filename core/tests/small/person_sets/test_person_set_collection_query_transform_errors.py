# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
from typing import Any

import pytest

from gpf.pedigrees.families_data import FamiliesData
from gpf.person_sets import (
    PersonSetCollection,
    PSCQuery,
    parse_person_set_collection_config,
)
from gpf.person_sets.person_sets import (
    AttributeQueriesUnsupportedException,
)

LOGGER = "gpf.person_sets.person_sets"


def _build_psc(
    families: FamiliesData,
    config: dict[str, Any],
    **kwargs: Any,
) -> PersonSetCollection:
    psc_config = parse_person_set_collection_config(config)
    return PersonSetCollection.from_families(psc_config, families, **kwargs)


def _single_source_config(
    psc_id: str,
    source: str,
    domain: list[tuple[str, str]],
    from_: str = "pedigree",
) -> dict[str, Any]:
    return {
        "id": psc_id,
        "name": psc_id,
        "sources": [{"from": from_, "source": source}],
        "domain": [
            {"id": ps_id, "name": ps_id, "values": [value], "color": "#111"}
            for ps_id, value in domain
        ],
        "default": {"id": "unknown", "name": "unknown", "color": "#ccc"},
    }


def _pheno_fetcher(
    sources: list[str], person_ids: list[str],
) -> list[dict[str, str]]:
    return [dict.fromkeys(sources, "1")] if person_ids else []


@pytest.fixture
def phenodb_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(
        families_fixture,
        _single_source_config("c", "m", [("a", "1")], from_="phenodb"),
        pheno_fetcher=_pheno_fetcher)


@pytest.fixture
def family_id_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(
        families_fixture,
        _single_source_config("c", "family_id", [("f1", "f1")]))


@pytest.fixture
def prb_only_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(
        families_fixture,
        _single_source_config("c", "role", [("p", "prb")]))


@pytest.fixture
def prb_sib_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(
        families_fixture,
        _single_source_config("c", "role", [("p", "prb"), ("s", "sib")]))


@pytest.fixture
def male_psc(families_fixture: FamiliesData) -> PersonSetCollection:
    return _build_psc(
        families_fixture,
        _single_source_config("c", "sex", [("m", "M")]))


def test_psc_id_mismatch_is_checked_before_sources(
    phenodb_psc: PersonSetCollection,
) -> None:
    with pytest.raises(
        ValueError,
        match="Query for PersonSetCollection other on PersonSetCollection c",
    ):
        phenodb_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("other", {"a"}))


def test_phenodb_source_is_unsupported(
    phenodb_psc: PersonSetCollection,
) -> None:
    with pytest.raises(
        AttributeQueriesUnsupportedException,
        match="Cannot create attribute queries for fields that are not "
              "from the pedigree!",
    ):
        phenodb_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("c", {"a"}))


def test_unsupported_pedigree_field_is_logged(
    family_id_psc: PersonSetCollection,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = family_id_psc._pedigree_query_has_unsupported_fields()

    assert result is True
    assert "queries over pedigree field <{'family_id'}> are not supported" \
        in caplog.messages


def test_unsupported_pedigree_field_raises(
    family_id_psc: PersonSetCollection,
) -> None:
    with pytest.raises(
        AttributeQueriesUnsupportedException,
        match="Cannot create attribute query for invalid pedigree fields!",
    ):
        family_id_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("c", {"f1"}))


def test_default_check_runs_before_field_check(
    family_id_psc: PersonSetCollection,
) -> None:
    with pytest.raises(
        AttributeQueriesUnsupportedException,
        match="Attribute queries not supported for the default person set!",
    ):
        family_id_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("c", {"unknown"}))


def test_all_sets_with_empty_default_needs_no_filter(
    status_psc: PersonSetCollection,
) -> None:
    query = PSCQuery("status", {"affected", "unaffected", "unspecified"})

    assert status_psc.transform_ps_query_to_attribute_queries(query) == {}


def test_naming_the_empty_default_raises(
    status_psc: PersonSetCollection,
) -> None:
    query = PSCQuery(
        "status", {"affected", "unaffected", "unspecified", "unknown"})

    with pytest.raises(
        AttributeQueriesUnsupportedException,
        match="Attribute queries not supported for the default person set!",
    ):
        status_psc.transform_ps_query_to_attribute_queries(query)


def test_all_sets_with_default_that_holds_persons_raises(
    prb_only_psc: PersonSetCollection,
) -> None:
    assert len(prb_only_psc.default.persons) > 0

    with pytest.raises(
        AttributeQueriesUnsupportedException,
        match="Attribute queries not supported for the default person set!",
    ):
        prb_only_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("c", {"p", "unknown"}))


def test_unknown_person_set_is_dropped_and_logged(
    status_psc: PersonSetCollection,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        result = status_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("status", {"affected", "zzz"}))

    assert result == {"affected_statuses": "any([affected])"}
    assert any(
        "unknown person sets" in message and "zzz" in message
        for message in caplog.messages)


@pytest.mark.parametrize("selected", [{"zzz"}, set()])
def test_no_valid_person_set_raises_value_error(
    status_psc: PersonSetCollection,
    selected: set[str],
) -> None:
    with pytest.raises(
        ValueError,
        match=r"Selected person sets \(set\(\)\) in the query do not match "
              r"any person set in the collection!",
    ):
        status_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("status", selected))


def test_role_collection_maps_to_roles(
    prb_sib_psc: PersonSetCollection,
) -> None:
    result = prb_sib_psc.transform_ps_query_to_attribute_queries(
        PSCQuery("c", {"s", "p"}))

    assert result == {"roles": "any([prb,sib])"}


def test_sex_collection_maps_to_sexes(male_psc: PersonSetCollection) -> None:
    result = male_psc.transform_ps_query_to_attribute_queries(
        PSCQuery("c", {"m"}))

    assert result == {"sexes": "any([M])"}


def test_one_multi_valued_field_is_supported(
    status_sex_psc: PersonSetCollection,
) -> None:
    result = status_sex_psc.transform_ps_query_to_attribute_queries(
        PSCQuery("status_sex", {"affected_male", "affected_female"}))

    assert result == {
        "affected_statuses": "any([affected])",
        "sexes": "any([F,M])",
    }


def test_two_multi_valued_fields_raise(
    status_sex_psc: PersonSetCollection,
) -> None:
    with pytest.raises(
        AttributeQueriesUnsupportedException,
        match="Cannot create attribute queries for person sets containing "
              "values which differ in more than 1 source!",
    ):
        status_sex_psc.transform_ps_query_to_attribute_queries(
            PSCQuery("status_sex", {"affected_female", "unaffected_male"}))
