# pylint: disable=W0621,C0114,C0116,W0212,W0613,too-many-lines
"""Pin the behavior of DenovoLoader._flexible_denovo_load_internal."""
import logging
import pathlib
import textwrap
from typing import Any

import numpy as np
import pandas as pd
import pytest
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.genomic_resources.testing import (
    setup_denovo,
    setup_genome,
    setup_pedigree,
)

from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants_loaders.dae.loader import DenovoLoader

RECORD_COLUMNS = [
    "chrom", "position", "reference", "alternative",
    "family_id", "genotype", "best_state",
]


@pytest.fixture
def loader(
    denovo_families: FamiliesData,
    denovo_default_style: pathlib.Path,
    acgt_genome_19: ReferenceGenome,
) -> DenovoLoader:
    return DenovoLoader(
        denovo_families, str(denovo_default_style), genome=acgt_genome_19)


@pytest.fixture
def own_families(tmp_path: pathlib.Path) -> FamiliesData:
    ped_path = setup_pedigree(
        tmp_path / "own" / "in.ped",
        """
        familyId personId dadId  momId  sex status role
        f1       m1       0      0      2   1      mom
        f1       d1       0      0      1   1      dad
        f1       p1       d1     m1     1   2      prb
        f2       m2       0      0      2   1      mom
        f2       d2       0      0      1   1      dad
        f2       p2       d2     m2     1   2      prb
        """)
    return FamiliesLoader(ped_path).load()


def _denovo(tmp_path: pathlib.Path, content: str) -> str:
    return str(setup_denovo(
        tmp_path / "data" / "in.tsv", textwrap.dedent(content)))


def _load(
    loader: DenovoLoader,
    path: str,
    families: FamiliesData,
    genome: ReferenceGenome | None = None,
    **kwargs: Any,
) -> tuple[pd.DataFrame, Any]:
    return loader._flexible_denovo_load_internal(
        path, genome if genome is not None else loader.genome, families,
        **kwargs)


def _gt(frame: pd.DataFrame) -> list[list[list[int]]]:
    return [gt.tolist() for gt in frame["genotype"]]


def _bs(frame: pd.DataFrame) -> list[list[list[int]]]:
    return [bs.tolist() for bs in frame["best_state"]]


# Asserts


def test_families_none_raises_assertion_error(
    loader: DenovoLoader, denovo_default_style: pathlib.Path,
) -> None:
    with pytest.raises(AssertionError):
        _load(loader, str(denovo_default_style), None)  # type: ignore


def test_families_wrong_type_raises_assertion_error(
    loader: DenovoLoader, denovo_default_style: pathlib.Path,
) -> None:
    with pytest.raises(AssertionError) as excinfo:
        _load(loader, str(denovo_default_style), "bla")  # type: ignore

    assert str(excinfo.value) == "families must be an instance of FamiliesData!"


