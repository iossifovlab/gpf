"""Pin the constructor of BitmaskEnumTranslator."""
# pylint: disable=missing-function-docstring
import logging
import re
from enum import Enum

import pytest

from gpf.utils.variant_utils import BitmaskEnumTranslator
from gpf.variants.attributes import Role, Sex, Status, Zygosity

LOGGER_NAME = "gpf.utils.variant_utils"
EMPTY_MAX = re.escape("max() iterable argument is empty")
PARTITION_ZERO = re.escape(
    "Cannot create translator partitioning for enum"
    "if a partitioning value is 0")
WARNING_TEXT = "Created bitwise translator with values larger than 64 bits!"


class M(Enum):
    A = 1
    B = 2
    C = 8


class P(Enum):
    X = 1
    Y = 4


def test_zygosity_by_status() -> None:
    translator = BitmaskEnumTranslator(
        main_enum_type=Zygosity, partition_by_enum_type=Status)

    assert translator.main_enum_type is Zygosity
    assert translator.partition_by_enum_type is Status
    assert translator.main_indexes == {"homozygous": 0, "heterozygous": 1}
    assert translator.tuple_length == 2
    assert translator.partition_indexes == {
        "unaffected": 0, "affected": 1, "unspecified": 2,
    }
    assert translator.partitions_count == 3
    assert translator.total_bits == 6


def test_zygosity_undefined_is_not_a_main_key() -> None:
    translator = BitmaskEnumTranslator(
        main_enum_type=Zygosity, partition_by_enum_type=Status)

    assert "undefined" not in translator.main_indexes


def test_zygosity_by_sex_skips_aliases() -> None:
    translator = BitmaskEnumTranslator(
        main_enum_type=Zygosity, partition_by_enum_type=Sex)

    assert translator.partition_indexes == {"M": 0, "F": 1, "U": 2}
    assert translator.total_bits == 6


def test_zygosity_by_role_counts_unused_bits() -> None:
    translator = BitmaskEnumTranslator(
        main_enum_type=Zygosity, partition_by_enum_type=Role)

    assert len(translator.partition_indexes) == 23
    assert translator.partition_indexes["maternal_grandmother"] == 0
    assert translator.partition_indexes["unknown"] == 25
    assert not {13, 14, 15} & set(translator.partition_indexes.values())
    assert translator.partitions_count == 26
    assert translator.total_bits == 52


def test_sparse_main_and_partition_bits() -> None:
    translator = BitmaskEnumTranslator(
        main_enum_type=M, partition_by_enum_type=P)

    assert translator.main_indexes == {"A": 0, "B": 1, "C": 3}
    assert translator.tuple_length == 4
    assert translator.partition_indexes == {"X": 0, "Y": 2}
    assert translator.partitions_count == 3
    assert translator.total_bits == 12
    assert translator.apply_mask(0, M.C.value, P.Y) == 2048


def test_partition_alias_adds_no_key() -> None:
    class PAlias(Enum):
        X = 1
        Y = 1  # ruff: ignore[non-unique-enums]

    translator = BitmaskEnumTranslator(
        main_enum_type=M, partition_by_enum_type=PAlias)

    assert translator.partition_indexes == {"X": 0}


def test_invalid_main_value_names_the_partition_enum() -> None:
    class MBad(Enum):
        A = 1
        B = 3

    with pytest.raises(ValueError, match=re.escape(
            "Encountered an invalid bitmask value 3 in enum <enum 'P'>")):
        BitmaskEnumTranslator(main_enum_type=MBad, partition_by_enum_type=P)


def test_invalid_partition_value() -> None:
    class P3(Enum):
        X = 1
        Y = 6

    with pytest.raises(ValueError, match=re.escape(
            "Encountered an invalid bitmask value 6 in enum <enum 'P3'>")):
        BitmaskEnumTranslator(main_enum_type=M, partition_by_enum_type=P3)


def test_partition_value_zero_raises() -> None:
    class PZero(Enum):
        X = 0
        Y = 1

    with pytest.raises(ValueError, match=PARTITION_ZERO):
        BitmaskEnumTranslator(main_enum_type=M, partition_by_enum_type=PZero)


