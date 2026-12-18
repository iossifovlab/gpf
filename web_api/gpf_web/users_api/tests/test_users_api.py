# pylint: disable=W0621,C0114,C0116,W0212,W0613,R0917
import json
import time

import pytest
from django.test.client import Client
from rest_framework import status
from utils.email_regex import EMAIL_REGEX, is_email_valid
from utils.password_requirements import is_password_valid

from users_api.models import WdaeUser


def test_invalid_reset_code(
    client: Client,
    researcher: WdaeUser,  # ruff: ignore[unused-function-argument]
) -> None:
    url = "/api/v3/users/reset_password"
    session = client.session
    session.update({"reset_code": "asdasfasfgadg"})
    session.save()
    data = {
        "new_password1": "samplenewpassword",
        "new_password2": "samplenewpassword",
    }
    response = client.post(
        url, json.dumps(data), content_type="application/json", format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_reset_pass(client: Client, researcher: WdaeUser) -> None:
    url = "/api/v3/users/forgotten_password"
    data = {"email": researcher.email}

    response = client.post(
        url, json.dumps(data), content_type="application/json", format="json",
    )
    assert response.status_code == status.HTTP_200_OK


def test_register_existing_user(client: Client, researcher: WdaeUser) -> None:
    url = "/api/v3/users/register"
    data = {
        "name": researcher.name,
        "email": researcher.email,
    }

    response = client.post(
        url, json.dumps(data), content_type="application/json", format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED


def test_register_rejects_long_bad_domain(client: Client) -> None:
    url = "/api/v3/users/register"
    data = {
        "name": "Someone",
        "email": "a@" + "a" * 26 + "!",
    }

    start = time.perf_counter()
    response = client.post(
        url, json.dumps(data), content_type="application/json", format="json",
    )
    elapsed = time.perf_counter() - start

    assert elapsed < 1.0
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "Invalid email address entered." in response.json()["error_msg"]


def test_email_regex_is_posix_compliant() -> None:
    assert r"+?" not in EMAIL_REGEX
    assert r"*?" not in EMAIL_REGEX
    assert r"(?:" not in EMAIL_REGEX
    assert r"\w" not in EMAIL_REGEX
    assert r"\d" not in EMAIL_REGEX


def test_email_validaiton() -> None:
    assert is_email_valid("test@test.com")
    assert is_email_valid("t3st@t3st.org")
    assert is_email_valid("test@test.uk")
    assert is_email_valid("te-st@test.com")
    assert is_email_valid("a@b.com")
    assert is_email_valid("UpperCase@email.com")

    assert not is_email_valid("abab")
    assert not is_email_valid("test@-test.com")
    assert not is_email_valid("test@com")
    assert not is_email_valid("@bla.com")
    assert not is_email_valid("invalid@UpperCaseDomain.com")
    assert not is_email_valid("invalid@uppercasedomain.Com")


def test_email_validation_rejects_long_bad_domain_fast() -> None:
    email = "a@" + "a" * 26 + "!"

    start = time.perf_counter()
    valid = is_email_valid(email)
    elapsed = time.perf_counter() - start

    assert not valid
    assert elapsed < 1.0


@pytest.mark.parametrize("email", [
    "a@" + "a" * 20000 + "!",
    "a@" + "a-" * 20000 + "!",
    "a" * 50000,
], ids=["long-domain", "long-hyphen-domain", "long-no-at"])
def test_email_validation_rejects_very_long_email_fast(email: str) -> None:
    start = time.perf_counter()
    valid = is_email_valid(email)
    elapsed = time.perf_counter() - start

    assert not valid
    assert elapsed < 1.0


def test_email_validation_rejects_email_over_254_characters() -> None:
    assert is_email_valid("a@" + "b" * 248 + ".com")
    assert not is_email_valid("a@" + "b" * 249 + ".com")


def test_password_validation() -> None:
    generic_password = "esg09dusfd"  # ruff: ignore[hardcoded-password-string]

    # Don't accept passwords shorter than 10 symbols
    for i in range(10):
        assert not is_password_valid(generic_password[:i])

    # Check if common password blacklist is used
    assert not is_password_valid("1234567890")
    assert not is_password_valid("qwertyuiop")
    assert not is_password_valid("qwerty123456")

    assert is_password_valid(generic_password)


@pytest.mark.parametrize(
    "page,page_size,status_code,length,first_email,last_email",
    [
        (
            1, None, status.HTTP_200_OK, 25,
            "admin@example.com", "user30@example.com",
        ),
        (
            2, None, status.HTTP_200_OK, 25,
            "user31@example.com", "user53@example.com",
        ),
        (
            3, None, status.HTTP_200_OK, 25,
            "user54@example.com", "user76@example.com",
        ),
        (
            4, None, status.HTTP_200_OK, 25,
            "user77@example.com", "user99@example.com",
        ),
        (5, None, status.HTTP_200_OK, 2, "user9@example.com",
         "user@example.com"),
        (6, None, status.HTTP_204_NO_CONTENT, None, None, None),
        (
            1, 50, status.HTTP_200_OK, 50,
            "admin@example.com", "user53@example.com",
        ),
        (
            1, 100, status.HTTP_200_OK, 100,
            "admin@example.com", "user99@example.com",
        ),
    ],
)
def test_users_pagination(
    admin_client: Client,
    hundred_users: list[WdaeUser],  # ruff: ignore[unused-function-argument]
    page: int,
    page_size: int | None,
    status_code: int,
    length: int,
    first_email: str | None,
    last_email: str | None,
) -> None:
    url = f"/api/v3/users?page={page}&page_size=25"
    if page_size is not None:
        url = f"{url}&page_size={page_size}"
    response = admin_client.get(url)
    assert response.status_code == status_code

    if length is not None:
        assert len(response.json()) == length

    if first_email is not None:
        data = response.json()
        assert data[0]["email"] == first_email

    if last_email is not None:
        data = response.json()

        assert data[length - 1]["email"] == last_email


def test_users_search(
    admin_client: Client,
    hundred_users: list[WdaeUser],  # ruff: ignore[unused-function-argument]
) -> None:
    url = "/api/v3/users?search=user9"
    response = admin_client.get(url)
    assert len(response.json()) == 11


@pytest.mark.parametrize(
    "page,status_code,length",
    [
        (1, status.HTTP_200_OK, 25),
        (2, status.HTTP_200_OK, 25),
        (3, status.HTTP_200_OK, 25),
        (4, status.HTTP_200_OK, 25),
        (5, status.HTTP_200_OK, 1),
        (6, status.HTTP_204_NO_CONTENT, None),
    ],
)
def test_users_search_pagination(
    admin_client: Client,
    hundred_users: list[WdaeUser],  # ruff: ignore[unused-function-argument]
    page: int,
    status_code: int,
    length: int | None,
) -> None:
    url = f"/api/v3/users?page={page}&page_size=25&search=user"
    response = admin_client.get(url)
    assert response.status_code == status_code
    if length is not None:
        data = response.json()
        assert len(data) == length
        for idx, user in enumerate(data):
            print(f"{idx}: {user['email']}")
