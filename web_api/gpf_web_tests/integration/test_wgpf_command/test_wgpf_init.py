# pylint: disable=W0621,C0114,C0116,W0212,W0613,C0415,
import pytest
from gpf_instance.gpf_instance import WGPFInstance

from gpf_web.wgpf import cli

pytestmark = pytest.mark.django_db(transaction=True)


def test_wgpf_init_simple(
    wgpf_fixture: WGPFInstance,
) -> None:
    assert not (
        wgpf_fixture.instance_dir / ".wgpf_init.flag"  # type: ignore
    ).exists()

    # When
    cli(["wgpf", "init"])

    # Then
    assert (
        wgpf_fixture.instance_dir / ".wgpf_init.flag"  # type: ignore
    ).exists()


@pytest.mark.usefixtures("wgpf_fixture")
def test_wgpf_reinit(capsys: pytest.CaptureFixture) -> None:
    cli(["wgpf", "init"])
    capsys.readouterr()

    # When
    with pytest.raises(SystemExit, match="0"):
        cli(["wgpf", "init"])

    _out, err = capsys.readouterr()
    assert err.endswith(
        "already initialized. "
        "If you need to re-init please use '--force' flag.\n")


@pytest.mark.usefixtures("wgpf_fixture")
def test_wgpf_force_reinit() -> None:
    cli(["wgpf", "init"])

    # When
    cli(["wgpf", "init", "--force"])
