# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import textwrap
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import pytest
from box import Box
from gain.genomic_resources.repository import GenomicResourceRepo
from gain.genomic_resources.testing import (
    setup_directories,
)

from gpf.gpf_instance.gpf_instance import GPFInstance
from gpf.testing.setup_helpers import setup_gpf_instance

LOGGER_NAME = "gpf.gpf_instance.gpf_instance"
TWO_CONFIGS_WARNING = (
    "Two annotation config files provided, both inline and in file."
)
NO_CONFIG_WARNING = (
    "Path to annotation configuration or inlined configuration not provided!"
)
MARKER = {"marker": "effect"}


class _MarkerInstance(GPFInstance):
    """A GPF instance whose effect annotator is a marker dict."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.effect_calls = 0

    def _construct_import_effect_annotator_config(self) -> dict[str, Any]:
        self.effect_calls += 1
        return dict(MARKER)


def _raw_instance(tmp_path: Path, config: dict) -> _MarkerInstance:
    return _MarkerInstance(
        Box({"instance_id": "test_instance", **config}),
        tmp_path,
        tmp_path / "gpf_instance.yaml",
    )


def _conf_file_instance(
    tmp_path: Path, name: str, content: str,
) -> _MarkerInstance:
    conf_file = tmp_path / name
    conf_file.write_text(content)
    return _raw_instance(
        tmp_path, {"annotation": {"conf_file": str(conf_file)}})


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage() for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == logging.WARNING
    ]


@pytest.fixture
def gpf_fixture(
    t4c8_grr: GenomicResourceRepo,
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[Callable, None, None]:
    instances: list[GPFInstance] = []

    def builder(instance_config: dict) -> GPFInstance:
        root_path = tmp_path_factory.mktemp("annotation_pipeline_config")
        setup_directories(
            root_path / "gpf_instance",
            instance_config,
        )
        instance = setup_gpf_instance(
            root_path / "gpf_instance",
            reference_genome_id="t4c8_genome",
            gene_models_id="t4c8_genes",
            grr=t4c8_grr,
        )
        instances.append(instance)
        return instance

    yield builder
    for instance in instances:
        instance.shutdown()


def _is_t4c8_effect_annotator(annotator: dict) -> bool:
    effect = annotator["effect_annotator"]
    return bool(
        effect["genome"] == "t4c8_genome"
        and effect["gene_models"] == "t4c8_genes",
    )


def test_no_annotation_key_gives_only_the_effect_annotator(
    gpf_fixture: Callable,
    caplog: pytest.LogCaptureFixture,
) -> None:
    gpf_instance = gpf_fixture({
        "gpf_instance.yaml": "instance_id: test_instance\n",
    })

    with caplog.at_level(logging.WARNING):
        config = gpf_instance.get_annotation_pipeline_config()

    assert isinstance(config, list)
    assert len(config) == 1
    assert _is_t4c8_effect_annotator(config[0])
    assert _warnings(caplog) == []


def test_empty_annotation_warns_and_gives_only_the_effect_annotator(
    gpf_fixture: Callable,
    caplog: pytest.LogCaptureFixture,
) -> None:
    gpf_instance = gpf_fixture({
        "gpf_instance.yaml": textwrap.dedent("""
            instance_id: test_instance
            annotation: {}
        """),
    })

    with caplog.at_level(logging.WARNING):
        config = gpf_instance.get_annotation_pipeline_config()

    assert isinstance(config, list)
    assert len(config) == 1
    assert _is_t4c8_effect_annotator(config[0])
    assert _warnings(caplog) == [NO_CONFIG_WARNING]


def test_inline_config_follows_the_effect_annotator(
    gpf_fixture: Callable,
    caplog: pytest.LogCaptureFixture,
) -> None:
    gpf_instance = gpf_fixture({
        "gpf_instance.yaml": textwrap.dedent("""
            instance_id: test_instance
            annotation:
              config:
                - position_score: s1
                  attributes: [a]
        """),
    })

    with caplog.at_level(logging.WARNING):
        config = gpf_instance.get_annotation_pipeline_config()

    assert isinstance(config, list)
    assert len(config) == 2
    assert _is_t4c8_effect_annotator(config[0])
    assert config[1] == {"position_score": "s1", "attributes": ["a"]}
    assert _warnings(caplog) == []


def test_inline_config_wins_over_conf_file_and_warns(
    gpf_fixture: Callable,
    caplog: pytest.LogCaptureFixture,
) -> None:
    gpf_instance = gpf_fixture({
        "gpf_instance.yaml": textwrap.dedent("""
            instance_id: test_instance
            annotation:
              conf_file: missing.yaml
              config:
                - position_score: s1
        """),
    })

    with caplog.at_level(logging.WARNING):
        config = gpf_instance.get_annotation_pipeline_config()

    assert isinstance(config, list)
    assert len(config) == 2
    assert _is_t4c8_effect_annotator(config[0])
    assert config[1] == {"position_score": "s1"}
    assert _warnings(caplog) == [TWO_CONFIGS_WARNING]


def test_parsed_relative_conf_file_resolves_to_the_instance_dir(
    gpf_fixture: Callable,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gpf_instance = gpf_fixture({
        "gpf_instance.yaml": textwrap.dedent("""
            instance_id: test_instance
            annotation:
              conf_file: list.yaml
        """),
        "list.yaml": "- position_score: s1\n",
    })
    monkeypatch.chdir(tmp_path)

    config = gpf_instance.get_annotation_pipeline_config()

    assert isinstance(config, list)
    assert len(config) == 2
    assert _is_t4c8_effect_annotator(config[0])
    assert config[1] == {"position_score": "s1"}


def test_dict_conf_file_gets_the_effect_annotator_in_annotators(
    tmp_path: Path,
) -> None:
    instance = _conf_file_instance(tmp_path, "dict.yaml", textwrap.dedent("""
        preamble: {}
        annotators:
          - position_score: s1
    """))

    config = instance.get_annotation_pipeline_config()

    assert config == {
        "preamble": {},
        "annotators": [MARKER, {"position_score": "s1"}],
    }


def test_dict_config_comes_back_as_the_same_dict(
    tmp_path: Path,
) -> None:
    # The YAML aliases point back at the loaded dict and its annotators
    # list, so a copy of either one shows up as a broken alias.
    instance = _conf_file_instance(tmp_path, "dict.yaml", textwrap.dedent("""
        &root
        annotators: &annotators
          - position_score: s1
        same_annotators: *annotators
        same_root: *root
    """))

    config: Any = instance.get_annotation_pipeline_config()

    assert config["same_root"] is config
    assert config["same_annotators"] is config["annotators"]
    assert config["annotators"] == [MARKER, {"position_score": "s1"}]


def test_dict_conf_file_without_annotators_gets_the_effect_annotator(
    tmp_path: Path,
) -> None:
    instance = _conf_file_instance(tmp_path, "dict.yaml", "preamble: {}\n")

    config: Any = instance.get_annotation_pipeline_config()

    assert config == {"preamble": {}, "annotators": [MARKER]}
    assert instance.effect_calls == 1


def test_missing_conf_file_raises_value_error_with_the_absolute_path(
    gpf_fixture: Callable,
) -> None:
    gpf_instance = gpf_fixture({
        "gpf_instance.yaml": textwrap.dedent("""
            instance_id: test_instance
            annotation:
              conf_file: missing.yaml
        """),
    })
    expected = Path(gpf_instance.dae_dir) / "missing.yaml"

    with pytest.raises(ValueError, match="not found") as excinfo:
        gpf_instance.get_annotation_pipeline_config()

    assert str(excinfo.value) == (
        f"annotation config file not found: {expected}")


def test_missing_conf_file_raises_before_the_file_is_opened(
    tmp_path: Path,
) -> None:
    # An open of the missing file raises FileNotFoundError, which is an
    # OSError and not a ValueError. The exact type proves the order.
    instance = _raw_instance(
        tmp_path,
        {"annotation": {"conf_file": str(tmp_path / "missing.yaml")}})

    with pytest.raises(
            ValueError, match="annotation config file not found") as excinfo:
        instance.get_annotation_pipeline_config()

    assert not isinstance(excinfo.value, OSError)
    assert instance.effect_calls == 0


@pytest.mark.parametrize("content, shown", [
    ("", "None"),
    ("foo\n", "foo"),
])
def test_non_container_conf_file_raises_type_error(
    tmp_path: Path,
    content: str,
    shown: str,
) -> None:
    instance = _conf_file_instance(tmp_path, "bad.yaml", content)

    with pytest.raises(TypeError) as excinfo:
        instance.get_annotation_pipeline_config()

    assert str(excinfo.value) == (
        f"unexpected annotation pipeline config: {shown}")


def test_annotators_mapping_raises_attribute_error(tmp_path: Path) -> None:
    instance = _conf_file_instance(tmp_path, "map.yaml", textwrap.dedent("""
        annotators:
          position_score: s1
    """))

    with pytest.raises(
            AttributeError, match="'dict' object has no attribute 'insert'"):
        instance.get_annotation_pipeline_config()


def test_raw_relative_conf_file_resolves_against_the_dae_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    (work_dir / "list.yaml").write_text("- position_score: from_work_dir\n")
    dae_dir = tmp_path / "dae"
    dae_dir.mkdir()
    (dae_dir / "list.yaml").write_text("- position_score: s1\n")
    instance = _raw_instance(
        dae_dir, {"annotation": {"conf_file": "list.yaml"}})
    monkeypatch.chdir(work_dir)

    config = instance.get_annotation_pipeline_config()

    assert config == [MARKER, {"position_score": "s1"}]


@pytest.mark.parametrize("relative_dae_dir", [False, True])
def test_missing_raw_relative_conf_file_error_names_the_dae_dir_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    relative_dae_dir: bool,
) -> None:
    dae_dir = tmp_path / "dae"
    dae_dir.mkdir()
    (tmp_path / "list.yaml").write_text("- position_score: s1\n")
    monkeypatch.chdir(tmp_path)
    instance = _raw_instance(
        Path("dae") if relative_dae_dir else dae_dir,
        {"annotation": {"conf_file": "list.yaml"}})

    with pytest.raises(ValueError, match="not found") as excinfo:
        instance.get_annotation_pipeline_config()

    assert str(excinfo.value) == (
        f"annotation config file not found: {dae_dir / 'list.yaml'}")


def test_empty_raw_conf_file_raises_value_error(tmp_path: Path) -> None:
    # An empty path resolves to the instance directory, which exists but
    # is not a file. An open of it raises IsADirectoryError.
    instance = _raw_instance(tmp_path, {"annotation": {"conf_file": ""}})

    with pytest.raises(
            ValueError, match="annotation config file not found"):
        instance.get_annotation_pipeline_config()


@pytest.mark.parametrize("conf_file", [5, None])
def test_non_str_conf_file_counts_as_no_config(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    conf_file: Any,
) -> None:
    instance = _raw_instance(
        tmp_path, {"annotation": {"conf_file": conf_file}})

    with caplog.at_level(logging.WARNING):
        config = instance.get_annotation_pipeline_config()

    assert config == [MARKER]
    assert _warnings(caplog) == [NO_CONFIG_WARNING]


def test_inline_config_with_non_str_conf_file_warns_about_two_configs(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    instance = _raw_instance(
        tmp_path, {"annotation": {"config": [{"a": 1}], "conf_file": 5}})

    with caplog.at_level(logging.WARNING):
        config = instance.get_annotation_pipeline_config()

    assert config == [MARKER, {"a": 1}]
    assert _warnings(caplog) == [TWO_CONFIGS_WARNING]


def test_empty_inline_config_gives_only_the_effect_annotator(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    instance = _raw_instance(tmp_path, {"annotation": {"config": []}})

    with caplog.at_level(logging.WARNING):
        config = instance.get_annotation_pipeline_config()

    assert config == [MARKER]
    assert _warnings(caplog) == []


def test_warnings_go_to_the_module_logger_at_warning_level(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    instance = _raw_instance(tmp_path, {"annotation": {}})

    with caplog.at_level(logging.DEBUG):
        instance.get_annotation_pipeline_config()

    records = [
        record for record in caplog.records
        if record.getMessage() == NO_CONFIG_WARNING
    ]
    assert [(r.name, r.levelno) for r in records] == [
        (LOGGER_NAME, logging.WARNING),
    ]


def test_each_call_builds_the_effect_annotator_once(tmp_path: Path) -> None:
    instance = _raw_instance(tmp_path, {"annotation": None})

    instance.get_annotation_pipeline_config()
    instance.get_annotation_pipeline_config()

    assert instance.effect_calls == 2


@pytest.mark.parametrize("annotation", [
    None,
    {},
    {"conf_file": 5},
])
def test_each_call_returns_a_new_list(
    tmp_path: Path,
    annotation: dict | None,
) -> None:
    instance = _raw_instance(tmp_path, {"annotation": annotation})

    first = instance.get_annotation_pipeline_config()
    second = instance.get_annotation_pipeline_config()

    assert first == second == [MARKER]
    assert first is not second


def test_inline_annotators_are_new_dicts_with_shared_values(
    tmp_path: Path,
) -> None:
    instance = _raw_instance(
        tmp_path,
        {"annotation": {"config": [
            {"position_score": "s1", "attributes": ["a"]},
        ]}},
    )
    source = instance.dae_config.annotation.config[0]

    first = instance.get_annotation_pipeline_config()
    second = instance.get_annotation_pipeline_config()

    assert isinstance(first, list)
    assert isinstance(second, list)
    assert isinstance(first[1], dict)
    assert not isinstance(first[1], Box)
    assert first[1] is not source
    assert first[1] is not second[1]
    assert first[1]["attributes"] is source["attributes"]
    assert second[1]["attributes"] is source["attributes"]
