"""
Email hook: THE FILE YOU EDIT TO PLUG IN YOUR MAILER.

It has the same signature as Elsewhere's ``api/notify_hook.py``, so you can reuse one
mailer for the whole toolset. Either edit this file, or point Contrail straight at
Elsewhere's hook with::

    CONTRAIL_NOTIFY_HOOK=/srv/ooo-calendar/api/notify_hook.py

Out of the box this writes each message to ``data/notifications.log``.

    from my_mailer import send_email

    def send_notification(recipients, subject, body_text, body_html, ics, **context):
        send_email(to=recipients, subject=subject, body=body_html, html=True)
        return True

``ics`` is always None for Contrail. ``context`` has ``event`` (e.g. "release.draft",
"release.breaking", "digest", "entry.confirm"), ``actor`` and ``app="contrail"``.
Raise on failure; Contrail logs it and carries on.
"""

import datetime
import os
from pathlib import Path

_LOG = Path(os.environ.get("CONTRAIL_DATA_DIR", Path(__file__).resolve().parent.parent / "data")) / "notifications.log"


def send_notification(recipients, subject, body_text, body_html, ics, **context):
    _LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with _LOG.open("a", encoding="utf-8") as fh:
        fh.write("=" * 72 + "\n")
        fh.write(f"{stamp}  app=contrail  event={context.get('event')}  actor={context.get('actor')}\n")
        fh.write(f"To: {', '.join(recipients)}\nSubject: {subject}\n\n{body_text}\n")
    return True
