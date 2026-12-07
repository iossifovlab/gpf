# pylint: disable=W0621,C0114,C0116,W0212,W0613,C0415,

import pytest
import pytest_mock
from gpf_instance.gpf_instance import WGPFInstance

from gpf_web import wgpf

pytestmark = pytest.mark.django_db


def test_wgpf_run_simple(
    wgpf_fixture: WGPFInstance,
    mocker: pytest_mock.MockerFixture,
) -> None:
    (wgpf_fixture.instance_dir / ".wgpf_init.flag").touch()  # type: ignore
    mocker.patch(
        "gpf_web.wgpf.execute_from_command_line",
        return_value=None)

    # When
    wgpf.cli(["wgpf", "run"])

    # Then
    # pylint: disable=no-member
    wgpf.execute_from_command_line.assert_called_once_with([
        "wgpf", "runserver", "0.0.0.0:8000", "--noreload", "--skip-checks",
    ])


@pytest.mark.usefixtures("wgpf_fixture")
def test_wgpf_run_without_init(mocker: pytest_mock.MockerFixture) -> None:

    mocker.patch(
        "gpf_web.wgpf.execute_from_command_line",
        return_value=None)

    # When
    wgpf.cli(["wgpf", "run"])

    # Then
    # pylint: disable=no-member
    wgpf.execute_from_command_line.assert_called_with([
        "wgpf", "runserver", "0.0.0.0:8000", "--noreload", "--skip-checks",
    ])

    wgpf.execute_from_command_line.assert_has_calls([
        mocker.call([
            "wgpf", "migrate", "--skip-checks",
        ]),
        mocker.call([
            "wgpf", "createapplication", "public", "authorization-code",
            "--client-id", "gpfjs", "--name", "GPF development server",
            "--redirect-uris", "http://localhost:8000/datasets",
            "--skip-checks",
        ]),
        mocker.call([
            "wgpf", "runserver", "0.0.0.0:8000", "--noreload", "--skip-checks",
        ]),
    ])


def test_wgpf_run_with_port(
    wgpf_fixture: WGPFInstance,
    mocker: pytest_mock.MockerFixture,
) -> None:

    (wgpf_fixture.instance_dir / ".wgpf_init.flag").touch()  # type: ignore
    mocker.patch(
        "gpf_web.wgpf.execute_from_command_line",
        return_value=None)

    # When
    wgpf.cli(["wgpf", "run", "-P", "9000"])

    # Then
    # pylint: disable=no-member
    wgpf.execute_from_command_line.assert_called_once_with([
        "wgpf", "runserver", "0.0.0.0:9000", "--noreload", "--skip-checks",
    ])


def test_wgpf_run_with_host(
    wgpf_fixture: WGPFInstance,
    mocker: pytest_mock.MockerFixture,
) -> None:

    (wgpf_fixture.instance_dir / ".wgpf_init.flag").touch()  # type: ignore
    mocker.patch(
        "gpf_web.wgpf.execute_from_command_line",
        return_value=None)

    # When
    wgpf.cli(["wgpf", "run", "--host", "localhost"])

    # Then
    # pylint: disable=no-member
    wgpf.execute_from_command_line.assert_called_once_with([
        "wgpf", "runserver", "localhost:8000", "--noreload", "--skip-checks",
    ])


def test_wgpf_run_check_wdae_directory(
    wgpf_fixture: WGPFInstance,
    mocker: pytest_mock.MockerFixture,
) -> None:
    (wgpf_fixture.instance_dir / ".wgpf_init.flag").touch()  # type: ignore
    mocker.patch(
        "gpf_web.wgpf.execute_from_command_line",
        return_value=None)

    # When
    wgpf.cli(["wgpf", "run"])

    # Then
    assert (wgpf_fixture.instance_dir / "wdae").exists()  # type: ignore
