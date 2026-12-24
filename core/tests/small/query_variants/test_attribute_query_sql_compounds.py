# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pytest
from lark.exceptions import VisitError
from sqlglot import column
from sqlglot.expressions import And, Expression, Or

from gpf.query_variants.attribute_queries import (
    AttributeQueryNotSupported,
    transform_attribute_query_to_sql_expression,
)
from gpf.utils.variant_utils import BitmaskEnumTranslator
from gpf.variants.attributes import Role, Sex, Zygosity

translator = BitmaskEnumTranslator(
    main_enum_type=Zygosity, partition_by_enum_type=Role,
)

ROLES_COLUMN = column("allele_in_roles", table="fa")
ZYGOSITY_COLUMN = column("zygosity_in_roles", table="fa")


def compound_sql(role: Role, zygosity: Zygosity) -> str:
    mask = translator.apply_mask(0, zygosity.value, role)
    return (
        f"(fa.allele_in_roles & {role.value}) <> 0 AND "
        f"(fa.zygosity_in_roles & {mask}) <> 0"
    )


def to_sql(query: str) -> Expression:
    return transform_attribute_query_to_sql_expression(
        Role, query, ROLES_COLUMN,
        complementary_type=Zygosity,
        complementary_column=ZYGOSITY_COLUMN,
    )


def test_compound_gives_and_of_role_and_zygosity_mask() -> None:
    result = to_sql("prb~homozygous")

    assert isinstance(result, And)
    assert result.sql() == compound_sql(Role.prb, Zygosity.homozygous)


@pytest.mark.parametrize(
    "query, role, zygosity",
    [
        ("prb~homozygous", Role.prb, Zygosity.homozygous),
        ("sib~heterozygous", Role.sib, Zygosity.heterozygous),
        ("PRB~Heterozygous", Role.prb, Zygosity.heterozygous),
        ("Sib~HOMOZYGOUS", Role.sib, Zygosity.homozygous),
    ],
)
def test_compound_matches_both_enum_names_case_insensitively(
    query: str, role: Role, zygosity: Zygosity,
) -> None:
    result = to_sql(query)

    assert result.sql() == compound_sql(role, zygosity)


def test_compound_with_undefined_zygosity_gives_zero_mask() -> None:
    result = to_sql("prb~undefined")

    assert translator.apply_mask(0, Zygosity.undefined.value, Role.prb) == 0
    assert result.sql() == (
        f"(fa.allele_in_roles & {Role.prb.value}) <> 0 AND "
        "(fa.zygosity_in_roles & 0) <> 0"
    )


def test_compound_resolves_main_alias() -> None:
    result = transform_attribute_query_to_sql_expression(
        Sex, "male~homozygous", column("s"),
        aliases=Sex.aliases(),
        complementary_type=Zygosity,
        complementary_column=ZYGOSITY_COLUMN,
    )

    sex_translator = BitmaskEnumTranslator(
        main_enum_type=Zygosity, partition_by_enum_type=Sex,
    )
    mask = sex_translator.apply_mask(0, Zygosity.homozygous.value, Sex.male)
    assert result.sql() == (
        f"(s & {Sex.male.value}) <> 0 AND "
        f"(fa.zygosity_in_roles & {mask}) <> 0"
    )


@pytest.mark.parametrize(
    "query, expected",
    [
        (
            "any([prb~homozygous, sib~homozygous])",
            (
                f"({compound_sql(Role.prb, Zygosity.homozygous)}) OR "
                f"({compound_sql(Role.sib, Zygosity.homozygous)})"
            ),
        ),
        (
            "not (prb~homozygous or sib) and mom~heterozygous",
            (
                f"NOT (({compound_sql(Role.prb, Zygosity.homozygous)}) OR "
                f"(fa.allele_in_roles & {Role.sib.value}) <> 0) AND "
                f"({compound_sql(Role.mom, Zygosity.heterozygous)})"
            ),
        ),
    ],
)
def test_compound_mixes_with_other_query_nodes(
    query: str, expected: str,
) -> None:
    result = to_sql(query)

    assert result.sql() == expected


def test_any_of_compounds_gives_or() -> None:
    result = to_sql("any([prb~homozygous, sib~homozygous])")

    assert isinstance(result, Or)


def test_strip_compounds_removes_compound_before_transform() -> None:
    result = transform_attribute_query_to_sql_expression(
        Role, "prb~homozygous", ROLES_COLUMN,
        complementary_type=Zygosity,
        complementary_column=ZYGOSITY_COLUMN,
        strip_compounds=True,
    )

    assert result.sql() == f"(fa.allele_in_roles & {Role.prb.value}) <> 0"


def test_compound_without_complementary_type_is_not_supported() -> None:
    with pytest.raises(VisitError) as exc_info:
        transform_attribute_query_to_sql_expression(
            Role, "prb~homozygous", ROLES_COLUMN,
        )

    assert exc_info.value.rule == "compound"
    orig_exc = exc_info.value.orig_exc
    assert isinstance(orig_exc, AttributeQueryNotSupported)
    assert str(orig_exc) == (
        "This transformer cannot handle compounds since it's initialized "
        "to handle only 1 enum type <enum 'Role'>!"
    )


def test_compound_without_complementary_column_raises_value_error() -> None:
    with pytest.raises(VisitError) as exc_info:
        transform_attribute_query_to_sql_expression(
            Role, "prb~homozygous", ROLES_COLUMN,
            complementary_type=Zygosity,
        )

    assert exc_info.value.rule == "compound"
    orig_exc = exc_info.value.orig_exc
    assert isinstance(orig_exc, ValueError)
    assert str(orig_exc) == (
        "No column given for complementary enum in transformer for "
        "<enum 'Role'>, <enum 'Zygosity'>!"
    )


def test_compound_checks_type_before_column() -> None:
    with pytest.raises(VisitError) as exc_info:
        transform_attribute_query_to_sql_expression(
            Role, "prb~homozygous", ROLES_COLUMN,
            complementary_column=ZYGOSITY_COLUMN,
        )

    assert isinstance(exc_info.value.orig_exc, AttributeQueryNotSupported)


def test_compound_with_unknown_main_name_fails_assertion() -> None:
    with pytest.raises(VisitError) as exc_info:
        to_sql("xyz~homozygous")

    assert exc_info.value.rule == "compound"
    assert isinstance(exc_info.value.orig_exc, AssertionError)


def test_compound_with_unknown_complementary_name_fails_assertion() -> None:
    with pytest.raises(VisitError) as exc_info:
        to_sql("prb~xyz")

    orig_exc = exc_info.value.orig_exc
    assert isinstance(orig_exc, AssertionError)
    assert str(orig_exc) == (
        "xyz not in dict_keys(['undefined', 'homozygous', 'heterozygous'])"
    )
