"""Pin the normalized resource configs of the enrichment backgrounds."""

from typing import Any

import pytest
from gain.genomic_resources.repository_ids import GR_CONF_FILE_NAME
from gain.genomic_resources.resource_config_model import normalize_with_model
from gain.genomic_resources.resource_errors import MalformedResourceError
from gain.genomic_resources.testing import build_inmemory_test_repository
from gain.utils.yaml_utils import parse_yaml
from pydantic import ValidationError

from gpf.enrichment_tool.base_enrichment_background import (
    BaseEnrichmentResourceBackground,
)
from gpf.enrichment_tool.gene_weights_background import (
    GeneWeightsEnrichmentBackground,
)
from gpf.enrichment_tool.samocha_background import SamochaEnrichmentBackground

# Copied verbatim from grr_sfari/enrichment/samocha_background/
# genomic_resource.yaml.
# Escape the whitespace-only line to preserve its four spaces.
SFARI_SAMOCHA_CONFIG = """type: samocha_enrichment_background

filename: background-samocha-et-al.csv.gz


meta:

  summary: |
    SamochaEtAl2014 Enrichment Background Model
\x20\x20\x20\x20
  description: |
    ## SamochaEtAl2014 Enrichment Background Model

    A background model for rates of de novo mutations developed in
    [Samocha KE, et al. A framework for the interpretation of
    de novo mutation in human disease. Nat Genet. 2014](https://pubmed.ncbi.nlm.nih.gov/25086666)."""


@pytest.mark.parametrize("cls, config, expected", [
    pytest.param(
        BaseEnrichmentResourceBackground,
        {"filename": "weights.tsv", "name": "Gene weights"},
        {"filename": "weights.tsv", "name": "Gene weights"},
        id="base-minimal",
    ),
    pytest.param(
        BaseEnrichmentResourceBackground,
        {
            "filename": "weights.tsv", "name": "Gene weights",
            "meta": {
                "description": "Gene weights background",
                "labels": {"build": "hg38"},
            },
        },
        {
            "filename": "weights.tsv", "name": "Gene weights",
            "meta": {
                "description": "Gene weights background",
                "labels": {"build": "hg38"},
            },
        },
        id="base-meta",
    ),
    pytest.param(
        BaseEnrichmentResourceBackground,
        {
            "type": "gene_weights_enrichment_background",
            "filename": "weights.tsv", "name": "Gene weights",
        },
        {
            "type": "gene_weights_enrichment_background",
            "filename": "weights.tsv", "name": "Gene weights",
        },
        id="base-type",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        {"filename": "samocha.csv"},
        {"filename": "samocha.csv"},
        id="samocha-minimal",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        {
            "filename": "samocha.csv",
            "meta": {
                "description": "Samocha background",
                "labels": {"build": "hg19"},
            },
        },
        {
            "filename": "samocha.csv",
            "meta": {
                "description": "Samocha background",
                "labels": {"build": "hg19"},
            },
        },
        id="samocha-meta",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        {
            "type": "samocha_enrichment_background",
            "filename": "samocha.csv",
        },
        {
            "type": "samocha_enrichment_background",
            "filename": "samocha.csv",
        },
        id="samocha-type",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        parse_yaml(SFARI_SAMOCHA_CONFIG),
        parse_yaml(SFARI_SAMOCHA_CONFIG),
        id="samocha-published-sfari",
    ),
])
def test_valid_configs_normalize_to_expected(
    cls: type[BaseEnrichmentResourceBackground],
    config: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    model = cls.resource_config_model
    assert model is not None

    normalized = normalize_with_model(model, config)

    assert normalized == expected


@pytest.mark.parametrize("cls, config", [
    pytest.param(
        BaseEnrichmentResourceBackground, {"name": "Gene weights"},
        id="base-missing-filename",
    ),
    pytest.param(
        BaseEnrichmentResourceBackground,
        {"filename": 42, "name": "Gene weights"},
        id="base-filename-not-string",
    ),
    pytest.param(
        BaseEnrichmentResourceBackground,
        {"filename": "weights.tsv", "name": "Gene weights", "unknown": True},
        id="base-unknown-key",
    ),
    pytest.param(
        BaseEnrichmentResourceBackground,
        {"filename": "weights.tsv", "name": "Gene weights", "meta": "text"},
        id="base-meta-not-mapping",
    ),
    pytest.param(
        BaseEnrichmentResourceBackground, {"filename": "weights.tsv"},
        id="base-missing-name",
    ),
    pytest.param(
        BaseEnrichmentResourceBackground,
        {"filename": "weights.tsv", "name": 42},
        id="base-name-not-string",
    ),
    pytest.param(
        SamochaEnrichmentBackground, {}, id="samocha-missing-filename",
    ),
    pytest.param(
        SamochaEnrichmentBackground, {"filename": 42},
        id="samocha-filename-not-string",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        {"filename": "samocha.csv", "unknown": True},
        id="samocha-unknown-key",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        {"filename": "samocha.csv", "meta": "text"},
        id="samocha-meta-not-mapping",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        {"filename": "samocha.csv", "name": "Samocha"},
        id="samocha-name-forbidden",
    ),
])
def test_invalid_configs_raise_validation_error(
    cls: type[BaseEnrichmentResourceBackground], config: dict[str, Any],
) -> None:
    model = cls.resource_config_model
    assert model is not None

    with pytest.raises(ValidationError):
        normalize_with_model(model, config)


@pytest.mark.parametrize("cls, config", [
    pytest.param(
        GeneWeightsEnrichmentBackground,
        """type: gene_weights_enrichment_background
filename: 42
name: Gene weights
""",
        id="gene-weights",
    ),
    pytest.param(
        SamochaEnrichmentBackground,
        """type: samocha_enrichment_background
filename: 42
""",
        id="samocha",
    ),
])
def test_constructor_reports_invalid_config_with_resource_id(
    cls: type[GeneWeightsEnrichmentBackground]
    | type[SamochaEnrichmentBackground],
    config: str,
) -> None:
    resource_id = "enrichment/background"
    repo = build_inmemory_test_repository({
        resource_id: {GR_CONF_FILE_NAME: config},
    })
    resource = repo.get_resource(resource_id)

    with pytest.raises(
        MalformedResourceError,
        match=f"^Invalid configuration: {resource_id}",
    ):
        cls(resource)


def test_validating_background_classes_declare_resource_config_models() -> None:
    base_model = BaseEnrichmentResourceBackground.resource_config_model
    gene_weights_model = GeneWeightsEnrichmentBackground.resource_config_model
    samocha_model = SamochaEnrichmentBackground.resource_config_model

    assert base_model is not None
    assert gene_weights_model is not None
    assert samocha_model is not None
    assert samocha_model is not base_model
