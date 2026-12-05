# pylint: disable=W0621,C0114,C0116,W0212,W0613,C0415,
import textwrap
from collections.abc import Generator

import pytest
import pytest_mock
from django.test import override_settings
from gain.genomic_resources.repository_factory import (
    build_genomic_resource_repository,
)
from gain.genomic_resources.testing import (
    setup_directories,
    setup_empty_gene_models,
    setup_genome,
)
from gpf_instance.gpf_instance import WGPFInstance

from gpf_web_tests.integration.testing import setup_wgpf_instance


@pytest.fixture
def wgpf_fixture(
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    mocker: pytest_mock.MockerFixture,
) -> Generator[WGPFInstance, None, None]:
    root_path = tmp_path_factory.mktemp("wgpf_command")
    instance_dir = root_path / "gpf_instance"
    monkeypatch.setenv("GPF_CONF_DIR", str(instance_dir))

    setup_directories(instance_dir, {
        "gpf_instance.yaml": textwrap.dedent(f"""
            instance_id: test
            grr:
              id: alla_local
              type: directory
              directory: {root_path / "alla_gpf"}
        """),
    })
    setup_genome(
        root_path / "alla_gpf" / "genome" / "allChr.fa",
        f"""
        >chrA
        {100 * "A"}
        """,
    )
    setup_empty_gene_models(
        root_path / "alla_gpf" / "empty_gene_models" / "empty_genes.txt")
    local_repo = build_genomic_resource_repository({
        "id": "alla_local",
        "type": "directory",
        "directory": str(root_path / "alla_gpf"),
    })
    wgpf_instance = setup_wgpf_instance(
        instance_dir,
        reference_genome_id="genome",
        gene_models_id="empty_gene_models",
        grr=local_repo,
    )
    mocker.patch(
        "gpf_instance.gpf_instance.get_wgpf_instance",
        return_value=wgpf_instance,
    )
    try:
        with override_settings(
            DEFAULT_WDAE_DIR=str(instance_dir / "wdae"),
            DISABLE_PERMISSIONS=True,
            STUDIES_EAGER_LOADING=True,
        ):
            yield wgpf_instance
    finally:
        wgpf_instance.shutdown()
