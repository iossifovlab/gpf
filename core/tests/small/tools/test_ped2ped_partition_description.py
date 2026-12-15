# pylint: disable=W0621,C0114,C0116,protected-access
import argparse
import hashlib
import pathlib
import re
import textwrap

import pandas as pd
import pytest
from gain.genomic_resources.testing import setup_pedigree

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.loader import FamiliesLoader
from gpf.tools.ped2ped import _handle_partition_description, main

pytestmark = pytest.mark.usefixtures("clean_genomic_context")

# The family bins of the `pedigree_path` persons at family_bin_size=10.
_BINS_AT_SIZE_10 = {
    "f1.dad": 9, "f1.mom": 9, "f1.prb": 9,
    "f2.mom": 6, "f2.prb": 6,
}


@pytest.fixture
def pedigree_path(tmp_path: pathlib.Path) -> pathlib.Path:
    return setup_pedigree(tmp_path / "input" / "fams.ped", textwrap.dedent(
        """
        familyId personId dadId  momId  sex    status role
        f1       f1.dad   0      0      male   1      dad
        f1       f1.mom   0      0      female 1      mom
        f1       f1.prb   f1.dad f1.mom male   2      prb
        f2       f2.mom   0      0      female 1      mom
        f2       f2.prb   0      f2.mom male   2      prb
        """))


@pytest.fixture
def families(pedigree_path: pathlib.Path) -> FamiliesData:
    return FamiliesLoader(str(pedigree_path)).load()


def _write(path: pathlib.Path, content: str) -> pathlib.Path:
    path.write_text(textwrap.dedent(content))
    return path


@pytest.fixture
def family_bin_conf(tmp_path: pathlib.Path) -> pathlib.Path:
    return _write(tmp_path / "pd.conf", """
        [family_bin]
        family_bin_size=10
        """)


def _expected_bin(family_id: str, size: int) -> int:
    digest = hashlib.sha256(family_id.encode()).digest()
    return int.from_bytes(digest, "big") % size


def _family_bins(families: FamiliesData) -> dict[str, object]:
    return {
        person.person_id: person.get_attr("family_bin")
        for family in families.values()
        for person in family.persons.values()
    }


def _has_any_family_bin(families: FamiliesData) -> bool:
    return any(
        person.has_attr("family_bin")
        for family in families.values()
        for person in family.persons.values()
    )


@pytest.mark.parametrize("partition_description", [None, ""])
def test_no_partition_description_leaves_families_unchanged(
    families: FamiliesData,
    partition_description: str | None,
) -> None:
    ped_df = families.ped_df

    result = _handle_partition_description(
        families,
        argparse.Namespace(partition_description=partition_description))

    assert result is families
    assert families._ped_df is ped_df
    assert not _has_any_family_bin(families)


@pytest.mark.parametrize("partition_description", [None, ""])
def test_no_partition_description_leaves_empty_families_unchanged(
    partition_description: str | None,
) -> None:
    families = FamiliesData.from_families({})
    ped_df = families.ped_df

    result = _handle_partition_description(
        families,
        argparse.Namespace(partition_description=partition_description))

    assert result is families
    assert families.ped_df is ped_df


def test_conf_family_bins_set_every_person_of_each_family(
    families: FamiliesData,
    family_bin_conf: pathlib.Path,
) -> None:
    result = _handle_partition_description(
        families,
        argparse.Namespace(partition_description=str(family_bin_conf)))

    assert result is families
    assert _family_bins(families) == _BINS_AT_SIZE_10


def test_family_bin_is_sha256_of_family_id_modulo_size(
    families: FamiliesData,
    family_bin_conf: pathlib.Path,
) -> None:
    _handle_partition_description(
        families,
        argparse.Namespace(partition_description=str(family_bin_conf)))

    for family in families.values():
        expected = _expected_bin(family.family_id, 10)
        for person in family.persons.values():
            assert person.get_attr("family_bin") == expected
            assert isinstance(person.get_attr("family_bin"), int)
            assert not isinstance(person.get_attr("family_bin"), bool)


def test_family_bin_clears_cached_ped_df(
    families: FamiliesData,
    family_bin_conf: pathlib.Path,
) -> None:
    old_ped_df = families.ped_df
    assert "family_bin" not in old_ped_df.columns

    _handle_partition_description(
        families,
        argparse.Namespace(partition_description=str(family_bin_conf)))

    assert families._ped_df is None
    new_ped_df = families.ped_df
    assert pd.api.types.is_integer_dtype(new_ped_df["family_bin"])
    assert dict(zip(
        new_ped_df["person_id"], new_ped_df["family_bin"], strict=True,
    )) == _BINS_AT_SIZE_10


def test_family_bin_does_not_depend_on_family_order(
    tmp_path: pathlib.Path,
    family_bin_conf: pathlib.Path,
) -> None:
    reversed_path = setup_pedigree(tmp_path / "rev.ped", textwrap.dedent(
        """
        familyId personId dadId  momId  sex    status role
        f2       f2.mom   0      0      female 1      mom
        f2       f2.prb   0      f2.mom male   2      prb
        f1       f1.dad   0      0      male   1      dad
        f1       f1.mom   0      0      female 1      mom
        f1       f1.prb   f1.dad f1.mom male   2      prb
        """))
    families = FamiliesLoader(str(reversed_path)).load()

    _handle_partition_description(
        families,
        argparse.Namespace(partition_description=str(family_bin_conf)))

    assert _family_bins(families) == _BINS_AT_SIZE_10


