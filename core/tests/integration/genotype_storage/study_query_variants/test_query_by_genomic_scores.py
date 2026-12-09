# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
import textwrap
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

import pytest
from gain.genomic_resources.repository_ids import (
    GR_CONF_FILE_NAME,
)
from gain.genomic_resources.testing import (
    convert_to_tab_separated,
    setup_directories,
    setup_genome,
    setup_pedigree,
    setup_vcf,
)
from gain.testing.alla_import import alla_grr
from gain.utils.regions import Region

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
    get_genotype_storage_factory,
)
from gpf.query_variants.sql.schema2.sql_query_builder import (
    CategoricalAttrFilterType,
)
from gpf.studies.study import GenotypeData
from gpf.testing.import_helpers import vcf_study
from gpf.testing.setup_helpers import setup_gpf_instance


@pytest.fixture(scope="module")
def imported_study(
    tmp_path_factory: pytest.TempPathFactory,
    genotype_storage_factory: Callable[[pathlib.Path], GenotypeStorage],
) -> Generator[GenotypeData, None, None]:
    root_path = tmp_path_factory.mktemp("test_query_by_genomic_scores")
    with import_score_study(root_path, genotype_storage_factory(root_path)) as (
        study, _,
    ):
        yield study


@contextmanager
def import_score_study(
    root_path: pathlib.Path,
    genotype_storage: GenotypeStorage,
) -> Generator[tuple[GenotypeData, GenotypeStorageRegistry], None, None]:

    setup_directories(
        root_path / "alla_gpf", {
            "allele_score": {
                GR_CONF_FILE_NAME: textwrap.dedent("""
                    type: allele_score
                    allele_score_mode: alleles
                    table:
                      filename: data.txt
                      reference:
                        name: reference
                      alternative:
                        name: alternative
                    scores:
                    - id: cat
                      type: str
                      desc: "variant ID"
                      name: cat
                    - id: icat
                      type: int
                      desc: "integer category"
                      name: icat
                    - id: label
                      type: str
                      desc: "variant category"
                      name: label
                    - id: numeric_label
                      type: str
                      desc: "numeric-looking category"
                      name: numeric_label
                    - id: freq
                      type: float
                      desc: ""
                      name: freq
                """),
                "data.txt": convert_to_tab_separated("""
        chrom pos_begin reference alternative cat icat freq label numeric_label
        1     1         A         C           ac1_1 0  0.1   x     01
        1     2         A         C           ac1_2 2  0.2   y     2
        1     3         A         C           ac1_3 3  1e-46 y     3
        1     4         A         C           ac1_4 4  0.4   x     4
        2     1         A         C           ac2_1 1  1.0   x     1
        2     2         A         C           ac2_2 2  2.0   y     2
        2     3         A         C           ac2_3 3  3.0   y     3
        2     4         A         C           ac2_4 4  4.0   x     4
                """),
            },
        })

    setup_directories(
        root_path / "gpf_instance", {
            "gpf_instance.yaml": textwrap.dedent("""
                instance_id: "test_instance"
                annotation:
                  conf_file: 'annotation.yaml'
            """),
            "annotation.yaml": textwrap.dedent("""
                - allele_score:
                    resource_id: allele_score
            """),
        },
    )

    setup_genome(
        root_path / "alla_gpf" / "numeric_genome" / "genome.fa",
        f">1\n{'A' * 100}\n>2\n{'A' * 100}\n",
    ).close()
    gpf_instance = setup_gpf_instance(
        root_path / "gpf_instance",
        grr=alla_grr(root_path),
        reference_genome_id="numeric_genome",
        gene_models_id="empty_gene_models",
    )
    gpf_instance.genotype_storages.register_default_storage(genotype_storage)
    ped_path = setup_pedigree(
        root_path / "vcf_data" / "in.ped",
        """
        familyId  personId  dadId  momId  sex  status  role
        f1        mom1      0      0      2    1       mom
        f1        dad1      0      0      1    1       dad
        f1        ch1       dad1   mom1   2    2       prb
        """)
    vcf_path = setup_vcf(
        root_path / "vcf_data" / "in.vcf.gz",
        """
##fileformat=VCFv4.2
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##contig=<ID=1>
##contig=<ID=2>
#CHROM POS ID REF ALT   QUAL FILTER INFO FORMAT mom1 dad1 ch1
1      1   .  A   C     .    .      .    GT     0/0  0/1  0/1
1      2   .  A   C     .    .      .    GT     0/0  0/1  0/1
1      3   .  A   C     .    .      .    GT     0/0  0/1  0/1
1      4   .  A   C     .    .      .    GT     0/0  0/1  0/1
1      5   .  A   C     .    .      .    GT     1/1  1/1  0/1
1      6   .  A   C     .    .      .    GT     1/1  1/1  0/1
2      1   .  A   C     .    .      .    GT     0/0  0/1  0/1
2      2   .  A   C     .    .      .    GT     0/0  0/1  0/1
2      3   .  A   C     .    .      .    GT     0/0  0/1  0/1
2      4   .  A   C     .    .      .    GT     0/0  0/1  0/1
2      5   .  A   C     .    .      .    GT     1/1  1/1  0/1
2      6   .  A   C     .    .      .    GT     1/1  1/1  0/1
        """)

    study = vcf_study(
        root_path,
        "test_query_by_genomic_scores", pathlib.Path(ped_path),
        [pathlib.Path(vcf_path)],
        gpf_instance=gpf_instance)
    try:
        yield study, gpf_instance.genotype_storages
    finally:
        gpf_instance.shutdown()


