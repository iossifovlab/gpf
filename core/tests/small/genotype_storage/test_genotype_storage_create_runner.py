# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from io import StringIO
from typing import Any, cast

import numpy as np
import pytest

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.inmemory_storage.inmemory_genotype_storage import (
    InmemoryGenotypeStorage,
)
from gpf.pedigrees.family import Family
from gpf.pedigrees.loader import FamiliesLoader
from gpf.query_variants.base_query_variants import QueryVariantsBase
from gpf.query_variants.query_runners import QueryRunner
from gpf.utils.variant_utils import GenotypeType
from gpf.variants.family_variant import FamilyAllele, FamilyVariant
from gpf.variants.variant import SummaryAllele, SummaryVariant

PED1 = """
# SIMPLE TRIO
familyId,    personId,    dadId,    momId,    sex,   status,    role
f1,          d1,          0,        0,        1,     1,         dad
f1,          m1,          0,        0,        2,     1,         mom
f1,          p1,          d1,       m1,       1,     2,         prb
"""


class FakeQueryRunner(QueryRunner):
    """A runner that does not run anything."""

    def run(self) -> None:
        raise NotImplementedError


class FakeBackend:
    """A backend that records the arguments of the runner request."""

    def __init__(self, runner: QueryRunner | None) -> None:
        self.runner = runner
        self.calls: list[dict[str, Any]] = []

    def build_family_variants_query_runner(
        self, **kwargs: Any,
    ) -> QueryRunner | None:
        self.calls.append(kwargs)
        return self.runner


@pytest.fixture
def storage(tmp_path: pathlib.Path) -> GenotypeStorage:
    return InmemoryGenotypeStorage({
        "id": "mem",
        "storage_type": "inmemory",
        "dir": str(tmp_path),
    })


def add_study(
    storage: GenotypeStorage,
    study_id: str,
    backend: FakeBackend,
    study_config: dict[str, Any] | None = None,
) -> None:
    storage.loaded_variants[study_id] = cast(QueryVariantsBase, backend)
    if study_config is not None:
        storage.study_configs[study_id] = study_config


@pytest.fixture
def runner() -> FakeQueryRunner:
    return FakeQueryRunner()


@pytest.fixture
def backend(runner: FakeQueryRunner) -> FakeBackend:
    return FakeBackend(runner)


@pytest.fixture
def loaded_storage(
    storage: GenotypeStorage, backend: FakeBackend,
) -> GenotypeStorage:
    add_study(storage, "s1", backend, {"id": "s1", "name": "Study One"})
    return storage


@pytest.fixture
def sample_family() -> Family:
    families = FamiliesLoader(StringIO(PED1), ped_sep=",").load()
    return families["f1"]


def build_variant(
    family: Family,
    alternatives: list[str],
    summary_attributes: dict[str, Any] | None = None,
) -> FamilyVariant:
    alleles = [
        SummaryAllele(
            "chr1", 11, "A", None,
            summary_index=0, allele_index=0,
            attributes=dict(summary_attributes or {}),
        ),
    ]
    alleles.extend(
        SummaryAllele(
            "chr1", 11, "A", alt,
            summary_index=0, allele_index=index,
            attributes=dict(summary_attributes or {}),
        )
        for index, alt in enumerate(alternatives, start=1)
    )
    genotype = np.array(
        [[0, 0, 0], [0, 0, min(1, len(alternatives))]],
        dtype=GenotypeType,
    )
    return FamilyVariant(
        SummaryVariant(alleles), family,
        genotype=genotype, best_state=None,
    )


def family_alleles(variant: FamilyVariant) -> list[FamilyAllele]:
    return cast(list[FamilyAllele], variant.alleles)


def summary_variant_id(allele: SummaryAllele) -> str:
    return f"{allele.cshl_location}:{allele.cshl_variant}"


def test_create_runner_returns_the_runner_of_the_backend(
    loaded_storage: GenotypeStorage,
    runner: FakeQueryRunner,
    backend: FakeBackend,
) -> None:
    result = loaded_storage.create_runner("s1", {})

    assert result is runner
    assert result.study_id == "s1"
    assert len(backend.calls) == 1


BACKEND_KWARGS = [
    "regions", "genes", "effect_types", "family_ids", "person_ids",
    "inheritance", "roles", "sexes", "affected_statuses", "variant_type",
    "real_attr_filter", "categorical_attr_filter", "ultra_rare",
    "frequency_filter", "return_reference", "return_unknown", "limit",
    "tags_query",
]


