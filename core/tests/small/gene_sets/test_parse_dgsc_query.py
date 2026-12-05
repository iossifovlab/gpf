# pylint: disable=W0621,C0114,C0116
"""Pin the behavior of ``parse_dgsc_query``."""

import re
from typing import Any

import pytest

from gpf.gene_sets.denovo_gene_sets_config import (
    DenovoGeneSetsConfig,
    DGSCQuery,
    EffectsCriteria,
    parse_denovo_gene_sets_config,
    parse_dgsc_query,
)

_CONFIG: dict[str, Any] = {
    "enabled": True,
    "selected_person_set_collections": ["phenotype", "status"],
    "standard_criterias": {
        "effect_types": {
            "segments": {
                "LGDs": "LGDs",
                "Missense": "missense",
            },
        },
        "sexes": {
            "segments": {
                "Female": "F",
                "Male": "M",
            },
        },
    },
    "recurrency_criteria": {
        "segments": {
            "Single": {"start": 1, "end": 2},
            "Recurrent": {"start": 2, "end": -1},
        },
    },
    "gene_sets_names": [
        "LGDs",
        "LGDs.Male.Recurrent",
        "Male",
        "LGDs.Missense",
        "Male.Female",
        "Single.Recurrent",
    ],
}


@pytest.fixture
def dgsc_config() -> DenovoGeneSetsConfig:
    config = parse_denovo_gene_sets_config(_CONFIG)
    assert config is not None
    return config


def names(criterias: list[Any]) -> list[str]:
    return [criteria.name for criteria in criterias]


def test_parses_gene_set_id_psc_id_and_person_sets(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("LGDs phenotype:autism,unaffected", dgsc_config)

    assert isinstance(query, DGSCQuery)
    assert query.gene_set_id == "LGDs"
    assert query.psc_id == "phenotype"
    assert query.selected_person_sets == {"autism", "unaffected"}
    assert names(query.effects) == ["LGDs"]
    assert names(query.sex) == ["Female", "Male"]
    assert query.recurrency is None


def test_reads_effect_sex_and_recurrency_segments(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query(
        "LGDs.Male.Recurrent phenotype:autism", dgsc_config)

    assert names(query.effects) == ["LGDs"]
    assert names(query.sex) == ["Male"]
    assert query.recurrency is not None
    assert query.recurrency.name == "Recurrent"


def test_no_effect_segment_falls_back_to_all_effect_types(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("Male phenotype:x", dgsc_config)

    assert names(query.effects) == ["LGDs", "Missense"]
    assert names(query.sex) == ["Male"]


def test_no_sex_segment_falls_back_to_all_sexes(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("LGDs status:x", dgsc_config)

    assert query.psc_id == "status"
    assert names(query.sex) == ["Female", "Male"]


def test_unknown_gene_set_id_raises(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    with pytest.raises(
        ValueError, match=re.escape("Invalid gene set id: Nope"),
    ):
        parse_dgsc_query("Nope phenotype:x", dgsc_config)


def test_unknown_psc_id_raises(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    with pytest.raises(
        ValueError,
        match=re.escape("Invalid person set collection id: nope"),
    ):
        parse_dgsc_query("LGDs nope:x", dgsc_config)


def test_gene_set_id_is_checked_before_psc_id(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    with pytest.raises(
        ValueError, match=re.escape("Invalid gene set id: Nope"),
    ):
        parse_dgsc_query("Nope nope:x", dgsc_config)


def _direct_config() -> DenovoGeneSetsConfig:
    return DenovoGeneSetsConfig(
        enabled=True,
        selected_person_set_collections=["phenotype"],
        effect_types={
            "LGDs": EffectsCriteria(name="LGDs", effects=["LGDs"]),
        },
        sexes={},
        recurrency={},
        gene_sets_ids=["LGDs.Bogus", "Bogus", "", "LGDs"],
    )


@pytest.mark.parametrize(
    "spec", ["LGDs.Bogus phenotype:x", "Bogus phenotype:x"])
def test_unknown_segment_raises(spec: str) -> None:
    with pytest.raises(
        ValueError, match=re.escape("Invalid segment: Bogus"),
    ):
        parse_dgsc_query(spec, _direct_config())


def test_empty_gene_set_id_raises_invalid_empty_segment() -> None:
    with pytest.raises(
        ValueError, match=f"^{re.escape('Invalid segment: ')}$",
    ):
        parse_dgsc_query(" phenotype:x", _direct_config())


def test_empty_sexes_fall_back_to_no_sexes() -> None:
    query = parse_dgsc_query("LGDs phenotype:x", _direct_config())

    assert query.sex == []
    assert names(query.effects) == ["LGDs"]


# Odd behavior, pinned as it is. A fix of each one is a separate issue.


def test_last_effect_segment_wins(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("LGDs.Missense phenotype:x", dgsc_config)

    assert names(query.effects) == ["Missense"]


def test_last_sex_segment_wins(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("Male.Female phenotype:x", dgsc_config)

    assert names(query.sex) == ["Female"]


def test_last_recurrency_segment_wins(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("Single.Recurrent phenotype:x", dgsc_config)

    assert query.recurrency is not None
    assert query.recurrency.name == "Recurrent"


@pytest.mark.parametrize("spec", ["LGDs", "LGDs phenotype"])
def test_missing_separator_raises_unpack_error(
    spec: str, dgsc_config: DenovoGeneSetsConfig,
) -> None:
    with pytest.raises(
        ValueError,
        match=re.escape("not enough values to unpack (expected 2, got 1)"),
    ):
        parse_dgsc_query(spec, dgsc_config)


@pytest.mark.parametrize("spec", [
    "LGDs  phenotype:x",
    "LGDs phenotype:x ",
    " LGDs phenotype:x",
    "LGDs phenotype:a, b",
    "LGDs phenotype:a:b",
])
def test_extra_separator_raises_unpack_error(
    spec: str, dgsc_config: DenovoGeneSetsConfig,
) -> None:
    with pytest.raises(
        ValueError, match=r"^too many values to unpack \(expected 2",
    ):
        parse_dgsc_query(spec, dgsc_config)


def test_empty_person_set_list_gives_empty_name(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("LGDs phenotype:", dgsc_config)

    assert query.selected_person_sets == {""}


def test_empty_and_repeated_person_set_names_stay_in_the_set(
    dgsc_config: DenovoGeneSetsConfig,
) -> None:
    query = parse_dgsc_query("LGDs phenotype:a,a,", dgsc_config)

    assert query.selected_person_sets == {"", "a"}
