# pylint: disable=W0621,C0114,C0116,W0212,W0613
from collections.abc import Iterator
from typing import Any

import pytest

from gpf.common_reports.denovo_report import DenovoReportTable
from gpf.person_sets import PersonSetCollection
from gpf.variants.family_variant import FamilyVariant


def _observed_events(table: DenovoReportTable) -> list[tuple[str, list[int]]]:
    return [
        (
            row["effect_type"],
            [cell["number_of_observed_events"] for cell in row["row"]],
        )
        for row in table.rows
    ]


def test_from_variants_drops_empty_rows_and_columns(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    effect_groups = ["Missense", "Splice-site"]
    effect_types = ["Frame-shift", "Nonsense"]

    table = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        effect_groups,
        effect_types,
        phenotype_role_collection,
    )

    assert table.group_name == "Phenotype"
    assert table.columns == ["autism (2)", "unaffected (2)"]
    assert table.effect_groups == ["Missense"]
    assert table.effect_types == ["Frame-shift"]
    assert _observed_events(table) == [
        ("Missense", [1, 1]),
        ("Frame-shift", [1, 0]),
    ]


def test_from_variants_does_not_change_the_caller_lists(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    effect_groups = ["Missense", "Splice-site"]
    effect_types = ["Frame-shift", "Nonsense"]

    DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        effect_groups,
        effect_types,
        phenotype_role_collection,
    )

    assert effect_groups == ["Missense", "Splice-site"]
    assert effect_types == ["Frame-shift", "Nonsense"]


def test_from_variants_without_variants_gives_an_empty_table(
    phenotype_role_collection: PersonSetCollection,
) -> None:
    table = DenovoReportTable.from_variants(
        [],
        ["Missense", "Splice-site"],
        ["Frame-shift", "Nonsense"],
        phenotype_role_collection,
    )

    assert table.columns == []
    assert table.rows == []
    assert table.effect_groups == []
    assert table.effect_types == []
    assert table.is_empty() is True


def test_from_variants_accepts_a_generator(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    def variants() -> Iterator[FamilyVariant]:
        yield from t4c8_dataset_denovo

    from_list = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        ["Missense", "Splice-site"],
        ["Frame-shift", "Nonsense"],
        phenotype_role_collection,
    )
    from_generator = DenovoReportTable.from_variants(
        variants(),
        ["Missense", "Splice-site"],
        ["Frame-shift", "Nonsense"],
        phenotype_role_collection,
    )

    assert from_generator.to_dict() == from_list.to_dict()


def test_from_variants_with_no_effects_gives_an_empty_table(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    table = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        [],
        [],
        phenotype_role_collection,
    )

    assert table.rows == []
    assert table.columns == []
    assert table.group_name == "Phenotype"
    assert table.is_empty() is True


def test_from_variants_effect_in_both_lists_gives_two_rows(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    table = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        ["Missense"],
        ["Missense"],
        phenotype_role_collection,
    )

    assert [row["effect_type"] for row in table.rows] == [
        "Missense", "Missense",
    ]
    assert table.effect_groups == ["Missense"]
    assert table.effect_types == ["Missense"]


def test_from_variants_effect_twice_in_groups_gives_two_rows(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    table = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        ["Missense", "Missense"],
        [],
        phenotype_role_collection,
    )

    assert [row["effect_type"] for row in table.rows] == [
        "Missense", "Missense",
    ]
    assert table.effect_groups == ["Missense", "Missense"]
    assert table.effect_types == []


def test_from_variants_empty_rows_remove_groups_before_types(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    table = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        ["Nonsense"],
        ["Nonsense", "Missense"],
        phenotype_role_collection,
    )

    assert table.effect_groups == []
    assert table.effect_types == ["Missense"]
    assert [row["effect_type"] for row in table.rows] == ["Missense"]


def test_from_variants_with_effect_types_only(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    table = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        [],
        ["Frame-shift", "Missense", "Synonymous"],
        phenotype_role_collection,
    )

    assert table.effect_groups == []
    assert table.effect_types == ["Frame-shift", "Missense", "Synonymous"]
    assert table.columns == ["autism (2)", "unaffected (2)"]
    assert _observed_events(table) == [
        ("Frame-shift", [1, 0]),
        ("Missense", [1, 1]),
        ("Synonymous", [1, 2]),
    ]


def test_from_variants_with_effect_groups_only(
    t4c8_dataset_denovo: list[FamilyVariant],
    phenotype_role_collection: PersonSetCollection,
) -> None:
    table = DenovoReportTable.from_variants(
        t4c8_dataset_denovo,
        ["LGDs", "Missense", "Synonymous"],
        [],
        phenotype_role_collection,
    )

    assert table.effect_groups == ["LGDs", "Missense", "Synonymous"]
    assert table.effect_types == []
    assert _observed_events(table) == [
        ("LGDs", [1, 0]),
        ("Missense", [1, 1]),
        ("Synonymous", [1, 2]),
    ]


_CELL_KEYS = [
    "number_of_observed_events",
    "number_of_children_with_event",
    "observed_rate_per_child",
    "percent_of_children_with_events",
]


def _cell(**values: float) -> dict[str, float]:
    cell: dict[str, float] = dict.fromkeys(_CELL_KEYS, 0)
    cell.update(values)
    return cell


def _table(rows: list[dict[str, Any]]) -> DenovoReportTable:
    return DenovoReportTable({
        "rows": rows,
        "group_name": "g",
        "columns": [],
        "effect_groups": [],
        "effect_types": [],
    })


def test_is_empty_without_rows() -> None:
    assert _table([]).is_empty() is True


def test_is_empty_with_a_row_without_cells() -> None:
    assert _table([{"row": []}]).is_empty() is True


def test_is_empty_with_an_all_zero_cell() -> None:
    assert _table([{"row": [_cell()]}]).is_empty() is True


@pytest.mark.parametrize("key", _CELL_KEYS)
def test_is_empty_false_when_one_value_is_positive(key: str) -> None:
    table = _table([{"row": [_cell(**{key: 1})]}])

    assert table.is_empty() is False


def test_is_empty_false_when_a_later_cell_is_positive() -> None:
    table = _table([
        {"row": [_cell(), _cell()]},
        {"row": [_cell(), _cell(number_of_observed_events=1)]},
    ])

    assert table.is_empty() is False
