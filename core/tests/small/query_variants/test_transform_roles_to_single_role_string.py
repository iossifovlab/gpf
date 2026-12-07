# pylint: disable=C0114,C0116
import pytest

from gpf.query_variants.base_query_variants import QueryVariants


def test_no_legacy_roles_returns_roles() -> None:
    result = QueryVariants.transform_roles_to_single_role_string(
        None, None, "r")

    assert result == "r"


def test_no_legacy_roles_and_no_roles_returns_none() -> None:
    result = QueryVariants.transform_roles_to_single_role_string(None, None)

    assert result is None


def test_parent_and_child_roles_are_joined_with_and() -> None:
    result = QueryVariants.transform_roles_to_single_role_string(
        "a", "b")

    assert result == "(a) and (b)"


def test_parent_and_child_queries_are_wrapped_without_parsing() -> None:
    result = QueryVariants.transform_roles_to_single_role_string(
        "prb or (", "not and", None)

    assert result == "(prb or () and (not and)"


@pytest.mark.parametrize(
    ("roles_in_parent", "roles_in_child", "expected"),
    [
        ("a", None, "a"),
        (None, "b", "b"),
        ("a", "", "a"),
        ("", "b", "b"),
    ],
)
def test_single_legacy_role_is_preserved(
    roles_in_parent: str | None,
    roles_in_child: str | None,
    expected: str,
) -> None:
    result = QueryVariants.transform_roles_to_single_role_string(
        roles_in_parent, roles_in_child)

    assert result == expected


@pytest.mark.parametrize(
    ("roles_in_parent", "roles_in_child"),
    [
        ("", None),
        ("", ""),
    ],
)
def test_empty_parent_roles_returns_empty_string(
    roles_in_parent: str | None,
    roles_in_child: str | None,
) -> None:
    result = QueryVariants.transform_roles_to_single_role_string(
        roles_in_parent, roles_in_child)

    assert result == ""


def test_empty_child_roles_without_parent_roles_returns_none() -> None:
    result = QueryVariants.transform_roles_to_single_role_string(
        None, "")

    assert result is None


@pytest.mark.parametrize(
    ("roles_in_parent", "roles_in_child"),
    [("mom", None), (None, "prb"), ("mom", "prb"), ("", None), (None, "")],
)
def test_combined_roles_cannot_be_mixed_with_split_roles(
    roles_in_parent: str | None,
    roles_in_child: str | None,
) -> None:
    with pytest.raises(ValueError, match="roles cannot be combined"):
        QueryVariants.transform_roles_to_single_role_string(
            roles_in_parent, roles_in_child, "sib")
