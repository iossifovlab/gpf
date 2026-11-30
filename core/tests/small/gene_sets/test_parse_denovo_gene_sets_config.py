# pylint: disable=C0114,C0116
"""Pin the behavior of ``parse_denovo_gene_sets_config``."""

import copy
import os
from typing import Any

import pydantic
import pytest

from gpf.gene_sets.denovo_gene_sets_config import (
    DenovoGeneSetsConfig,
    EffectsCriteria,
    RecurrentCriteria,
    SexesCriteria,
    SingleCriteria,
    TripleCriteria,
    parse_denovo_gene_sets_config,
    parse_denovo_gene_sets_study_config,
)
from gpf.variants.attributes import Sex

_BASE_CONFIG: dict[str, Any] = {
    "enabled": True,
    "selected_person_set_collections": ["phenotype"],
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
            "Triple": {"start": 3, "end": -1},
        },
    },
    "gene_sets_names": [
        "LGDs",
        "LGDs.Male",
        "Missense.Female.Recurrent",
    ],
}


# The effect types of the LGDs group, in their order under PYTHONHASHSEED=0.
_LGDS_EFFECTS = [
    "nonsense",
    "splice-site",
    "no-frame-shift-newStop",
    "frame-shift",
]


def make_config(**changes: Any) -> dict[str, Any]:
    """Return a deep copy of the base config with the given changes.

    A change with the value ``None`` removes the key.
    """
    config = copy.deepcopy(_BASE_CONFIG)
    for key, value in changes.items():
        if value is None:
            config.pop(key, None)
        else:
            config[key] = value
    return config


def parse(
    config: dict[str, Any], **kwargs: Any,
) -> DenovoGeneSetsConfig:
    result = parse_denovo_gene_sets_config(config, **kwargs)
    assert result is not None
    return result


# enabled


def test_full_config_is_parsed() -> None:
    result = parse(make_config())

    assert result == DenovoGeneSetsConfig(
        enabled=True,
        selected_person_set_collections=["phenotype"],
        effect_types={
            "LGDs": EffectsCriteria(name="LGDs", effects=["LGDs"]),
            "Missense": EffectsCriteria(
                name="Missense", effects=["missense"]),
        },
        sexes={
            "Female": SexesCriteria(name="Female", sexes=[Sex.F]),
            "Male": SexesCriteria(name="Male", sexes=[Sex.M]),
        },
        recurrency={
            "Single": SingleCriteria(name="Single", start=1, end=2),
            "Recurrent": RecurrentCriteria(
                name="Recurrent", start=2, end=-1),
            "Triple": TripleCriteria(name="Triple", start=3, end=-1),
        },
        gene_sets_ids=["LGDs", "LGDs.Male", "Missense.Female.Recurrent"],
    )


def test_missing_enabled_without_denovo_returns_none() -> None:
    assert parse_denovo_gene_sets_config(make_config(enabled=None)) is None


def test_missing_enabled_with_denovo_is_enabled() -> None:
    result = parse(make_config(enabled=None), has_denovo=True)

    assert result.enabled is True


def test_explicit_false_enabled_with_denovo_returns_none() -> None:
    result = parse_denovo_gene_sets_config(
        make_config(enabled=False), has_denovo=True)

    assert result is None


def test_empty_config_without_denovo_returns_none() -> None:
    assert parse_denovo_gene_sets_config({}) is None


def test_truthy_non_bool_enabled_is_converted_by_pydantic() -> None:
    result = parse(make_config(enabled="yes"))

    assert result.enabled is True


def test_unreadable_enabled_raises_validation_error() -> None:
    with pytest.raises(pydantic.ValidationError, match="enabled"):
        parse_denovo_gene_sets_config(make_config(enabled="maybe"))


def test_unreadable_enabled_is_checked_after_gene_sets_names() -> None:
    config = make_config(enabled="maybe", gene_sets_names=[])

    with pytest.raises(
        ValueError,
        match="No gene sets ids defined in denovo gene sets config",
    ):
        parse_denovo_gene_sets_config(config)


# selected person set collections


def test_config_person_set_collections_win_over_study() -> None:
    result = parse(
        make_config(),
        study_person_set_collections={
            "selected_person_set_collections": ["status"],
        },
    )

    assert result.selected_person_set_collections == ["phenotype"]


