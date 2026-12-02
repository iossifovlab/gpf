# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from gpf.gene_sets.denovo_gene_set_collection import DenovoGeneSetCollection
from gpf.studies.study import GenotypeData
from gpf.variants.attributes import Inheritance

DENOVO = Inheritance.denovo
UNKNOWN = Inheritance.unknown
MENDELIAN = Inheritance.mendelian


def _entries(dgsc: DenovoGeneSetCollection) -> list[str]:
    result = []
    for psc_id, psc_cache in dgsc.cache.items():
        for ps_id, ps_cache in psc_cache.items():
            for group, group_cache in ps_cache.items():
                for sex, sex_cache in group_cache.items():
                    for gene, families in sex_cache.items():
                        result.append(
                            f"{psc_id}/{ps_id}/{group}/{sex}/{gene}="
                            f"{sorted(families)}")
    return sorted(result)


def _effects(*genes: tuple[str | None, str | None]) -> SimpleNamespace:
    return SimpleNamespace(genes=[
        SimpleNamespace(symbol=symbol, effect=effect)
        for symbol, effect in genes
    ])


def _allele(
    study: GenotypeData,
    family_id: str,
    members: list[str | None],
    inheritance: list[Inheritance],
    effects: SimpleNamespace | None,
) -> SimpleNamespace:
    return SimpleNamespace(
        family=study.families[family_id],
        variant_in_members=members,
        inheritance_in_members=inheritance,
        effects=effects,
    )


def _p1_allele(
    study: GenotypeData,
    effects: SimpleNamespace | None,
    p1_inheritance: Inheritance = DENOVO,
) -> SimpleNamespace:
    return _allele(
        study, "f1",
        [None, None, "p1", None],
        [UNKNOWN, UNKNOWN, p1_inheritance, UNKNOWN],
        effects,
    )


class _FakeQuery:
    def __init__(self, variants: Any) -> None:
        self.variants = variants
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self.variants


@pytest.fixture
def fake_query(
    trios2_study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., _FakeQuery]:
    def install(*alleles: SimpleNamespace) -> _FakeQuery:
        fake = _FakeQuery([
            SimpleNamespace(family_alt_alleles=[fa]) for fa in alleles
        ])
        monkeypatch.setattr(trios2_study, "query_variants", fake)
        return fake
    return install


def _config_update(
    study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
    **update: Any,
) -> None:
    cfg = dict(study.config)
    cfg.pop("denovo_gene_sets", None)
    cfg.update(update)
    monkeypatch.setattr(study, "config", cfg)


