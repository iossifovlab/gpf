# pylint: disable=redefined-outer-name,C0114,C0116,protected-access
import logging
import pathlib
from collections.abc import Generator

import pytest
from box import Box

from gpf.gene_profile.db import GeneProfileDB
from gpf.gpf_instance import GPFInstance
from gpf.testing.t4c8_import import t4c8_gpf

LOGGER_NAME = "gpf.gpf_instance.gpf_instance"
LEGACY_MESSAGE = "Using legacy sqlite gpdb!"
STUB_GENE_MODELS = {"AbC": ["x"], "abc": ["y"], "Zed": ["z"]}


@pytest.fixture
def fresh_instance(
    tmp_path: pathlib.Path,
) -> Generator[GPFInstance, None, None]:
    instance = t4c8_gpf(tmp_path)
    yield instance
    instance.shutdown()


@pytest.mark.parametrize(
    ("symbol", "expected_key"),
    [
        ("t4", "t4"),
        ("T4", "t4"),
        ("c8", "c8"),
        ("C8", "c8"),
    ],
)
def test_get_transcript_models_matches_symbol_ignoring_case(
    t4c8_instance: GPFInstance,
    symbol: str,
    expected_key: str,
) -> None:
    key, models = t4c8_instance.get_transcript_models(symbol)

    assert key == expected_key
    assert models is t4c8_instance.gene_models.gene_models[expected_key]
    assert models is not None
    assert len(models) == 1


@pytest.mark.parametrize("symbol", ["nope", "", "t4 "])
def test_get_transcript_models_returns_none_pair_for_unknown_symbol(
    t4c8_instance: GPFInstance,
    symbol: str,
) -> None:
    result = t4c8_instance.get_transcript_models(symbol)

    assert result == (None, None)


def test_get_transcript_models_raises_attribute_error_on_none(
    t4c8_instance: GPFInstance,
) -> None:
    # The test passes None on purpose to pin the unguarded AttributeError,
    # so mypy must accept an argument that the signature does not allow.
    with pytest.raises(AttributeError, match="lower"):
        t4c8_instance.get_transcript_models(None)  # type: ignore[arg-type]


def test_get_transcript_models_first_key_in_dict_order_wins(
    fresh_instance: GPFInstance,
) -> None:
    fresh_instance.__dict__["gene_models"] = Box(
        {"gene_models": STUB_GENE_MODELS})

    result: object = fresh_instance.get_transcript_models("ABC")

    assert result == ("AbC", ["x"])


@pytest.mark.parametrize("symbol", ["zed", "Zed"])
def test_get_transcript_models_returns_key_as_stored(
    fresh_instance: GPFInstance,
    symbol: str,
) -> None:
    fresh_instance.__dict__["gene_models"] = Box(
        {"gene_models": STUB_GENE_MODELS})

    result: object = fresh_instance.get_transcript_models(symbol)

    assert result == ("Zed", ["z"])


def test_get_transcript_models_with_no_gene_models_returns_none_pair(
    fresh_instance: GPFInstance,
) -> None:
    fresh_instance.__dict__["gene_models"] = Box({"gene_models": {}})

    assert fresh_instance.get_transcript_models("t4") == (None, None)


def test_gene_profile_db_without_config_uses_legacy_name(
    fresh_instance: GPFInstance,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dae_dir = pathlib.Path(fresh_instance.dae_dir)

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        gpdb = fresh_instance._gene_profile_db

    assert fresh_instance._gene_profile_config is None
    assert isinstance(gpdb, GeneProfileDB)
    assert gpdb.dbfile == str(dae_dir / "gpdb")
    assert gpdb.configuration == {}
    assert gpdb.gene_sets_categories == {}
    assert (LOGGER_NAME, logging.INFO, LEGACY_MESSAGE) in caplog.record_tuples
    assert not (dae_dir / "gpdb").exists()


def test_gene_profile_db_is_cached(
    fresh_instance: GPFInstance,
) -> None:
    first = fresh_instance._gene_profile_db

    assert fresh_instance._gene_profile_db is first


def test_gene_profile_db_can_be_replaced_by_assignment(
    fresh_instance: GPFInstance,
) -> None:
    replacement = GeneProfileDB(None, "planted")
    fresh_instance._gene_profile_db = replacement

    assert fresh_instance._gene_profile_db is replacement


def test_gene_profile_db_prefers_duckdb_file(
    fresh_instance: GPFInstance,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dae_dir = pathlib.Path(fresh_instance.dae_dir)
    (dae_dir / "gpdb.duckdb").touch()

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        gpdb = fresh_instance._gene_profile_db

    assert gpdb.dbfile == str(dae_dir / "gpdb.duckdb")
    assert LEGACY_MESSAGE not in caplog.messages


def test_gene_profile_db_treats_duckdb_directory_as_missing(
    fresh_instance: GPFInstance,
) -> None:
    dae_dir = pathlib.Path(fresh_instance.dae_dir)
    (dae_dir / "gpdb.duckdb").mkdir()

    gpdb = fresh_instance._gene_profile_db

    assert gpdb.dbfile == str(dae_dir / "gpdb")


def test_gene_profile_db_with_legacy_file_only_uses_legacy_name(
    fresh_instance: GPFInstance,
) -> None:
    dae_dir = pathlib.Path(fresh_instance.dae_dir)
    (dae_dir / "gpdb").touch()

    gpdb = fresh_instance._gene_profile_db

    assert gpdb.dbfile == str(dae_dir / "gpdb")


def test_gene_profile_db_passes_a_copy_of_the_config(
    fresh_instance: GPFInstance,
) -> None:
    config = Box({
        "gene_sets": [{
            "category": "c",
            "sets": [{"collection_id": "col", "set_id": "s"}],
        }],
        "gene_scores": [{"category": "g"}],
        "datasets": {"d": {}},
    })
    fresh_instance.__dict__["_gene_profile_config"] = config

    gpdb = fresh_instance._gene_profile_db

    assert isinstance(gpdb.configuration, dict)
    assert not isinstance(gpdb.configuration, Box)
    assert gpdb.configuration["order"] == ["c_rank", "g", "d"]
    assert gpdb.gene_sets_categories == {"col_s": "c"}
    assert "order" not in config
