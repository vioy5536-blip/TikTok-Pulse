"""The panel's powers from inside TikTok, for the owner, on a phone he approved.

Three things have to agree before anything is done:

- the account: a key from ``/prove/check``, handed only to somebody who could
  write into that account's bio (``vouched``), and a TikTok uid listed in
  ``ADMIN_UIDS`` -- that list alone decides who may administer;
- the device: a key made in the phone's keystore, which never leaves it,
  shown to the server once; a phone whose account is the owner's is approved
  on the spot, with no code and no Telegram bot to send it;
- the request: signed by that key, made in the last two minutes and never
  seen before.

A stolen token alone does nothing, and neither does a copied request. A lost
phone is struck off in the panel, or from another approved phone.
"""

import base64
import hashlib
import json
import os
import re
import secrets
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

#: how old a signed request may be, either way, in seconds
FRESH = 120

#: filled in by badges.py: connect, vouched, sane
use = {}


def _ids(name, default):
    """A comma-separated set from the environment, or the pinned default."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return {one.strip() for one in raw.replace(";", ",").split(",") if one.strip()}


def _pairs(name, default):
    """``uid=sec_uid`` pairs from the environment, or the pinned default."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    out = {}
    for one in raw.replace(";", ",").split(","):
        uid, _, sec = one.partition("=")
        uid, sec = uid.strip(), sec.strip()
        if uid:
            out[uid] = sec
    return out


#: the TikTok accounts allowed to administer, by numeric uid. Set ADMIN_UIDS
#: ("111,222") to administer from other accounts without editing this file.
# Empty by default: set ADMIN_UIDS in the environment for a deployment.
ADMIN_UIDS = _ids("ADMIN_UIDS", set())
#: optional uid -> sec_uid pins; an account without a pin is checked by uid only.
#: Setting ADMIN_UIDS on its own drops the pinned sec_uid, so one variable is
#: enough to hand the admin to another account.
ADMIN_SEC_UIDS = _pairs("ADMIN_SEC_UIDS", {})

#: a generated promo code's shape: the same alphabet the CLI accepts
PROMO_CODE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
PROMO_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PROMO_MOST = 1000000


