# pylint: disable=W0621,C0114,C0116
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from gpf.pheno.pheno_data import PhenotypeGroup
from gpf.pheno.prepare_data import PreparePhenoBrowserBase


@pytest.fixture
def prep(tmp_path: Path) -> PreparePhenoBrowserBase:
    return PreparePhenoBrowserBase(
        tmp_path,
        MagicMock(),
        cast(Any, SimpleNamespace(pheno_id="p")),
        MagicMock(),
        images_dir=tmp_path / "images",
    )


def _node(
    config: dict[str, Any],
    children: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(config=config, children=children or [])


def _group(*children: SimpleNamespace) -> PhenotypeGroup:
    return cast(PhenotypeGroup, SimpleNamespace(children=list(children)))


def test_no_children_returns_empty_dict(
    prep: PreparePhenoBrowserBase,
) -> None:
    assert prep.collect_child_configs(_group()) == {}


def test_study_child_adds_its_config_by_id(
    prep: PreparePhenoBrowserBase,
) -> None:
    config = {"type": "study", "id": "s1"}

    result = prep.collect_child_configs(_group(_node(config)))

    assert result == {"s1": config}


def test_values_are_the_child_config_objects_not_copies(
    prep: PreparePhenoBrowserBase,
) -> None:
    config = {"type": "study", "id": "s1"}

    result = prep.collect_child_configs(_group(_node(config)))

    assert result["s1"] is config


def test_group_child_adds_its_config_and_nested_configs(
    prep: PreparePhenoBrowserBase,
) -> None:
    inner = {"type": "study", "id": "s2"}
    deep = {"type": "study", "id": "s3"}
    deep_group = {"type": "group", "id": "g2"}
    outer = {"type": "group", "id": "g1"}
    child = _node(
        outer, [_node(inner), _node(deep_group, [_node(deep)])],
    )

    result = prep.collect_child_configs(_group(child))

    assert result == {"g1": outer, "s2": inner, "g2": deep_group, "s3": deep}
    assert list(result) == ["g1", "s2", "g2", "s3"]


def test_later_child_with_same_id_replaces_earlier_config(
    prep: PreparePhenoBrowserBase,
) -> None:
    first = {"type": "study", "id": "x", "n": 1}
    second = {"type": "study", "id": "x", "n": 2}

    result = prep.collect_child_configs(_group(_node(first), _node(second)))

    assert result == {"x": second}
    assert result["x"] is second


def test_nested_group_merge_replaces_earlier_config_with_same_id(
    prep: PreparePhenoBrowserBase,
) -> None:
    earlier = {"type": "study", "id": "x", "n": 1}
    nested = {"type": "study", "id": "x", "n": 2}
    group = {"type": "group", "id": "g"}

    result = prep.collect_child_configs(
        _group(_node(earlier), _node(group, [_node(nested)])),
    )

    assert result == {"x": nested, "g": group}
    assert result["x"] is nested


def test_unknown_type_raises_value_error(
    prep: PreparePhenoBrowserBase,
) -> None:
    config = {"type": "weird", "id": "w", "name": "Weird"}

    with pytest.raises(
        ValueError, match=r"^Unknown config type weird for Weird$",
    ):
        prep.collect_child_configs(_group(_node(config)))


def test_unknown_type_without_name_raises_key_error(
    prep: PreparePhenoBrowserBase,
) -> None:
    config = {"type": "weird", "id": "w"}

    with pytest.raises(KeyError, match="name"):
        prep.collect_child_configs(_group(_node(config)))


def test_config_without_type_raises_key_error(
    prep: PreparePhenoBrowserBase,
) -> None:
    config = {"id": "s1", "name": "S1"}

    with pytest.raises(KeyError, match="type"):
        prep.collect_child_configs(_group(_node(config)))


def test_reads_no_attribute_of_self() -> None:
    group = {"type": "group", "id": "g"}
    config = {"type": "study", "id": "s1"}
    bare = PreparePhenoBrowserBase.__new__(PreparePhenoBrowserBase)

    result = bare.collect_child_configs(
        _group(_node(group, [_node(config)])),
    )

    assert result == {"g": group, "s1": config}
    assert vars(bare) == {}
