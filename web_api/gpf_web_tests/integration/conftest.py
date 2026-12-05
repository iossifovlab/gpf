# pylint: disable=W0621,C0114,C0116,W0212,W0613

import contextlib
import sys
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager
from importlib import import_module

import pytest
from django.test import override_settings
from gpf_instance import gpf_instance
from gpf_instance.apps import WDAEConfig
from gpf_instance.gpf_instance import WGPFInstance

from gpf_web_tests.integration.testing import LiveServer


@pytest.fixture
def wdae_django_server(
    transactional_db: None,  # ruff: ignore[unused-function-argument]
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[WGPFInstance, str], AbstractContextManager[LiveServer]]:

    @contextlib.contextmanager
    def builder(
        gpf: WGPFInstance, test_settings: str,
    ) -> Generator[LiveServer, None, None]:
        settings_module = import_module(test_settings)
        with monkeypatch.context() as patch, override_settings(
            STUDIES_EAGER_LOADING=settings_module.STUDIES_EAGER_LOADING,
            GPF_INSTANCE_CONFIG=gpf.instance_config,  # type: ignore[attr-defined]
        ):
            patch.setattr(gpf_instance, "_GPF_INSTANCE", gpf)
            gpf_instance.reload_datasets(gpf)
            # The test settings omit WDAEConfig from INSTALLED_APPS.
            with monkeypatch.context() as startup:
                startup.setattr(sys, "argv", ["wgpf", "runserver"])
                WDAEConfig("gpf_instance", gpf_instance).ready()

            server = LiveServer("localhost:0")
            try:
                yield server
            finally:
                server.stop()

    return builder
