"""AI Receptionist backend.

Retell handles the live voice call. During a call, Retell calls the
`/retell/*` custom-function endpoints below to check availability and book a
meeting. After a booking, the admin approves it, which triggers the
email + WhatsApp follow-up to the customer.

Notifications (WhatsApp/email) are stubbed here so the whole flow is runnable
and testable with no external accounts. Real senders drop into notify.py later.
"""
import os
import logging

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

import store
import notify
import gcal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai-receptionist")

app = FastAPI(title="AI Receptionist Backend")

ADMIN_SECRET = os.environ.get("ADMIN_SECRET")


def _require_admin(secret: str | None) -> None:
    if not ADMIN_SECRET or secret != ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="Invalid or missing admin secret")


@app.get("/")
async def root():
    return {"status": "ok", "service": "ai-receptionist-backend"}


# ---------------------------------------------------------------------------
# Retell custom functions (called by the AI *during* a live call)
# Retell sends {"call": {...}, "name": "...", "args": {...}} and uses the JSON
# we return as the function result the agent speaks back to the caller.
# ---------------------------------------------------------------------------

class RetellCall(BaseModel):
    name: str | None = None
    args: dict = {}
    call: dict | None = None

    def caller_number(self) -> str:
        """The number the customer is calling FROM (caller ID).

        Retell includes call metadata in the webhook. Using this is far more
        reliable than asking the caller to speak their number aloud.
        """
        if not self.call:
            return ""
        return (self.call.get("from_number")
                or self.call.get("from")
                or "")


@app.post("/retell/check-availability")
async def check_availability(payload: RetellCall):
    date = payload.args.get("date", "")
    time = payload.args.get("time", "")
    if not date or not time:
        return {"available": False, "message": "I need both a date and a time to check."}

    taken = store.is_slot_taken(date, time) or gcal.is_busy(date, time)
    if taken:
        return {"available": False,
                "message": f"Sorry, {date} at {time} is already booked. Want another time?"}
    return {"available": True,
            "message": f"{date} at {time} is free. Shall I book it for you?"}


@app.post("/retell/book-meeting")
async def book_meeting(payload: RetellCall):
    args = payload.args
    name = args.get("customer_name", "").strip()
    date = args.get("date", "").strip()
    time = args.get("time", "").strip()

    if not (name and date and time):
        return {"booked": False,
                "message": "I still need your name, the date and the time to book."}

    if store.is_slot_taken(date, time) or gcal.is_busy(date, time):
        return {"booked": False,
                "message": f"That slot on {date} at {time} was just taken. Another time?"}

    # Prefer the caller ID over anything spoken aloud (voice mishears numbers).
    phone = payload.caller_number() or args.get("customer_phone", "")

    booking = store.create_booking(
        customer_name=name,
        date=date,
        time=time,
        customer_phone=phone,
        customer_email=args.get("customer_email", ""),
        notes=args.get("notes", ""),
    )

    # Mail (and WhatsApp) the admin. Nothing is confirmed to the customer yet —
    # the slot is only really booked once the admin approves.
    notify.notify_admin_new_booking(booking, store.get_admin_number(),
                                    store.get_admin_email())

    return {"booked": True,
            "booking_id": booking["id"],
            "message": (f"Thanks, {name}. Your request for {date} at {time} "
                        "is being processed. You'll get a confirmation shortly — "
                        "please wait.")}


# ---------------------------------------------------------------------------
# Admin approval (used from a phone/browser after the call)
# ---------------------------------------------------------------------------

class AdminNumberUpdate(BaseModel):
    phone_number: str


class AdminEmailUpdate(BaseModel):
    email: str


@app.get("/admin/config")
async def read_admin_config(x_admin_secret: str | None = Header(default=None)):
    _require_admin(x_admin_secret)
    return {"admin_phone_number": store.get_admin_number(),
            "admin_email": store.get_admin_email()}


@app.post("/admin/number")
async def update_admin_number(body: AdminNumberUpdate,
                              x_admin_secret: str | None = Header(default=None)):
    _require_admin(x_admin_secret)
    try:
        updated = store.set_admin_number(body.phone_number)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"admin_phone_number": updated}


@app.post("/admin/email")
async def update_admin_email(body: AdminEmailUpdate,
                             x_admin_secret: str | None = Header(default=None)):
    _require_admin(x_admin_secret)
    try:
        updated = store.set_admin_email(body.email)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"admin_email": updated}


@app.get("/admin/bookings")
async def list_pending(x_admin_secret: str | None = Header(default=None),
                       status: str | None = None):
    _require_admin(x_admin_secret)
    return {"bookings": store.list_bookings(status=status)}


@app.post("/admin/bookings/{booking_id}/approve")
async def approve_booking(booking_id: str,
                          x_admin_secret: str | None = Header(default=None)):
    _require_admin(x_admin_secret)
    booking = store.set_booking_status(booking_id, store.APPROVED)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    # On approval: create the calendar event, then notify the customer.
    event_link = gcal.create_event(booking)
    if event_link:
        booking = store.set_booking_event(booking_id, event_link) or booking
    notify.send_customer_followups(booking)
    return {"booking": booking}


@app.post("/admin/bookings/{booking_id}/reject")
async def reject_booking(booking_id: str,
                         x_admin_secret: str | None = Header(default=None)):
    _require_admin(x_admin_secret)
    booking = store.set_booking_status(booking_id, store.REJECTED)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return {"booking": booking}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("app:app", host="0.0.0.0", port=port)
