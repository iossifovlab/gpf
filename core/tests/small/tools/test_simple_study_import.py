# pylint: disable=W0621,C0114,C0116,W0212,W0613
import logging
import os
import pathlib
import textwrap
from collections.abc import Callable

import pytest
from gain.genomic_resources.testing import (
    setup_dae_transmitted,
    setup_denovo,
    setup_directories,
    setup_pedigree,
    setup_vcf,
)

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.gpf_instance import GPFInstance
from gpf.import_tools.import_tools import ImportProject
from gpf.testing.alla_import import alla_gpf
from gpf.testing.foobar_import import foobar_gpf
from gpf.tools.simple_study_import import main


def relative_to_this_test_folder(path: str) -> str:
    return os.path.join(
        os.path.dirname(os.path.realpath(__file__)),
        path,
    )


@pytest.fixture(scope="session")
def fixture_dirname() -> Callable[[str], str]:

    def builder(relpath: str) -> str:
        return relative_to_this_test_folder(os.path.join("fixtures", relpath))

    return builder


def test_del_loader_prefix() -> None:
    params = {"ped_alabala": "alabala", "portokala": "portokala"}
    res = ImportProject.del_loader_prefix(params, "ped_")
    assert res["alabala"] == "alabala"
    assert res["portokala"] == "portokala"