def test_zygosity_as_partition_raises_for_zero() -> None:
    with pytest.raises(ValueError, match=PARTITION_ZERO):
        BitmaskEnumTranslator(
            main_enum_type=Status, partition_by_enum_type=Zygosity)


def test_main_with_only_zero_raises_from_max() -> None:
    class MZero(Enum):
        A = 0

    with pytest.raises(ValueError, match=EMPTY_MAX):
        BitmaskEnumTranslator(main_enum_type=MZero, partition_by_enum_type=P)


def test_empty_main_raises_from_max() -> None:
    class MEmpty(Enum):
        pass

    with pytest.raises(ValueError, match=EMPTY_MAX):
        BitmaskEnumTranslator(main_enum_type=MEmpty, partition_by_enum_type=P)


def test_empty_partition_raises_from_max() -> None:
    class PEmpty(Enum):
        pass

    with pytest.raises(ValueError, match=EMPTY_MAX):
        BitmaskEnumTranslator(main_enum_type=M, partition_by_enum_type=PEmpty)


def test_negative_main_value_raises_invalid_bitmask_value() -> None:
    class MNeg(Enum):
        A = -1

    with pytest.raises(ValueError, match=re.escape(
            "Encountered an invalid bitmask value -1 in enum <enum 'P'>")):
        BitmaskEnumTranslator(main_enum_type=MNeg, partition_by_enum_type=P)


def test_negative_partition_value_raises_invalid_bitmask_value() -> None:
    class PNeg(Enum):
        X = 1
        Y = -1

    with pytest.raises(ValueError, match=re.escape(
            "Encountered an invalid bitmask value -1 in enum <enum 'PNeg'>")):
        BitmaskEnumTranslator(main_enum_type=M, partition_by_enum_type=PNeg)


def test_negative_float_main_value_raises_invalid_bitmask_value() -> None:
    class MNegFloat(Enum):
        A = -2.0

    with pytest.raises(ValueError, match=re.escape(
            "Encountered an invalid bitmask value -2.0 in enum <enum 'P'>")):
        BitmaskEnumTranslator(
            main_enum_type=MNegFloat, partition_by_enum_type=P)


def test_string_main_value_raises_type_error() -> None:
    class MStr(Enum):
        A = "a"

    with pytest.raises(TypeError, match="must be real number, not str"):
        BitmaskEnumTranslator(main_enum_type=MStr, partition_by_enum_type=P)


def test_fractional_main_value_gives_index_minus_one() -> None:
    class MHalf(Enum):
        A = 0.5
        B = 1

    translator = BitmaskEnumTranslator(
        main_enum_type=MHalf, partition_by_enum_type=P)

    assert translator.main_indexes == {"A": -1, "B": 0}
    assert translator.tuple_length == 1


def test_fractional_partition_value_gives_zero_bits() -> None:
    class PHalf(Enum):
        X = 0.5

    translator = BitmaskEnumTranslator(
        main_enum_type=M, partition_by_enum_type=PHalf)

    assert translator.partition_indexes == {"X": -1}
    assert translator.partitions_count == 0
    assert translator.total_bits == 0


class MainBit7(Enum):
    M0 = 1 << 7


class PartBit7(Enum):
    P0 = 1 << 7


class MainBit31(Enum):
    M0 = 1 << 31


class PartBits01(Enum):
    P0 = 1
    P1 = 2


@pytest.mark.parametrize("main,part", [
    (MainBit7, PartBit7),
    (MainBit31, PartBits01),
])
def test_exactly_64_bits_logs_nothing(
    caplog: pytest.LogCaptureFixture,
    main: type[Enum],
    part: type[Enum],
) -> None:
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        translator = BitmaskEnumTranslator(
            main_enum_type=main, partition_by_enum_type=part)

    assert translator.total_bits == 64
    assert caplog.records == []


def test_above_64_bits_logs_a_warning_and_stays_usable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class C(Enum):
        A = 1 << 8

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        translator = BitmaskEnumTranslator(
            main_enum_type=MainBit7, partition_by_enum_type=C)

    assert translator.total_bits == 72
    assert [(r.name, r.levelno, r.getMessage()) for r in caplog.records] == [
        (LOGGER_NAME, logging.WARNING, WARNING_TEXT),
    ]
    assert translator.apply_mask(0, 128, C.A) == 2361183241434822606848
