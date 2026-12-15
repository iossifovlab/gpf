# pylint: disable=W0621,C0114,C0116,W0212,W0613
import io
import pathlib
import textwrap
from collections.abc import Callable, Generator
from contextlib import redirect_stdout
from datetime import datetime
from glob import glob
from itertools import groupby
from operator import itemgetter

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import pytest_mock
from gain.annotation.position_score_annotator import PositionScoreAnnotator
from gain.genomic_resources.genomic_context import (
    clear_registered_contexts,
)
from gain.genomic_resources.testing import (
    setup_denovo,
    setup_directories,
    setup_pedigree,
    setup_vcf,
)
from gain.utils.regions import Region

import gpf.parquet.schema2.annotate_schema2_parquet
from gpf.gpf_instance import GPFInstance
from gpf.parquet.schema2.annotate_schema2_parquet import cli, produce_regions
from gpf.parquet.schema2.loader import ParquetLoader
from gpf.testing.import_helpers import denovo_study, vcf_study
from gpf.testing.t4c8_import import t4c8_gpf

pytestmark = pytest.mark.usefixtures("clean_genomic_context")


@pytest.fixture
def t4c8_instance(tmp_path: pathlib.Path) -> Generator[GPFInstance, None, None]:
    root_path = tmp_path
    setup_directories(
        root_path,
        {
            "grr.yaml": textwrap.dedent(f"""
                id: t4c8_local
                type: directory
                directory: {root_path!s}
            """),
            "new_annotation.yaml": textwrap.dedent("""
                - position_score:
                    resource_id: three
                    attributes:
                    - source: score_three
                      name: score_A
                    - source: score_three
                      name: score_A_internal
                      internal: true
            """),
            "new_annotation_2.yaml": textwrap.dedent("""
                - position_score:
                    resource_id: three
                    attributes:
                    - source: score_three
                      name: score_A
                    - source: score_three
                      name: score_A_internal
                      internal: true
                - position_score: two
            """),
            "one": {
                "genomic_resource.yaml": textwrap.dedent("""
                        type: position_score
                        table:
                            filename: data.txt
                        scores:
                        - id: score_one
                          type: float
                          name: score
                """),
            },
            "two": {
                "genomic_resource.yaml": textwrap.dedent("""
                        type: position_score
                        table:
                            filename: data.txt
                        scores:
                        - id: score_two
                          type: float
                          name: score
                """),
            },
            "three": {
                "genomic_resource.yaml": textwrap.dedent("""
                        type: position_score
                        table:
                            filename: data.txt
                        scores:
                        - id: score_three
                          type: float
                          name: score
                """),
            },
        },
    )
    one_content = textwrap.dedent("""
        chrom  pos_begin  score
        chr1   4          0.01
        chr1   54         0.02
        chr1   90         0.03
        chr1   100        0.04
        chr1   119        0.05
        chr1   122        0.06
    """)
    two_content = textwrap.dedent("""
        chrom  pos_begin  score
        chr1   4          0.11
        chr1   54         0.12
        chr1   90         0.13
        chr1   100        0.14
        chr1   119        0.15
        chr1   122        0.16
    """)
    three_content = textwrap.dedent("""
        chrom  pos_begin  score
        chr1   4          0.21
        chr1   54         0.22
        chr1   90         0.23
        chr1   100        0.24
        chr1   119        0.25
        chr1   122        0.26
    """)
    setup_denovo(root_path / "one" / "data.txt", one_content)
    setup_denovo(root_path / "two" / "data.txt", two_content)
    setup_denovo(root_path / "three" / "data.txt", three_content)
    instance = t4c8_gpf(root_path)
    yield instance
    instance.shutdown()


@pytest.fixture
def t4c8_study_pedigree() -> str:
    return textwrap.dedent("""
        familyId personId dadId momId sex status role
        f1.1     mom1     0     0     2   1      mom
        f1.1     dad1     0     0     1   1      dad
        f1.1     ch1      dad1  mom1  2   2      prb
        f1.3     mom3     0     0     2   1      mom
        f1.3     dad3     0     0     1   1      dad
        f1.3     ch3      dad3  mom3  2   2      prb
    """)


@pytest.fixture
def t4c8_study_variants() -> str:
    return textwrap.dedent("""
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr1>
    ##contig=<ID=chr2>
    ##contig=<ID=chr3>
    #CHROM POS  ID REF ALT QUAL FILTER INFO FORMAT mom1 dad1 ch1 mom3 dad3 ch3
    chr1   4    .  T   G,TA .    .      .    GT     0/1  0/1  0/0 0/1  0/2  0/2
    chr1   54   .  T   C    .    .      .    GT     0/1  0/0  0/1 0/0  0/0  0/0
    chr1   90   .  G   C,GA .    .      .    GT     0/1  0/2  0/2 0/1  0/2  0/1
    chr1   100  .  T   G,TA .    .      .    GT     0/1  0/1  0/0 0/2  0/2  0/0
    chr1   119  .  A   G,C  .    .      .    GT     0/0  0/2  0/2 0/1  0/2  0/1
    chr1   122  .  A   C,AC .    .      .    GT     0/1  0/1  0/1 0/2  0/2  0/2
    """)


@pytest.fixture
def t4c8_study_variants_denovo() -> str:
    return textwrap.dedent("""
    chrom  position   ref   alt   family_id  genotype
    chr1   4          T     G,TA  f1.1       0/1,0/1,0/0
    chr1   54         T     C     f1.1       0/1,0/0,0/1
    chr1   90         G     C,GA  f1.1       0/1,0/2,0/2
    chr1   100        T     G,TA  f1.1       0/1,0/1,0/0
    chr1   119        A     G,C   f1.1       0/0,0/2,0/2
    chr1   122        A     C,AC  f1.1       0/1,0/1,0/1
    chr1   4          T     G,TA  f3.1       0/1,0/2,0/2
    chr1   54         T     C     f3.1       0/0,0/0,0/0
    chr1   90         G     C,GA  f3.1       0/1,0/2,0/1
    chr1   100        T     G,TA  f3.1       0/2,0/2,0/0
    chr1   119        A     G,C   f3.1       0/1,0/2,0/1
    chr1   122        A     C,AC  f3.1       0/2,0/2,0/2
    """)