@pytest.fixture
def pedigree_data(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    root_path = tmp_path_factory.mktemp("pedigree")
    return setup_pedigree(
        root_path / "pedigree_data" / "in.ped",
        """
            familyId personId dadId	 momId	sex status role
            f1       m1       0      0      2   1      mom
            f1       d1       0      0      1   1      dad
            f1       p1       d1     m1     2   2      prb
            f1       s1       d1     m1     2   1      sib
            f2       m2       0      0      2   1      mom
            f2       d2       0      0      1   1      dad
            f2       p2       d2     m2     2   2      prb
        """,
    )


@pytest.fixture
def denovo_dae_data(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    root_path = tmp_path_factory.mktemp("denovo_dae_path")
    return setup_denovo(
        root_path / "denovo_dae_data" / "in.tsv",
        """
          familyId  location  variant    bestState
          f1        foo:10    sub(A->G)  2||2||1||1/0||0||1||0
          f1        foo:11    sub(T->A)  2||2||1||2/0||0||1||0
          f1        bar:10    sub(G->A)  2||2||2||1/0||0||0||1
          f2        bar:11    sub(G->A)  2||2||1/0||0||1
          f2        bar:12    sub(G->A)  2||2||1/0||0||1
        """,
    )


def test_import_denovo_dae_style_into_genotype_storage(
    tmp_path: pathlib.Path,
    pedigree_data: pathlib.Path, denovo_dae_data: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> None:
    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)
    study_id = f"test_denovo_dae_style_{genotype_storage.storage_id}"

    argv = [
        str(pedigree_data),
        "--id",
        study_id,
        # "--skip-reports",
        "--denovo-file",
        str(denovo_dae_data),
        "--denovo-location",
        "location",
        "--denovo-variant",
        "variant",
        "--denovo-family-id",
        "familyId",
        "--denovo-best-state",
        "bestState",
        "--genotype-storage",
        genotype_storage.storage_id,
        "-o",
        str(root_path / "output"),
    ]

    main(argv, gpf_instance)

    gpf_instance.reload()
    study = gpf_instance.get_genotype_data(study_id)
    assert study is not None
    assert study.has_denovo
    assert not study.has_transmitted
    assert not study.has_cnv

    vs = list(study.query_variants())
    assert len(vs) == 5


def test_import_denovo_dae_style_sep(
    tmp_path: pathlib.Path,
    pedigree_data: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> None:
    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)

    in_var = textwrap.dedent("""
          familyId$chrom$pos$ref$alt$bestState
          f1$foo$10$A$G$2 2 1 1/0 0 1 0
          f1$foo$11$T$A$2 2 1 2/0 0 1 0
          f1$bar$10$G$A$2 2 2 1/0 0 0 1
          f2$bar$11$G$A$2 2 1/0 0 1
          f2$bar$12$G$A$2 2 1/0 0 1
        """)

    setup_directories(root_path, {
        "denovo_separator_data": {
            "in.dsv": in_var,
        },
    })

    denovo_filename = str(root_path / "denovo_separator_data" / "in.dsv")
    study_id = f"test_denovo_dae_style_sep_{genotype_storage.storage_id}"

    argv = [
        str(pedigree_data),
        "--id",
        study_id,
        "--skip-reports",
        "--denovo-file",
        denovo_filename,
        "--denovo-pos",
        "pos",
        "--denovo-chrom",
        "chrom",
        "--denovo-ref",
        "ref",
        "--denovo-alt",
        "alt",
        "--denovo-family-id",
        "familyId",
        "--denovo-best-state",
        "bestState",
        "--denovo-sep",
        "$",
        "--genotype-storage",
        genotype_storage.storage_id,
        "-o",
        str(root_path / "output"),
    ]

    main(argv, gpf_instance)

    gpf_instance.reload()
    study = gpf_instance.get_genotype_data(study_id)
    assert study is not None
    assert study.has_denovo
    assert not study.has_transmitted
    assert not study.has_cnv

    vs = list(study.query_variants())
    assert len(vs) == 5


@pytest.fixture
def vcf_data(
    tmp_path: pathlib.Path,
) -> pathlib.Path:
    root_path = tmp_path

    return setup_vcf(root_path / "vcf_data" / "in.vcf.gz", textwrap.dedent("""
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1  s1
        foo    7   .  A   C   .    .      .    GT     0/1 0/0 0/1 0/0
        foo    10  .  C   G   .    .      .    GT     0/0 0/1 0/1 0/0
        """))


def test_import_comp_vcf_into_genotype_storage(
    tmp_path: pathlib.Path,
    pedigree_data: pathlib.Path, vcf_data: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> None:
    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)
    study_id = f"test_comp_vcf_{genotype_storage.storage_id}"

    argv = [
        str(pedigree_data),
        "--id",
        study_id,
        "--skip-reports",
        "--vcf-files",
        str(vcf_data),
        "--vcf-denovo-mode", "possible_denovo",
        "--vcf-omission-mode", "possible_omission",
        "--genotype-storage",
        genotype_storage.storage_id,
        "-o",
        str(root_path / "output"),
    ]

    main(argv, gpf_instance)

    gpf_instance.reload()
    study = gpf_instance.get_genotype_data(study_id)
    assert study is not None
    assert not study.has_denovo
    assert not study.has_cnv

    vs = list(study.query_variants())
    assert len(vs) == 2


def test_import_vcf_and_denovo_into_genotype_storage(
    tmp_path: pathlib.Path,
    pedigree_data: pathlib.Path,
    denovo_dae_data: pathlib.Path, vcf_data: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> None:
    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)

    study_id = f"test_comp_all_{genotype_storage.storage_id}"

    argv = [
        str(pedigree_data),
        "--skip-reports",
        "--id", study_id,
        "--vcf-denovo-mode", "possible_denovo",
        "--vcf-omission-mode", "possible_omission",
        "--vcf-files", str(vcf_data),
        "--denovo-file", str(denovo_dae_data),
        "--denovo-location", "location",
        "--denovo-variant", "variant",
        "--denovo-family-id", "familyId",
        "--denovo-best-state", "bestState",
        "--genotype-storage", genotype_storage.storage_id,
        "-o", str(root_path / "output"),
    ]

    main(argv, gpf_instance)

    gpf_instance.reload()
    study = gpf_instance.get_genotype_data(study_id)
    assert study is not None
    assert study.has_denovo
    assert study.has_transmitted
    assert not study.has_cnv

    vs = list(study.query_variants())
    assert len(vs) == 7


def test_import_transmitted_dae_into_genotype_storage(
    tmp_path: pathlib.Path,
    pedigree_data: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> None:

    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)
    study_id = f"test_dae_transmitted_{genotype_storage.storage_id}"

    summary_data, _toomany_data = setup_dae_transmitted(
        root_path,
        textwrap.dedent("""
chr position variant   familyData all.nParCalled all.prcntParCalled all.nAltAlls all.altFreq
foo 10       sub(T->G) TOOMANY    1400           27.03              13           0.49
bar 10       sub(T->C) TOOMANY    1460           29.54              1            0.03
bar 11       sub(A->G) TOOMANY    300            6.07               588          98.00
        """),  # ruff: ignore[line-too-long]
        textwrap.dedent("""
chr position variant   familyData
foo 10       sub(T->G) f1:0000/2222:0||0||0||0/71||38||36||29/0||0||0||0
bar 10       sub(T->C) f1:0110/2112:0||63||67||0/99||56||57||98/0||0||0||0
bar 11       sub(A->G) f1:1121/1101:38||4||83||25/16||23||0||16/0||0||0||0;f2:211/011:13||5||5/0||13||17/0||0||0
        """)  # ruff: ignore[missing-trailing-comma, line-too-long]
    )

    argv = [
        str(pedigree_data),
        "--id",
        study_id,
        "--skip-reports",
        "--dae-summary-file",
        str(summary_data),
        "--genotype-storage",
        genotype_storage.storage_id,
        "-o",
        str(root_path / "output"),
    ]

    main(argv, gpf_instance)

    gpf_instance.reload()
    study = gpf_instance.get_genotype_data(study_id)
    assert study is not None
    assert not study.has_denovo
    assert study.has_transmitted
    assert not study.has_cnv

    vs = list(study.query_variants())
    assert len(vs) == 4


def test_import_wild_multivcf_into_genotype_storage(
    tmp_path: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
    pedigree_data: pathlib.Path,
) -> None:
    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)

    setup_vcf(
        root_path / "vcf_data" / "multivcf_f1_foo.vcf.gz",
        content=textwrap.dedent("""
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        ##contig=<ID=bar>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1  s1
        foo    7   .  A   C   .    .      .    GT     0/1 0/0 0/1 0/0
        foo    10  .  C   G   .    .      .    GT     0/0 0/1 0/1 0/0
        """))
    setup_vcf(
        root_path / "vcf_data" / "multivcf_f1_bar.vcf.gz",
        content=textwrap.dedent("""
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        ##contig=<ID=bar>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m1  d1  p1  s1
        bar    10  .  C   A   .    .      .    GT     0/1 0/0 0/1 0/0
        bar    11  .  C   G   .    .      .    GT     0/0 0/1 0/1 0/0
        """))
    setup_vcf(
        root_path / "vcf_data" / "multivcf_f2_foo.vcf.gz",
        content=textwrap.dedent("""
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        ##contig=<ID=bar>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m2  d2  p2
        foo    7   .  A   C   .    .      .    GT     0/1 0/0 0/1
        foo    11  .  G   T   .    .      .    GT     0/0 0/1 0/1
        """))
    setup_vcf(
        root_path / "vcf_data" / "multivcf_f2_bar.vcf.gz",
        content=textwrap.dedent("""
        ##fileformat=VCFv4.2
        ##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
        ##contig=<ID=foo>
        ##contig=<ID=bar>
        #CHROM POS ID REF ALT QUAL FILTER INFO FORMAT m2  d2  p2
        bar    11  .  C   A   .    .      .    GT     0/1 0/0 0/1
        bar    12  .  A   T   .    .      .    GT     0/0 0/1 0/1
        """))

    study_id = f"test_wile_multivcf_{genotype_storage.storage_id}"
    argv = [
        str(pedigree_data),
        "--id", study_id,
        "--skip-reports",
        "--vcf-denovo-mode", "possible_denovo",
        "--vcf-omission-mode", "possible_omission",
        "--vcf-files",
        str(root_path / "vcf_data" / "multivcf_f1_[vc].vcf.gz"),
        str(root_path / "vcf_data" / "multivcf_f2_[vc].vcf.gz"),
        "--vcf-vcsubst", "foo;bar",
        "--genotype-storage", genotype_storage.storage_id,
        "-o", str(root_path / "output"),
    ]

    main(argv, gpf_instance)

    gpf_instance.reload()
    study = gpf_instance.get_genotype_data(study_id)
    assert study is not None
    assert not study.has_denovo
    assert study.has_transmitted
    assert not study.has_cnv

    vs = list(study.query_variants())
    assert len(vs) == 8


def test_import_study_config_arg(
    tmp_path: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
    pedigree_data: pathlib.Path,
    vcf_data: pathlib.Path,
) -> None:
    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = foobar_gpf(root_path, genotype_storage)

    study_config = root_path / "study_import" / "study_config.conf"
    study_config.parent.mkdir()
    with open(study_config, "wt", encoding="utf8") as outfile:
        outfile.write("""name="asdf"\n""")

    study_id = f"test_comp_vcf_{genotype_storage.storage_id}"

    argv = [
        str(pedigree_data),
        "--id", study_id,
        "--skip-reports",
        "--vcf-denovo-mode", "possible_denovo",
        "--vcf-omission-mode", "possible_omission",
        "--vcf-files", str(vcf_data),
        "--genotype-storage", genotype_storage.storage_id,
        "--study-config", str(study_config),
        "-F",
        "-o", str(root_path / "output"),
    ]
    with pytest.raises(SystemExit):
        main(argv, gpf_instance)


def test_denovo_db_import(
    tmp_path: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
    fixture_dirname: Callable[[str], str],
) -> None:
    root_path = tmp_path
    genotype_storage = genotype_storage_factory(root_path)
    gpf_instance = alla_gpf(root_path, genotype_storage)
    try:
        families_filename = fixture_dirname("denovo-db-person-id.ped")
        denovo_filename = fixture_dirname("denovo-db-person-id.tsv")
        study_id = f"test_denovo_db_import_{genotype_storage.storage_id}"

        argv = [
            "--study-id", study_id,
            families_filename,
            "-o", str(root_path / "output"),
            "--skip-reports",
            "--denovo-chrom", "Chr",
            "--denovo-pos", "Position",
            "--denovo-ref", "Ref",
            "--denovo-alt", "Alt",
            "--denovo-person-id", "SampleID",
            "--denovo-file", denovo_filename,
            "--genotype-storage", genotype_storage.storage_id,
            "--add-chrom-prefix", "chr",
        ]

        main(argv, gpf_instance)

        gpf_instance.reload()
        study = gpf_instance.get_genotype_data(study_id)
        assert study is not None
        assert study.has_denovo
        assert not study.has_transmitted
        assert not study.has_cnv

        vs = list(study.query_variants(inheritance="denovo"))
        assert len(vs) == 17
    finally:
        gpf_instance.shutdown()


def _denovo_argv(
    study_id: str,
    pedigree_data: pathlib.Path,
    denovo_dae_data: pathlib.Path,
    genotype_storage: GenotypeStorage,
    root_path: pathlib.Path,
) -> list[str]:
    return [
        str(pedigree_data),
        "--id", study_id,
        "--denovo-file", str(denovo_dae_data),
        "--denovo-location", "location",
        "--denovo-variant", "variant",
        "--denovo-family-id", "familyId",
        "--denovo-best-state", "bestState",
        "--genotype-storage", genotype_storage.storage_id,
        "-o", str(root_path / "output"),
    ]


def test_reimport_of_disabled_study_runs_denovo_gene_sets_step(
    tmp_path: pathlib.Path,
    pedigree_data: pathlib.Path, denovo_dae_data: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
    caplog: pytest.LogCaptureFixture,
) -> None:
    genotype_storage = genotype_storage_factory(tmp_path)
    gpf_instance = foobar_gpf(tmp_path, genotype_storage)
    argv = _denovo_argv(
        "s1", pedigree_data, denovo_dae_data, genotype_storage, tmp_path)
    main([*argv, "--skip-reports"], gpf_instance)
    study_config = pathlib.Path(gpf_instance.dae_dir) / "studies/s1/s1.yaml"
    study_config.write_text(
        "enabled: false\n" + study_config.read_text(encoding="utf8"),
        encoding="utf8")
    fresh_instance = GPFInstance.build(
        gpf_instance.dae_config_path, grr=gpf_instance.grr)
    fresh_instance.genotype_storages.register_default_storage(
        genotype_storage)
    caplog.set_level(logging.INFO)

    main(argv, fresh_instance)

    assert "study s1 not found! skipping..." in caplog.messages
    assert any(
        message.startswith("DONE: generating de Novo gene sets")
        for message in caplog.messages)


# The duckdb storage uses the study ID as an SQL table name without quotes,
# so it cannot import these IDs.
@pytest.mark.gs_inmemory
@pytest.mark.parametrize("study_id", ["study ", "a,b"])
def test_import_builds_report_of_exact_study_id(
    study_id: str,
    tmp_path: pathlib.Path,
    pedigree_data: pathlib.Path, denovo_dae_data: pathlib.Path,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> None:
    genotype_storage = genotype_storage_factory(tmp_path)
    gpf_instance = foobar_gpf(tmp_path, genotype_storage)
    argv = _denovo_argv(
        study_id, pedigree_data, denovo_dae_data, genotype_storage, tmp_path)

    main(argv, gpf_instance)

    study = gpf_instance.get_genotype_data(study_id)
    assert pathlib.Path(study.config["common_report"]["file_path"]).exists()
