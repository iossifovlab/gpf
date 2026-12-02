# pylint: disable=C0114,C0116
# pylint: disable=protected-access
import copy
import pathlib
import textwrap
from typing import Any

import pytest
from box import Box
from gain.testing.t4c8_import import setup_t4c8_grr

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.studies.variants_db import DEFAULT_STUDY_CONFIG, VariantsDb

expand = VariantsDb._expand_default_download_columns


def _ann() -> list[dict[str, Any]]:
    return [
        {"name": "score_a", "source": "score_a", "format": "%.5f"},
        {"name": "score_b", "source": "score_b"},
    ]


@pytest.mark.parametrize("config", [
    {"x": 1},
    {"genotype_browser": None},
    {"genotype_browser": {}},
    {"genotype_browser": {"download_columns": ["v"]}},
    {"genotype_browser": {"columns": None, "download_columns": ["v"]}},
    {"genotype_browser": {
        "columns": {"family": {}}, "download_columns": ["v"]}},
])
def test_early_return_leaves_config_unchanged(
    config: dict[str, Any],
) -> None:
    expected = copy.deepcopy(config)

    result = expand(config, _ann())

    assert result is None
    assert config == expected


def test_no_download_columns_still_fills_genotype_columns() -> None:
    config: dict[str, Any] = {
        "genotype_browser": {"columns": {"genotype": {}}}}

    result = expand(config, _ann())

    assert result is None
    assert config == {"genotype_browser": {"columns": {"genotype": {
        "score_a": _ann()[0], "score_b": _ann()[1],
    }}}}


def test_fills_genotype_columns_and_download_columns_in_order() -> None:
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {"g": {}}},
        "download_columns": ["v"],
    }}

    expand(config, _ann())

    genotype = config["genotype_browser"]["columns"]["genotype"]
    assert list(genotype) == ["g", "score_a", "score_b"]
    assert genotype["score_a"] == _ann()[0]
    assert genotype["score_b"] == _ann()[1]
    assert config["genotype_browser"]["download_columns"] == [
        "v", "score_a", "score_b"]


def test_empty_annotation_columns_leave_config_unchanged() -> None:
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {"g": {}}},
        "download_columns": ["v"],
    }}
    expected = copy.deepcopy(config)

    expand(config, [])

    assert config == expected


def test_empty_genotype_and_download_columns_still_get_columns() -> None:
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {}},
        "download_columns": [],
    }}

    expand(config, _ann())

    assert list(config["genotype_browser"]["columns"]["genotype"]) == [
        "score_a", "score_b"]
    assert config["genotype_browser"]["download_columns"] == [
        "score_a", "score_b"]


def test_genotype_entry_is_a_deep_copy_of_the_column() -> None:
    ann = [{"name": "score_a", "source": "score_a", "nested": {"k": [1]}}]
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {}}}}

    expand(config, ann)

    entry = config["genotype_browser"]["columns"]["genotype"]["score_a"]
    assert entry == ann[0]
    assert entry is not ann[0]
    assert entry["nested"] is not ann[0]["nested"]
    assert entry["nested"]["k"] is not ann[0]["nested"]["k"]


def test_existing_name_is_replaced_and_download_name_repeated() -> None:
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {"family": {"name": "old"}}},
        "download_columns": ["family"],
    }}
    family = {"name": "family", "source": "fam"}

    expand(config, [family])

    assert config["genotype_browser"]["columns"]["genotype"] == {
        "family": family}
    assert config["genotype_browser"]["download_columns"] == [
        "family", "family"]


def test_repeated_annotation_name_keeps_last_genotype_entry() -> None:
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {}},
        "download_columns": [],
    }}
    first = {"name": "a", "source": "first"}
    last = {"name": "a", "source": "last"}

    expand(config, [first, last])

    assert config["genotype_browser"]["columns"]["genotype"] == {"a": last}
    assert config["genotype_browser"]["download_columns"] == ["a", "a"]


