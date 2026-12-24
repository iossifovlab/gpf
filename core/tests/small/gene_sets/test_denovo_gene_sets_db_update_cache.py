# pylint: disable=W0621,C0114,C0116,W0212,W0613
# pylint: disable=protected-access
import copy
import logging
from typing import Any

import pytest

from gpf.gene_sets.denovo_gene_sets_config import DenovoGeneSetsConfig
from gpf.gene_sets.denovo_gene_sets_db import DenovoGeneSetsDb
from gpf.gpf_instance.gpf_instance import GPFInstance


@pytest.fixture(scope="module")
def payload(t4c8_instance: GPFInstance) -> dict[str, dict[str, Any]]:
    collections = \
        t4c8_instance.denovo_gene_sets_db._denovo_gene_set_collections
    return {
        study_id: {
            "cache": collection._convert_cache_innermost_types(
                collection.cache, set, list),
            "legend": collection.get_gene_sets_types_legend(),
        }
        for study_id, collection in collections.items()
    }


@pytest.fixture
def db(t4c8_instance: GPFInstance) -> DenovoGeneSetsDb:
    return DenovoGeneSetsDb(t4c8_instance)


def test_update_cache_loads_a_study_with_denovo_gene_sets(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    assert list(db._gene_set_collections_cache) == ["t4c8_study_4"]
    assert list(db._gene_set_configs_cache) == ["t4c8_study_4"]


def test_payload_fixture_holds_the_four_denovo_studies(
    payload: dict[str, dict[str, Any]],
) -> None:
    assert set(payload) == {
        "t4c8_dataset", "t4c8_study_1", "t4c8_study_2", "t4c8_study_4",
    }


def test_update_cache_with_an_empty_dict_leaves_the_caches_empty(
    db: DenovoGeneSetsDb,
) -> None:
    db.update_cache({})

    assert db._gene_set_collections_cache == {}
    assert db._gene_set_configs_cache == {}


def test_update_cache_does_not_load_the_cache_from_disk(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    assert len(db) == 1
    assert db.has_gene_sets()


def test_update_cache_builds_the_collection_of_the_study(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    collection = db._gene_set_collections_cache["t4c8_study_4"]
    assert collection.study_id == "t4c8_study_4"
    assert collection.study_name == "t4c8_study_4"


def test_update_cache_stores_the_config_of_the_collection(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    collection = db._gene_set_collections_cache["t4c8_study_4"]
    config = db._gene_set_configs_cache["t4c8_study_4"]
    assert config is collection.config
    assert isinstance(config, DenovoGeneSetsConfig)


def test_update_cache_turns_the_innermost_lists_into_sets(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    cache = db._gene_set_collections_cache["t4c8_study_4"].cache
    leaf = cache["phenotype"]["autism"]["Missense"]["Female"]["c8"]
    assert leaf == {"f4.1"}
    assert isinstance(leaf, set)


def test_update_cache_shares_the_legend_of_the_payload(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    collection = db._gene_set_collections_cache["t4c8_study_4"]
    assert collection._gene_sets_types_legend \
        is payload["t4c8_study_4"]["legend"]


def test_update_cache_copies_the_cache_of_the_payload(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    collection = db._gene_set_collections_cache["t4c8_study_4"]
    assert collection.cache is not payload["t4c8_study_4"]["cache"]


def test_update_cache_does_not_mutate_the_payload(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    before = copy.deepcopy(payload)

    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    assert payload == before


def test_update_cache_replaces_the_collection_on_a_second_call(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})
    first = db._gene_set_collections_cache["t4c8_study_4"]

    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    assert db._gene_set_collections_cache["t4c8_study_4"] is not first


def test_update_cache_keeps_the_studies_of_earlier_calls(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})

    db.update_cache({"t4c8_study_1": payload["t4c8_study_1"]})

    assert set(db._gene_set_collections_cache) == {
        "t4c8_study_1", "t4c8_study_4",
    }
    assert set(db._gene_set_configs_cache) == {
        "t4c8_study_1", "t4c8_study_4",
    }


def test_update_cache_skips_a_study_without_denovo_gene_sets(
    db: DenovoGeneSetsDb,
) -> None:
    db.update_cache({"t4c8_study_3": {"cache": {}, "legend": {}}})

    assert db._gene_set_collections_cache == {}
    assert db._gene_set_configs_cache == {}


def test_update_cache_logs_a_skipped_study_at_info(
    db: DenovoGeneSetsDb,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(
            logging.INFO, logger="gpf.gene_sets.denovo_gene_sets_db"):
        db.update_cache({"t4c8_study_3": {"cache": {}, "legend": {}}})

    assert (
        "gpf.gene_sets.denovo_gene_sets_db",
        logging.INFO,
        "no denovo gene sets defined for t4c8_study_3",
    ) in caplog.record_tuples


def test_update_cache_does_not_read_the_value_of_a_skipped_study(
    db: DenovoGeneSetsDb,
) -> None:
    db.update_cache({"t4c8_study_3": {}})

    assert db._gene_set_collections_cache == {}


def test_next_read_after_an_all_skipped_update_loads_from_disk(
    db: DenovoGeneSetsDb,
) -> None:
    db.update_cache({"t4c8_study_3": {}})

    collections = db._denovo_gene_set_collections

    assert set(collections) == {
        "t4c8_dataset", "t4c8_study_1", "t4c8_study_2", "t4c8_study_4",
    }


def test_update_cache_skips_one_study_and_keeps_the_next(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    db.update_cache({
        "t4c8_study_3": {},
        "t4c8_study_4": payload["t4c8_study_4"],
    })

    assert list(db._gene_set_collections_cache) == ["t4c8_study_4"]
    assert list(db._gene_set_configs_cache) == ["t4c8_study_4"]


def test_a_skipped_study_keeps_an_older_entry_of_the_same_id(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db.update_cache({"t4c8_study_4": payload["t4c8_study_4"]})
    older = db._gene_set_collections_cache["t4c8_study_4"]
    monkeypatch.setattr(
        "gpf.gene_sets.denovo_gene_sets_db"
        ".parse_denovo_gene_sets_study_config",
        lambda *_args, **_kwargs: None,
    )

    db.update_cache({"t4c8_study_4": {}})

    assert db._gene_set_collections_cache["t4c8_study_4"] is older


def test_update_cache_raises_on_an_unknown_study_id(
    db: DenovoGeneSetsDb,
) -> None:
    with pytest.raises(AssertionError, match=r"^nope$"):
        db.update_cache({"nope": {}})


def test_update_cache_keeps_the_studies_before_an_unknown_id(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    with pytest.raises(AssertionError):
        db.update_cache({
            "t4c8_study_4": payload["t4c8_study_4"],
            "nope": {},
        })

    assert list(db._gene_set_collections_cache) == ["t4c8_study_4"]
    assert list(db._gene_set_configs_cache) == ["t4c8_study_4"]


def test_update_cache_raises_on_a_value_without_a_cache_key(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    value = {"legend": payload["t4c8_study_4"]["legend"]}

    with pytest.raises(KeyError, match="'cache'"):
        db.update_cache({"t4c8_study_4": value})


def test_update_cache_raises_on_a_value_without_a_legend_key(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    value = {"cache": payload["t4c8_study_4"]["cache"]}

    with pytest.raises(KeyError, match="'legend'"):
        db.update_cache({"t4c8_study_4": value})


def test_update_cache_rejects_a_none_legend(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
) -> None:
    value = {"cache": payload["t4c8_study_4"]["cache"], "legend": None}

    with pytest.raises(ValueError, match=r"\bt4c8_study_4\b"):
        db.update_cache({"t4c8_study_4": value})


@pytest.mark.parametrize("rejected_id", [
    "t4c8_study_2",
    pytest.param("t4c8_study_3", id="t4c8_study_3-no-denovo-config"),
])
def test_update_cache_keeps_the_caches_when_a_later_legend_is_none(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
    rejected_id: str,
) -> None:
    db.update_cache({"t4c8_study_1": payload["t4c8_study_1"]})
    collections = dict(db._gene_set_collections_cache)
    configs = dict(db._gene_set_configs_cache)

    with pytest.raises(ValueError, match=rf"\b{rejected_id}\b"):
        db.update_cache({
            "t4c8_study_4": payload["t4c8_study_4"],
            rejected_id: {"cache": {}, "legend": None},
        })

    assert db._gene_set_collections_cache == collections
    assert db._gene_set_configs_cache == configs


def test_update_cache_serves_the_same_gene_set_as_the_instance(
    db: DenovoGeneSetsDb,
    payload: dict[str, dict[str, Any]],
    t4c8_instance: GPFInstance,
) -> None:
    spec = {"t4c8_study_4": {"phenotype": ["autism", "unaffected"]}}
    db.update_cache(payload)

    gene_set = db.get_gene_set("Missense", spec)

    expected = t4c8_instance.denovo_gene_sets_db.get_gene_set(
        "Missense", spec)
    assert gene_set is not None
    assert expected is not None
    assert gene_set["count"] == 2
    assert gene_set["count"] == expected["count"]
    assert gene_set["syms"] == expected["syms"]
