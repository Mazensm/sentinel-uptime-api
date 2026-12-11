import httpx
import respx

from tests.conftest import register_and_login

MONITOR = {"name": "My API", "url": "https://api.example.com/health", "interval_seconds": 60}


async def test_crud_flow(client, auth_headers):
    r = await client.post("/monitors", json=MONITOR, headers=auth_headers)
    assert r.status_code == 201
    monitor = r.json()
    assert monitor["status"] == "pending"

    r = await client.get("/monitors", headers=auth_headers)
    assert r.json()["total"] == 1

    r = await client.patch(
        f"/monitors/{monitor['id']}", json={"name": "Renamed"}, headers=auth_headers
    )
    assert r.json()["name"] == "Renamed"

    r = await client.delete(f"/monitors/{monitor['id']}", headers=auth_headers)
    assert r.status_code == 204
    assert (await client.get(f"/monitors/{monitor['id']}", headers=auth_headers)).status_code == 404


async def test_validation(client, auth_headers):
    bad_url = {**MONITOR, "url": "not a url"}
    assert (await client.post("/monitors", json=bad_url, headers=auth_headers)).status_code == 422
    too_fast = {**MONITOR, "interval_seconds": 5}
    assert (await client.post("/monitors", json=too_fast, headers=auth_headers)).status_code == 422


async def test_users_cannot_see_each_others_monitors(client, auth_headers):
    r = await client.post("/monitors", json=MONITOR, headers=auth_headers)
    monitor_id = r.json()["id"]

    other = await register_and_login(client, "other@example.com")
    assert (await client.get(f"/monitors/{monitor_id}", headers=other)).status_code == 404
    assert (await client.delete(f"/monitors/{monitor_id}", headers=other)).status_code == 404
    assert (await client.get("/monitors", headers=other)).json()["total"] == 0


async def test_pause_and_resume(client, auth_headers):
    monitor_id = (await client.post("/monitors", json=MONITOR, headers=auth_headers)).json()["id"]
    r = await client.patch(
        f"/monitors/{monitor_id}", json={"is_active": False}, headers=auth_headers
    )
    assert r.json()["status"] == "paused"
    r = await client.patch(
        f"/monitors/{monitor_id}", json={"is_active": True}, headers=auth_headers
    )
    assert r.json()["status"] == "pending"


@respx.mock
async def test_check_now_and_stats(client, auth_headers, respx_mock):
    respx_mock.get("https://api.example.com/health").mock(return_value=httpx.Response(200))

    monitor_id = (await client.post("/monitors", json=MONITOR, headers=auth_headers)).json()["id"]
    r = await client.post(f"/monitors/{monitor_id}/check", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["is_up"] is True

    stats = (await client.get(f"/monitors/{monitor_id}/stats", headers=auth_headers)).json()
    assert stats["total_checks"] == 1
    assert stats["uptime_percent"] == 100.0

    monitor = (await client.get(f"/monitors/{monitor_id}", headers=auth_headers)).json()
    assert monitor["status"] == "up"
