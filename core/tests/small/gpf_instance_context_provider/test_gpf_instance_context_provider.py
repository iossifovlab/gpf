# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
from collections.abc import Callable

import pytest
import pytest_mock
from gain.genomic_resources.genomic_context import GenomicContext

from gpf.gpf_instance import GPFInstance
from gpf.gpf_instance_plugin.gpf_instance_context_plugin import (
    GPFInstanceContextProvider,
    GPFInstanceGenomicContext,
)


@pytest.fixture
def context_fixture(
    t4c8_instance: GPFInstance,
    gpf_instance_genomic_context_fixture: Callable[[GPFInstance], GenomicContext],  # ruff: ignore[line-too-long]
) -> GenomicContext:
    return gpf_instance_genomic_context_fixture(t4c8_instance)


def test_gpf_instance_genomic_context_plugin(
    context_fixture: GenomicContext,
) -> None:
    source = context_fixture.get_source()
    assert source.startswith("GPFInstanceGenomicContext(")


def test_gpf_instance_context_reference_genome(
    context_fixture: GenomicContext,
) -> None:
    genome = context_fixture.get_reference_genome()
    assert genome is not None
    assert genome.resource.resource_id == "t4c8_genome"


def test_gpf_instance_context_gene_models(
    context_fixture: GenomicContext,
) -> None:
    gene_models = context_fixture.get_gene_models()
    assert gene_models is not None
    assert gene_models.resource.resource_id == "t4c8_genes"


def test_gpf_instance_context_keys(
    context_fixture: GenomicContext,
) -> None:
    keys = context_fixture.get_context_keys()
    assert len(keys) == 6
    assert keys == {
        "gene_models", "reference_genome",
        "genomic_resources_repository", "annotation_pipeline", "gpf_instance",
        "genotype_storages",
    }


@pytest.mark.parametrize(
    "gpf_instance, type_name",
    [
        ("x", "<class 'str'>"),
        (0, "<class 'int'>"),
    ],
)
def test_init_rejects_gpf_instance_of_wrong_type(
    gpf_instance: object,
    type_name: str,
) -> None:
    provider = GPFInstanceContextProvider()

    with pytest.raises(TypeError) as excinfo:
        provider.init(gpf_instance=gpf_instance)

    assert str(excinfo.value) == (
        f"Invalid type for gpf_instance: {type_name}")


def test_init_wraps_the_given_gpf_instance(
    t4c8_instance: GPFInstance,
) -> None:
    provider = GPFInstanceContextProvider()

    context = provider.init(gpf_instance=t4c8_instance)

    assert isinstance(context, GPFInstanceGenomicContext)
    assert context.gpf_instance is t4c8_instance


def test_init_gpf_instance_wins_over_the_other_keys(
    t4c8_instance: GPFInstance,
    tmp_path: pathlib.Path,
) -> None:
    provider = GPFInstanceContextProvider()

    context = provider.init(
        gpf_instance=t4c8_instance,
        instance=str(tmp_path / "missing.yaml"),
        grr_filename=str(tmp_path / "missing_grr.yaml"),
        grr_directory=str(tmp_path / "missing_dir"),
    )

    assert isinstance(context, GPFInstanceGenomicContext)
    assert context.gpf_instance is t4c8_instance


def test_init_returns_none_for_a_missing_instance_file(
    tmp_path: pathlib.Path,
) -> None:
    provider = GPFInstanceContextProvider()

    context = provider.init(instance=str(tmp_path / "missing.yaml"))

    assert context is None


@pytest.fixture
def grr_directory(tmp_path: pathlib.Path) -> pathlib.Path:
    directory = tmp_path / "grr_dir"
    directory.mkdir()
    return directory


@pytest.fixture
def grr_filename(tmp_path: pathlib.Path) -> pathlib.Path:
    file_dir = tmp_path / "grr_file_dir"
    file_dir.mkdir()
    filename = tmp_path / "grr.yaml"
    filename.write_text(
        "id: from_file\n"
        "type: directory\n"
        f"directory: {file_dir}\n",
    )
    return filename


@pytest.fixture
def build_mock(
    mocker: pytest_mock.MockerFixture,
    t4c8_instance: GPFInstance,
) -> pytest_mock.MockType:
    return mocker.patch.object(
        GPFInstance, "build", return_value=t4c8_instance)


def test_init_builds_a_directory_grr_from_grr_directory(
    build_mock: pytest_mock.MockType,
    grr_directory: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    provider = GPFInstanceContextProvider()
    instance = str(tmp_path / "gpf_instance.yaml")

    context = provider.init(
        instance=instance, grr_directory=str(grr_directory))

    assert isinstance(context, GPFInstanceGenomicContext)
    build_mock.assert_called_once()
    assert build_mock.call_args.kwargs["config_filename"] == instance
    assert build_mock.call_args.kwargs["grr"].definition == {
        "id": "local",
        "type": "directory",
        "directory": str(grr_directory),
    }


def test_init_builds_the_grr_of_grr_filename(
    build_mock: pytest_mock.MockType,
    grr_filename: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    provider = GPFInstanceContextProvider()

    context = provider.init(
        instance=str(tmp_path / "gpf_instance.yaml"),
        grr_filename=str(grr_filename))

    assert isinstance(context, GPFInstanceGenomicContext)
    build_mock.assert_called_once()
    assert build_mock.call_args.kwargs["grr"].definition == {
        "id": "from_file",
        "type": "directory",
        "directory": str(tmp_path / "grr_file_dir"),
    }


def test_init_grr_filename_wins_over_grr_directory(
    build_mock: pytest_mock.MockType,
    grr_filename: pathlib.Path,
    grr_directory: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    provider = GPFInstanceContextProvider()

    provider.init(
        instance=str(tmp_path / "gpf_instance.yaml"),
        grr_filename=str(grr_filename),
        grr_directory=str(grr_directory))

    build_mock.assert_called_once()
    assert build_mock.call_args.kwargs["grr"].definition["id"] == "from_file"