def test_build_collection_real_query_passes_effect_types_in_config_order(
    trios2_study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    real_query = trios2_study.query_variants

    def spy(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return real_query(**kwargs)

    monkeypatch.setattr(trios2_study, "query_variants", spy)

    DenovoGeneSetCollection.build_collection(trios2_study)

    assert calls == [{
        "effect_types": [
            "nonsense", "splice-site", "no-frame-shift-newStop",
            "frame-shift", "missense", "synonymous",
        ],
        "inheritance": ["denovo"],
        "unique_family_variants": False,
    }]


def test_build_collection_real_query_fills_the_cache(
    trios2_study: GenotypeData,
) -> None:
    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == [
        "status/affected/LGDs/Female/g2=['f2']",
        "status/affected/LGDs/Male/g1=['f1']",
        "status/affected/Missense/Female/g2=['f2']",
        "status/affected/Synonymous/Male/g2=['f1']",
        "status/unaffected/Missense/Female/g1=['f1']",
    ]


def test_build_collection_disabled_config_returns_none_without_query(
    trios2_study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake = fake_query()
    _config_update(
        trios2_study, monkeypatch, denovo_gene_sets={"enabled": False})

    result = DenovoGeneSetCollection.build_collection(trios2_study)

    assert result is None
    assert fake.calls == []


def test_build_collection_no_config_and_no_denovo_returns_none(
    trios2_study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake = fake_query()
    _config_update(trios2_study, monkeypatch, has_denovo=False)

    result = DenovoGeneSetCollection.build_collection(trios2_study)

    assert result is None
    assert fake.calls == []


def test_build_collection_no_enabled_and_has_denovo_builds_collection(
    trios2_study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake = fake_query()
    section = dict(trios2_study.config["denovo_gene_sets"])
    section.pop("enabled", None)
    _config_update(
        trios2_study, monkeypatch,
        denovo_gene_sets=section, has_denovo=True)

    result = DenovoGeneSetCollection.build_collection(trios2_study)

    assert isinstance(result, DenovoGeneSetCollection)
    assert len(fake.calls) == 1


def test_build_collection_no_variants_gives_empty_cache(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query()

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert dgsc.cache == dgsc._build_empty_cache()


def test_build_collection_denovo_proband_adds_gene(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_p1_allele(trios2_study, _effects(("g1", "missense"))))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == ["status/affected/Missense/Male/g1=['f1']"]


def test_build_collection_skips_member_that_is_not_denovo(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_p1_allele(
        trios2_study, _effects(("g1", "missense")), MENDELIAN))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == []


def test_build_collection_skips_allele_with_no_effects(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_p1_allele(trios2_study, None))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == []


def test_build_collection_skips_none_members_even_when_denovo(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_allele(
        trios2_study, "f1",
        [None, None, None, None],
        [DENOVO, DENOVO, DENOVO, DENOVO],
        _effects(("g1", "missense")),
    ))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == []


def test_build_collection_no_denovo_person_skips_before_reading_effects(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    class _Unreadable:
        @property
        def genes(self) -> Any:
            raise AssertionError("effects were read")

    allele = _p1_allele(trios2_study, None, MENDELIAN)
    allele.effects = _Unreadable()
    fake_query(allele)

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == []


def test_build_collection_drops_genes_with_none_symbol_or_effect(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_p1_allele(trios2_study, _effects(
        (None, "missense"), ("g2", None), ("g3", "missense"))))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == ["status/affected/Missense/Male/g3=['f1']"]


def test_build_collection_effects_with_no_gene_change_nothing(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_p1_allele(trios2_study, _effects()))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert dgsc.cache == dgsc._build_empty_cache()


def test_build_collection_two_denovo_members_both_count(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_allele(
        trios2_study, "f1",
        [None, None, "p1", "s1"],
        [UNKNOWN, UNKNOWN, DENOVO, DENOVO],
        _effects(("g1", "missense")),
    ))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == [
        "status/affected/Missense/Male/g1=['f1']",
        "status/unaffected/Missense/Female/g1=['f1']",
    ]


def test_build_collection_effect_outside_groups_changes_nothing(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_p1_allele(trios2_study, _effects(("g1", "intergenic"))))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert dgsc.cache == dgsc._build_empty_cache()


def test_build_collection_alleles_of_two_families(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(
        _p1_allele(trios2_study, _effects(("g1", "missense"))),
        _allele(
            trios2_study, "f2",
            [None, None, "p2"],
            [UNKNOWN, UNKNOWN, DENOVO],
            _effects(("g1", "missense")),
        ),
    )

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == [
        "status/affected/Missense/Female/g1=['f2']",
        "status/affected/Missense/Male/g1=['f1']",
    ]


def test_build_collection_one_gene_with_effects_of_two_groups(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_p1_allele(trios2_study, _effects(
        ("g1", "missense"), ("g1", "frame-shift"))))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == [
        "status/affected/LGDs/Male/g1=['f1']",
        "status/affected/Missense/Male/g1=['f1']",
    ]


def test_build_collection_denovo_parent_counts_like_a_child(
    trios2_study: GenotypeData,
    fake_query: Callable[..., _FakeQuery],
) -> None:
    fake_query(_allele(
        trios2_study, "f1",
        [None, "d1", None, None],
        [UNKNOWN, DENOVO, UNKNOWN, UNKNOWN],
        _effects(("g1", "missense")),
    ))

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == ["status/unaffected/Missense/Male/g1=['f1']"]


def test_build_collection_reads_variants_from_a_generator(
    trios2_study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allele = _p1_allele(trios2_study, _effects(("g1", "missense")))

    def generate(**_kwargs: Any) -> Iterator[SimpleNamespace]:
        yield SimpleNamespace(family_alt_alleles=[])
        yield SimpleNamespace(family_alt_alleles=[allele])

    monkeypatch.setattr(trios2_study, "query_variants", generate)

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert _entries(dgsc) == ["status/affected/Missense/Male/g1=['f1']"]


def test_build_collection_each_call_builds_a_new_collection(
    trios2_study: GenotypeData,
) -> None:
    first = DenovoGeneSetCollection.build_collection(trios2_study)
    second = DenovoGeneSetCollection.build_collection(trios2_study)

    assert first is not None
    assert second is not None
    assert first is not second
    assert first.cache == second.cache


def test_build_collection_does_not_save_the_collection(
    trios2_study: GenotypeData,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    cfg = dict(trios2_study.config)
    cfg["conf_dir"] = str(cache_dir)
    monkeypatch.setattr(trios2_study, "config", cfg)

    dgsc = DenovoGeneSetCollection.build_collection(trios2_study)

    assert dgsc is not None
    assert not dgsc.is_cached(str(cache_dir))
    assert not list(cache_dir.iterdir())