def test_missing_person_set_collections_fall_back_to_study() -> None:
    result = parse(
        make_config(selected_person_set_collections=None),
        study_person_set_collections={
            "selected_person_set_collections": ["status", "phenotype"],
        },
    )

    assert result.selected_person_set_collections == ["status", "phenotype"]


def test_empty_person_set_collections_fall_back_to_study() -> None:
    result = parse(
        make_config(selected_person_set_collections=[]),
        study_person_set_collections={
            "selected_person_set_collections": ["status"],
        },
    )

    assert result.selected_person_set_collections == ["status"]


def test_no_person_set_collections_and_no_study_raises() -> None:
    config = make_config(selected_person_set_collections=None)

    with pytest.raises(
        ValueError, match="No person set collections selected",
    ):
        parse_denovo_gene_sets_config(config)


def test_no_person_set_collections_in_study_section_raises() -> None:
    config = make_config(selected_person_set_collections=None)

    with pytest.raises(
        ValueError, match="No person set collections selected",
    ):
        parse_denovo_gene_sets_config(
            config, study_person_set_collections={"other": ["status"]})


def test_empty_person_set_collections_in_study_raises() -> None:
    config = make_config(selected_person_set_collections=[])

    with pytest.raises(
        ValueError, match="No person set collections selected",
    ):
        parse_denovo_gene_sets_config(
            config,
            study_person_set_collections={
                "selected_person_set_collections": [],
            },
        )


def test_study_fallback_reads_the_person_set_collections_section() -> None:
    study_config = {
        "denovo_gene_sets": make_config(selected_person_set_collections=None),
        "selected_person_set_collections": ["top_level"],
        "person_set_collections": {
            "selected_person_set_collections": ["status"],
        },
    }

    result = parse_denovo_gene_sets_study_config(study_config)

    assert result is not None
    assert result.selected_person_set_collections == ["status"]


def test_study_top_level_person_set_collections_are_ignored() -> None:
    study_config = {
        "denovo_gene_sets": make_config(selected_person_set_collections=None),
        "selected_person_set_collections": ["top_level"],
    }

    with pytest.raises(
        ValueError, match="No person set collections selected",
    ):
        parse_denovo_gene_sets_study_config(study_config)


# selected standard criterias values


def test_default_selected_criterias_are_effect_types_and_sexes() -> None:
    result = parse(make_config(selected_starndard_criterias_values=None))

    assert set(result.effect_types) == {"LGDs", "Missense"}
    assert set(result.sexes) == {"Female", "Male"}


def test_empty_selected_criterias_raises() -> None:
    config = make_config(selected_starndard_criterias_values=[])

    with pytest.raises(
        ValueError, match="No standard criterias values selected",
    ):
        parse_denovo_gene_sets_config(config)


def test_invalid_selected_criteria_raises() -> None:
    config = make_config(
        selected_starndard_criterias_values=["effect_types", "recurrency"])

    with pytest.raises(
        ValueError, match="Invalid standard criteria: recurrency",
    ):
        parse_denovo_gene_sets_config(config)


def test_missing_standard_criterias_raises() -> None:
    config = make_config(standard_criterias=None)

    with pytest.raises(ValueError, match="No standard criterias defined"):
        parse_denovo_gene_sets_config(config)


def test_empty_standard_criterias_raises() -> None:
    config = make_config(standard_criterias={})

    with pytest.raises(ValueError, match="No standard criterias defined"):
        parse_denovo_gene_sets_config(config)


def test_selected_criteria_not_defined_raises() -> None:
    config = make_config()
    del config["standard_criterias"]["sexes"]

    with pytest.raises(
        ValueError, match="Standard criteria sexes not defined",
    ):
        parse_denovo_gene_sets_config(config)


def test_only_effect_types_selected_leaves_sexes_empty() -> None:
    config = make_config(
        selected_starndard_criterias_values=["effect_types"],
        gene_sets_names=["LGDs", "Missense.Recurrent"],
    )

    result = parse(config)

    assert set(result.effect_types) == {"LGDs", "Missense"}
    assert result.sexes == {}


