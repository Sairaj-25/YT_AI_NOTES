import pytest


@pytest.mark.asyncio
async def test_home_redirects_when_unauthenticated(client):
    resp = await client.get("/", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


@pytest.mark.asyncio
async def test_login_and_register_pages_render(client):
    login_resp = await client.get("/login")
    assert login_resp.status_code == 200
    assert "Sign In" in login_resp.text

    reg_resp = await client.get("/register")
    assert reg_resp.status_code == 200
    assert "Create Account" in reg_resp.text


@pytest.mark.asyncio
async def test_home_renders_when_authenticated(authenticated_client):
    resp = await authenticated_client.get("/")
    assert resp.status_code == 200
    assert "Test User" in resp.text
    assert "Generate Notes" in resp.text
