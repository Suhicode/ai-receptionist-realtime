"""Google Calendar integration (service-account based).

Production setup (one time, free):
  1. Google Cloud console -> create a project -> enable "Google Calendar API".
  2. Create a Service Account -> create a JSON key -> download it.
  3. In Google Calendar, share the target calendar with the service account's
     email address, permission "Make changes to events".
  4. Set env vars:
       GOOGLE_SERVICE_ACCOUNT_JSON = path to the key file (or the JSON itself)
       GOOGLE_CALENDAR_ID          = the calendar id (often your gmail address)
       BOOKING_TIMEZONE            = e.g. Asia/Kolkata  (default)
       BOOKING_DURATION_MIN        = e.g. 30            (default)

Graceful degradation: if creds are absent, every function logs what it *would*
do and behaves as "slot is free" / "event pretended created", so the whole app
runs end-to-end with zero setup. Add the creds and it goes live, no code change.
"""
import os
import json
import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger("ai-receptionist.gcal")

CALENDAR_ID = os.environ.get("GOOGLE_CALENDAR_ID", "")
TIMEZONE = os.environ.get("BOOKING_TIMEZONE", "Asia/Kolkata")
DURATION_MIN = int(os.environ.get("BOOKING_DURATION_MIN", "30"))

# Fixed offset fallback so we never hard-depend on zoneinfo/tzdata being present.
_TZ_OFFSETS = {"Asia/Kolkata": timedelta(hours=5, minutes=30), "UTC": timedelta(0)}


def _service():
    """Build a Calendar API client, or return None if not configured."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not (raw and CALENDAR_ID):
        return None
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        info = json.loads(raw) if raw.strip().startswith("{") else json.load(open(raw))
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/calendar"]
        )
        return build("calendar", "v3", credentials=creds, cache_discovery=False)
    except Exception:
        logger.exception("Could not build Google Calendar client")
        return None


def _to_rfc3339(date: str, time: str) -> tuple[str, str]:
    """('2026-07-16','15:00') -> (start_iso, end_iso) with configured tz + duration."""
    offset = _TZ_OFFSETS.get(TIMEZONE)
    tz = timezone(offset) if offset is not None else timezone.utc
    start = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    end = start + timedelta(minutes=DURATION_MIN)
    return start.isoformat(), end.isoformat()


def is_busy(date: str, time: str) -> bool:
    """True if the calendar already has an event overlapping this slot."""
    svc = _service()
    if svc is None:
        logger.info("[GCAL] (stub) treating %s %s as free", date, time)
        return False
    try:
        start_iso, end_iso = _to_rfc3339(date, time)
        body = {"timeMin": start_iso, "timeMax": end_iso, "items": [{"id": CALENDAR_ID}]}
        resp = svc.freebusy().query(body=body).execute()
        busy = resp["calendars"][CALENDAR_ID].get("busy", [])
        return len(busy) > 0
    except Exception:
        logger.exception("freebusy query failed; treating slot as free")
        return False


def create_event(booking: dict) -> str | None:
    """Create the calendar event for an approved booking. Returns event link/id."""
    svc = _service()
    start_iso, end_iso = _to_rfc3339(booking["date"], booking["time"])

    if svc is None:
        logger.info("[GCAL] (stub) would create event for %s at %s %s",
                    booking["customer_name"], booking["date"], booking["time"])
        return None

    attendees = []
    if booking.get("customer_email"):
        attendees.append({"email": booking["customer_email"]})

    event = {
        "summary": f"Meeting with {booking['customer_name']}",
        "description": (f"Booked via AI receptionist.\n"
                        f"Phone: {booking.get('customer_phone') or 'n/a'}\n"
                        f"Notes: {booking.get('notes') or '-'}"),
        "start": {"dateTime": start_iso, "timeZone": TIMEZONE},
        "end": {"dateTime": end_iso, "timeZone": TIMEZONE},
        "attendees": attendees,
    }
    try:
        created = svc.events().insert(calendarId=CALENDAR_ID, body=event).execute()
        link = created.get("htmlLink") or created.get("id")
        logger.info("[GCAL] event created: %s", link)
        return link
    except Exception:
        logger.exception("Failed to create calendar event")
        return None