def test_only_effect_types_selected_rejects_a_sex_gene_set_name() -> None:
    config = make_config(
        selected_starndard_criterias_values=["effect_types"],
        gene_sets_names=["LGDs.Male"],
    )

    with pytest.raises(
        ValueError,
        match=r"Invalid gene set name: LGDs\.Male; bad segement: Male",
    ):
        parse_denovo_gene_sets_config(config)


def test_only_sexes_selected_leaves_effect_types_empty() -> None:
    config = make_config(
        selected_starndard_criterias_values=["sexes"],
        gene_sets_names=["Male", "Female.Single"],
    )

    result = parse(config)

    assert result.effect_types == {}
    assert set(result.sexes) == {"Female", "Male"}


def test_unselected_criteria_is_not_parsed() -> None:
    config = make_config(
        selected_starndard_criterias_values=["effect_types"],
        gene_sets_names=["LGDs"],
    )
    config["standard_criterias"]["sexes"] = {"segments": {"Bad": "X"}}

    result = parse(config)

    assert result.sexes == {}


# criteria segments


def test_effect_type_group_is_expanded() -> None:
    result = parse(make_config())

    assert sorted(result.effect_types["LGDs"].effects) == sorted(
        _LGDS_EFFECTS)
    assert result.effect_types["Missense"].effects == ["missense"]


@pytest.mark.skipif(
    os.environ.get("PYTHONHASHSEED") != "0",
    reason="the order of the expanded effects depends on PYTHONHASHSEED",
)
def test_effect_type_group_order_under_hash_seed_zero() -> None:
    result = parse(make_config())

    assert result.effect_types["LGDs"].effects == _LGDS_EFFECTS


def test_sex_names_are_parsed() -> None:
    config = make_config(gene_sets_names=["LGDs"])
    config["standard_criterias"]["sexes"]["segments"] = {
        "Female": "female",
        "Male": "1",
        "Unspecified": "U",
    }

    result = parse(config)

    assert {
        name: criteria.sexes for name, criteria in result.sexes.items()
    } == {
        "Female": [Sex.F],
        "Male": [Sex.M],
        "Unspecified": [Sex.U],
    }


def test_effect_types_without_segments_raises_key_error() -> None:
    config = make_config()
    config["standard_criterias"]["effect_types"] = {"other": {}}

    with pytest.raises(KeyError, match="segments"):
        parse_denovo_gene_sets_config(config)


def test_sexes_without_segments_raises_key_error() -> None:
    config = make_config()
    config["standard_criterias"]["sexes"] = {"other": {}}

    with pytest.raises(KeyError, match="segments"):
        parse_denovo_gene_sets_config(config)


def test_invalid_effect_type_raises() -> None:
    config = make_config()
    config["standard_criterias"]["effect_types"]["segments"]["Bad"] = "bad"

    with pytest.raises(ValueError, match="Invalid effect type: bad"):
        parse_denovo_gene_sets_config(config)


def test_unknown_sex_name_raises() -> None:
    config = make_config()
    config["standard_criterias"]["sexes"]["segments"]["Bad"] = "X"

    with pytest.raises(ValueError, match="unexpected sex name: x"):
        parse_denovo_gene_sets_config(config)


def test_missing_recurrency_criteria_gives_empty_recurrency() -> None:
    config = make_config(
        recurrency_criteria=None, gene_sets_names=["LGDs.Male"])

    result = parse(config)

    assert result.recurrency == {}


def test_empty_recurrency_criteria_gives_empty_recurrency() -> None:
    config = make_config(
        recurrency_criteria={}, gene_sets_names=["LGDs.Male"])

    result = parse(config)

    assert result.recurrency == {}


def test_recurrency_without_segments_raises_key_error() -> None:
    config = make_config(recurrency_criteria={"other": {}})

    with pytest.raises(KeyError, match="segments"):
        parse_denovo_gene_sets_config(config)


def test_recurrency_segment_without_start_raises_key_error() -> None:
    config = make_config()
    del config["recurrency_criteria"]["segments"]["Single"]["start"]

    with pytest.raises(KeyError, match="start"):
        parse_denovo_gene_sets_config(config)


def test_recurrency_segment_without_end_raises_key_error() -> None:
    config = make_config()
    del config["recurrency_criteria"]["segments"]["Triple"]["end"]

    with pytest.raises(KeyError, match="end"):
        parse_denovo_gene_sets_config(config)


