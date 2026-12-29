from sqlalchemy import select
from sqlalchemy.orm import Session

from moderator_accounts import ModeratorAccount, check_password
from routes import admin
from tests.test_data_path import database
from tests.test_station_reports import ADMIN, ORIGIN, report_client, sample

TEAM = "/api/admin/moderators"
ADMIN_HEADERS = {**ORIGIN, "Referer": "http://testserver/admin/moderators"}


def test_moderators_can_review_but_cannot_manage_admin(database, monkeypatch):
    client = report_client(database, monkeypatch)
    assert client.get("/admin/moderators").status_code == 401
    page = client.get("/admin/moderators", auth=ADMIN, headers=ADMIN_HEADERS)
    assert page.status_code == 200 and "teamForm" in page.text
    assert page.headers["cache-control"] == "private, no-store"
    assert client.get(TEAM, auth=ADMIN, headers=ADMIN_HEADERS).json() == []
    assert client.post(TEAM, auth=ADMIN, json={"username": "alex.mod"}).status_code == 403
    for name in ("<script>", "abc:", "AAAm", ADMIN[0]):
        reply = client.post(TEAM, auth=ADMIN, json={"username": name}, headers=ADMIN_HEADERS)
        assert reply.status_code in (409, 422)
    created = client.post(TEAM, auth=ADMIN, json={"username": "alex.mod"}, headers=ADMIN_HEADERS)
    assert created.status_code == 201
    assert created.headers["cache-control"] == "private, no-store"
    account = created.json()
    assert account["active"] is True and len(account["password"]) >= 40
    credentials = (account["username"], account["password"])
    with Session(database) as db:
        stored = db.scalar(select(ModeratorAccount))
        assert stored.password_hash != credentials[1]
        assert check_password(credentials[1], stored.password_hash)
        assert stored.created_by == ADMIN[0]
    assert client.post(TEAM, auth=ADMIN, json={"username": account["username"]}, headers=ADMIN_HEADERS).status_code == 409
    listing = client.get(TEAM, auth=ADMIN, headers=ADMIN_HEADERS).json()
    assert listing == [{k: account[k] for k in ("id", "username", "active", "created_at", "rotated_at", "revoked_at")}]
    assert "password" not in listing[0]
    # The moderator sees only the moderation UI, without the dashboard link.
    mod_page = client.get("/admin/reports", auth=credentials)
    assert mod_page.status_code == 200 and 'href="/admin"' not in mod_page.text
    assert client.get("/admin/reports", auth=ADMIN).status_code == 200
    assert 'href="/admin"' in client.get("/admin/reports", auth=ADMIN).text
    submission = sample()
    assert client.post("/stations/1/reports", json=submission, headers=ORIGIN).status_code == 201
    items = client.get("/api/admin/reports", auth=credentials).json()["reports"]
    assert items[0]["id"] == submission["id"]
    decision = "/api/admin/reports/" + submission["id"] + "/decision"
    assert client.post(decision, auth=credentials, json={"state": "verified"}).status_code == 403
    assert client.post(decision, auth=credentials, json={"state": "verified"}, headers=ORIGIN).status_code == 200
    item = client.get("/api/admin/reports?state=verified", auth=credentials).json()["reports"][0]
    assert item["reviewed_by"] == credentials[0]
    # No analytics, administration or privilege escalation.
    forbidden = ["/admin", "/api/admin/overview", "/api/admin/data?from=2026-01-01&to=2026-01-01",
                 "/api/admin/product?from=2026-01-01&to=2026-01-01", TEAM, "/admin/moderators"]
    for path in forbidden:
        admin.attempts_by_ip.clear()
        assert client.get(path, auth=credentials, headers=ADMIN_HEADERS).status_code == 401
    admin.attempts_by_ip.clear()
    assert client.post(TEAM, auth=credentials, json={"username": "evil.mod"}, headers=ADMIN_HEADERS).status_code == 401
    assert client.post(TEAM + "/" + account["id"] + "/rotate", auth=credentials, json={}, headers=ADMIN_HEADERS).status_code == 401
    assert client.post(TEAM + "/" + account["id"] + "/revoke", auth=credentials, json={}, headers=ADMIN_HEADERS).status_code == 401


def test_rotate_revoke_and_no_username_reuse(database, monkeypatch):
    client = report_client(database, monkeypatch)
    created = client.post(TEAM, auth=ADMIN, json={"username":"test.mod"}, headers=ADMIN_HEADERS).json()
    old = (created["username"], created["password"])
    assert client.get("/api/admin/reports", auth=old).status_code == 200
    path = TEAM + "/" + created["id"]
    assert client.post(path + "/rotate", auth=ADMIN, json={}).status_code == 403
    rotated = client.post(path + "/rotate", auth=ADMIN, json={}, headers=ADMIN_HEADERS)
    assert rotated.status_code == 200
    newer = (created["username"], rotated.json()["password"])
    assert newer[1] != old[1] and rotated.json()["rotated_at"]
    assert client.get("/api/admin/reports", auth=old).status_code == 401
    assert client.get("/api/admin/reports", auth=newer).status_code == 200
    assert client.post(path + "/revoke", auth=ADMIN, json={}, headers={"Origin":"https://evil.example","Referer":ADMIN_HEADERS["Referer"]}).status_code == 403
    revoked = client.post(path + "/revoke", auth=ADMIN, json={}, headers=ADMIN_HEADERS)
    assert revoked.status_code == 200 and revoked.json()["active"] is False
    assert "password" not in revoked.json()
    assert client.get("/api/admin/reports", auth=newer).status_code == 401
    assert client.post(path + "/revoke", auth=ADMIN, json={}, headers=ADMIN_HEADERS).json() == revoked.json()
    assert client.post(path + "/rotate", auth=ADMIN, json={}, headers=ADMIN_HEADERS).status_code == 409
    assert client.post(TEAM, auth=ADMIN, json={"username":created["username"]}, headers=ADMIN_HEADERS).status_code == 409
    assert client.get(TEAM, auth=ADMIN, headers=ADMIN_HEADERS).json() == [revoked.json()]
