import pytest
from fastapi import HTTPException

from schemas.db_schema import UserCreate, UserLogin
from services.auth_service import (
    authenticate_user,
    create_user,
    get_or_create_github_user,
    hash_password,
    pick_github_email,
    verify_password,
)


def test_password_hashing_and_verification():
    hashed = hash_password("MySecret123!")
    assert hashed != "MySecret123!"
    assert verify_password("MySecret123!", hashed) is True
    assert verify_password("wrong", hashed) is False


@pytest.mark.asyncio
async def test_create_and_authenticate_user(db_session):
    created = await create_user(
        db_session,
        UserCreate(name="Alice", email="alice@example.com", password="Password123!"),
    )
    assert created.id is not None
    assert created.email == "alice@example.com"

    authed = await authenticate_user(
        db_session, UserLogin(username="alice@example.com", password="Password123!")
    )
    assert authed.id == created.id


@pytest.mark.asyncio
async def test_create_user_duplicate_email_raises(db_session):
    await create_user(
        db_session,
        UserCreate(name="Alice", email="alice@example.com", password="Password123!"),
    )
    with pytest.raises(HTTPException) as exc:
        await create_user(
            db_session,
            UserCreate(
                name="Alice2", email="alice@example.com", password="Password456!"
            ),
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_authenticate_user_invalid_credentials(db_session):
    await create_user(
        db_session,
        UserCreate(name="Alice", email="alice@example.com", password="Password123!"),
    )
    with pytest.raises(HTTPException) as exc1:
        await authenticate_user(
            db_session,
            UserLogin(username="missing@example.com", password="Password123!"),
        )
    assert exc1.value.status_code == 401

    with pytest.raises(HTTPException) as exc2:
        await authenticate_user(
            db_session,
            UserLogin(username="alice@example.com", password="WrongPassword"),
        )
    assert exc2.value.status_code == 401


def test_pick_github_email_priority_and_errors():
    assert (
        pick_github_email(
            {"email": "public@example.com"},
            [{"email": "primary@example.com", "primary": True, "verified": True}],
        )
        == "public@example.com"
    )
    assert (
        pick_github_email(
            {},
            [
                {"email": "secondary@example.com", "primary": False, "verified": True},
                {"email": "primary@example.com", "primary": True, "verified": True},
            ],
        )
        == "primary@example.com"
    )
    assert (
        pick_github_email(
            {},
            [{"email": "verified@example.com", "primary": False, "verified": True}],
        )
        == "verified@example.com"
    )
    with pytest.raises(HTTPException) as exc:
        pick_github_email({}, [{"email": "unverified@example.com", "verified": False}])
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_get_or_create_github_user_create_update_and_link(db_session):
    # Create new GitHub user
    gh_user = await get_or_create_github_user(
        db_session,
        {
            "id": 1001,
            "login": "octocat",
            "name": "Octo Cat",
            "avatar_url": "https://img/1",
        },
        [{"email": "octo@example.com", "primary": True, "verified": True}],
    )
    assert gh_user.github_id == "1001"
    assert gh_user.auth_provider == "github"

    # Update existing GitHub user
    updated = await get_or_create_github_user(
        db_session,
        {
            "id": 1001,
            "login": "octocat",
            "name": "Octo Updated",
            "avatar_url": "https://img/2",
        },
        [{"email": "octo@example.com", "primary": True, "verified": True}],
    )
    assert updated.id == gh_user.id
    assert updated.name == "Octo Updated"

    # Link existing local user by email
    local = await create_user(
        db_session,
        UserCreate(name="Local", email="local@example.com", password="Password123!"),
    )
    linked = await get_or_create_github_user(
        db_session,
        {"id": 2002, "login": "localgh", "avatar_url": "https://img/3"},
        [{"email": "local@example.com", "primary": True, "verified": True}],
    )
    assert linked.id == local.id
    assert linked.github_id == "2002"
