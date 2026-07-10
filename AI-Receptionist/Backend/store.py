"""Tiny JSON-file store for bookings and admin config.

Deliberately dependency-free so it runs anywhere for the demo. Swap for a real
free Postgres (Supabase/Neon) before production — the function signatures here
are what the rest of the app depends on, so a later swap stays local to this file.
"""
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone

_DIR = os.path.dirname(__file__)
DATA_PATH = os.environ.get("DATA_PATH", os.path.join(_DIR, "data.json"))

_DEFAULTS = {
    "admin_phone_number": "+916380035213",
    "admin_email": "",
    "bookings": {},
}

_lock = threading.RLock()
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")

# Booking lifecycle: pending -> approved | rejected
PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"


def _read() -> dict:
    if not os.path.exists(DATA_PATH):
        return {**_DEFAULTS, "bookings": {}}
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {**_DEFAULTS, **data}


def _write(data: dict) -> None:
    tmp = DATA_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, DATA_PATH)


# ---- admin number -----------------------------------------------------------

def get_admin_number() -> str:
    with _lock:
        return _read()["admin_phone_number"]


def set_admin_number(number: str) -> str:
    if not _E164_RE.match(number):
        raise ValueError("Phone number must be in E.164 format, e.g. +916380035213")
    with _lock:
        data = _read()
        data["admin_phone_number"] = number
        _write(data)
        return number


def get_admin_email() -> str:
    with _lock:
        return _read()["admin_email"]


def set_admin_email(email: str) -> str:
    if "@" not in email or "." not in email.split("@")[-1]:
        raise ValueError("Invalid email address")
    with _lock:
        data = _read()
        data["admin_email"] = email
        _write(data)
        return email


# ---- bookings ---------------------------------------------------------------

def create_booking(*, customer_name: str, date: str, time: str,
                   customer_phone: str = "", customer_email: str = "",
                   notes: str = "") -> dict:
    with _lock:
        data = _read()
        booking_id = uuid.uuid4().hex[:8]
        booking = {
            "id": booking_id,
            "customer_name": customer_name,
            "date": date,
            "time": time,
            "customer_phone": customer_phone,
            "customer_email": customer_email,
            "notes": notes,
            "status": PENDING,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        data["bookings"][booking_id] = booking
        _write(data)
        return booking


def get_booking(booking_id: str) -> dict | None:
    with _lock:
        return _read()["bookings"].get(booking_id)


def list_bookings(status: str | None = None) -> list[dict]:
    with _lock:
        bookings = list(_read()["bookings"].values())
    if status:
        bookings = [b for b in bookings if b["status"] == status]
    return sorted(bookings, key=lambda b: b["created_at"], reverse=True)


def set_booking_status(booking_id: str, status: str) -> dict | None:
    if status not in (PENDING, APPROVED, REJECTED):
        raise ValueError(f"Invalid status: {status}")
    with _lock:
        data = _read()
        booking = data["bookings"].get(booking_id)
        if not booking:
            return None
        booking["status"] = status
        booking["decided_at"] = datetime.now(timezone.utc).isoformat()
        _write(data)
        return booking


def set_booking_event(booking_id: str, event_link: str) -> dict | None:
    with _lock:
        data = _read()
        booking = data["bookings"].get(booking_id)
        if not booking:
            return None
        booking["calendar_event"] = event_link
        _write(data)
        return booking


def is_slot_taken(date: str, time: str) -> bool:
    """A slot counts as taken only if a non-rejected booking already holds it."""
    with _lock:
        for b in _read()["bookings"].values():
            if b["date"] == date and b["time"] == time and b["status"] != REJECTED:
                return True
    return False
