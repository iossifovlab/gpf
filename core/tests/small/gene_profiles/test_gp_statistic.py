# pylint: disable=protected-access,C0114,C0116
import copy
import json
from typing import Any

import pytest

from gpf.gene_profile.statistic import GPStatistic


def _statistic(
    gene_scores: dict | None = None,
    variant_counts: dict | None = None,
) -> GPStatistic:
    return GPStatistic("CHD8", ["a_b"], gene_scores or {}, variant_counts or {})


@pytest.mark.parametrize(
    "gene_scores, expected",
    [
        pytest.param({}, [], id="empty"),
        pytest.param(
            {"c1": {}},
            [{"id": "c1", "scores": []}],
            id="category-without-scores-stays",
        ),
        pytest.param(
            {
                "protection_scores": {
                    "RVIS": {"value": -2.34, "format": "%s"},
                    "SFARI": {"value": 1, "format": "%d"},
                },
                "autism": {"X": {"value": None, "format": "%s"}},
            },
            [
                {
                    "id": "protection_scores",
                    "scores": [
                        {"id": "RVIS", "value": -2.34, "format": "%s"},
                        {"id": "SFARI", "value": 1, "format": "%d"},
                    ],
                },
                {
                    "id": "autism",
                    "scores": [{"id": "X", "value": None, "format": "%s"}],
                },
            ],
            id="two-categories-several-scores",
        ),
        pytest.param(
            {"c": {"A": {"id": "zz", "value": 3}}},
            [{"id": "c", "scores": [{"id": "zz", "value": 3}]}],
            id="score-id-key-overrides-score-id",
        ),
    ],
)
def test_scores_to_json(
    gene_scores: dict[str, Any], expected: list[dict[str, Any]],
) -> None:
    result = _statistic(gene_scores=gene_scores)._scores_to_json()

    assert result == expected


def test_scores_to_json_keeps_input_order() -> None:
    gene_scores = {
        "zeta": {"b": {"value": 1}, "a": {"value": 2}},
        "alpha": {"y": {"value": 3}},
    }

    result = _statistic(gene_scores=gene_scores)._scores_to_json()

    assert [c["id"] for c in result] == ["zeta", "alpha"]
    assert [s["id"] for s in result[0]["scores"]] == ["b", "a"]


@pytest.mark.parametrize(
    "score, error",
    [
        pytest.param(5, "'int' object is not a mapping", id="int"),
        pytest.param(None, "'NoneType' object is not a mapping", id="none"),
        pytest.param([1], "'list' object is not a mapping", id="list"),
    ],
)
def test_scores_to_json_score_not_a_mapping_raises_type_error(
    score: Any, error: str,
) -> None:
    statistic = _statistic(gene_scores={"c": {"A": score}})

    with pytest.raises(TypeError, match=error):
        statistic._scores_to_json()


def test_scores_to_json_category_not_a_mapping_raises_attribute_error(
) -> None:
    statistic = _statistic(gene_scores={"c": ["A"]})

    with pytest.raises(
        AttributeError, match="'list' object has no attribute 'items'",
    ):
        statistic._scores_to_json()


def test_scores_to_json_leaves_input_unchanged() -> None:
    gene_scores = {
        "c1": {"A": {"value": 1, "format": "%d"}},
        "c2": {"B": {"value": 2.5, "format": "%s"}},
    }
    original = copy.deepcopy(gene_scores)
    statistic = _statistic(gene_scores=gene_scores)

    result = statistic._scores_to_json()
    result[0]["scores"][0]["value"] = 99
    result[0]["scores"].append({"id": "new"})
    result.append({"id": "c3", "scores": []})

    assert gene_scores == original


@pytest.mark.parametrize(
    "variant_counts, expected",
    [
        pytest.param({}, [], id="empty"),
        pytest.param(
            {"st": {}},
            [{"id": "st", "personSets": []}],
            id="study-without-person-sets-stays",
        ),
        pytest.param(
            {
                "st1": {
                    "ps1": {
                        "missense": {"count": 1, "rate": 0.5},
                        "lgds": {"count": 2, "rate": None},
                    },
                    "ps2": {},
                },
                "st2": {},
            },
            [
                {
                    "id": "st1",
                    "personSets": [
                        {
                            "id": "ps1",
                            "effectTypes": [
                                {
                                    "id": "missense",
                                    "value": {"count": 1, "rate": 0.5},
                                },
                                {
                                    "id": "lgds",
                                    "value": {"count": 2, "rate": None},
                                },
                            ],
                        },
                        {"id": "ps2", "effectTypes": []},
                    ],
                },
                {"id": "st2", "personSets": []},
            ],
            id="two-studies-several-person-sets",
        ),
        pytest.param(
            {"st": {"ps": {"e": 3}}},
            [{
                "id": "st",
                "personSets": [
                    {"id": "ps", "effectTypes": [{"id": "e", "value": 3}]},
                ],
            }],
            id="plain-value-passes-through",
        ),
    ],
)
def test_variant_counts_to_json(
    variant_counts: dict[str, Any], expected: list[dict[str, Any]],
) -> None:
    result = _statistic(
        variant_counts=variant_counts)._variant_counts_to_json()

    assert result == expected


