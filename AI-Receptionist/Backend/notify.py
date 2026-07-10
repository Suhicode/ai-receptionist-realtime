"""Notification senders: admin alert, customer email, customer WhatsApp.

Every sender degrades gracefully: if the relevant credentials are not set,
it logs what *would* have been sent and returns, so the whole flow is
demoable end-to-end with zero external accounts. Fill in the credentials
(env vars) to make them real — no code change needed.
"""
import os
import smtplib
import logging
from email.message import EmailMessage

try:
    import urllib.request
    import urllib.error
    import json
except ImportError:  # pragma: no cover
    pass

logger = logging.getLogger("ai-receptionist.notify")


def _fmt(booking: dict) -> str:
    return (f"{booking['customer_name']} — {booking['date']} at {booking['time']}"
            f" (booking {booking['id']})")


# ---- admin alert ------------------------------------------------------------

def notify_admin_new_booking(booking: dict, admin_number: str,
                             admin_email: str = "") -> None:
    """Tell the admin a booking is waiting for approval, by mail and WhatsApp."""
    text = (f"New meeting request:\n{_fmt(booking)}\n"
            f"Phone: {booking.get('customer_phone') or 'n/a'}\n"
            f"Email: {booking.get('customer_email') or 'n/a'}\n"
            "Approve or reject it in your admin panel.")

    if admin_email:
        _send_email(admin_email, "New meeting request — approval needed", text)
    _send_whatsapp(admin_number, text, who="admin")


# ---- customer follow-ups (fired on approval) --------------------------------

def send_customer_followups(booking: dict) -> None:
    name = booking["customer_name"]
    when = f"{booking['date']} at {booking['time']}"

    if booking.get("customer_email"):
        subject = "Your meeting is confirmed"
        body = (f"Hi {name},\n\nYour meeting is confirmed for {when}.\n"
                "We look forward to speaking with you.\n\n— Reception")
        _send_email(booking["customer_email"], subject, body)

    if booking.get("customer_phone"):
        text = (f"Hi {name}, your meeting on {when} is confirmed. "
                "See you then! — Reception")
        _send_whatsapp(booking["customer_phone"], text, who="customer")


# ---- transport: WhatsApp Cloud API ------------------------------------------

def _send_whatsapp(to_number: str, text: str, who: str = "") -> None:
    token = os.environ.get("WHATSAPP_TOKEN")
    phone_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID")

    if not (token and phone_id):
        logger.info("[WHATSAPP → %s %s] (stub, no creds)\n%s", who, to_number, text)
        return

    url = f"https://graph.facebook.com/v20.0/{phone_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to_number.lstrip("+"),
        "type": "text",
        "text": {"body": text},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        logger.info("[WHATSAPP → %s %s] sent", who, to_number)
    except Exception:
        logger.exception("WhatsApp send failed for %s", to_number)


# ---- transport: email via SMTP (Gmail app password works) -------------------

def _send_email(to_addr: str, subject: str, body: str) -> None:
    host = os.environ.get("SMTP_HOST")
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    port = int(os.environ.get("SMTP_PORT", "587"))
    from_addr = os.environ.get("SMTP_FROM", user or "")

    if not (host and user and password):
        logger.info("[EMAIL → %s] (stub, no creds)\nSubject: %s\n%s",
                    to_addr, subject, body)
        return

    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(msg)
        logger.info("[EMAIL → %s] sent", to_addr)
    except Exception:
        logger.exception("Email send failed for %s", to_addr)