@pytest.fixture(
    scope="module", params=["inmemory", "parquet", "duckdb_parquet"],
)
def categorical_study(
    tmp_path_factory: pytest.TempPathFactory,
    request: pytest.FixtureRequest,
) -> Generator[tuple[GenotypeData, GenotypeStorageRegistry], None, None]:
    root_path = tmp_path_factory.mktemp("categorical_study")
    storage_type = request.param
    storage_factory = get_genotype_storage_factory(storage_type)
    storage_path = str(root_path / "storage")
    config = {"id": storage_type, "storage_type": storage_type}
    config["base_dir" if storage_type == "duckdb_parquet" else "dir"] = (
        storage_path
    )
    with import_score_study(root_path, storage_factory(config)) as study:
        yield study


def test_inmemory_family_query_filters_by_family_count(
    tmp_path: pathlib.Path,
) -> None:
    storage_factory = get_genotype_storage_factory("inmemory")
    storage = storage_factory({
        "id": "inmemory", "storage_type": "inmemory", "dir": str(tmp_path),
    })
    with import_score_study(tmp_path, storage) as (study, _):
        variants = study.query_variants(
            regions=[Region("1", 1, 5)],
            categorical_attr_filter=[("family_variants_count", [1])],
        )
        matches = sorted(
            (variant.family_id, allele.position)
            for variant in variants for allele in variant.matched_alleles
        )

    assert matches == [("f1", 1), ("f1", 2), ("f1", 3), ("f1", 4), ("f1", 5)]


categorical_cases = pytest.mark.parametrize(
    "constraints, expected",
    [
        pytest.param([("label", None)], [(5, None)], id="null"),
        pytest.param(
            [("label", [])],
            [(1, "x"), (2, "y"), (3, "y"), (4, "x")],
            id="non-null",
        ),
        pytest.param([("icat", None)], [(5, None)], id="integer-null"),
        pytest.param(
            [("icat", [])],
            [(1, "x"), (2, "y"), (3, "y"), (4, "x")],
            id="integer-non-null",
        ),
        pytest.param([("label", ["x"])], [(1, "x"), (4, "x")], id="selected"),
        pytest.param(
            [("reference", ["A"])],
            [(1, "x"), (2, "y"), (3, "y"), (4, "x"), (5, None)],
            id="reference-selected",
        ),
        pytest.param([("reference", None)], [], id="reference-null"),
        pytest.param([("position", ["1"])], [(1, "x")], id="numeric-string"),
        pytest.param(
            [("numeric_label", [1])], [(1, "x")], id="numeric-looking-label",
        ),
        pytest.param(
            [("numeric_label", ["01"])], [(1, "x")], id="exact-numeric-label",
        ),
        pytest.param(
            [("numeric_label", ["1"])], [], id="different-numeric-label",
        ),
        pytest.param(
            [("chromosome", [1])],
            [(1, "x"), (2, "y"), (3, "y"), (4, "x"), (5, None)],
            id="numeric-chromosome",
        ),
        pytest.param([("freq", ["0.1"])], [(1, "x")], id="float-string"),
        pytest.param(
            [("icat", ["2.1"])], [(2, "y")], id="nullable-integer-string",
        ),
        pytest.param(
            [("freq", [0])], [(3, "y")], id="float32-integer-selection",
        ),
        pytest.param(
            [("variant_type", [1])],
            [(1, "x"), (2, "y"), (3, "y"), (4, "x"), (5, None)],
            id="variant-type",
        ),
        pytest.param(
            [("icat", [3, 4])], [(3, "y"), (4, "x")], id="multi-value",
        ),
        pytest.param(
            [("label", ["x"]), ("icat", [3, 4])], [(4, "x")], id="conjunction",
        ),
    ],
)