def test_variant_counts_to_json_value_is_the_input_object() -> None:
    missense = {"count": 1, "rate": 0.5}
    statistic = _statistic(
        variant_counts={"st": {"ps": {"missense": missense}}})

    result = statistic._variant_counts_to_json()

    assert result[0]["personSets"][0]["effectTypes"][0]["value"] is missense


def test_variant_counts_to_json_keeps_input_order() -> None:
    variant_counts = {
        "zeta": {"q": {"z": 1, "a": 2}, "b": {}},
        "alpha": {},
    }

    result = _statistic(
        variant_counts=variant_counts)._variant_counts_to_json()

    assert [s["id"] for s in result] == ["zeta", "alpha"]
    person_sets = result[0]["personSets"]
    assert [p["id"] for p in person_sets] == ["q", "b"]
    assert [e["id"] for e in person_sets[0]["effectTypes"]] == ["z", "a"]


@pytest.mark.parametrize(
    "variant_counts, error",
    [
        pytest.param(
            {"st": {"ps": 5}},
            "'int' object has no attribute 'items'",
            id="person-set-int",
        ),
        pytest.param(
            {"st": None},
            "'NoneType' object has no attribute 'items'",
            id="study-none",
        ),
    ],
)
def test_variant_counts_to_json_level_not_a_mapping_raises_attribute_error(
    variant_counts: dict[str, Any], error: str,
) -> None:
    statistic = _statistic(variant_counts=variant_counts)

    with pytest.raises(AttributeError, match=error):
        statistic._variant_counts_to_json()


def test_to_json_with_realistic_input() -> None:
    gene_scores = {
        "protection_scores": {
            "RVIS": {"value": -2.34, "format": "%s"},
            "SFARI gene score": {"value": 1, "format": "%d"},
        },
        "autism_scores": {"pLI": {"value": None, "format": "%.3f"}},
    }
    variant_counts = {
        "iossifov_2014": {
            "autism": {
                "missense": {"count": 3, "rate": 1.5},
                "lgds": {"count": 1, "rate": 0.5},
            },
            "unaffected": {
                "missense": {"count": 0, "rate": 0.0},
                "lgds": {"count": 0, "rate": 0.0},
            },
        },
    }
    statistic = GPStatistic(
        "CHD8", ["main_SFARI_ALL", "main_FMRP"],
        gene_scores, variant_counts,
    )

    result = statistic.to_json()

    assert result == {
        "geneSymbol": "CHD8",
        "geneSets": ["main_SFARI_ALL", "main_FMRP"],
        "geneScores": [
            {
                "id": "protection_scores",
                "scores": [
                    {"id": "RVIS", "value": -2.34, "format": "%s"},
                    {"id": "SFARI gene score", "value": 1, "format": "%d"},
                ],
            },
            {
                "id": "autism_scores",
                "scores": [{"id": "pLI", "value": None, "format": "%.3f"}],
            },
        ],
        "studies": [
            {
                "id": "iossifov_2014",
                "personSets": [
                    {
                        "id": "autism",
                        "effectTypes": [
                            {
                                "id": "missense",
                                "value": {"count": 3, "rate": 1.5},
                            },
                            {
                                "id": "lgds",
                                "value": {"count": 1, "rate": 0.5},
                            },
                        ],
                    },
                    {
                        "id": "unaffected",
                        "effectTypes": [
                            {
                                "id": "missense",
                                "value": {"count": 0, "rate": 0.0},
                            },
                            {
                                "id": "lgds",
                                "value": {"count": 0, "rate": 0.0},
                            },
                        ],
                    },
                ],
            },
        ],
    }
    assert json.loads(json.dumps(result)) == result