def test_family_bin_reaches_missing_persons(
    tmp_path: pathlib.Path,
    family_bin_conf: pathlib.Path,
) -> None:
    path = setup_pedigree(tmp_path / "gen.ped", textwrap.dedent(
        """
        familyId personId dadId  momId  sex    status role generated
        f1       f1.dad   0      0      male   1      dad  True
        f1       f1.mom   0      0      female 1      mom  False
        f1       f1.prb   f1.dad f1.mom male   2      prb  False
        """))
    families = FamiliesLoader(str(path)).load()
    dad = families.persons_by_person_id["f1.dad"][0]
    assert dad.missing
    assert dad not in families["f1"].members_in_order

    _handle_partition_description(
        families,
        argparse.Namespace(partition_description=str(family_bin_conf)))

    assert dad.get_attr("family_bin") == 9


def test_yaml_partition_description(
    families: FamiliesData,
    tmp_path: pathlib.Path,
) -> None:
    yaml_path = _write(tmp_path / "pd.yaml", """
        family_bin:
          family_bin_size: 3
        """)

    _handle_partition_description(
        families,
        argparse.Namespace(partition_description=str(yaml_path)))

    assert _family_bins(families) == {
        "f1.dad": 1, "f1.mom": 1, "f1.prb": 1,
        "f2.mom": 1, "f2.prb": 1,
    }


@pytest.mark.parametrize("content", [
    "[region_bin]\nchromosomes = 1\nregion_length = 100\n",
    "",
    "[family_bin]\nfamily_bin_size=0\n",
])
def test_no_family_bins_raises_and_keeps_cache(
    families: FamiliesData,
    tmp_path: pathlib.Path,
    content: str,
) -> None:
    conf = tmp_path / "pd.conf"
    conf.write_text(content)
    families["f1"].persons["f1.dad"].set_attr("family_bin", 7)
    persons_before = [
        person.to_json()
        for family in families.values()
        for person in family.persons.values()
    ]
    ped_df = families.ped_df

    with pytest.raises(ValueError, match=r"does not define family bins\."):
        _handle_partition_description(
            families,
            argparse.Namespace(partition_description=str(conf)))

    assert families._ped_df is ped_df
    assert [
        person.to_json()
        for family in families.values()
        for person in family.persons.values()
    ] == persons_before


@pytest.mark.parametrize("suffix", [".txt", ".yml"])
def test_unsupported_suffix_raises(
    families: FamiliesData,
    tmp_path: pathlib.Path,
    suffix: str,
) -> None:
    path = _write(tmp_path / f"pd{suffix}", """
        family_bin:
          family_bin_size: 3
        """)
    ped_df = families.ped_df

    with pytest.raises(
            ValueError,
            match=re.escape(
                f"unsupported partition description format <{suffix}>")):
        _handle_partition_description(
            families,
            argparse.Namespace(partition_description=str(path)))

    assert families._ped_df is ped_df


def test_missing_file_raises(
    families: FamiliesData,
    tmp_path: pathlib.Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        _handle_partition_description(
            families,
            argparse.Namespace(
                partition_description=str(tmp_path / "missing.conf")))


@pytest.mark.parametrize("content", [
    pytest.param(
        "[region_bin]\nchromosomes = 1\nregion_length = 100\n",
        id="region-only"),
    pytest.param("", id="empty"),
    pytest.param("[family_bin]\nfamily_bin_size=0\n", id="zero-size"),
])
def test_empty_families_without_family_bins_raise_and_keep_cache(
    tmp_path: pathlib.Path,
    content: str,
) -> None:
    conf = _write(tmp_path / "pd.conf", content)
    families = FamiliesData.from_families({})
    ped_df = families.ped_df

    with pytest.raises(ValueError, match=r"does not define family bins\."):
        _handle_partition_description(
            families,
            argparse.Namespace(partition_description=str(conf)))

    assert families.ped_df is ped_df


@pytest.mark.parametrize("with_pd", [True, False])
def test_main_writes_family_bin_column(
    pedigree_path: pathlib.Path,
    family_bin_conf: pathlib.Path,
    tmp_path: pathlib.Path,
    *,
    with_pd: bool,
) -> None:
    out = tmp_path / "out.ped"
    argv = [str(pedigree_path), "--output", str(out)]
    if with_pd:
        argv += ["--pd", str(family_bin_conf)]

    main(argv)

    df = pd.read_csv(out, sep="\t")
    if with_pd:
        assert pd.api.types.is_integer_dtype(df["family_bin"])
        bins = df.groupby("familyId")["family_bin"].unique()
        assert {
            family_id: values.tolist() for family_id, values in bins.items()
        } == {"f1": [9], "f2": [6]}
    else:
        assert "family_bin" not in df.columns
