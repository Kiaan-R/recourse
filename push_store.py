"""
RECOURSE - Push notification storage and delivery.

WHAT THIS FILE IS
------------------
Deadline reminders (Feature 2) need the server to remember two things so it
can wake a closed browser at a future date: a push subscription address,
and when to fire. That is real server-side persistence -- the one
deliberate exception to this project's "we store nothing" claim -- so it's
drawn as narrowly as code can enforce, not just as a promise in the copy.

WHAT IS STORED, AND WHAT IS NOT
--------------------------------
Stored per reminder: a push subscription (endpoint + keys -- meaningless
without the matching browser), a send time, and a short generic title/body
("3 days left to file your appeal"). Never stored: denial reason, treatment
category, plan type, state, age, sex, or anything the user typed. The
client keeps all of that; add_reminders() below only accepts the fields in
REMINDER_FIELDS, so there's no code path that could smuggle a case field
into this store even by accident. See test_recourse.py for the behavioral
test that leans on this.

A reminder is deleted the moment it's sent (or found to be un-sendable
because the subscription is gone) -- nothing lingers after its one job is
done.

RUN THE TESTS
  python3 test_recourse.py
"""
from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from py_vapid.utils import b64urlencode
from pywebpush import WebPushException, webpush

HERE = os.path.dirname(os.path.abspath(__file__))
VAPID_PEM_FILE = os.path.join(HERE, "vapid_private_key.pem")
REMINDER_FILE = os.path.join(HERE, "push_reminders.json")
ADMIN_SUB_FILE = os.path.join(HERE, "admin_push_subs.json")

# mailto: contact required by the VAPID spec so a push service can reach the
# sender if something's wrong. Override in production via env var.
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:recourse-app@example.com")

# A subscribe call can register at most this many reminders at once (the
# real feature needs 4 -- 30/14/3/1 days out). Just a sanity bound against a
# client-side bug looping the request, not a real abuse-prevention system;
# nothing in this app has auth, consistent with its no-accounts design.
MAX_REMINDERS_PER_CALL = 12

# The only fields a reminder record is ever allowed to carry.
REMINDER_FIELDS = {"id", "endpoint", "keys", "sendAt", "title", "body"}

_lock = threading.Lock()
_vapid: Optional[Vapid02] = None


def vapid() -> Vapid02:
    """The server's VAPID keypair. An env var wins (stable across restarts
    and redeploys); otherwise generated once and persisted to a local PEM
    file, since regenerating it would silently invalidate every existing
    browser subscription."""
    global _vapid
    if _vapid is None:
        priv_env = os.environ.get("VAPID_PRIVATE_KEY")
        _vapid = Vapid02.from_string(priv_env) if priv_env else Vapid02.from_file(VAPID_PEM_FILE)
    return _vapid


def public_key_b64() -> str:
    """Base64url-encoded uncompressed public key, in the form the browser's
    PushManager.subscribe() applicationServerKey option expects."""
    pub_bytes = vapid().public_key.public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    return b64urlencode(pub_bytes)


def private_key_b64() -> str:
    """The raw private key value, base64url-encoded -- the form Vapid02.from_string()
    (and so VAPID_PRIVATE_KEY) expects. Only meaningful for exporting a
    locally-generated keypair to production env vars; see render.yaml."""
    from py_vapid.utils import num_to_bytes

    raw = num_to_bytes(vapid().private_key.private_numbers().private_value, 32)
    return b64urlencode(raw)


if __name__ == "__main__":
    # Print env-var-ready VAPID values for production deployment. Run this
    # locally (after vapid_private_key.pem already exists, so it exports the
    # SAME key the local server has been using, not a fresh one) and paste
    # the output into Render's env var settings -- see render.yaml.
    print(f"VAPID_PUBLIC_KEY={public_key_b64()}")
    print(f"VAPID_PRIVATE_KEY={private_key_b64()}")


def _read_all() -> List[dict]:
    if not os.path.exists(REMINDER_FILE):
        return []
    with open(REMINDER_FILE, encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def _write_all(rows: List[dict]) -> None:
    with open(REMINDER_FILE, "w", encoding="utf-8") as f:
        json.dump(rows, f)


def add_reminders(subscription: dict, reminders: List[dict]) -> List[str]:
    """Store new reminders for a push subscription.

    Each reminder must be exactly {sendAt: ISO 8601 string, title: str,
    body: str} -- any other field is dropped, not passed through, so a
    caller can never smuggle case/health data into the store even if it
    tried. Returns the generated ids so the client can cancel them later.
    """
    if "endpoint" not in subscription or "keys" not in subscription:
        raise ValueError("subscription missing endpoint/keys")
    if not reminders:
        raise ValueError("no reminders given")
    if len(reminders) > MAX_REMINDERS_PER_CALL:
        raise ValueError(f"at most {MAX_REMINDERS_PER_CALL} reminders per call")

    ids = []
    with _lock:
        rows = _read_all()
        for r in reminders:
            if "sendAt" not in r:
                raise ValueError("reminder missing sendAt")
            rid = uuid.uuid4().hex
            row = {
                "id": rid,
                "endpoint": subscription["endpoint"],
                "keys": subscription["keys"],
                "sendAt": str(r["sendAt"]),
                "title": str(r.get("title", "Recourse"))[:120],
                "body": str(r.get("body", ""))[:200],
            }
            assert set(row) == REMINDER_FIELDS
            rows.append(row)
            ids.append(rid)
        _write_all(rows)
    return ids


def cancel_reminders(ids: List[str]) -> int:
    with _lock:
        rows = _read_all()
        id_set = set(ids)
        keep = [r for r in rows if r["id"] not in id_set]
        removed = len(rows) - len(keep)
        _write_all(keep)
    return removed


def remove_reminder(reminder_id: str) -> None:
    with _lock:
        rows = _read_all()
        rows = [r for r in rows if r["id"] != reminder_id]
        _write_all(rows)


def due_reminders(now: Optional[datetime] = None) -> List[dict]:
    now = now or datetime.now(timezone.utc)
    due = []
    for r in _read_all():
        try:
            send_at = datetime.fromisoformat(r["sendAt"])
        except ValueError:
            continue
        if send_at.tzinfo is None:
            send_at = send_at.replace(tzinfo=timezone.utc)
        if send_at <= now:
            due.append(r)
    return due


def send_reminder(row: dict) -> bool:
    """Send one reminder via Web Push. Returns True if it was delivered, or
    if it should be dropped because the subscription no longer exists
    (browser data cleared, permission revoked, etc.) -- False means try
    again on the next tick."""
    subscription_info = {"endpoint": row["endpoint"], "keys": row["keys"]}
    payload = json.dumps({"title": row["title"], "body": row["body"]})
    try:
        webpush(
            subscription_info=subscription_info,
            data=payload,
            vapid_private_key=vapid(),
            vapid_claims={"sub": VAPID_SUBJECT},
        )
        return True
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):
            return True
        logging.warning("push send failed (will retry): %s", exc)
        return False