def test_invalid_recurrency_name_raises() -> None:
    config = make_config()
    config["recurrency_criteria"]["segments"]["Double"] = {
        "start": 2, "end": 3,
    }

    with pytest.raises(
        ValueError, match="Invalid recurrency criteria: Double",
    ):
        parse_denovo_gene_sets_config(config)


def test_invalid_recurrency_start_raises_validation_error() -> None:
    config = make_config()
    config["recurrency_criteria"]["segments"]["Single"]["start"] = 5

    with pytest.raises(pydantic.ValidationError, match="start"):
        parse_denovo_gene_sets_config(config)


# gene sets names


def test_invalid_gene_set_name_raises() -> None:
    config = make_config(gene_sets_names=["LGDs", "LGDs.Bad.Male"])

    with pytest.raises(
        ValueError,
        match=r"Invalid gene set name: LGDs\.Bad\.Male; bad segement: Bad",
    ):
        parse_denovo_gene_sets_config(config)


def test_missing_gene_sets_names_raises() -> None:
    config = make_config(gene_sets_names=None)

    with pytest.raises(
        ValueError,
        match="No gene sets ids defined in denovo gene sets config",
    ):
        parse_denovo_gene_sets_config(config)


def test_empty_gene_sets_names_raises() -> None:
    config = make_config(gene_sets_names=[])

    with pytest.raises(
        ValueError,
        match="No gene sets ids defined in denovo gene sets config",
    ):
        parse_denovo_gene_sets_config(config)


# order of the checks


def test_person_set_collections_are_checked_before_criterias() -> None:
    config = make_config(
        selected_person_set_collections=None,
        selected_starndard_criterias_values=["bad"],
    )

    with pytest.raises(
        ValueError, match="No person set collections selected",
    ):
        parse_denovo_gene_sets_config(config)


def test_invalid_criteria_is_checked_before_standard_criterias() -> None:
    config = make_config(
        selected_starndard_criterias_values=["bad"],
        standard_criterias=None,
    )

    with pytest.raises(ValueError, match="Invalid standard criteria: bad"):
        parse_denovo_gene_sets_config(config)


def test_standard_criterias_are_checked_before_gene_sets_names() -> None:
    config = make_config(standard_criterias=None, gene_sets_names=[])

    with pytest.raises(ValueError, match="No standard criterias defined"):
        parse_denovo_gene_sets_config(config)


def test_criteria_segments_are_parsed_before_gene_sets_names() -> None:
    config = make_config(gene_sets_names=[])
    config["standard_criterias"]["sexes"]["segments"]["Bad"] = "X"

    with pytest.raises(ValueError, match="unexpected sex name: x"):
        parse_denovo_gene_sets_config(config)


def test_effect_types_are_parsed_before_sexes() -> None:
    config = make_config()
    config["standard_criterias"]["effect_types"]["segments"]["Bad"] = "bad"
    config["standard_criterias"]["sexes"]["segments"]["Bad"] = "X"

    with pytest.raises(ValueError, match="Invalid effect type: bad"):
        parse_denovo_gene_sets_config(config)


def test_sexes_are_parsed_before_recurrency() -> None:
    config = make_config()
    config["standard_criterias"]["sexes"]["segments"]["Bad"] = "X"
    config["recurrency_criteria"]["segments"]["Double"] = {
        "start": 2, "end": 3,
    }

    with pytest.raises(ValueError, match="unexpected sex name: x"):
        parse_denovo_gene_sets_config(config)


def test_standard_criterias_are_checked_before_recurrency() -> None:
    config = make_config(standard_criterias=None)
    config["recurrency_criteria"]["segments"]["Double"] = {
        "start": 2, "end": 3,
    }

    with pytest.raises(ValueError, match="No standard criterias defined"):
        parse_denovo_gene_sets_config(config)


def test_gene_set_names_are_checked_before_enabled_conversion() -> None:
    config = make_config(enabled="maybe", gene_sets_names=["Bad"])

    with pytest.raises(
        ValueError, match="Invalid gene set name: Bad; bad segement: Bad",
    ):
        parse_denovo_gene_sets_config(config)