@pytest.fixture
def t4c8_project_config() -> dict:
    return {
        "destination": {"storage_type": "schema2"},
        "annotation": [
            {"position_score": {
                "resource_id": "one",
                "attributes": [{
                    "source": "score_one",
                    "name": "score_A",
                }],
            }},
            {"position_score": "two"},
        ],
    }


@pytest.fixture
def t4c8_study_nonpartitioned(
    t4c8_instance: GPFInstance,
    t4c8_study_pedigree: str,
    t4c8_study_variants: str,
    t4c8_project_config: dict,
) -> str:
    root_path = pathlib.Path(t4c8_instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "study_nonpartitioned" / "pedigree" / "in.ped",
        t4c8_study_pedigree,
    )
    vcf_path = setup_vcf(
        root_path / "study_nonpartitioned" / "vcf" / "in.vcf.gz",
        t4c8_study_variants,
    )
    vcf_study(
        root_path, "study_nonpartitioned",
        ped_path, [vcf_path],
        gpf_instance=t4c8_instance,
        project_config_overwrite=t4c8_project_config,
    )
    return f"{root_path}/work_dir/study_nonpartitioned"


@pytest.fixture
def t4c8_study_partitioned(
    t4c8_instance: GPFInstance,
    t4c8_study_pedigree: str,
    t4c8_study_variants: str,
    t4c8_project_config: dict,
) -> str:
    root_path = pathlib.Path(t4c8_instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "study_partitioned" / "pedigree" / "in.ped",
        t4c8_study_pedigree,
    )
    vcf_path = setup_vcf(
        root_path / "study_partitioned" / "vcf" / "in.vcf.gz",
        t4c8_study_variants,
    )

    project_config_update = {
        "partition_description": {
            "region_bin": {
                "chromosomes": ["chr1"],
                "region_length": 100,
            },
            "frequency_bin": {
                "rare_boundary": 25.0,
            },
            "coding_bin": {
                "coding_effect_types": [
                    "frame-shift",
                    "noStart",
                    "missense",
                    "synonymous",
                ],
            },
            "family_bin": {
                "family_bin_size": 2,
            },
        },
    }
    vcf_study(
        root_path, "study_partitioned",
        ped_path, [vcf_path],
        gpf_instance=t4c8_instance,
        project_config_update=project_config_update,
        project_config_overwrite=t4c8_project_config,
    )
    return f"{root_path}/work_dir/study_partitioned"


@pytest.fixture
def t4c8_annotationless_study(
    t4c8_instance: GPFInstance,
    t4c8_study_pedigree: str,
    t4c8_study_variants: str,
) -> str:
    root_path = pathlib.Path(t4c8_instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "annotationless_study" / "pedigree" / "in.ped",
        t4c8_study_pedigree,
    )
    vcf_path = setup_vcf(
        root_path / "annotationless_study" / "vcf" / "in.vcf.gz",
        t4c8_study_variants,
    )
    vcf_study(
        root_path, "annotationless_study",
        ped_path, [vcf_path],
        gpf_instance=t4c8_instance,
        project_config_overwrite={
            "destination": {"storage_type": "schema2"},
            "annotation": [],
        },
    )
    return f"{root_path}/work_dir/annotationless_study"


@pytest.fixture
def t4c8_study_denovo(
    t4c8_instance: GPFInstance,
    t4c8_study_pedigree: str,
    t4c8_study_variants_denovo: str,
    t4c8_project_config: dict,
) -> str:
    root_path = pathlib.Path(t4c8_instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / "study_denovo" / "pedigree" / "in.ped",
        t4c8_study_pedigree,
    )
    dnv_path = setup_denovo(
        root_path / "study_denovo" / "denovo" / "variants.tsv",
        t4c8_study_variants_denovo,
    )

    config_update = {
        "input": {
            "denovo": {
                "chrom": "chrom",
                "pos": "position",
                "ref": "ref",
                "alt": "alt",
                "family_id": "family_id",
                "genotype": "genotype",
            },
        },
    }

    denovo_study(
        root_path, "study_denovo",
        ped_path, [dnv_path],
        gpf_instance=t4c8_instance,
        project_config_update=config_update,
        project_config_overwrite=t4c8_project_config,
    )
    return f"{root_path}/work_dir/study_denovo"


@pytest.fixture(params=["nonpartitioned", "partitioned",
                        "annotationless", "denovo"])
def study(
    t4c8_study_nonpartitioned: str,
    t4c8_study_partitioned: str,
    t4c8_annotationless_study: str,
    t4c8_study_denovo: str,
    request: pytest.FixtureRequest,
) -> str:
    if request.param == "nonpartitioned":
        return t4c8_study_nonpartitioned
    if request.param == "partitioned":
        return t4c8_study_partitioned
    if request.param == "denovo":
        return t4c8_study_denovo
    return t4c8_annotationless_study