def test_falsy_genome_raises_assertion_error(
    loader: DenovoLoader,
    denovo_default_style: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    with pytest.raises(AssertionError) as excinfo:
        loader._flexible_denovo_load_internal(
            str(denovo_default_style),
            None,  # type: ignore
            denovo_families)

    assert str(excinfo.value) == "You must provide a genome object!"


# Column defaults


def test_default_columns_read_chrom_pos_ref_alt_person_id(
    loader: DenovoLoader,
    denovo_default_style: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    frame, extra = _load(loader, str(denovo_default_style), denovo_families)

    assert list(frame.columns) == RECORD_COLUMNS
    assert frame[["chrom", "position", "reference", "alternative",
                  "family_id"]].to_numpy().tolist() == [
        ["1", 1, "A", "T", "f1"],
        ["2", 1, "A", "T", "f1"],
        ["2", 5, "A", "T", "f2"],
        ["3", 1, "A", "T", "f3"],
    ]
    assert extra == []


def test_chrom_without_pos_falls_back_to_default_pair(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id CHR
        1     1   A   T   p1        9
    """)

    frame, extra = _load(
        loader, path, denovo_families, denovo_chrom="CHR")

    assert frame["chrom"].tolist() == ["1"]
    assert frame["position"].tolist() == [1]
    assert extra == ["CHR"]


def test_ref_without_alt_falls_back_to_default_pair(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id REF
        1     1   A   T   p1        G
    """)

    frame, extra = _load(loader, path, denovo_families, denovo_ref="REF")

    assert frame["reference"].tolist() == ["A"]
    assert frame["alternative"].tolist() == ["T"]
    assert extra == ["REF"]


def test_family_id_alone_defaults_person_id_column(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id familyId
        1     1   A   T   p1        f1
    """)

    frame, extra = _load(
        loader, path, denovo_families, denovo_family_id="familyId")

    assert frame["family_id"].tolist() == ["f1"]
    assert _gt(frame) == [[[0, 0, 0, 0], [0, 0, 1, 0]]]
    assert frame["best_state"].tolist() == [None]
    assert extra == []


def test_sep_none_reads_tab_separated_file(
    loader: DenovoLoader,
    denovo_default_style: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    frame, _ = _load(
        loader, str(denovo_default_style), denovo_families,
        denovo_sep=None)

    assert len(frame) == 4


def test_custom_sep_reads_comma_separated_file(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = tmp_path / "in.csv"
    path.write_text("chrom,pos,ref,alt,person_id\n1,1,A,T,p1\n")

    frame, _ = _load(loader, str(path), denovo_families, denovo_sep=",")

    assert frame[["chrom", "position", "family_id"]].to_numpy().tolist() \
        == [["1", 1, "f1"]]


# The read of the file


def test_comment_lines_are_skipped(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        ## a comment line
        chrom pos ref alt person_id
        ## another comment line
        1     1   A   T   p1
    """)

    frame, _ = _load(loader, path, denovo_families)

    assert frame["family_id"].tolist() == ["f1"]


def test_empty_values_stay_empty_strings(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = tmp_path / "in.tsv"
    path.write_text(
        "chrom\tpos\tref\talt\tperson_id\tnote\n1\t1\tA\tT\tp1\t\n")

    frame, extra = _load(loader, str(path), denovo_families)

    assert frame["note"].tolist() == [""]
    assert extra == ["note"]


def test_named_columns_are_read_as_strings(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId chrom pos ref alt bestState
        f1       1     1   A   T   2||2||1||2/0||0||1||0
    """)

    frame, _ = _load(
        loader, path, denovo_families,
        denovo_family_id="familyId", denovo_best_state="bestState")

    assert frame["chrom"].tolist() == ["1"]
    assert isinstance(frame["chrom"].iloc[0], str)


# Locus


def test_location_splits_into_chrom_and_position(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId location ref alt bestState
        f1       2:7      A   T   2||2||1||2/0||0||1||0
    """)

    frame, extra = _load(
        loader, path, denovo_families,
        denovo_location="location",
        denovo_family_id="familyId", denovo_best_state="bestState")

    assert frame[["chrom", "position"]].to_numpy().tolist() == [["2", 7]]
    assert extra == []


def test_chrom_and_pos_columns_by_name(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        CHR POS ref alt person_id
        3   9   A   T   p3
    """)

    frame, extra = _load(
        loader, path, denovo_families, denovo_chrom="CHR", denovo_pos="POS")

    assert frame[["chrom", "position"]].to_numpy().tolist() == [["3", 9]]
    assert extra == []


# Variant


def test_variant_column_converts_sub_ins_and_del(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        location variant   person_id
        1:5      sub(A->T) p1
        1:6      ins(GG)   p1
        1:6      del(2)    p1
    """)

    frame, extra = _load(
        loader, path, denovo_families,
        denovo_location="location", denovo_variant="variant")

    assert frame[["chrom", "position", "reference", "alternative"]] \
        .to_numpy().tolist() == [
        ["1", 5, "A", "AGG"],
        ["1", 5, "A", "T"],
        ["1", 5, "ACG", "A"],
    ]
    assert extra == []


def test_variant_on_unknown_chromosome_is_dropped(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
    caplog: pytest.LogCaptureFixture,
) -> None:
    path = _denovo(tmp_path, """
        familyId location variant   bestState
        f1       1:5      sub(A->T) 2||2||1||2/0||0||1||0
        f1       9:5      sub(A->T) 2||2||1||2/0||0||1||0
    """)

    with caplog.at_level(logging.WARNING):
        frame, _ = _load(
            loader, path, denovo_families,
            denovo_location="location", denovo_variant="variant",
            denovo_family_id="familyId", denovo_best_state="bestState")

    assert frame[["chrom", "position", "reference", "alternative"]] \
        .to_numpy().tolist() == [["1", 5.0, "A", "T"]]
    assert frame["position"].dtype == np.float64
    assert "chromosome 9 not found in the reference genome" in caplog.text


def test_variant_check_uses_loader_genome_and_conversion_uses_parameter(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    other_genome = setup_genome(
        tmp_path / "other" / "genome.fa",
        f"""
        >1
        {25 * "GGTT"}
        >4
        {25 * "GGTT"}
        """,
    )
    path = _denovo(tmp_path, """
        location variant person_id
        1:6      del(1)  p1
        4:6      del(1)  p1
    """)

    frame, _ = _load(
        loader, path, denovo_families, genome=other_genome,
        denovo_location="location", denovo_variant="variant")

    assert frame[["chrom", "position", "reference", "alternative"]] \
        .to_numpy().tolist() == [["1", 5.0, "GG", "G"]]


# Extra attributes


def test_extra_attributes_are_sorted_columns_minus_named_ones(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        zeta chrom pos ref alt person_id alpha
        z1   1     1   A   T   p1        a1
    """)

    frame, extra = _load(loader, path, denovo_families)

    assert extra == ["alpha", "zeta"]
    assert list(frame.columns) == [*RECORD_COLUMNS, "alpha", "zeta"]
    assert frame[["alpha", "zeta"]].to_numpy().tolist() == [["a1", "z1"]]


# Person mode


def test_person_mode_with_family_column_gives_one_record_per_family(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id familyId
        1     1   A   T   p1        f1
        1     1   A   T   s1        f1
    """)

    frame, extra = _load(
        loader, path, denovo_families, denovo_family_id="familyId")

    assert frame["family_id"].tolist() == ["f1"]
    assert _gt(frame) == [[[0, 0, 0, 0], [0, 0, 1, 1]]]
    assert extra == []


def test_person_mode_without_family_column_gives_one_record_per_person(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
        1     1   A   T   p1
        1     1   A   T   s1
    """)

    frame, _ = _load(loader, path, denovo_families)

    assert frame["family_id"].tolist() == ["f1", "f1"]
    assert _gt(frame) == [
        [[0, 0, 0, 0], [0, 0, 1, 0]],
        [[0, 0, 0, 0], [0, 0, 0, 1]],
    ]


def test_person_ids_split_on_comma_and_semicolon(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id familyId
        1     1   A   T   p1;s1     f1
        2     1   A   T   m1,d1     f1
    """)

    frame, _ = _load(
        loader, path, denovo_families, denovo_family_id="familyId")

    assert _gt(frame) == [
        [[0, 0, 0, 0], [0, 0, 1, 1]],
        [[0, 0, 0, 0], [1, 1, 0, 0]],
    ]


def test_person_mode_record_has_best_state_none(
    loader: DenovoLoader,
    denovo_default_style: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    frame, _ = _load(loader, str(denovo_default_style), denovo_families)

    assert frame["best_state"].tolist() == [None, None, None, None]
    assert _gt(frame)[3] == [[0], [1]]


def test_unknown_person_with_family_column_raises_key_error(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id familyId
        1     1   A   T   zz        f1
    """)

    with pytest.raises(KeyError) as excinfo:
        _load(loader, path, denovo_families, denovo_family_id="familyId")

    assert excinfo.value.args == (("f1", "zz"),)


def test_unknown_person_without_family_column_is_skipped(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    own_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
        1     1   A   T   p1,zz
    """)

    frame, _ = _load(loader, path, own_families)

    assert frame["family_id"].tolist() == ["f1"]
    assert _gt(frame) == [[[0, 0, 0], [0, 0, 1]]]
    assert own_families.persons_by_person_id["zz"] == []


def test_empty_person_item_is_skipped(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    own_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
        1     1   A   T   p2;m2,
    """)

    frame, _ = _load(loader, path, own_families)

    assert frame["family_id"].tolist() == ["f2"]
    assert _gt(frame) == [[[0, 0, 0], [1, 0, 1]]]
    assert "" in own_families.persons_by_person_id
    assert own_families.persons_by_person_id[""] == []


def test_person_in_two_families_raises_value_error(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ped_path = setup_pedigree(
        tmp_path / "twice" / "in.ped",
        """
        familyId personId dadId  momId  sex status role
        f1       m1       0      0      2   1      mom
        f1       p1       0      m1     1   2      prb
        f2       m2       0      0      2   1      mom
        f2       p1       0      m2     1   2      prb
        """)
    families = FamiliesLoader(ped_path).load()
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
        1     1   A   T   p1
    """)

    with caplog.at_level(logging.WARNING), pytest.raises(
            ValueError, match=r"^person p1 in multiple families$"):
        _load(loader, path, families)

    assert "person p1 is in multiple families" in caplog.text


def test_extra_attributes_come_from_first_row_of_group(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id familyId note
        1     1   A   T   p1        f1       first
        1     1   A   T   s1        f1       second
    """)

    frame, extra = _load(
        loader, path, denovo_families, denovo_family_id="familyId")

    assert extra == ["note"]
    assert frame["note"].tolist() == ["first"]


def test_person_mode_records_come_in_sort_order_of_group_keys(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
        3     1   A   T   p3
        2     5   A   T   p2
        1     1   A   T   p1
    """)

    frame, _ = _load(loader, path, denovo_families)

    assert frame[["chrom", "position", "family_id"]].to_numpy().tolist() \
        == [["1", 1, "f1"], ["2", 5, "f2"], ["3", 1, "f3"]]


def test_person_mode_genotype_sees_file_chromosome_before_adjust(
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
    denovo_default_style: pathlib.Path,
    acgt_genome_19: ReferenceGenome,
) -> None:
    mapping = tmp_path / "mapping.txt"
    mapping.write_text("1 X\n")
    mapped_loader = DenovoLoader(
        denovo_families, str(denovo_default_style), genome=acgt_genome_19,
        params={"chrom_mapping": str(mapping)})
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
        1     1   A   T   p1
    """)

    frame, _ = _load(mapped_loader, path, denovo_families)

    assert frame["chrom"].tolist() == ["X"]
    assert _gt(frame) == [[[0, 0, 0, 0], [0, 0, 1, 0]]]


def test_person_mode_with_header_only_raises_key_error_chrom(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
    """)

    with pytest.raises(KeyError) as excinfo:
        _load(loader, path, denovo_families)

    assert excinfo.value.args == ("chrom",)


def test_person_mode_with_only_unknown_persons_raises_key_error_chrom(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    own_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id
        1     1   A   T   zz
    """)

    with pytest.raises(KeyError) as excinfo:
        _load(loader, path, own_families)

    assert excinfo.value.args == ("chrom",)


def test_person_id_wins_over_family_id_with_best_state(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        chrom pos ref alt person_id familyId bestState
        1     1   A   T   p1        f1       2||2||1||2/0||0||1||0
    """)

    frame, extra = _load(
        loader, path, denovo_families,
        denovo_person_id="person_id", denovo_family_id="familyId",
        denovo_best_state="bestState")

    assert extra == []
    assert list(frame.columns) == RECORD_COLUMNS
    assert frame["best_state"].tolist() == [None]
    assert _gt(frame) == [[[0, 0, 0, 0], [0, 0, 1, 0]]]


# Family mode


def test_family_mode_best_state_column(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId chrom pos ref alt bestState note
        f1       1     1   A   T   2||2||1||2/0||0||1||0 n1
        f3       3     1   A   T   1/1                   n3
    """)

    frame, extra = _load(
        loader, path, denovo_families,
        denovo_family_id="familyId", denovo_best_state="bestState")

    assert list(frame.columns) == [*RECORD_COLUMNS, "note"]
    assert frame["family_id"].tolist() == ["f1", "f3"]
    assert frame["genotype"].tolist() == [None, None]
    assert _bs(frame) == [[[2, 2, 1, 2], [0, 0, 1, 0]], [[1], [1]]]
    assert frame["note"].tolist() == ["n1", "n3"]
    assert extra == ["note"]


def test_family_mode_genotype_column(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId chrom pos ref alt gt
        f2       2     5   A   T   0/0,0/0,0/1
    """)

    frame, extra = _load(
        loader, path, denovo_families,
        denovo_family_id="familyId", denovo_genotype="gt")

    assert frame["best_state"].tolist() == [None]
    assert _gt(frame) == [[[0, 0, 0], [0, 0, 1]]]
    assert extra == []


def test_family_mode_best_state_wins_over_genotype(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId chrom pos ref alt bestState gt
        f3       3     1   A   T   1/1       0/1
    """)

    frame, extra = _load(
        loader, path, denovo_families,
        denovo_family_id="familyId", denovo_best_state="bestState",
        denovo_genotype="gt")

    assert frame["genotype"].tolist() == [None]
    assert _bs(frame) == [[[1], [1]]]
    assert extra == []


def test_family_mode_with_header_only_returns_empty_frame(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId chrom pos ref alt bestState
    """)

    frame, extra = _load(
        loader, path, denovo_families,
        denovo_family_id="familyId", denovo_best_state="bestState")

    assert frame.empty
    assert list(frame.columns) == RECORD_COLUMNS
    assert extra == []


def test_family_mode_keeps_unknown_family_id(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId chrom pos ref alt bestState
        fx       1     1   A   T   1/1
    """)

    frame, _ = _load(
        loader, path, denovo_families,
        denovo_family_id="familyId", denovo_best_state="bestState")

    assert frame["family_id"].tolist() == ["fx"]


# The last step


def test_adjust_chrom_applies_to_result_chrom(
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
    acgt_genome_19: ReferenceGenome,
) -> None:
    path = _denovo(tmp_path, """
        familyId chrom pos ref alt bestState
        f3       3     1   A   T   1/1
    """)
    prefix_loader = DenovoLoader(
        denovo_families, path, genome=acgt_genome_19,
        params={
            "add_chrom_prefix": "chr",
            "denovo_family_id": "familyId",
            "denovo_best_state": "bestState",
        })

    frame, _ = _load(
        prefix_loader, path, denovo_families,
        denovo_family_id="familyId", denovo_best_state="bestState")

    assert frame["chrom"].tolist() == ["chr3"]


def test_rows_with_missing_reference_are_dropped(
    loader: DenovoLoader,
    tmp_path: pathlib.Path,
    denovo_families: FamiliesData,
) -> None:
    path = _denovo(tmp_path, """
        familyId location variant   bestState
        f3       3:1      sub(A->T) 1/1
        f3       7:1      sub(A->T) 1/1
    """)

    frame, _ = _load(
        loader, path, denovo_families,
        denovo_location="location", denovo_variant="variant",
        denovo_family_id="familyId", denovo_best_state="bestState")

    assert frame["chrom"].tolist() == ["3"]
    assert frame[["reference", "alternative"]].notna().all().all()