def test_annotation_column_without_name_raises_key_error() -> None:
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {}}}}

    with pytest.raises(KeyError, match="name"):
        expand(config, [{"source": "score_a"}])


def test_download_columns_tuple_raises_after_genotype_change() -> None:
    config: dict[str, Any] = {"genotype_browser": {
        "columns": {"genotype": {}},
        "download_columns": ("v",),
    }}

    with pytest.raises(AttributeError, match="append"):
        expand(config, _ann())

    assert list(config["genotype_browser"]["columns"]["genotype"]) == [
        "score_a", "score_b"]
    assert config["genotype_browser"]["download_columns"] == ("v",)


def test_deep_copy_of_default_study_config_gets_columns() -> None:
    original_download = list(
        DEFAULT_STUDY_CONFIG["genotype_browser"]["download_columns"])
    config = copy.deepcopy(DEFAULT_STUDY_CONFIG)
    assert isinstance(config, dict)

    expand(config, _ann())

    download = config["genotype_browser"]["download_columns"]
    assert download == [*original_download, "score_a", "score_b"]
    genotype = config["genotype_browser"]["columns"]["genotype"]
    assert list(genotype)[-2:] == ["score_a", "score_b"]
    assert len(original_download) == 15
    assert DEFAULT_STUDY_CONFIG["genotype_browser"]["download_columns"] == \
        original_download
    assert "score_a" not in \
        DEFAULT_STUDY_CONFIG["genotype_browser"]["columns"]["genotype"]


def test_box_config_gives_same_result_as_dict() -> None:
    content = {"genotype_browser": {
        "columns": {"genotype": {"g": {}}},
        "download_columns": ["v"],
    }}
    plain = copy.deepcopy(content)
    boxed = Box(copy.deepcopy(content))

    expand(plain, _ann())
    expand(boxed, _ann())

    assert boxed.to_dict() == plain


def test_annotation_columns_reach_loaded_study_config(
    tmp_path: pathlib.Path,
) -> None:
    grr = setup_t4c8_grr(tmp_path / "grr")
    instance_dir = tmp_path / "instance"
    instance_dir.mkdir()
    config_path = instance_dir / "gpf_instance.yaml"
    config_path.write_text(textwrap.dedent("""\
        instance_id: expand_test
        reference_genome:
          resource_id: t4c8_genome
        gene_models:
          resource_id: t4c8_genes
        annotation:
          config:
          - position_score:
              resource_id: genomic_scores/score_one
              attributes:
              - source: score_one
                name: s1
              - source: score_one
                name: s1_int
                internal: true
    """))

    instance = GPFInstance.build(config_path, grr=grr)
    try:
        variants_db = instance._variants_db
        studies_dir = instance_dir / "studies"
        (studies_dir / "st1").mkdir(parents=True)
        (studies_dir / "st1" / "st1.yaml").write_text("id: st1\n")
        (studies_dir / "st2").mkdir(parents=True)
        (studies_dir / "st2" / "st2.yaml").write_text(textwrap.dedent("""\
            id: st2
            genotype_browser:
              download_columns: [family]
        """))

        configs = variants_db._load_study_configs()

        assert variants_db.annotation_columns == [
            {"name": "s1", "source": "s1", "format": "%.5f"}]
        st1 = configs["st1"].genotype_browser
        assert list(st1.download_columns)[-3:] == [
            "geneeffect", "effectdetails", "s1"]
        assert "s1" in st1.columns.genotype
        assert "s1_int" not in st1.columns.genotype
        assert list(configs["st2"].genotype_browser.download_columns) == [
            "family"]
        default_browser = DEFAULT_STUDY_CONFIG["genotype_browser"]
        assert "s1" not in default_browser["columns"]["genotype"]
        assert "s1" not in default_browser["download_columns"]
    finally:
        instance.shutdown()