def run_due_reminders() -> int:
    """Send every reminder that's come due, deleting each one as it's
    handled (sent, or dropped as un-sendable). Returns how many left the
    store this tick."""
    handled = 0
    for row in due_reminders():
        if send_reminder(row):
            remove_reminder(row["id"])
            handled += 1
    return handled


def scheduler_loop(poll_seconds: int = 30, stop_event: Optional[threading.Event] = None) -> None:
    stop_event = stop_event or threading.Event()
    while not stop_event.is_set():
        try:
            run_due_reminders()
        except Exception:
            logging.exception("push reminder scheduler tick failed")
        stop_event.wait(poll_seconds)


# ---------------------------------------------------------------------------
# Admin alerts (Community moderation, 2026-08-23). ROADMAP.md's own flagged
# process gap: "nothing notifies Kiaan when a report needs review --
# /admin/community has to be checked on a routine, or moderation doesn't
# actually happen." This is that notification.
#
# Deliberately a SEPARATE store from REMINDER_FILE, not a repurposing of it:
# reminders are one-shot (fire once at a future sendAt, then deleted) and
# belong to whichever browser tracked that one deadline. Admin subscriptions
# are standing (fire immediately, indefinitely, whenever something needs
# review) and belong to Kiaan specifically -- registering one requires the
# same admin_key() already gating the moderation page itself (see
# recourse_app.py's /api/community/admin/subscribe), so this can't be used
# to spam an arbitrary browser with alerts meant for the admin.
# ---------------------------------------------------------------------------


def _read_admin_subs() -> List[dict]:
    if not os.path.exists(ADMIN_SUB_FILE):
        return []
    with open(ADMIN_SUB_FILE, encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def _write_admin_subs(rows: List[dict]) -> None:
    with open(ADMIN_SUB_FILE, "w", encoding="utf-8") as f:
        json.dump(rows, f)


def add_admin_subscription(subscription: dict) -> None:
    """Registers (or re-registers) a browser to receive admin alerts.
    De-duplicated by endpoint so re-subscribing -- a new device, or the
    same browser after clearing storage -- doesn't pile up dead entries
    next to the live one."""
    if "endpoint" not in subscription or "keys" not in subscription:
        raise ValueError("subscription missing endpoint/keys")
    with _lock:
        rows = _read_admin_subs()
        rows = [r for r in rows if r["endpoint"] != subscription["endpoint"]]
        rows.append({"endpoint": subscription["endpoint"], "keys": subscription["keys"]})
        _write_admin_subs(rows)


def _send_admin_push(row: dict, title: str, body: str) -> str:
    """Like send_reminder(), but distinguishes *why* a send didn't succeed
    instead of collapsing "delivered" and "gone" into the same True --
    send_reminder()'s contract (delete unconditionally on True) is right
    for one-shot reminders, wrong here: a standing subscription should
    only be dropped when the push service says it's actually gone (404/
    410), not on every transient failure, or a real subscriber gets
    silently unsubscribed by a bad network moment."""
    subscription_info = {"endpoint": row["endpoint"], "keys": row["keys"]}
    payload = json.dumps({"title": title, "body": body})
    try:
        webpush(
            subscription_info=subscription_info,
            data=payload,
            vapid_private_key=vapid(),
            vapid_claims={"sub": VAPID_SUBJECT},
        )
        return "sent"
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):
            return "gone"
        logging.warning("admin push send failed (will retry next time): %s", exc)
        return "retry"


def notify_admins(title: str, body: str) -> int:
    """Best-effort fan-out to every registered admin subscription. Never
    raises -- a failed or missing admin alert must never break the report/
    flag flow that triggered it; the moderation queue itself is still the
    source of truth regardless of whether this notification landed.
    Returns how many actually sent, purely informational."""
    rows = _read_admin_subs()
    if not rows:
        return 0
    sent = 0
    keep = []
    for row in rows:
        try:
            result = _send_admin_push(row, title, body)
        except Exception:
            logging.exception("notify_admins: unexpected error sending to one subscription")
            result = "retry"
        if result == "sent":
            sent += 1
            keep.append(row)
        elif result == "retry":
            keep.append(row)
        # "gone" -- dropped, not kept
    if len(keep) != len(rows):
        with _lock:
            _write_admin_subs(keep)
    return sent
