# pylint: disable=C0114,C0116
import numpy as np
import pytest

from gpf.utils.variant_utils import GenotypeType, fgt2str, str2fgt


def test_fgt2str_writes_one_column_per_member_row() -> None:
    family_genotypes = np.array([[0, 1], [1, 1], [0, 0]], dtype=GenotypeType)

    result = fgt2str(family_genotypes)

    assert result == "0/1;1/1;0/0"


def test_fgt2str_writes_negative_values_as_dot() -> None:
    family_genotypes = np.array([[0, 1], [-1, 0], [1, -1]], dtype=GenotypeType)

    result = fgt2str(family_genotypes)

    assert result == "0/1;./0;1/."


def test_fgt2str_writes_each_negative_value_as_dot_not_only_minus_one() -> None:
    family_genotypes = np.array([[-2, -5]], dtype=GenotypeType)

    result = fgt2str(family_genotypes)

    assert result == "./."


def test_fgt2str_joins_rows_with_the_given_sep() -> None:
    family_genotypes = np.array([[0, 1], [-1, 0]], dtype=GenotypeType)

    result = fgt2str(family_genotypes, sep=",")

    assert result == "0/1,./0"


def test_fgt2str_of_an_empty_input_is_the_empty_string() -> None:
    family_genotypes = np.zeros(shape=(0, 2), dtype=GenotypeType)

    result = fgt2str(family_genotypes)

    assert result == ""


def test_fgt2str_reads_only_the_first_two_values_of_each_row() -> None:
    family_genotypes = np.array([[0, 1, 2], [1, 0, -1]], dtype=GenotypeType)

    result = fgt2str(family_genotypes)

    assert result == "0/1;1/0"


def test_fgt2str_raises_index_error_on_a_row_with_one_value() -> None:
    family_genotypes = np.array([[0], [1]], dtype=GenotypeType)

    with pytest.raises(IndexError):
        fgt2str(family_genotypes)


def test_str2fgt_returns_two_rows_with_one_column_per_member() -> None:
    result = str2fgt("0/1;1/1;0/0")

    assert result.shape == (2, 3)
    assert result.dtype == GenotypeType
    np.testing.assert_array_equal(
        result, np.array([[0, 1, 0], [1, 1, 0]], dtype=GenotypeType))


def test_str2fgt_reads_dot_as_minus_one() -> None:
    result = str2fgt("./0;1/.")

    np.testing.assert_array_equal(
        result, np.array([[-1, 1], [0, -1]], dtype=GenotypeType))


def test_str2fgt_reads_minus_one_token_as_minus_one() -> None:
    result = str2fgt("-1/0")

    np.testing.assert_array_equal(
        result, np.array([[-1], [0]], dtype=GenotypeType))


def test_str2fgt_reads_only_the_first_two_tokens_of_each_column() -> None:
    result = str2fgt("0/1/2;1/0/5")

    np.testing.assert_array_equal(
        result, np.array([[0, 1], [1, 0]], dtype=GenotypeType))


def test_str2fgt_of_fgt2str_is_the_transpose() -> None:
    family_genotypes = np.array([[0, 1], [-1, 0]], dtype=GenotypeType)

    result = str2fgt(fgt2str(family_genotypes))

    assert result.shape == (2, 2)
    np.testing.assert_array_equal(result, family_genotypes.T)


def test_str2fgt_always_splits_on_semicolon() -> None:
    text = fgt2str(
        np.array([[0, 1], [1, 0]], dtype=GenotypeType), sep=",")

    with pytest.raises(ValueError, match="invalid literal"):
        str2fgt(text)


@pytest.mark.parametrize("fgt", ["0", ".", "0/1;1"])
def test_str2fgt_raises_index_error_on_a_column_with_no_slash(
    fgt: str,
) -> None:
    with pytest.raises(IndexError):
        str2fgt(fgt)


def test_str2fgt_raises_value_error_on_the_empty_string() -> None:
    with pytest.raises(ValueError, match="invalid literal"):
        str2fgt("")
