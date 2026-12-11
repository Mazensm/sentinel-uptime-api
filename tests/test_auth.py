from tests.conftest import register_and_login


async def test_register_login_and_me(client):
    headers = await register_and_login(client, "Zen@Example.com")
    r = await client.get("/auth/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["email"] == "zen@example.com"  # normalized to lowercase


async def test_duplicate_email_rejected(client):
    body = {"email": "a@example.com", "password": "password123"}
    assert (await client.post("/auth/register", json=body)).status_code == 201
    assert (await client.post("/auth/register", json=body)).status_code == 409


async def test_short_password_rejected(client):
    r = await client.post("/auth/register", json={"email": "a@example.com", "password": "short"})
    assert r.status_code == 422


async def test_wrong_password(client):
    await client.post("/auth/register", json={"email": "a@example.com", "password": "password123"})
    r = await client.post(
        "/auth/token", data={"username": "a@example.com", "password": "nope-nope"}
    )
    assert r.status_code == 401


async def test_protected_routes_need_token(client):
    assert (await client.get("/monitors")).status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert (await client.get("/monitors", headers=bad)).status_code == 401
