# pylint: disable=W0621,C0114,C0116,W0212,W0613
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import pytest
from datasets_api.permissions import add_group_perm_to_user
from django.contrib.auth.models import Group, User
from django.test import Client
from gpf_instance.gpf_instance import WGPFInstance
from rest_framework import status
from users_api.models import WdaeUser

from genotype_browser.views import GenotypeBrowserQueryDownloadView
from gpf.genotype_storage.genotype_storage_registry import (
    GenotypeStorageRegistry,
)

QUERY_VARIANTS_DOWNLOAD_URL = "/api/v3/genotype_browser/query-download"
DOWNLOAD_LIMIT = 2
STUDY_DOWNLOAD_ROWS = 12


@dataclass
class StorageLimits:
    """The limits that the storage layer saw in one download."""

    kwargs_limits: list[int | None] = field(default_factory=list)


@pytest.fixture
def storage_limits(monkeypatch: pytest.MonkeyPatch) -> StorageLimits:
    """Record the limit passed to the registry for each query."""
    limits = StorageLimits()
    original_query_variants = GenotypeStorageRegistry.query_variants

    def spy_query_variants(
        self: GenotypeStorageRegistry,
        study_kwargs: list[tuple[str, dict[str, Any]]],
        limit: int | None = None,
    ) -> Iterable[Any]:
        limits.kwargs_limits.append(study_kwargs[0][1].get("limit"))
        return original_query_variants(self, study_kwargs, limit=limit)

    monkeypatch.setattr(
        GenotypeStorageRegistry, "query_variants", spy_query_variants)
    return limits


@pytest.fixture(autouse=True)
def small_download_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        GenotypeBrowserQueryDownloadView, "DOWNLOAD_LIMIT", DOWNLOAD_LIMIT)


def download(client: Client, max_variants_count: Any) -> int:
    data: dict[str, Any] = {"datasetId": "t4c8_study_1"}
    if max_variants_count is not None:
        data["maxVariantsCount"] = max_variants_count
    response = client.post(
        QUERY_VARIANTS_DOWNLOAD_URL,
        json.dumps(data),
        content_type="application/json",
    )
    assert response.status_code == status.HTTP_200_OK
    header, *rows = list(response.streaming_content)  # type: ignore
    assert header.startswith(b"family id\t")
    return len(rows)


@pytest.mark.parametrize(
    "max_variants_count",
    [1_000_000_000, -1, 0, -5, "many", None, "\u00b2", "\u2460"],
)
def test_download_limit_is_capped_for_ordinary_user(
    user: User,
    user_client: Client,
    t4c8_wgpf_instance: WGPFInstance,  # ruff: ignore[unused-function-argument] ; setup WGPF instance
    storage_limits: StorageLimits,
    max_variants_count: Any,
) -> None:
    add_group_perm_to_user("t4c8_study_1", user)

    rows = download(user_client, max_variants_count)

    assert storage_limits.kwargs_limits == [DOWNLOAD_LIMIT]
    assert rows == DOWNLOAD_LIMIT


def test_download_limit_below_cap_is_honoured_for_ordinary_user(
    user: User,
    user_client: Client,
    t4c8_wgpf_instance: WGPFInstance,  # ruff: ignore[unused-function-argument] ; setup WGPF instance
    storage_limits: StorageLimits,
) -> None:
    add_group_perm_to_user("t4c8_study_1", user)

    rows = download(user_client, 1)

    assert storage_limits.kwargs_limits == [1]
    assert rows == 1


@pytest.fixture
def unlimited_user(user: User) -> User:
    group, _ = Group.objects.get_or_create(
        name=WdaeUser.UMLIMITED_DOWNLOAD_GROUP)
    user.groups.add(group)
    add_group_perm_to_user("t4c8_study_1", user)
    return user


@pytest.fixture
def unlimited_user_client(
    unlimited_user: User,  # ruff: ignore[unused-function-argument]
    user_client: Client,
) -> Client:
    return user_client


@pytest.mark.parametrize(
    ("client_fixture", "max_variants_count", "expected_limit", "expected_rows"),
    [
        ("admin_client", -1, None, STUDY_DOWNLOAD_ROWS),
        ("admin_client", None, None, STUDY_DOWNLOAD_ROWS),
        ("admin_client", 1_000_000_000, 1_000_000_000, STUDY_DOWNLOAD_ROWS),
        ("admin_client", 3.0, 3, 3),
        ("admin_client", "3", 3, 3),
        ("unlimited_user_client", -1, None, STUDY_DOWNLOAD_ROWS),
        ("unlimited_user_client", None, None, STUDY_DOWNLOAD_ROWS),
        ("unlimited_user_client", 1_000_000_000,
         1_000_000_000, STUDY_DOWNLOAD_ROWS),
    ],
)
def test_download_limit_for_privileged_user(
    request: pytest.FixtureRequest,
    t4c8_wgpf_instance: WGPFInstance,  # ruff: ignore[unused-function-argument] ; setup WGPF instance
    storage_limits: StorageLimits,
    client_fixture: str,
    max_variants_count: Any, *,
    expected_limit: int | None,
    expected_rows: int,
) -> None:
    client = request.getfixturevalue(client_fixture)

    rows = download(client, max_variants_count)

    assert storage_limits.kwargs_limits == [expected_limit]
    assert rows == expected_rows