def test_create_runner_passes_18_keyword_arguments_to_the_backend(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    kwargs: dict[str, Any] = {key: object() for key in BACKEND_KWARGS}
    kwargs["effect_types"] = []
    kwargs["summary_variant_ids"] = ["chr1:11:sub(A->T)"]
    kwargs["unknown_key"] = object()

    loaded_storage.create_runner("s1", kwargs)

    assert len(backend.calls) == 1
    call = backend.calls[0]
    assert sorted(call) == sorted(BACKEND_KWARGS)
    for key in BACKEND_KWARGS:
        assert call[key] is kwargs[key]


def test_create_runner_passes_none_for_each_missing_key(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    loaded_storage.create_runner("s1", {})

    assert backend.calls[0] == dict.fromkeys(BACKEND_KWARGS)


def test_create_runner_returns_none_for_a_study_out_of_study_filters(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    result = loaded_storage.create_runner(
        "s1", {"study_filters": ["other"]})

    assert result is None
    assert backend.calls == []


def test_create_runner_returns_none_for_empty_study_filters(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    result = loaded_storage.create_runner("s1", {"study_filters": []})

    assert result is None
    assert backend.calls == []


def test_create_runner_accepts_a_study_in_study_filters(
    loaded_storage: GenotypeStorage,
    runner: FakeQueryRunner,
) -> None:
    result = loaded_storage.create_runner(
        "s1", {"study_filters": ["other", "s1"]})

    assert result is runner


def test_create_runner_returns_none_for_empty_person_ids(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    result = loaded_storage.create_runner("s1", {"person_ids": []})

    assert result is None
    assert backend.calls == []


def test_create_runner_passes_non_empty_person_ids(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    loaded_storage.create_runner("s1", {"person_ids": ["p1"]})

    assert backend.calls[0]["person_ids"] == ["p1"]


def test_create_runner_wraps_a_string_inheritance_in_a_list(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    loaded_storage.create_runner("s1", {"inheritance": "denovo"})

    assert backend.calls[0]["inheritance"] == ["denovo"]


def test_create_runner_keeps_a_list_inheritance(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    inheritance = ["denovo", "mendelian"]

    loaded_storage.create_runner("s1", {"inheritance": inheritance})

    assert backend.calls[0]["inheritance"] is inheritance


def test_create_runner_expands_effect_type_groups(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    loaded_storage.create_runner("s1", {"effect_types": ["LGDs"]})

    effect_types = backend.calls[0]["effect_types"]
    assert "LGDs" not in effect_types
    assert "nonsense" in effect_types
    assert "frame-shift" in effect_types


def test_create_runner_keeps_empty_effect_types(
    loaded_storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    loaded_storage.create_runner("s1", {"effect_types": []})

    assert backend.calls[0]["effect_types"] == []


def test_create_runner_returns_none_for_a_study_that_is_not_loaded(
    storage: GenotypeStorage,
) -> None:
    result = storage.create_runner("s1", {"study_filters": ["s1"]})

    assert result is None


def test_create_runner_returns_none_when_the_backend_has_no_runner(
    storage: GenotypeStorage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    add_study(storage, "s1", FakeBackend(None), {"id": "s1"})

    with caplog.at_level("DEBUG"):
        result = storage.create_runner("s1", {})

    assert result is None
    assert "study s1 has no varants... skipping" in caplog.text


def test_create_runner_raises_key_error_without_a_study_config(
    storage: GenotypeStorage,
    backend: FakeBackend,
) -> None:
    add_study(storage, "s1", backend)

    with pytest.raises(KeyError):
        storage.create_runner("s1", {})

    assert len(backend.calls) == 1


def test_adapter_returns_none_for_none(
    loaded_storage: GenotypeStorage,
) -> None:
    result = loaded_storage.create_runner("s1", {})
    assert result is not None

    assert result.deserializer(None) is None


def test_adapter_runs_on_the_output_of_the_old_deserializer(
    storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, ["T"])
    runner = FakeQueryRunner(deserializer=lambda _raw: variant)
    add_study(storage, "s1", FakeBackend(runner), {"id": "s1"})

    result = storage.create_runner("s1", {})
    assert result is not None

    assert result.deserializer("raw") is variant


def test_adapter_sets_study_name_and_phenotype_on_each_allele(
    storage: GenotypeStorage,
    runner: FakeQueryRunner,
    sample_family: Family,
) -> None:
    add_study(storage, "s1", FakeBackend(runner), {
        "id": "s1", "name": "Study One", "study_phenotype": "autism",
    })
    variant = build_variant(sample_family, ["T"])

    result = storage.create_runner("s1", {})
    assert result is not None
    adapted = result.deserializer(variant)

    assert adapted is variant
    assert len(variant.alleles) == 2
    for allele in variant.alleles:
        assert allele.get_attribute("study_name") == "Study One"
        assert allele.get_attribute("study_phenotype") == "autism"


def test_adapter_uses_the_defaults_of_a_study_config(
    storage: GenotypeStorage,
    runner: FakeQueryRunner,
    sample_family: Family,
) -> None:
    add_study(storage, "s1", FakeBackend(runner), {"id": "s1"})
    variant = build_variant(sample_family, ["T"])

    result = storage.create_runner("s1", {})
    assert result is not None
    result.deserializer(variant)

    for allele in variant.alleles:
        assert allele.get_attribute("study_name") == "s1"
        assert allele.get_attribute("study_phenotype") == "-"


def test_adapter_uses_a_study_name_of_none(
    storage: GenotypeStorage,
    runner: FakeQueryRunner,
    sample_family: Family,
) -> None:
    add_study(storage, "s1", FakeBackend(runner), {"id": "s1", "name": None})
    variant = build_variant(sample_family, ["T"])

    result = storage.create_runner("s1", {})
    assert result is not None
    result.deserializer(variant)

    for allele in variant.alleles:
        assert allele.has_attribute("study_name")
        assert allele.get_attribute("study_name") is None


def test_adapter_keeps_a_family_attribute_that_is_not_none(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, ["T"])
    for allele in variant.alleles:
        allele.update_attributes({"study_name": "family name"})

    result = loaded_storage.create_runner("s1", {})
    assert result is not None
    result.deserializer(variant)

    for allele in variant.alleles:
        assert allele.get_attribute("study_name") == "family name"


def test_adapter_keeps_a_summary_attribute_that_is_not_none(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(
        sample_family, ["T"],
        {"study_name": "summary name", "study_phenotype": ""})

    result = loaded_storage.create_runner("s1", {})
    assert result is not None
    result.deserializer(variant)

    for allele in family_alleles(variant):
        assert allele.get_attribute("study_name") == "summary name"
        assert allele.get_attribute("study_phenotype") == ""
        assert "study_name" not in allele.family_attributes


def test_adapter_writes_family_attributes_and_not_summary_attributes(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, ["T"])

    result = loaded_storage.create_runner("s1", {})
    assert result is not None
    result.deserializer(variant)

    for allele in family_alleles(variant):
        assert allele.family_attributes["study_name"] == "Study One"
        assert "study_name" not in allele.summary_allele.attributes
        assert "study_phenotype" not in allele.summary_allele.attributes


def test_adapter_keeps_a_variant_in_summary_variant_ids(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, ["T"])
    svid = summary_variant_id(variant.alt_alleles[0])

    result = loaded_storage.create_runner(
        "s1", {"summary_variant_ids": ["other", svid]})
    assert result is not None

    assert result.deserializer(variant) is variant
    assert variant.alleles[0].get_attribute("study_name") == "Study One"


def test_adapter_keeps_a_variant_when_only_a_later_alt_allele_matches(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    summary_variant = build_variant(sample_family, ["T", "G"]).summary_variant
    variant = FamilyVariant(
        summary_variant, sample_family,
        genotype=np.array([[0, 0, 1], [0, 0, 2]], dtype=GenotypeType),
        best_state=None,
    )
    first, second = variant.alt_alleles
    first_svid = summary_variant_id(first)
    second_svid = summary_variant_id(second)
    assert first_svid != second_svid

    result = loaded_storage.create_runner(
        "s1", {"summary_variant_ids": [second_svid]})
    assert result is not None

    assert result.deserializer(variant) is variant
    assert variant.alleles[0].get_attribute("study_name") == "Study One"


def test_adapter_rejects_a_variant_out_of_summary_variant_ids(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, ["T"])

    result = loaded_storage.create_runner(
        "s1", {"summary_variant_ids": ["chr1:11:sub(A->G)"]})
    assert result is not None

    assert result.deserializer(variant) is None
    assert variant.alleles[0].get_attribute("study_name") is None


def test_adapter_rejects_each_variant_for_empty_summary_variant_ids(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, ["T"])

    result = loaded_storage.create_runner(
        "s1", {"summary_variant_ids": []})
    assert result is not None

    assert result.deserializer(variant) is None


def test_adapter_rejects_a_variant_with_no_alt_allele(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, [])
    assert variant.alt_alleles == []

    result = loaded_storage.create_runner(
        "s1", {"summary_variant_ids": ["chr1:11:sub(A->T)"]})
    assert result is not None

    assert result.deserializer(variant) is None


def test_adapter_keeps_a_variant_with_no_alt_allele_without_ids(
    loaded_storage: GenotypeStorage,
    sample_family: Family,
) -> None:
    variant = build_variant(sample_family, [])

    result = loaded_storage.create_runner("s1", {})
    assert result is not None

    assert result.deserializer(variant) is variant
    assert variant.alleles[0].get_attribute("study_name") == "Study One"