def test_reannotate_parquet_metadata(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    cli([
        study, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    loader_result = ParquetLoader.load_from_dir(output_dir)

    result_pipeline = dict(loader_result.meta).pop("annotation_pipeline")

    expected_pipeline = textwrap.dedent(textwrap.dedent("""
        - position_score:
            resource_id: three
            attributes:
            - source: score_three
              name: score_A
            - source: score_three
              name: score_A_internal
              internal: true
        """))[1:]
    assert result_pipeline == expected_pipeline


def test_reannotate_parquet_symlinking(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    cli([
        study, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    loader_old = ParquetLoader.load_from_dir(study)
    loader_result = ParquetLoader.load_from_dir(output_dir)

    # check pedigree is symlinked
    pedigree_path = pathlib.Path(loader_result.layout.pedigree)
    assert pedigree_path.parent.is_symlink()
    assert pedigree_path.parent.exists()
    assert pedigree_path.samefile(loader_old.layout.pedigree)

    # check family variants are symlinked
    assert loader_result.layout.family is not None
    assert loader_old.layout.family is not None
    family_vs_path = pathlib.Path(loader_result.layout.family)
    assert family_vs_path.is_symlink()
    assert family_vs_path.exists()
    assert family_vs_path.samefile(loader_old.layout.family)


def test_reannotate_parquet_symlinking_relative(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    # Use relative path instead of absolute
    input_dir_parent = pathlib.Path(study).parent.absolute()
    study = str(pathlib.Path(study).relative_to(input_dir_parent))
    monkeypatch.chdir(input_dir_parent)

    cli([
        study, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    loader_old = ParquetLoader.load_from_dir(study)
    loader_result = ParquetLoader.load_from_dir(output_dir)

    # check pedigree is symlinked
    pedigree_path = pathlib.Path(loader_result.layout.pedigree)
    assert pedigree_path.parent.is_symlink()
    assert pedigree_path.parent.exists()
    assert pedigree_path.samefile(loader_old.layout.pedigree)

    # check family variants are symlinked
    assert loader_result.layout.family is not None
    assert loader_old.layout.family is not None
    family_vs_path = pathlib.Path(loader_result.layout.family)
    assert family_vs_path.is_symlink()
    assert family_vs_path.exists()
    assert family_vs_path.samefile(loader_old.layout.family)


def test_reannotate_parquet_variants(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    cli([
        study, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    loader_result = ParquetLoader.load_from_dir(output_dir)

    # check variants are correctly reannotated
    result = set()
    for sv in loader_result.fetch_summary_variants():
        assert not sv.has_attribute("score_two")
        assert sv.has_attribute("score_A")
        result.add(sv.get_attribute("score_A").pop())
    assert sorted(result) == pytest.approx(
        [0.21, 0.22, 0.23, 0.24, 0.25, 0.26], rel=1e-3)


def test_reannotate_parquet_merging(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = tmp_path / "out"
    work_dir = str(tmp_path / "work")

    cli([
        study, annotation_file_new,
        "-o", str(output_dir),
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "--region-size", "25",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    expected_pq_files = 5 if "study_partitioned" in study else 1

    # check only merged parquet files are left
    parquets_glob = str(output_dir / "summary" / "**" / "*.parquet")
    assert len(glob(parquets_glob, recursive=True)) == expected_pq_files

    # check all variants present
    loader_result = ParquetLoader.load_from_dir(str(output_dir))
    assert len(list(loader_result.fetch_summary_variants())) == 6


@pytest.mark.parametrize("region, positions, indices", [
    (None, [4, 54, 90, 100, 119, 122], [0, 1, 2, 3, 4, 5]),
    (Region("chr1", 95, 122), [90, 100, 119, 122], [2, 3, 4, 5]),
])
def test_reannotated_boundary_deletion_keeps_original_family_genotypes(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_pedigree: str,
    t4c8_project_config: dict,
    *,
    region: Region | None,
    positions: list[int],
    indices: list[int],
) -> None:
    root = pathlib.Path(t4c8_instance.dae_dir)
    vcf = setup_vcf(tmp_path / "boundary.vcf.gz", textwrap.dedent("""
    ##fileformat=VCFv4.2
    ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
    ##contig=<ID=chr1>
    #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT mom1 dad1 ch1 mom3 dad3 ch3
    chr1 4 . T G,TA . . . GT 0/1 0/1 0/0 0/1 0/2 0/2
    chr1 54 . T C . . . GT 0/1 0/0 0/1 0/0 0/0 0/0
    chr1 90 . GNNNNNNNNATAAGGATGGGGC G . . . GT 0/1 0/1 0/1 0/1 0/1 0/1
    chr1 100 . T G,TA . . . GT 0/1 0/1 0/0 0/2 0/2 0/0
    chr1 119 . A G,C . . . GT 0/0 0/2 0/2 0/1 0/2 0/1
    chr1 122 . A C,AC . . . GT 0/1 0/1 0/1 0/2 0/2 0/2
    """))
    vcf_study(
        root, "boundary",
        setup_pedigree(tmp_path / "boundary.ped", t4c8_study_pedigree),
        [vcf], gpf_instance=t4c8_instance,
        project_config_overwrite=t4c8_project_config,
    )
    original = ParquetLoader.load_from_dir(str(root / "work_dir/boundary"))
    output = tmp_path / "out"

    cli([
        original.layout.study, str(root.parent / "new_annotation.yaml"),
        "-o", str(output), "-w", str(tmp_path / "work"),
        "--grr", str(root.parent / "grr.yaml"), "-j", "1",
        "--region-size", "100", "-i", str(root / "gpf_instance.yaml"),
    ])
    reannotated = ParquetLoader.load_from_dir(str(output))
    rows = pq.read_table(output / "summary/merged.parquet").to_pylist()
    rows = [next(group) for _, group in groupby(
        rows, key=itemgetter("bucket_index", "summary_index"))]
    original_variants = list(original.fetch_variants(region))
    result = list(reannotated.fetch_variants(region))

    # The writer repeats the deletion after the variant at position 100.
    assert [row["position"] for row in rows] == [4, 54, 90, 100, 90, 119, 122]
    stored_keys = [(row["bucket_index"], row["summary_index"]) for row in rows]
    assert stored_keys[2] == stored_keys[4]
    expected_keys = [(100000, index) for index in indices]
    assert [sv.position for sv, _ in original_variants] == positions
    assert [
        (sv.ref_allele.get_attribute("bucket_index"), sv.summary_index)
        for sv, _ in original_variants
    ] == expected_keys
    assert [sv.position for sv, _ in result] == positions
    assert [
        (sv.ref_allele.get_attribute("bucket_index"), sv.summary_index)
        for sv, _ in result
    ] == expected_keys
    assert [
        {fv.family_id: fv.genotype for fv in fvs}
        for _, fvs in result
    ] == [
        {fv.family_id: fv.genotype for fv in fvs}
        for _, fvs in original_variants
    ]


def test_internal_attributes_reannotation(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    cli([
        study, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    # check internal attributes are not saved
    for sv in ParquetLoader.load_from_dir(output_dir).fetch_summary_variants():
        assert not sv.has_attribute("score_A_internal")


def test_autodetection_reannotate(
    mocker: pytest_mock.MockerFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    spy = mocker.spy(gpf.parquet.schema2.annotate_schema2_parquet,
                     "ReannotationPipeline")

    cli([
        t4c8_study_nonpartitioned, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    # Reannotation is autodetected from the dataset's embedded annotation.
    # ReannotationPipeline is constructed twice: once for the always-on plan
    # (_print_annotation_plan) and again by the in-process worker
    # (process_parquet, observable here because -j 1 runs it in-process).
    assert spy.call_count == 2


def test_reannotate_previous_pipeline_gets_explicit_work_dir(
    mocker: pytest_mock.MockerFixture,
    caplog: pytest.LogCaptureFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")
    spy = mocker.spy(gpf.parquet.schema2.annotate_schema2_parquet,
                     "load_pipeline_from_yaml")
    build_spy = mocker.spy(gpf.parquet.schema2.annotate_schema2_parquet,
                           "build_annotation_pipeline")

    # -j 1 runs process_parquet in this process, so caplog sees its records.
    cli([
        t4c8_study_nonpartitioned, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    # _print_annotation_plan and process_parquet each load the previous
    # pipeline from the Parquet meta.
    assert spy.call_count == 2
    assert all(
        call.kwargs.get("work_dir") is not None
        for call in spy.call_args_list
    )
    # The previous pipeline gets its own work directory, apart from the
    # work directory of the new pipeline.
    new_work_dirs = {
        call.kwargs.get("work_dir") for call in build_spy.call_args_list
    }
    assert new_work_dirs
    assert not {
        call.kwargs["work_dir"] for call in spy.call_args_list
    } & new_work_dirs
    assert not [
        rec for rec in caplog.records
        if rec.name == "gain.annotation.annotation_factory"
        and "no `work_dir` passed" in rec.getMessage()
    ]


@pytest.mark.parametrize("force", [[], ["--force"]], ids=["normal", "force"])
def test_reannotate_in_place(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
    force: list[str],
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")

    cli([
        study, annotation_file_new,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "--in-place", *force,
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    date = datetime.today().strftime("%Y%m%d")

    assert pathlib.Path(study, "summary").exists()  # new
    assert pathlib.Path(study, f"summary_{date}").exists()  # backup

    assert pathlib.Path(study, "meta", "meta.parquet").exists()  # new
    assert pathlib.Path(
        study, "meta", f"meta_{date}.parquet").exists()  # backup

    # check variants are correctly reannotated
    loader = ParquetLoader.load_from_dir(study)
    vs = list(loader.fetch_summary_variants())
    assert len(vs) == 6
    result = set()
    for sv in vs:
        assert not sv.has_attribute("score_two")
        assert sv.has_attribute("score_A")
        result.add(sv.get_attribute("score_A").pop())
    assert sorted(result) == pytest.approx(
        [0.21, 0.22, 0.23, 0.24, 0.25, 0.26], rel=1e-3)


def test_reannotate_in_place_increment_backup_filenames(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")

    times = 5

    for _ in range(times):
        clear_registered_contexts()
        cli([
            study, annotation_file_new,
            "-w", work_dir,
            "--grr", grr_file,
            "-j", "1",
            "--in-place",
            "-i", str(
                pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
        ])

    date = datetime.today().strftime("%Y%m%d")

    assert pathlib.Path(study, "summary").exists()
    for i in range(times - 1):
        assert pathlib.Path(study, f"summary_{date}-{i + 1}").exists()

    assert pathlib.Path(study, "meta", "meta.parquet").exists()
    for i in range(times - 1):
        assert pathlib.Path(
            study, "meta", f"meta_{date}-{i + 1}.parquet").exists()


def test_print_meta(
    t4c8_instance: GPFInstance,
    t4c8_study_partitioned: str,
) -> None:
    buf = io.StringIO()
    with redirect_stdout(buf):
        cli([
            t4c8_study_partitioned, "--meta",
            "-i", str(
                pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
        ])
    res = buf.getvalue()
    assert res
    assert "partition_description" in res
    assert "annotation_pipeline" in res
    assert "summary_schema" in res
    assert "family_schema" in res


def _study_files(study: pathlib.Path) -> dict[pathlib.Path, bytes]:
    return {
        path.relative_to(study): path.read_bytes()
        for path in study.rglob("*") if path.is_file()
    }


def test_repeated_annotation_requires_force_to_replace_linked_output(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    source = pathlib.Path(t4c8_study_nonpartitioned)
    output = tmp_path / "out"
    retry_work = tmp_path / "retry-work"
    cli_args = [
        str(source), str(tmp_path / "new_annotation.yaml"),
        "-o", str(output), "--grr", str(tmp_path / "grr.yaml"), "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ]
    cli([*cli_args, "-w", str(tmp_path / "work")])
    source_before = _study_files(source)
    output_before = _study_files(output)
    clear_registered_contexts()

    with pytest.raises(
        ValueError, match=r"already holds an annotated study.*--force",
    ) as excinfo:
        cli([*cli_args, "-w", str(retry_work)])

    assert "--in-place" not in str(excinfo.value)
    assert _study_files(source) == source_before
    assert _study_files(output) == output_before
    assert not retry_work.exists()


@pytest.mark.parametrize("force", [[], ["--force"]], ids=["normal", "force"])
@pytest.mark.parametrize(
    ("input_path", "output"),
    [("{}", "{}"), ("{}", "."), ("{}", "{}/"), ("{}", "../study-link"),
     ("{}", "../summary-link/.."), ("../study-link", "{}")],
    ids=["same-path", "relative", "trailing-slash", "symlink",
         "symlink-parent", "input-symlink"],
)
def test_output_cannot_be_the_input_study(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
    *,
    force: list[str],
    input_path: str,
    output: str,
) -> None:
    study = pathlib.Path(t4c8_study_nonpartitioned)
    instance_config = pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"
    monkeypatch.chdir(study)
    (study.parent / "study-link").symlink_to(study, target_is_directory=True)
    (study.parent / "summary-link").symlink_to(
        study / "summary", target_is_directory=True)
    before = _study_files(study)

    with pytest.raises(ValueError, match=r"input study.*--in-place"):
        cli([
            input_path.format(study), str(tmp_path / "new_annotation.yaml"),
            "-o", output.format(study), *force,
            "-w", str(study / "work"), "--grr", str(tmp_path / "grr.yaml"),
            "-i", str(instance_config), "-j", "1",
        ])

    assert _study_files(study) == before
    assert not (study / "work").exists()


def test_force_protects_backing_data_of_annotated_input(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    source = pathlib.Path(t4c8_study_nonpartitioned)
    annotated = tmp_path / "out"
    options = [
        "--grr", str(tmp_path / "grr.yaml"), "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ]
    cli([
        str(source), str(tmp_path / "new_annotation.yaml"),
        "-o", str(annotated), "-w", str(tmp_path / "work"), *options,
    ])
    before = _study_files(source)
    clear_registered_contexts()

    with pytest.raises(ValueError, match="input study"):
        cli([
            str(annotated), str(tmp_path / "new_annotation.yaml"),
            "-o", str(source), "--force", *options,
        ])

    assert _study_files(source) == before


@pytest.mark.parametrize("force", [[], ["--force"]], ids=["normal", "force"])
def test_output_preserves_intermediate_annotated_study(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
    force: list[str],
) -> None:
    intermediate = tmp_path / "intermediate"
    latest = tmp_path / "latest"
    source = pathlib.Path(t4c8_study_nonpartitioned)
    for study, output in [(source, intermediate), (intermediate, latest)]:
        cli([
            str(study), str(tmp_path / "new_annotation.yaml"),
            "-o", str(output), "-w", str(tmp_path / f"work-{output.name}"),
            "--grr", str(tmp_path / "grr.yaml"), "-j", "1",
            "-i", str(pathlib.Path(t4c8_instance.dae_dir)
                      / "gpf_instance.yaml"),
        ])
        clear_registered_contexts()
    before = _study_files(intermediate)
    loader = ParquetLoader.load_from_dir(str(latest))
    variants = sorted(fv.fvuid for fv in loader.fetch_family_variants())

    with pytest.raises(
        ValueError, match="overlaps the input study",
    ) as excinfo:
        cli([str(latest), "-o", str(intermediate), *force])

    assert "--force" not in str(excinfo.value)
    assert _study_files(intermediate) == before
    loader = ParquetLoader.load_from_dir(str(latest))
    assert sorted(fv.fvuid for fv in loader.fetch_family_variants()) == variants


def test_output_metadata_file_link_preserves_input(
    tmp_path: pathlib.Path,
    t4c8_study_nonpartitioned: str,
) -> None:
    metadata = pathlib.Path(t4c8_study_nonpartitioned, "meta", "meta.parquet")
    output = tmp_path / "out"
    (output / "meta").mkdir(parents=True)
    (output / "meta" / "meta.parquet").symlink_to(metadata)
    before = metadata.read_bytes()

    with pytest.raises(ValueError, match="input study"):
        cli([t4c8_study_nonpartitioned, "-o", str(output)])

    assert metadata.read_bytes() == before


def test_output_links_follow_relocated_input(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    study = pathlib.Path(t4c8_study_nonpartitioned)
    alias = tmp_path / "current"
    alias.symlink_to(study, target_is_directory=True)
    output = tmp_path / "out"
    launch = tmp_path / "job"
    launch.mkdir()
    monkeypatch.chdir(launch)

    cli([
        "../current", str(tmp_path / "new_annotation.yaml"), "-o", str(output),
        "-w", str(tmp_path / "work"), "--grr", str(tmp_path / "grr.yaml"),
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
        "-j", "1",
    ])
    launch.rename(tmp_path / "finished")
    relocated = study.rename(tmp_path / "relocated")
    alias.unlink()
    alias.symlink_to(relocated, target_is_directory=True)

    assert (output / "pedigree").samefile(relocated / "pedigree")
    assert (output / "family").samefile(relocated / "family")


@pytest.mark.parametrize(
    "suffix", ["", "/"], ids=["relative", "trailing-slash"])
def test_output_argument_behaviour(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
    suffix: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")
    monkeypatch.chdir(tmp_path)
    study = pathlib.Path(t4c8_study_nonpartitioned).relative_to(tmp_path)
    output_dir = f"out{suffix}"

    cli_args = [
        f"{study}{suffix}",
        annotation_file_new,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ]

    with pytest.raises(ValueError, match="No output path was provided!"):
        cli(cli_args)

    clear_registered_contexts()
    cli([*cli_args, "-o", output_dir, "--force"])
    vs = list(ParquetLoader.load_from_dir(output_dir).fetch_summary_variants())
    assert len(vs) == 6


@pytest.mark.parametrize("existing", [
    {},
    {"notes.txt": "keep"},
    {"summary": {"stale": ""}, "meta": {"stale": ""},
     "family": {"stale": ""}, "notes.txt": "keep"},
], ids=["empty", "unrelated-file", "missing-pedigree"])
def test_force_completes_partial_output(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
    existing: dict,
) -> None:
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    setup_directories(output_dir, existing)
    source = ParquetLoader.load_from_dir(t4c8_study_nonpartitioned)
    expected_variants = sorted(
        fv.fvuid for fv in source.fetch_family_variants())

    cli([
        t4c8_study_nonpartitioned, str(tmp_path / "new_annotation.yaml"),
        "-o", str(output_dir), "--force", "-w", str(tmp_path / "work"),
        "--grr", str(tmp_path / "grr.yaml"), "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    loader = ParquetLoader.load_from_dir(str(output_dir))
    assert len(list(loader.fetch_summary_variants())) == 6
    assert sorted(
        fv.fvuid for fv in loader.fetch_family_variants()) == expected_variants
    assert not list(output_dir.rglob("stale"))
    if "notes.txt" in existing:
        assert (output_dir / "notes.txt").read_text() == "keep"


def test_region_option(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    cli([
        study, annotation_file_new,
        "-o", output_dir,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "--region", "chr1:90-100",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    loader_result = ParquetLoader.load_from_dir(output_dir)

    result = set()
    for sv in loader_result.fetch_summary_variants():
        assert not sv.has_attribute("score_two")
        assert sv.has_attribute("score_A")
        result.add(sv.get_attribute("score_A").pop())
    assert sorted(result) == pytest.approx([0.23, 0.24], rel=1e-3)


def test_region_option_invalid(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = str(tmp_path / "out")
    work_dir = str(tmp_path / "work")

    with pytest.raises(
        KeyError, match="No such contig 'chrX' found in data!",
    ):
        cli([
            study, annotation_file_new,
            "-o", output_dir,
            "-w", work_dir,
            "--grr", grr_file,
            "-j", "1",
            "--region", "chrX:90-100",
            "-i", str(pathlib.Path(t4c8_instance.dae_dir) /
                      "gpf_instance.yaml"),
        ])


def test_data_removal_func_preserves_other_files(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")
    output_dir = tmp_path / "out"

    cli_args = [
        t4c8_study_nonpartitioned,
        annotation_file_new,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-o", str(output_dir),
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ]

    cli(cli_args)

    some_file = output_dir / "some_random_file.txt"
    some_file.touch()
    some_dir = output_dir / "some_random_dir"
    some_dir.mkdir()

    assert some_file.exists()
    assert some_dir.exists()
    assert {path.name for path in output_dir.glob("*")} == {
        "meta", "summary", "family", "pedigree",  # schema2 dirs
        "some_random_file.txt", "some_random_dir",  # new stuff
    }

    clear_registered_contexts()
    cli([*cli_args, "--force"])

    assert some_file.exists()
    assert some_dir.exists()
    assert {path.name for path in output_dir.glob("*")} == {
        "meta", "summary", "family", "pedigree",  # schema2 dirs
        "some_random_file.txt", "some_random_dir",  # new stuff
    }


def test_full_reannotation_flag(
    mocker: pytest_mock.MockerFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    grr_file = str(root_path / "grr.yaml")

    out_path = str(tmp_path / "out")
    cli([
        t4c8_study_nonpartitioned,
        str(root_path / "new_annotation_2.yaml"),
        "--grr", grr_file,
        "-j", "1",
        "-o", out_path,
        "-w", str(tmp_path / "work"),
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    mocker.spy(PositionScoreAnnotator, "annotate")

    out_path_2 = str(tmp_path / "out2")
    clear_registered_contexts()
    cli([out_path,
         str(root_path / "new_annotation.yaml"),
         "--grr", grr_file,
         "-j", "1",
         "--full-reannotation",
         "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
         "-o", out_path_2,
         "-w", str(tmp_path / "work2")])

    # due to --full-reannotation being passed, the position score annotator
    # should have re-annotated (even though it has not changed), indicated
    # by 11 calls to its annotate method
    assert PositionScoreAnnotator.annotate.call_count == 11  # type: ignore

    loader = ParquetLoader.load_from_dir(out_path_2)
    vs = list(loader.fetch_summary_variants())
    attrs = list(vs[0].alt_alleles[0].attributes.keys())

    # the difference between new_annotation_2.yaml and
    # new_annotation.yaml is that new_annotation_2.yaml also
    # annotates with the resource "two", while new_annotation.yaml doesn't
    # this is used to test that --full-reannotation will clear out attributes
    # from previous annotations properly
    assert "score_A" in attrs
    assert "score_two" not in attrs


def test_dry_run_prints_reannotation_plan(
    capsys: pytest.CaptureFixture[str],
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation_2.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")

    # --dry-run is mutually exclusive with -o/--output; the tool must not
    # write any output dataset regardless of the work dir.
    cli([
        t4c8_study_nonpartitioned, annotation_file_new,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "--dry-run",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    captured = capsys.readouterr()
    plan = captured.err
    assert "Reannotation plan (vs embedded annotation):" in plan
    assert "COPIED" in plan
    assert "ADDED" in plan
    assert "COMPUTED" in plan
    assert "DELETED" in plan

    # nothing is written on a dry-run
    assert not pathlib.Path(work_dir).exists()


def test_dry_run_reannotation_plan_has_copied(
    capsys: pytest.CaptureFixture[str],
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    # The study is annotated with resource "one" (score_A) + "two".
    # new_annotation_2.yaml swaps "one" -> "three" (still score_A) but
    # keeps "two" unchanged, so the "two" annotator must land under COPIED.
    annotation_file_new = str(root_path / "new_annotation_2.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")

    cli([
        t4c8_study_nonpartitioned, annotation_file_new,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "--dry-run",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    plan = capsys.readouterr().err
    copied_line = next(
        line for line in plan.splitlines() if "COPIED" in line)
    # the unchanged "two" annotator -> score_two must be COPIED
    assert "score_two" in copied_line


def test_dry_run_full_reannotation_tag(
    capsys: pytest.CaptureFixture[str],
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation_2.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")

    cli([
        t4c8_study_nonpartitioned, annotation_file_new,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "--dry-run",
        "--full-reannotation",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    plan = capsys.readouterr().err
    assert "[full reannotation]" in plan
    assert not pathlib.Path(work_dir).exists()


def test_dry_run_prints_plain_plan_for_unannotated(
    capsys: pytest.CaptureFixture[str],
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_annotationless_study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation.yaml")
    grr_file = str(root_path / "grr.yaml")
    work_dir = str(tmp_path / "work")

    cli([
        t4c8_annotationless_study, annotation_file_new,
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "--dry-run",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    plan = capsys.readouterr().err
    assert "Annotation plan:" in plan
    assert "Reannotation plan" not in plan
    assert not pathlib.Path(work_dir).exists()


def test_reannotation_run_prints_plan_and_writes(
    capsys: pytest.CaptureFixture[str],
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    annotation_file_new = str(root_path / "new_annotation_2.yaml")
    grr_file = str(root_path / "grr.yaml")
    output_dir = tmp_path / "out"
    work_dir = str(tmp_path / "work")

    cli([
        t4c8_study_nonpartitioned, annotation_file_new,
        "-o", str(output_dir),
        "-w", work_dir,
        "--grr", grr_file,
        "-j", "1",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    plan = capsys.readouterr().err
    # always-on plan is printed for a real reannotation run
    assert "Reannotation plan (vs embedded annotation):" in plan

    # and the output dataset is still produced
    loader_result = ParquetLoader.load_from_dir(str(output_dir))
    assert len(list(loader_result.fetch_summary_variants())) == 6


@pytest.mark.parametrize(
    "region_size,target_region,expected",
    [
        (100, "chrZ:200-600",
         ["chrZ:200-200",
          "chrZ:201-300",
          "chrZ:301-400",
          "chrZ:401-500",
          "chrZ:501-600"]),

        (50, "chrZ:234-345",
         ["chrZ:234-250",
          "chrZ:251-300",
          "chrZ:301-345"]),

        (300, "chrZ:200-700",
         ["chrZ:200-300",
          "chrZ:301-600",
          "chrZ:601-700"]),

        (500, None,
         ["chrZ:1-500",
          "chrZ:501-1000",
          "chrW:1-500",
          "chrW:501-1000",
          "chrW:1001-1500",
          "chrW:1501-2000"]),

        (500, "chrZ:1-9999",
         ["chrZ:1-500",
          "chrZ:501-1000"]),

        (500, "chrZ:800-900",
         ["chrZ:800-900"]),

        (9999, None,
         ["chrZ:1-1000",
          "chrW:1-2000"]),
    ],
)
def test_produce_regions(
    region_size: int,
    target_region: str | None,
    expected: list[str],
) -> None:
    contig_lens = {"chrZ": 1000, "chrW": 2000}
    result = produce_regions(target_region, region_size, contig_lens)
    assert result == expected


def _cached_resource_ids(spy: pytest_mock.MockType) -> set[str]:
    """Collect the resource ids of the pipeline that the spy received."""
    assert spy.call_count == 1
    pipeline = spy.call_args.args[1]
    return {
        resource_id
        for annotator in pipeline.annotators
        for resource_id in annotator.resource_ids
    }


def _annotate_then_reannotate(
    mocker: pytest_mock.MockerFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    input_dir: str,
    extra_args: list[str],
) -> pytest_mock.MockType:
    """Annotate with new_annotation.yaml, then reannotate the output.

    Return the spy on ``cache_pipeline_resources`` of the second run.
    """
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    grr_file = str(root_path / "grr.yaml")
    instance_file = str(
        pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml")

    out_path = str(tmp_path / "out")
    cli([
        input_dir, str(root_path / "new_annotation.yaml"),
        "--grr", grr_file,
        "-j", "1",
        "-o", out_path,
        "-w", str(tmp_path / "work"),
        "-i", instance_file,
    ])
    clear_registered_contexts()

    spy = mocker.spy(gpf.parquet.schema2.annotate_schema2_parquet,
                     "cache_pipeline_resources")
    cli([
        out_path, str(root_path / "new_annotation_2.yaml"),
        "--grr", grr_file,
        "-j", "1",
        "-o", str(tmp_path / "out2"),
        "-w", str(tmp_path / "work2"),
        "-i", instance_file,
        *extra_args,
    ])
    return spy


def test_reannotation_caches_only_the_resources_of_annotators_that_run(
    mocker: pytest_mock.MockerFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    spy = _annotate_then_reannotate(
        mocker, tmp_path, t4c8_instance, t4c8_study_nonpartitioned, [])

    # The "three" annotator is COPIED from the embedded annotation, so its
    # resource needs no cache.
    assert _cached_resource_ids(spy) == {"two"}


def test_full_reannotation_caches_the_resources_of_every_annotator(
    mocker: pytest_mock.MockerFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    spy = _annotate_then_reannotate(
        mocker, tmp_path, t4c8_instance, t4c8_study_nonpartitioned,
        ["--full-reannotation"])

    assert _cached_resource_ids(spy) == {"three", "two"}


def test_annotation_without_embedded_annotation_caches_every_resource(
    mocker: pytest_mock.MockerFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_annotationless_study: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    spy = mocker.spy(gpf.parquet.schema2.annotate_schema2_parquet,
                     "cache_pipeline_resources")

    cli([
        t4c8_annotationless_study, str(root_path / "new_annotation_2.yaml"),
        "--grr", str(root_path / "grr.yaml"),
        "-j", "1",
        "-o", str(tmp_path / "out"),
        "-w", str(tmp_path / "work"),
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    assert _cached_resource_ids(spy) == {"three", "two"}


def test_dry_run_caches_nothing(
    mocker: pytest_mock.MockerFixture,
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    spy = mocker.spy(gpf.parquet.schema2.annotate_schema2_parquet,
                     "cache_pipeline_resources")

    cli([
        t4c8_study_nonpartitioned, str(root_path / "new_annotation_2.yaml"),
        "-w", str(tmp_path / "work"),
        "--grr", str(root_path / "grr.yaml"),
        "-j", "1",
        "--dry-run",
        "-i", str(pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml"),
    ])

    assert spy.call_count == 0


def test_reannotation_with_cached_grr_never_fetches_copied_resources(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_nonpartitioned: str,
) -> None:
    root_path = pathlib.Path(t4c8_instance.dae_dir) / ".."
    instance_file = str(
        pathlib.Path(t4c8_instance.dae_dir) / "gpf_instance.yaml")
    cache_dir = tmp_path / "grr_cache"
    cached_grr_file = tmp_path / "cached_grr.yaml"
    cached_grr_file.write_text(textwrap.dedent(f"""
        id: t4c8_cached
        type: directory
        directory: {root_path!s}
        cache_dir: {cache_dir!s}
    """))

    out_path = str(tmp_path / "out")
    cli([
        t4c8_study_nonpartitioned, str(root_path / "new_annotation.yaml"),
        "--grr", str(root_path / "grr.yaml"),
        "-j", "1",
        "-o", out_path,
        "-w", str(tmp_path / "work"),
        "-i", instance_file,
    ])
    clear_registered_contexts()

    output_dir = str(tmp_path / "out2")
    cli([
        out_path, str(root_path / "new_annotation_2.yaml"),
        "--grr", str(cached_grr_file),
        "-j", "1",
        "-o", output_dir,
        "-w", str(tmp_path / "work2"),
        "-i", instance_file,
    ])

    score_a: set[float] = set()
    score_two: set[float] = set()
    for sv in ParquetLoader.load_from_dir(output_dir).fetch_summary_variants():
        score_a.update(sv.get_attribute("score_A"))
        score_two.update(sv.get_attribute("score_two"))
    # The COPIED score_A column keeps the values of resource "three" from
    # the first run, and the ADDED "two" annotator computes score_two.
    assert sorted(score_a) == pytest.approx(
        [0.21, 0.22, 0.23, 0.24, 0.25, 0.26])
    assert sorted(score_two) == pytest.approx(
        [0.11, 0.12, 0.13, 0.14, 0.15, 0.16])
    # The run fetches the resource of the ADDED annotator, and never
    # fetches the resource of the COPIED annotator.
    assert (cache_dir / "t4c8_cached" / "two" / "data.txt").exists()
    assert not (cache_dir / "t4c8_cached" / "three").exists()


def _t4c8_vcf_study(
    instance: GPFInstance,
    study_id: str,
    pedigree: str,
    variants: str,
    project_config: dict,
    *,
    include_reference: bool,
) -> str:
    root_path = pathlib.Path(instance.dae_dir)
    ped_path = setup_pedigree(
        root_path / study_id / "pedigree" / "in.ped", pedigree)
    vcf_path = setup_vcf(
        root_path / study_id / "vcf" / "in.vcf.gz", variants)
    vcf_study(
        root_path, study_id,
        ped_path, [vcf_path],
        gpf_instance=instance,
        project_config_update={
            "processing_config": {"include_reference": include_reference},
        },
        project_config_overwrite=project_config,
    )
    return f"{root_path}/work_dir/{study_id}"


@pytest.fixture
def t4c8_study_with_reference(
    t4c8_instance: GPFInstance,
    t4c8_study_pedigree: str,
    t4c8_study_variants: str,
    t4c8_project_config: dict,
) -> str:
    return _t4c8_vcf_study(
        t4c8_instance, "study_with_reference",
        t4c8_study_pedigree, t4c8_study_variants, t4c8_project_config,
        include_reference=True)


@pytest.fixture
def t4c8_study_without_reference(
    t4c8_instance: GPFInstance,
    t4c8_study_pedigree: str,
    t4c8_study_variants: str,
    t4c8_project_config: dict,
) -> str:
    return _t4c8_vcf_study(
        t4c8_instance, "study_without_reference",
        t4c8_study_pedigree, t4c8_study_variants, t4c8_project_config,
        include_reference=False)


def _allele0_sj_indexes(study_dir: str) -> set[int]:
    summary_dir = ParquetLoader.load_from_dir(study_dir).layout.summary
    assert summary_dir is not None
    result: set[int] = set()
    for path in glob(f"{summary_dir}/**/*.parquet", recursive=True):
        rows = pq.read_table(
            path, columns=["sj_index", "allele_index"]).to_pylist()
        result.update(
            row["sj_index"] for row in rows if row["allele_index"] == 0)
    return result


def _reannotate(
    tmp_path: pathlib.Path, instance: GPFInstance, study_dir: str,
) -> str:
    root_path = pathlib.Path(instance.dae_dir) / ".."
    output_dir = str(tmp_path / "out")
    cli([
        study_dir, str(root_path / "new_annotation.yaml"),
        "-o", output_dir,
        "-w", str(tmp_path / "work"),
        "--grr", str(root_path / "grr.yaml"),
        "-j", "1",
        "-i", str(pathlib.Path(instance.dae_dir) / "gpf_instance.yaml"),
    ])
    return output_dir


def test_reannotation_keeps_reference_alleles_of_include_reference_study(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_with_reference: str,
) -> None:
    expected = _allele0_sj_indexes(t4c8_study_with_reference)

    output_dir = _reannotate(
        tmp_path, t4c8_instance, t4c8_study_with_reference)

    assert expected
    assert _allele0_sj_indexes(output_dir) == expected


def test_reannotation_of_study_without_reference_writes_no_reference_alleles(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_without_reference: str,
) -> None:
    output_dir = _reannotate(
        tmp_path, t4c8_instance, t4c8_study_without_reference)

    assert _allele0_sj_indexes(output_dir) == set()


def test_reannotation_keeps_include_reference_meta_key(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_with_reference: str,
) -> None:
    output_dir = _reannotate(
        tmp_path, t4c8_instance, t4c8_study_with_reference)

    meta = ParquetLoader.load_from_dir(output_dir).meta
    assert meta["include_reference"] == "True"


def _rewrite_meta(
    study_dir: str,
    edit: Callable[[list[dict[str, str]]], list[dict[str, str]]],
) -> None:
    meta_path = ParquetLoader.load_from_dir(study_dir).layout.meta
    table = pq.read_table(meta_path)
    pq.write_table(
        pa.Table.from_pylist(edit(table.to_pylist()), schema=table.schema),
        meta_path)


def _delete_meta_key(study_dir: str, key: str) -> None:
    def edit(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        kept = [row for row in rows if row["key"] != key]
        assert len(kept) == len(rows) - 1
        return kept

    _rewrite_meta(study_dir, edit)


def test_reannotation_without_meta_key_keeps_reference_alleles(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_with_reference: str,
) -> None:
    _delete_meta_key(t4c8_study_with_reference, "include_reference")
    expected = _allele0_sj_indexes(t4c8_study_with_reference)

    output_dir = _reannotate(
        tmp_path, t4c8_instance, t4c8_study_with_reference)

    assert expected
    assert _allele0_sj_indexes(output_dir) == expected


def _set_meta_value(study_dir: str, key: str, value: str) -> None:
    _rewrite_meta(study_dir, lambda rows: [
        {**row, "value": value} if row["key"] == key else row
        for row in rows
    ])


def test_reannotation_meta_key_wins_over_reference_alleles_in_data(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_with_reference: str,
) -> None:
    _set_meta_value(t4c8_study_with_reference, "include_reference", "False")
    assert _allele0_sj_indexes(t4c8_study_with_reference)

    output_dir = _reannotate(
        tmp_path, t4c8_instance, t4c8_study_with_reference)

    assert _allele0_sj_indexes(output_dir) == set()


def test_reannotation_without_meta_key_writes_no_reference_alleles(
    tmp_path: pathlib.Path,
    t4c8_instance: GPFInstance,
    t4c8_study_without_reference: str,
) -> None:
    _delete_meta_key(t4c8_study_without_reference, "include_reference")

    output_dir = _reannotate(
        tmp_path, t4c8_instance, t4c8_study_without_reference)

    assert _allele0_sj_indexes(output_dir) == set()
