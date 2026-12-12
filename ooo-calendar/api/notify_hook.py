"""
Email notification hook  --  THIS IS THE FILE YOU EDIT TO PLUG IN YOUR MAILER.

The calendar calls ``send_notification`` whenever a request is created,
changed, cancelled or restored (and the requester left "Email the people
below" ticked). The scheduled job (``api/scheduled.py``) uses the same hook
for the day-before reminder and the weekly "who's out" digest.
Everything is already rendered for you: recipients, subject, a plain-text
body, an HTML body and an .ics calendar attachment (``ics`` is None for the
reminder and digest emails, so skip the attachment when it's None).

Out of the box it only writes each message to ``data/notifications.log`` so you
can confirm the wiring works before connecting real email.

To send real email, replace the body of ``send_notification`` with a call into
your own module, for example::

    from my_mailer import send_email          # your existing module

    def send_notification(recipients, subject, body_text, body_html, ics, **context):
        send_email(
            to=recipients,
            subject=subject,
            body=body_html,                   # or body_text if your module is plain-text
            html=True,
            attachments=[("time-off.ics", ics, "text/calendar")] if ics else [],
        )
        return True

Rules:
  * Return True (or None) on success, False if you chose not to send.
  * Raise an exception on failure; the request is still saved and the user
    sees a warning that the email did not go out. The error is logged to
    ``data/notifications.log``.
  * Keep it fast: it runs inside the web request (except for the scheduled job).

``context`` contains:
    event    -- "created" | "updated" | "cancelled" | "restored" | "reminder" | "digest"
    request  -- dict with name, email, type, start, end, note, coverage, handoff, notify, ...
                (not present for "digest")
    series   -- for repeating requests, every occurrence affected (else None)
    previous -- the request before an update (or None)
    actor    -- email of the person who made the change ("" if unknown)
    config   -- the full parsed config.json
"""

import datetime
import os

_HERE = os.path.dirname(os.path.abspath(__file__))


def _log_path(config):
    data_dir = os.environ.get("OOO_DATA_DIR") or (config or {}).get("data_dir") or "data"
    if not os.path.isabs(data_dir):
        data_dir = os.path.join(os.path.dirname(_HERE), data_dir)
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "notifications.log")


def send_notification(recipients, subject, body_text, body_html, ics, **context):
    """Default implementation: append the message to data/notifications.log."""
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with open(_log_path(context.get("config")), "a", encoding="utf-8") as fh:
        fh.write("=" * 72 + "\n")
        fh.write(f"{stamp}  event={context.get('event')}  actor={context.get('actor')}\n")
        fh.write(f"To: {', '.join(recipients)}\nSubject: {subject}\n\n{body_text}\n")
    return True