@categorical_cases
def test_family_query_matches_categorical_constraints(
    categorical_study: tuple[GenotypeData, GenotypeStorageRegistry],
    constraints: CategoricalAttrFilterType,
    expected: list[tuple[int, str | None]],
) -> None:
    study, _ = categorical_study
    chromosome = "1"

    variants = study.query_variants(
        regions=[Region(chromosome, 1, 5)], categorical_attr_filter=constraints,
    )
    matches = [
        (allele.chrom, allele.position, allele.alternative,
         variant.family_id, allele.attributes["label"])
        for variant in variants for allele in variant.matched_alleles
    ]

    assert sorted(matches) == [
        (chromosome, position, "C", "f1", label)
        for position, label in expected
    ]


@categorical_cases
def test_summary_query_matches_categorical_constraints(
    categorical_study: tuple[GenotypeData, GenotypeStorageRegistry],
    constraints: CategoricalAttrFilterType,
    expected: list[tuple[int, str | None]],
) -> None:
    study, registry = categorical_study
    chromosome = "1"

    variants = registry.query_summary_variants(
        [study.study_id],
        {"regions": [Region(chromosome, 1, 5)],
         "categorical_attr_filter": constraints},
    )
    matches = [
        (allele.chrom, allele.position, allele.alternative,
         allele.attributes["label"])
        for variant in variants for allele in variant.matched_alleles
    ]

    assert sorted(matches) == [
        (chromosome, position, "C", label) for position, label in expected
    ]


@pytest.mark.parametrize(
    "query, count",
    [
        (None, 12),
        ({
            "real_attr_filter": [
                ("freq", (0.099999, 0.100001)),
            ],
         }, 1),
        ({
            "real_attr_filter": [
                ("freq", (0.399999, 0.400001)),
            ],
         }, 1),
        ({
            "real_attr_filter": [
                ("freq", (0.4, 1.0)),
            ],
         }, 2),
        ({
            "categorical_attr_filter": [
                ("cat", ["ac1_4"]),
            ],
         }, 1),
        ({
            "categorical_attr_filter": [
                ("cat", ["ac2_1"]),
            ],
         }, 1),
        ({
            "categorical_attr_filter": [
                ("cat", ["ac1_4", "ac2_1"]),
            ],
         }, 2),
        ({
            "categorical_attr_filter": [
                ("cat", None),
            ],
         }, 4),
        ({
            "categorical_attr_filter": [
                ("cat", []),
            ],
         }, 8),
        ({
            "categorical_attr_filter": [
                ("icat", [4]),
            ],
         }, 2),
        ({
            "categorical_attr_filter": [
                ("icat", [3]),
            ],
         }, 2),
        ({
            "categorical_attr_filter": [
                ("icat", [3, 4]),
            ],
         }, 4),
    ],
)
def test_query_by_genomic_scores(
    imported_study: GenotypeData,
    query: dict[str, Any] | None, count: int,
) -> None:
    if query is None:
        vs = list(imported_study.query_variants())
    else:
        vs = list(imported_study.query_variants(**query))
    assert len(vs) == count
