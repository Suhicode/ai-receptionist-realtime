"""End-to-end tests for the receptionist flow. Run: pytest -q

These use a temp DATA_PATH and the stub notifiers/calendar, so they need no
external accounts and are safe to run in CI.
"""
import importlib
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

SECRET = "test-secret"
H = {"X-Admin-Secret": SECRET}


@pytest.fixture()
def client(tmp_path):
    os.environ["ADMIN_SECRET"] = SECRET
    os.environ["DATA_PATH"] = str(tmp_path / "data.json")
    # Re-import so modules pick up the fresh env each test.
    import store, app
    importlib.reload(store)
    importlib.reload(app)
    return TestClient(app.app)


def test_health(client):
    assert client.get("/").json()["status"] == "ok"


def test_admin_requires_secret(client):
    assert client.get("/admin/config").status_code == 401
    assert client.get("/admin/config", headers={"X-Admin-Secret": "wrong"}).status_code == 401
    assert client.get("/admin/config", headers=H).status_code == 200


def test_full_booking_flow(client):
    # 1. free slot
    r = client.post("/retell/check-availability",
                    json={"args": {"date": "2026-07-16", "time": "15:00"}})
    assert r.json()["available"] is True

    # 2. request (AI must NOT confirm, only say "processing")
    r = client.post("/retell/book-meeting", json={"args": {
        "customer_name": "Ravi", "date": "2026-07-16", "time": "15:00",
        "customer_email": "ravi@example.com", "customer_phone": "+919000000001"}})
    body = r.json()
    assert body["booked"] is True
    assert "processed" in body["message"].lower()
    bid = body["booking_id"]

    # 3. same slot now taken
    r = client.post("/retell/check-availability",
                    json={"args": {"date": "2026-07-16", "time": "15:00"}})
    assert r.json()["available"] is False

    # 4. admin sees it pending
    r = client.get("/admin/bookings?status=pending", headers=H)
    assert [b["id"] for b in r.json()["bookings"]] == [bid]

    # 5. approve -> becomes approved
    r = client.post(f"/admin/bookings/{bid}/approve", headers=H)
    assert r.json()["booking"]["status"] == "approved"


def test_missing_fields_are_rejected_gracefully(client):
    r = client.post("/retell/book-meeting", json={"args": {"customer_name": "X"}})
    assert r.json()["booked"] is False


def test_reject_releases_slot(client):
    r = client.post("/retell/book-meeting", json={"args": {
        "customer_name": "Meena", "date": "2026-07-17", "time": "11:00"}})
    bid = r.json()["booking_id"]
    client.post(f"/admin/bookings/{bid}/reject", headers=H)
    r = client.post("/retell/check-availability",
                    json={"args": {"date": "2026-07-17", "time": "11:00"}})
    assert r.json()["available"] is True


def test_caller_id_used_as_phone(client):
    # Retell includes the caller's real number in call metadata; we should
    # use it instead of anything spoken aloud.
    r = client.post("/retell/book-meeting", json={
        "args": {"customer_name": "Asha", "date": "2026-08-01", "time": "09:00",
                 "customer_phone": "+910000000000"},  # mis-heard spoken number
        "call": {"from_number": "+919812345678"}})     # true caller ID
    bid = r.json()["booking_id"]
    r = client.get("/admin/bookings", headers=H)
    booking = next(b for b in r.json()["bookings"] if b["id"] == bid)
    assert booking["customer_phone"] == "+919812345678"


def test_admin_number_validation(client):
    assert client.post("/admin/number", headers=H,
                       json={"phone_number": "+916380035213"}).status_code == 200
    assert client.post("/admin/number", headers=H,
                       json={"phone_number": "not-a-number"}).status_code == 422
