# AI Receptionist — Backend

The "brain" of the receptionist. Retell handles the live voice call; this
backend handles scheduling, admin approval, Google Calendar, and the
email/WhatsApp follow-ups.

## Flow

1. Caller dials your number, which forwards to Retell.
2. During the call, Retell calls `POST /retell/check-availability` and
   `POST /retell/book-meeting` (custom functions).
3. The AI collects the request and tells the caller: *"your request is
   processed shortly, please wait."* Nothing is confirmed on the call.
4. The admin is emailed (and WhatsApped) a request to approve/reject.
5. On approve → a Google Calendar event is created → the customer gets a
   confirmation email + WhatsApp.

## Run locally

```bash
pip install -r requirements.txt
export ADMIN_SECRET=some-secret        # Windows: $env:ADMIN_SECRET="some-secret"
uvicorn app:app --reload
```

With no other env vars set, the app runs in **stub mode**: instead of really
sending mail/WhatsApp or touching Calendar, it logs what it *would* do. This
lets you test the whole flow for free. Fill in `.env` (see `.env.example`) to
make each integration live — no code change needed.

## Test

```bash
pytest -q
```

## Endpoints

| Method | Path | Who calls it |
|---|---|---|
| POST | `/retell/check-availability` | Retell, during a call |
| POST | `/retell/book-meeting` | Retell, during a call |
| GET  | `/admin/config` | admin (needs `X-Admin-Secret`) |
| POST | `/admin/number` | admin — change admin phone |
| POST | `/admin/email` | admin — change admin email |
| GET  | `/admin/bookings?status=pending` | admin |
| POST | `/admin/bookings/{id}/approve` | admin |
| POST | `/admin/bookings/{id}/reject` | admin |

## Notes / roadmap

- `store.py` uses a JSON file. Swap for free Postgres (Supabase/Neon) before
  real production — the function signatures stay the same.
- Add Retell webhook signature verification once you have a Retell API key.
- Deploy anywhere that runs a Python web process (Render/Railway/Fly free tier);
  `Procfile` is included.