def prepare(db):
    """The device table. ``code``, ``code_made`` and ``tries`` are left over
    from the Telegram approval that is gone: kept so an existing database keeps
    opening, written as empty now."""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS admin_device (
            id        TEXT PRIMARY KEY,
            uid       TEXT NOT NULL,
            key       TEXT NOT NULL,
            name      TEXT NOT NULL DEFAULT '',
            made      INTEGER NOT NULL,
            approved  INTEGER NOT NULL DEFAULT 0,
            code      TEXT NOT NULL DEFAULT '',
            code_made INTEGER NOT NULL DEFAULT 0,
            tries     INTEGER NOT NULL DEFAULT 0,
            last      INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS admin_nonce (
            nonce TEXT PRIMARY KEY,
            at    INTEGER NOT NULL
        );
    """)


def device_id(der):
    return hashlib.sha256(der).hexdigest()[:24]


def _owner(uid, sec_uid=""):
    """Whether this account is the administration: its TikTok uid, nothing else.

    The uid comes from the request body and is only trusted after ``vouched``
    has checked the account's key (the one given for writing into its bio), so
    the list in ``ADMIN_UIDS`` cannot be claimed by sending a uid alone. When
    the phone also sends a sec_uid and that uid has a pin, the two must agree;
    an account with no pin is checked by uid only.
    """
    if uid not in ADMIN_UIDS:
        return False
    expected = ADMIN_SEC_UIDS.get(uid)
    return not (sec_uid and expected and sec_uid != expected)


def device(body):
    """A phone asks to be the owner's: the TikTok account decides, on the spot."""
    db = use["connect"]()
    try:
        uid = use["vouched"](db, body)
        if not uid:
            return 403, {"error": "prove"}
        if not _owner(uid, str(body.get("sec_uid") or "")):
            return 403, {"error": "owner only"}
        try:
            der = base64.b64decode(body.get("key", ""), validate=True)
            key = serialization.load_der_public_key(der)
        except Exception:
            return 400, {"error": "key"}
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
            return 400, {"error": "key"}
        which = device_id(der)
        name = " ".join(str(body.get("name") or "").split())[:60] or "?"
        now = int(time.time())
        row = db.execute("SELECT uid, approved FROM admin_device WHERE id = ?", (which,)).fetchone()
        if row and row[0] != uid:
            return 403, {"error": "owner only"}
        if row and row[1]:
            return 200, {"state": "approved", "device": which}
        db.execute("INSERT INTO admin_device (id, uid, key, name, made, approved, code, code_made, tries)"
                   " VALUES (?, ?, ?, ?, ?, 1, '', 0, 0)"
                   " ON CONFLICT(id) DO UPDATE SET uid=excluded.uid, key=excluded.key,"
                   " name=excluded.name, approved=1, code='', tries=0",
                   (which, uid, base64.b64encode(der).decode(), name, now))
        db.commit()
        return 200, {"state": "approved", "device": which}
    finally:
        db.close()


def _signed(db, body):
    """The request inside, if the account, the device and the signature all agree."""
    text, sig = body.get("signed"), body.get("sig")
    if not isinstance(text, str) or not isinstance(sig, str) or len(text) > 4096:
        return None, None, (400, {"error": "signed"})
    try:
        said = json.loads(text)
    except ValueError:
        return None, None, (400, {"error": "signed"})
    if not isinstance(said, dict):
        return None, None, (400, {"error": "signed"})
    uid = use["vouched"](db, said)
    if not uid:
        return None, None, (403, {"error": "prove"})
    if not _owner(uid, str(said.get("sec_uid") or "")):
        return None, None, (403, {"error": "owner only"})
    row = db.execute("SELECT id, uid, key, approved, code, code_made, tries, name FROM admin_device WHERE id = ?",
                     (str(said.get("device", "")),)).fetchone()
    if not row or row[1] != uid:
        return None, None, (403, {"error": "device"})
    now = int(time.time())
    at = said.get("at")
    if not isinstance(at, int) or abs(now - at) > FRESH:
        return None, None, (403, {"error": "late"})
    try:
        key = serialization.load_der_public_key(base64.b64decode(row[2]))
        key.verify(base64.b64decode(sig), text.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError):
        return None, None, (403, {"error": "signature"})
    nonce = str(said.get("nonce", ""))
    if not 16 <= len(nonce) <= 64:
        return None, None, (400, {"error": "nonce"})
    db.execute("DELETE FROM admin_nonce WHERE at < ?", (now - 2 * FRESH,))
    try:
        db.execute("INSERT INTO admin_nonce (nonce, at) VALUES (?, ?)", (nonce, now))
    except Exception:
        return None, None, (403, {"error": "again"})
    db.execute("UPDATE admin_device SET last = ? WHERE id = ?", (now, row[0]))
    db.commit()
    return said, row, None


def act(body):
    """One signed request from an owner's phone."""
    db = use["connect"]()
    try:
        said, row, refused = _signed(db, body)
        if refused:
            return refused
        op = said.get("op")
        if op == "confirm":
            return _confirm(db, row, str(said.get("code", "")))
        if not row[3]:
            return 403, {"error": "device"}
        if op == "promo":
            return _promo(db, said)
        target = str(said.get("target", ""))
        if op in ("look", "give", "take", "verdict", "gradient") and not use["sane"](target):
            return 400, {"error": "target"}
        if op == "look":
            return 200, _look(db, target)
        if op == "give" or op == "take":
            badge = str(said.get("badge", ""))
            if not db.execute("SELECT 1 FROM badge WHERE id = ?", (badge,)).fetchone():
                return 400, {"error": "badge"}
            if op == "give":
                db.execute("INSERT OR IGNORE INTO held (uid, badge, given_at) VALUES (?, ?, ?)",
                           (target, badge, int(time.time())))
            else:
                db.execute("DELETE FROM held WHERE uid = ? AND badge = ?", (target, badge))
            db.commit()
            return 200, _look(db, target)
        if op == "verdict":
            good = said.get("good")
            if good is None:
                db.execute("DELETE FROM verdict WHERE uid = ?", (target,))
            else:
                reason = " ".join(str(said.get("reason") or "").split())[:300]
                db.execute("INSERT INTO verdict (uid, good, reason, at) VALUES (?, ?, ?, ?)"
                           " ON CONFLICT(uid) DO UPDATE SET good=excluded.good,"
                           " reason=excluded.reason, at=excluded.at",
                           (target, 1 if good else 0, reason, int(time.time())))
            db.commit()
            return 200, _look(db, target)
        if op == "gradient":
            db.execute("DELETE FROM gradient WHERE uid = ?", (target,))
            db.commit()
            return 200, _look(db, target)
        if op == "devices":
            rows = db.execute("SELECT id, name, approved, made, last FROM admin_device WHERE uid = ?"
                              " ORDER BY made", (row[1],)).fetchall()
            return 200, {"devices": [{"id": r[0], "name": r[1], "approved": bool(r[2]), "made": r[3],
                                      "last": r[4], "this": r[0] == row[0]} for r in rows]}
        if op == "forget":
            gone = str(said.get("which", ""))
            db.execute("DELETE FROM admin_device WHERE id = ? AND uid = ?", (gone, row[1]))
            db.commit()
            return 200, {"ok": True}
        return 400, {"error": "op"}
    finally:
        db.close()


def _promo(db, said):
    """Make a promo code with a chosen number of activations, from an approved phone.

    The same table and the same shape `/promo` reads, so redeeming one does
    not know or care whether it came from the console, the panel or here.
    `uses` of zero keeps the old CLI meaning: no limit.
    """
    badge = str(said.get("badge") or "").strip()
    if not badge or not db.execute("SELECT 1 FROM badge WHERE id = ?", (badge,)).fetchone():
        return 400, {"error": "badge"}
    raw = said.get("uses", said.get("max_uses", said.get("activations", 1)))
    try:
        uses = int(raw)
    except (TypeError, ValueError):
        return 400, {"error": "uses"}
    if uses < 0 or uses > PROMO_MOST:
        return 400, {"error": "uses"}
    asked = str(said.get("code") or "").strip()
    if asked:
        code = asked.upper()
        if not PROMO_CODE.match(code):
            return 400, {"error": "code"}
        if db.execute("SELECT 1 FROM promo_codes WHERE code = ?", (code,)).fetchone():
            return 409, {"error": "code exists"}
    else:
        code = ""
        for _ in range(6):
            candidate = "PULSE-" + "".join(secrets.choice(PROMO_ALPHABET) for _ in range(8))
            if not db.execute("SELECT 1 FROM promo_codes WHERE code = ?", (candidate,)).fetchone():
                code = candidate
                break
        if not code:
            return 500, {"error": "code"}
    now = int(time.time())
    db.execute("INSERT INTO promo_codes (code, badge_id, max_uses, used_count,"
               " expires_at, active, created_at) VALUES (?,?,?,0,0,1,?)",
               (code, badge, uses, now))
    db.commit()
    return 200, {"code": code, "badge": badge, "max_uses": uses,
                 "remaining": uses if uses else None}


def _confirm(db, row, _code=""):
    """Kept for a phone built while codes existed: there is nothing to confirm.

    The account was already checked by ``vouched`` and ``ADMIN_UIDS`` in
    ``_signed``, so an old client that still asks is simply let in.
    """
    if not row[3]:
        db.execute("UPDATE admin_device SET approved = 1, code = '' WHERE id = ?", (row[0],))
        db.commit()
    return 200, {"state": "approved"}


def _look(db, target):
    held = [{"id": r[0], "shown": bool(r[1])} for r in
            db.execute("SELECT badge, shown FROM held WHERE uid = ? ORDER BY place, given_at", (target,))]
    verdict = db.execute("SELECT good, reason FROM verdict WHERE uid = ?", (target,)).fetchone()
    gradient = db.execute("SELECT colours FROM gradient WHERE uid = ?", (target,)).fetchone()
    owner = db.execute("SELECT proved, name FROM owner WHERE uid = ?", (target,)).fetchone()
    return {
        "uid": target,
        "badges": held,
        "verdict": None if not verdict else {"good": bool(verdict[0]), "reason": verdict[1]},
        "gradient": bool(gradient),
        "proved": bool(owner and owner[0]),
        "name": owner[1] if owner else "",
    }


# ------------------------------------------------------------- the panel

def devices_all(db):
    return db.execute("SELECT id, uid, name, approved, made, last FROM admin_device ORDER BY made").fetchall()


def forget(db, which):
    db.execute("DELETE FROM admin_device WHERE id = ?", (which,))
    db.commit()
