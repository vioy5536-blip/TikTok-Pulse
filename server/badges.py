#!/usr/bin/env python3
"""The badge server.

Badges used to be a file in the repository that every phone re-read every five
minutes. That worked and cost nothing, and it had two limits worth leaving it
for: granting one meant a commit, and nobody could decide anything about their
own -- which of theirs to show, and in what order.

So this holds them instead. It is deliberately small: the standard library, one
sqlite file, and nginx in front for rate limiting. There is no framework here
because there is nothing a framework would do.

    GET  /badges            what every phone reads
    POST /claim             a phone asks what an account holds
    POST /prove             a code to put in that account's bio
    POST /prove/check       the page is read, and the account gets its key
    POST /profile           that account decides what to show and in what order
    POST /old               the badge anyone running the mod before the 24th gets
    POST /promo             a promo code gives a badge once, within its limit
    GET  /icon/<name>.png   the pictures badges are drawn with

On authentication: the key to an account is given to whoever can change what
that account's profile page says. The server hands out a short code, the
person puts it in their bio, the server reads the page and sees it there.
Nobody else can put anything in somebody else's bio, so nobody else gets the
key.

This replaces first-come-first-served, which lasted exactly as long as it took
somebody to write a loop: fifty-odd badges were handed to accounts that had
never run the mod, and a million requests went through asking for keys to
accounts by id. Every key made under the old rule has been thrown away.

What is enforced, and enforced here rather than in the app where it could be
edited out: which badges a claim may grant, how often anything may be written,
and when the free badge stops being free.

Promo codes are made and managed from the same file:

    python3 server/badges.py promo new PULSE-2026 --badge pulse_femboy --uses 100
    python3 server/badges.py promo list
    python3 server/badges.py promo off PULSE-2026
    python3 server/badges.py promo delete PULSE-2026

For WSGI (PythonAnywhere and the like), `application(environ, start_response)`
at the bottom of this file is the entry point.
"""

import argparse
import datetime
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import urllib.request
import zipfile

# `cgi` was removed in Python 3.13. It is only needed for the admin forms
# that upload a picture or a plugin; the badge and promo routes do not touch
# it, so a WSGI host on a newer Python can still import and serve them.
try:
    import cgi
except ImportError:  # pragma: no cover - exercised by the newest Pythons
    cgi = None
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import dep
import margychat
import guard
import panel
import patcher
import mc
import admin_mod
import sponsor
import tiktok
import words as visible_words

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "badges.db")
ICONS = os.path.join(HERE, "icons")
PLUGINS = os.path.join(HERE, "plugins")

#: who may use the panel. Read from a file so it is not in the source, and
#: written by hand on the server rather than by anything here.
WHO = os.path.join(HERE, "admin.txt")

#: the free badge, and the moment it stops being given out. After this the
#: badge stays on everyone who took it and is offered to nobody -- which is
#: what makes it worth having and what makes its wording true. The id is the
#: Pulse one: `pulse_first` is the badge for the people who were here first.
FREE = "pulse_first"
FREE_UNTIL = 1790197200          # 2026-09-24 00:00 UTC+3

#: how often one account, or one address, may change anything. It used to be
#: a minute, back when anybody could write as anybody; now a write costs a
#: proved account, so the wait is only there to stop a stuck finger
EVERY = 5

MOST_BADGES = 16

#: the badge that makes somebody a supporter, and the two things it unlocks
SUPPORTER = "pulse_supporter"

#: how often a gradient may be changed. Not a rule of taste: it is seen by
#: everyone, and does not need changing by the second
GRADIENT_WAIT = 60

#: as many colours as a gradient is worth having
MOST_COLOURS = 5

#: a crash report: how big one may be, how many are kept, how many an address
#: may send in an hour. The phone sends nothing until its owner has said yes.
CRASH_MOST = 32 * 1024
CRASH_KEEP = 500
CRASH_EACH = 20

#: proving an account is yours: how long a code is good for, and how many
#: times a page may be read before the code is spent. Long enough to open
#: TikTok, paste and come back; short enough that a code left in a bio is not
#: a key lying around.
PROOF_LIVES = 30 * 60
PROOF_TRIES = 15

#: a code with less than this left is not handed out again. Somebody who
#: opens the card gets a code they have time to use rather than the tail end
#: of one somebody asked for half an hour ago
PROOF_SPARE = 10 * 60

#: the proof code's shape: `pulse` and six digits, with or without the dash.
#: Digits only so a code can be read aloud, and the fixed length so the bio
#: line stays predictable.
PROOF_CODE = re.compile(r"^pulse-?\d{6}$", re.IGNORECASE)


def new_proof_code():
    """A fresh proof code: `pulse-` and six decimal digits."""
    return "pulse-" + ("%06d" % secrets.randbelow(1000000))


def valid_proof_code(value):
    return isinstance(value, str) and bool(PROOF_CODE.match(value.strip()))

#: how many checks may read TikTok in a minute, all callers together. A name
#: is remembered once it is known, so a check usually costs one request.
#: Per-address limits are nginx's job; this one is about TikTok's patience
#: with this address, which the bot depends on as well. Twenty was too mean
#: on an evening when everybody was proving an account at once.
PROOF_READS = 60


# --------------------------------------------------------------- the store

def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    return db


def prepare():
    db = connect()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS badge (
            id      TEXT PRIMARY KEY,
            colour  TEXT NOT NULL DEFAULT '',
            image   TEXT NOT NULL DEFAULT '',
            title   TEXT NOT NULL DEFAULT '',
            title_ru TEXT NOT NULL DEFAULT '',
            title_uk TEXT NOT NULL DEFAULT '',
            text    TEXT NOT NULL DEFAULT '',
            text_ru TEXT NOT NULL DEFAULT '',
            text_uk TEXT NOT NULL DEFAULT '',
            button  TEXT NOT NULL DEFAULT '',
            claimable INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS held (
            uid      TEXT NOT NULL,
            badge    TEXT NOT NULL,
            shown    INTEGER NOT NULL DEFAULT 1,
            place    INTEGER NOT NULL DEFAULT 0,
            given_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (uid, badge)
        );
        CREATE TABLE IF NOT EXISTS promo_codes (
            code       TEXT PRIMARY KEY,
            badge_id   TEXT NOT NULL,
            max_uses   INTEGER NOT NULL DEFAULT 0,
            used_count INTEGER NOT NULL DEFAULT 0,
            expires_at INTEGER NOT NULL DEFAULT 0,
            active     INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS promo_uses (
            code    TEXT NOT NULL,
            uid     TEXT NOT NULL,
            used_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (code, uid)
        );
        CREATE TABLE IF NOT EXISTS owner (
            uid       TEXT PRIMARY KEY,
            token     TEXT NOT NULL,
            claimed   INTEGER NOT NULL,
            written   INTEGER NOT NULL DEFAULT 0,
            proved    INTEGER NOT NULL DEFAULT 0,
            proved_at INTEGER NOT NULL DEFAULT 0,
            name      TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS admin (
            user    TEXT PRIMARY KEY,
            salt    TEXT NOT NULL,
            hash    TEXT NOT NULL,
            secret  TEXT NOT NULL,
            changed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS proofs (
            uid      TEXT NOT NULL,
            holder   TEXT NOT NULL,
            code     TEXT NOT NULL,
            made     INTEGER NOT NULL DEFAULT 0,
            tried    INTEGER NOT NULL DEFAULT 0,
            last     INTEGER NOT NULL DEFAULT 0,
            was      TEXT NOT NULL DEFAULT '',
            was_made INTEGER NOT NULL DEFAULT 0,
            ip       TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (uid, holder)
        );
        CREATE TABLE IF NOT EXISTS gradient (
            uid     TEXT PRIMARY KEY,
            colours TEXT NOT NULL,
            changed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS crash (
            id   INTEGER PRIMARY KEY AUTOINCREMENT,
            at   INTEGER NOT NULL,
            mod  TEXT NOT NULL DEFAULT '',
            what TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS face (
            id   TEXT PRIMARY KEY,
            url  TEXT NOT NULL,
            seen INTEGER NOT NULL DEFAULT 0,
            told TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS visitor (
            ip      TEXT PRIMARY KEY,
            written INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS verdict (
            uid    TEXT PRIMARY KEY,
            good   INTEGER NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            at     INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS frame (
            id       TEXT PRIMARY KEY,
            image    TEXT NOT NULL DEFAULT '',
            scale    REAL NOT NULL DEFAULT 1.5,
            dy       REAL NOT NULL DEFAULT 0,
            badge    TEXT NOT NULL DEFAULT '',
            place    INTEGER NOT NULL DEFAULT 0,
            title    TEXT NOT NULL DEFAULT '',
            title_ru TEXT NOT NULL DEFAULT '',
            title_uk TEXT NOT NULL DEFAULT '',
            text     TEXT NOT NULL DEFAULT '',
            text_ru  TEXT NOT NULL DEFAULT '',
            text_uk  TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS frame_given (
            uid      TEXT NOT NULL,
            frame    TEXT NOT NULL,
            given_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (uid, frame)
        );
        CREATE TABLE IF NOT EXISTS worn (
            uid     TEXT PRIMARY KEY,
            frame   TEXT NOT NULL DEFAULT '',
            changed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS plugin (
            id      TEXT PRIMARY KEY,
            name    TEXT NOT NULL DEFAULT '',
            version TEXT NOT NULL DEFAULT '',
            author  TEXT NOT NULL DEFAULT '',
            about   TEXT NOT NULL DEFAULT '',
            tiktok  TEXT NOT NULL DEFAULT '',
            file    TEXT NOT NULL DEFAULT '',
            icon    TEXT NOT NULL DEFAULT '',
            size    INTEGER NOT NULL DEFAULT 0,
            added   INTEGER NOT NULL DEFAULT 0
        );
    """)
    # the name telegram gives a picture came after the table did, and a
    # server that is already running is not going to grow the column by
    # being asked for the table again
    if "told" not in [row[1] for row in db.execute("PRAGMA table_info(face)")]:
        db.execute("ALTER TABLE face ADD COLUMN told TEXT NOT NULL DEFAULT ''")
    # a badge grew a short name after it had a description: the description is
    # a sentence and belongs in the popup, the name is what it is called
    badge_columns = [row[1] for row in db.execute("PRAGMA table_info(badge)")]
    for column in ("title_ru", "title_uk"):
        if column not in badge_columns:
            db.execute("ALTER TABLE badge ADD COLUMN %s TEXT NOT NULL DEFAULT ''"
                       % column)
    # keys used to be handed to whoever asked first, so every key that exists
    # was made under a rule that no longer holds
    # codes are now one per asker rather than one per account: a code that
    # everybody was handed proved nothing about who was asking
    db.execute("DROP TABLE IF EXISTS proof")
    owner_columns = [row[1] for row in db.execute("PRAGMA table_info(owner)")]
    for column, kind in (("proved", "INTEGER NOT NULL DEFAULT 0"),
                         ("proved_at", "INTEGER NOT NULL DEFAULT 0"),
                         ("name", "TEXT NOT NULL DEFAULT ''")):
        if column not in owner_columns:
            db.execute("ALTER TABLE owner ADD COLUMN %s %s" % (column, kind))
    for row in FRAMES:
        db.execute("INSERT OR IGNORE INTO frame (id, image, scale, dy, badge, place, title, title_ru, title_uk,"
                   " text, text_ru, text_uk) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", row)
    # The frames keep their ids so worn/given rows survive, but an existing
    # database still points at the old pictures and badge names until the
    # rows are repointed.
    for old, new in (("owner", "pulse_creator"), ("supporter", SUPPORTER)):
        db.execute("UPDATE frame SET badge = ? WHERE badge = ?", (new, old))
    for row in FRAMES:
        db.execute("UPDATE frame SET image = ?, title = ?, title_ru = ?, title_uk = ?,"
                   " text = ?, text_ru = ?, text_uk = ? WHERE id = ?",
                   (row[1], row[6], row[7], row[8], row[9], row[10], row[11], row[0]))
    # the six badges this build owns; re-writing the rows keeps a live
    # database's wording and pictures in step without touching who holds what
    for row in PULSE:
        db.execute("INSERT INTO badge (id, colour, image, title, title_ru, title_uk,"
                   " text, text_ru, text_uk, button, claimable)"
                   " VALUES (?,?,?,?,?,?,?,?,?,?,0)"
                   " ON CONFLICT(id) DO UPDATE SET colour = excluded.colour,"
                   " image = excluded.image, title = excluded.title,"
                   " title_ru = excluded.title_ru, title_uk = excluded.title_uk,"
                   " text = excluded.text, text_ru = excluded.text_ru,"
                   " text_uk = excluded.text_uk, button = excluded.button", row)
    # An earlier draft of this set used other ids. Carry a holder across so
    # nobody loses a badge to a rename, then drop the rows that are gone.
    for old, new in (("owner", "pulse_creator"),
                     ("pulse_owner", "pulse_creator"),
                     ("supporter", "pulse_supporter"),
                     ("old", "pulse_first")):
        if old == new:
            continue
        db.execute("INSERT OR IGNORE INTO held (uid, badge, shown, place, given_at)"
                   " SELECT uid, ?, shown, place, given_at FROM held WHERE badge = ?",
                   (new, old))
        db.execute("DELETE FROM held WHERE badge = ?", (old,))
        db.execute("UPDATE promo_codes SET badge_id = ? WHERE badge_id = ?", (new, old))
    db.execute("DELETE FROM badge WHERE id IN"
               " ('owner', 'supporter', 'old', 'pulse_owner',"
               "  'pulse_artist', 'pulse_chat')")
    # accounts named here hold the whole set; the inserts are idempotent so a
    # restart neither duplicates them nor undoes a hidden/reordered badge
    granted = int(time.time())
    for uid in WHOLE_SET:
        for place, row in enumerate(PULSE):
            db.execute("INSERT OR IGNORE INTO held (uid, badge, shown, place, given_at)"
                       " VALUES (?, ?, 1, ?, ?)", (uid, row[0], place, granted))
    dep.prepare(db)
    margychat.prepare(db)
    admin_mod.prepare(db)
    db.commit()
    db.close()
    take_in_admin()


def take_in_admin():
    """Move the panel's password out of the file it used to live in.

    It was a json file beside the database: a name and a password in plain
    text, readable by anything that could read the disk. The name and the key
    the cookie is signed with come across as they are; the password is hashed
    on the way and the file is left with `.old` on the end, to be deleted by
    hand once signing in has been seen to work.
    """
    db = connect()
    already = db.execute("SELECT count(*) FROM admin").fetchone()[0]
    db.close()
    if already or not os.path.isfile(WHO):
        return
    try:
        with open(WHO, encoding="utf-8") as handle:
            said = json.load(handle)
        user = said.get("user", "")
        password = said.get("password", "")
        if not user or not password:
            return
        db = connect()
        db.execute("INSERT INTO admin (user, salt, hash, secret, changed)"
                   " VALUES (?,?,?,?,?)",
                   (user, "00", "", said.get("secret", "") or secrets.token_hex(32),
                    int(time.time())))
        db.commit()
        db.close()
        panel.set_password(user, password)
        os.rename(WHO, WHO + ".old")
        print("the panel password is in the database now")
    except Exception as trouble:
        print("could not take the panel password in: %s" % trouble)


# ------------------------------------------------------------ what is served

#: what a badge is drawn with when it says nothing: the mod's own note
PLAIN = "note.png"

#: path -> ((mtime_ns, size, inode), "name?v=...").  The badge list asks for
#: every picture on every request; reading and hashing all of them each time
#: was the expensive part.  A changed file gets a new stat key and is hashed
#: again, so the cache cannot hide a redrawn picture.
STAMPED = {}
STAMPED_LOCK = threading.Lock()
STAMPED_MOST = 2000


def stamped(name):
    """A picture's name with a mark of what is in it.

    Phones keep a picture by the name it came under, and these names do not
    change when the drawing does -- so a new crown would never reach anybody
    who already had the old one. The mark makes a redrawn picture a different
    picture as far as any cache is concerned.

    The mark is remembered by the file's stat: a server with many icons no
    longer reads and hashes every one of them for every phone every few
    minutes.

    A name whose file is gone falls back to the mod's own note rather than
    being handed out as it is: an old row in `badge` or `frame` may still
    point at a picture that was deleted, and a phone that is told to fetch it
    gets a 404 and draws nothing. The fallback is a real file, so every name
    `/badges` advertises resolves to a picture.
    """
    if not name:
        name = PLAIN
    path = os.path.join(ICONS, os.path.basename(name.split("?")[0]))
    try:
        stat = os.stat(path)
        key = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        with STAMPED_LOCK:
            known = STAMPED.get(path)
            if known is not None and known[0] == key:
                return known[1]
        with open(path, "rb") as handle:
            mark = hashlib.sha256(handle.read()).hexdigest()[:8]
        stamp = "%s?v=%s" % (os.path.basename(path), mark)
        with STAMPED_LOCK:
            if len(STAMPED) >= STAMPED_MOST:
                STAMPED.clear()
            STAMPED[path] = (key, stamp)
        return stamp
    except OSError:
        if os.path.basename(path) != PLAIN:
            return stamped(PLAIN)
        return PLAIN


def supporter(db, uid):
    """Whether this account holds the supporter badge.

    A hidden badge counts: somebody who paid and keeps it off has still paid.
    """
    row = db.execute("SELECT 1 FROM held WHERE uid = ? AND badge = ?",
                     (uid, SUPPORTER)).fetchone()
    return row is not None


def vouched(db, body):
    """The account a request speaks for, if it really does.

    Returns the uid, or None. The token is the one given at `/prove/check`,
    and only to somebody who could write into that account's bio. A key from
    before that rule existed no longer counts: `proved` is nought on all of
    them.
    """
    uid, token = body.get("uid", ""), body.get("token", "")
    if not sane(uid) or not isinstance(token, str) or not token:
        return None
    row = db.execute("SELECT token, proved FROM owner WHERE uid = ?",
                     (uid,)).fetchone()
    if not row or not row[1]:
        return None
    if not secrets.compare_digest(row[0], token):
        return None
    return uid


# ------------------------------------------------------- frames round an avatar

#: The frames that come with the service. More can go into the table by hand, or through the panel.
FRAMES = (
    ("owner", "frame_owner.png", 1.85, 0.0, "pulse_creator", 0,
     "Crown", "Корона", "Корона",
     "This is the person who makes TikTok Pulse.",
     "Этот человек делает TikTok Pulse.",
     "Ця людина робить TikTok Pulse."),
    ("supporter", "frame_supporter.png", 1.55, 0.0, SUPPORTER, 1,
     "Angel's glow", "Ангельское свечение", "Янгольське сяйво",
     "Shines for supporting TikTok Pulse.",
     "Светится за поддержку TikTok Pulse.",
     "Сяє за підтримку TikTok Pulse."),
    ("tilcayo", "frame_screamer.png", 2.05, 0.0, "", 2,
     "Screamer", "Скример", "Скример",
     "A screaming manul has landed on this head.",
     "На этой голове приземлился орущий манул.",
     "На цій голові приземлився манул, що репетує."),
    ("manulik", "manulik.png", 1.85, 0.0, "pulse_creator", 3,
     "Manul", "Манул", "Манул",
     "A manul runs a lap around this avatar.",
     "Манул нарезает круг вокруг аватарки.",
     "Манул намотує коло навколо аватарки."),
)

#: The badges this build owns, in the order the service lists them.  The
#: Dep calculator and Margy Chat rows are not here: those two features add
#: their own badges when the server starts, and they are kept beside this set
#: only because their prizes and codes still depend on them.
PULSE = (
    ("pulse_femboy", "B07CD8", "pulse_femboy.png",
     "Femboy", "Фембой", "Фембой",
     "Wears the bow, sets the vibe.",
     "Носит бант и задаёт вайб.",
     "Носить бант і задає вайб.", "Got it"),
    ("pulse_dumbass", "8E6BB8", "pulse_dumbass.png",
     "Dumbass", "Долбоёб", "Довбень",
     "The cap fits, and it is worn with pride.",
     "Колпак по размеру, и носится с гордостью.",
     "Ковпак за розміром, і носиться з гордістю.", "Got it"),
    ("pulse_creator", "7C52B5", "pulse_creator.png",
     "Creator", "Создатель", "Творець",
     "Made TikTok Pulse and keeps it alive.",
     "Сделал «ТикТок Пульс» и держит его живым.",
     "Зробив «ТікТок Пульс» і тримає його живим.", "Got it"),
    ("pulse_supporter", "A98BD6", "pulse_supporter.png",
     "Supporter", "Саппортер", "Саппортер",
     "Backed TikTok Pulse with support, ideas or a kind word.",
     "Поддержал «ТикТок Пульс» делом, идеей или добрым словом.",
     "Підтримав «ТікТок Пульс» ділом, ідеєю або добрим словом.", "Got it"),
    ("pulse_first", "9A72CD", "pulse_first.png",
     "One of the first", "Один из первых", "Один із перших",
     "Was here from the start, before there was a crowd.",
     "Был здесь с самого начала, до того как стало людно.",
     "Був тут від самого початку, до того як стало людно.", "Got it"),
    ("pulse_tester", "E8DDF7", "pulse_tester.png",
     "Beta tester", "Бета-тестер", "Бета-тестер",
     "Tried early builds and told us what broke.",
     "Пробовал ранние сборки и рассказывал, что сломалось.",
     "Пробував ранні збірки й розповідав, що зламалося.", "Got it"),
)

#: Accounts that hold the whole set from the first start.  A fresh database
#: would otherwise need six manual grants through the panel, and a redeploy
#: would silently leave the account without them again.  The rows are added
#: with INSERT OR IGNORE, so a choice to hide or reorder a badge is kept.
# A placeholder account for local tests; set TIKTOK_PULSE_WHOLE_SET in production.
WHOLE_SET = tuple(one.strip() for one in os.environ.get("TIKTOK_PULSE_WHOLE_SET", "7000000000000000009").split(",") if one.strip())


def frames_of(db, uid=None):
    """Who holds which frame: by holding the badge it comes with, or by being given it.

    With `uid`, a list of that account's frames, best first. Without, every account's.
    """
    rows = db.execute("SELECT id, badge FROM frame ORDER BY place, id").fetchall()
    order = [row[0] for row in rows]
    out = {}
    for frame, badge in rows:
        query = "SELECT uid FROM held WHERE badge = ?" + (" AND uid = ?" if uid else "")
        for (who,) in db.execute(query, (badge, uid) if uid else (badge,)):
            out.setdefault(who, set()).add(frame)
    query = "SELECT uid, frame FROM frame_given" + (" WHERE uid = ?" if uid else "")
    for who, frame in db.execute(query, (uid,) if uid else ()):
        if frame in order:
            out.setdefault(who, set()).add(frame)
    ranked = {who: [frame for frame in order if frame in theirs] for who, theirs in out.items()}
    return ranked.get(uid, []) if uid else ranked


def frames_for_panel():
    db = connect()
    out = []
    for row in db.execute("SELECT id, image, title_ru, title, text_ru, badge FROM frame ORDER BY place, id").fetchall():
        by_badge = db.execute("SELECT COUNT(*) FROM held WHERE badge = ?", (row[5],)).fetchone()[0]
        by_hand = db.execute("SELECT COUNT(*) FROM frame_given WHERE frame = ?", (row[0],)).fetchone()[0]
        out.append({"id": row[0], "image": row[1], "title": visible_words.pulse(row[2] or row[3]),
                    "text": visible_words.pulse(row[4]), "by_badge": by_badge, "by_hand": by_hand})
    db.close()
    return out


def wearing(holds, choice):
    """What an account shows: what it chose if it can, nothing if it chose that, else its best."""
    if choice is None:
        return holds[0] if holds else ""
    if choice == "":
        return ""
    return choice if choice in holds else (holds[0] if holds else "")


def mine_frames(db, uid):
    holds = frames_of(db, uid)
    row = db.execute("SELECT frame FROM worn WHERE uid = ?", (uid,)).fetchone()
    return {"frames": holds, "worn": wearing(holds, row[0] if row else None)}


def wear(body, ip):
    """Which of its frames an account shows, or none. Only with the proved key, like the badges."""
    db = connect()
    uid = vouched(db, body)
    if not uid:
        db.close()
        return 403, {"error": "prove"}
    wait = too_soon(db, uid, ip)
    if wait:
        db.close()
        return 429, {"error": "too often", "wait": wait}
    frame = body.get("frame") or ""
    if not isinstance(frame, str):
        db.close()
        return 400, {"error": "that is not a frame"}
    if frame and frame not in frames_of(db, uid):
        db.close()
        return 403, {"error": "not yours"}
    db.execute("INSERT INTO worn (uid, frame, changed) VALUES (?,?,?)"
               " ON CONFLICT(uid) DO UPDATE SET frame = excluded.frame, changed = excluded.changed",
               (uid, frame, int(time.time())))
    wrote(db, uid, ip)
    db.commit()
    out = mine_frames(db, uid)
    db.close()
    return 200, out


def public():
    """Every badge and who wears it, in the shape the mod already reads."""
    db = connect()
    badges = {}
    for row in db.execute(
            "SELECT id, colour, image, title, text, text_ru, text_uk, button,"
            " title_ru, title_uk FROM badge"):
        badges[row[0]] = {
            "id": row[0], "colour": row[1], "image": stamped(row[2]),
            "title": visible_words.pulse(row[3]),
            "text": visible_words.pulse(row[4]), "text_ru": visible_words.pulse(row[5]),
            "text_uk": visible_words.pulse(row[6]), "button": visible_words.pulse(row[7]),
            "title_ru": visible_words.pulse(row[8]), "title_uk": visible_words.pulse(row[9]),
            "users": [],
        }
    # the order a person chose is the order their badges are listed in
    for uid, badge in db.execute(
            "SELECT uid, badge FROM held WHERE shown = 1 ORDER BY place, badge"):
        if badge in badges:
            badges[badge]["users"].append(uid)

    # only accounts that still hold the badge, so a gradient left over from
    # a badge that was taken away stops being shown at once
    paid = {uid for (uid,) in db.execute(
        "SELECT uid FROM held WHERE badge = ?", (SUPPORTER,))}
    gradients = {uid: colours.split(",") for uid, colours
                 in db.execute("SELECT uid, colours FROM gradient")
                 if uid in paid and colours}
    # what the administration says about an account, shown on its profile
    verdicts = {uid: {"good": bool(good), "reason": reason}
                for uid, good, reason in db.execute("SELECT uid, good, reason FROM verdict")}
    frames = [{"id": row[0], "image": stamped(row[1]), "scale": row[2], "dy": row[3],
               "title": visible_words.pulse(row[4]),
               "title_ru": visible_words.pulse(row[5]), "title_uk": visible_words.pulse(row[6]),
               "text": visible_words.pulse(row[7]), "text_ru": visible_words.pulse(row[8]),
               "text_uk": visible_words.pulse(row[9]),
               "shapes": frame_shapes(row[1])}
              for row in db.execute("SELECT id, image, scale, dy, title, title_ru, title_uk, text, text_ru, text_uk"
                                    " FROM frame ORDER BY place, id")]
    chosen = dict(db.execute("SELECT uid, frame FROM worn"))
    worn = {}
    for uid, holds in frames_of(db).items():
        frame = wearing(holds, chosen.get(uid))
        if frame:
            worn[uid] = frame
    db.close()

    out = [badges[key] for key in sorted(badges)]
    return {"badges": out, "gradients": gradients, "verdicts": verdicts,
            "frames": frames, "worn": worn,
            "free_until": FREE_UNTIL, "now": int(time.time())}


def frame_shapes(image):
    """A frame drawn once for each avatar shape (frame_x_<shape>.png beside frame_x.png): the app
    takes the one for the shape chosen in its settings, older apps keep drawing frame_x.png."""
    base = os.path.basename(image.split("?")[0])[:-len(".png")] + "_"
    out = {}
    try:
        for name in os.listdir(ICONS):
            if name.startswith(base) and name.endswith(".png"):
                out[name[len(base):-len(".png")]] = stamped(name)
    except OSError:
        pass
    return out


def mine(uid):
    """What one account holds, shown or not, in the order it chose."""
    db = connect()
    rows = db.execute(
        "SELECT badge, shown, place FROM held WHERE uid = ? ORDER BY place, badge",
        (uid,)).fetchall()
    db.close()
    return [{"id": badge, "shown": bool(shown), "place": place}
            for badge, shown, place in rows]


# ------------------------------------------------------------- what is taken

def claim(uid, ip):
    """What an account holds, and whether it has proved it is anybody's.

    No key comes out of here any more. This used to hand one to whoever asked
    first, which meant whoever asked at all.
    """
    if not sane(uid):
        return 400, {"error": "that is not an account id"}
    db = connect()
    row = db.execute("SELECT proved FROM owner WHERE uid = ?", (uid,)).fetchone()
    proved = bool(row and row[0])
    framed = mine_frames(db, uid)
    db.close()
    return 200, {"uid": uid, "proved": proved, "badges": mine(uid), **framed}


# ------------------------------------------------- proving an account is yours

_reads = []
_reads_lock = threading.Lock()


def a_read_to_spare():
    """Whether another profile page may be read this minute.

    Reading pages is the one thing here that TikTok can answer by refusing to
    answer at all, and the bot reads them too. So the whole server shares one
    allowance rather than each address having its own.
    """
    now = time.time()
    with _reads_lock:
        while _reads and now - _reads[0] > 60:
            _reads.pop(0)
        if len(_reads) >= PROOF_READS:
            return False
        _reads.append(now)
        return True


#: how many codes one account may have out at once, one per asker
PROOFS_EACH = 5


def prove(body, ip):
    """A code for this account to put in its bio, and a secret for the asker.

    One code per asker, not one per account. A code everybody was handed
    proved only that somebody, somewhere, had put it in the bio -- and the
    key went to whoever called the check first, which could be anyone
    watching that bio. Now the check asks for the code *that asker* was
    given, and only its holder can spend it.

    The same asker gets the same code back: a code that changes while it is
    sitting in somebody's bio is how people were stranded before.
    """
    uid = body.get("uid", "")
    if not sane(uid):
        return 400, {"error": "that is not an account id"}

    now = int(time.time())
    db = connect()
    # a phone that already has a secret for this account gets its own code
    # back; anybody else asking gets one of their own, which is not the code
    # sitting in that bio
    row = mine_proof(db, uid, body.get("holder", ""), ip)

    fresh = bool(body.get("fresh"))
    if row and not fresh:
        code, holder = row[1], row[0]
        # a code left from the old `margyt-...` format is replaced rather than
        # handed back, so every new proof is a pulse code
        if not valid_proof_code(code):
            code = new_proof_code()
        db.execute("UPDATE proofs SET code = ?, made = ?, tried = 0, last = 0, ip = ?"
                   " WHERE uid = ? AND holder = ?", (code, now, ip, uid, holder))
    elif row and fresh:
        # the one already in a bio keeps working for a while, so asking for
        # another does not strand whoever had pasted the first
        code, holder = new_proof_code(), row[0]
        db.execute("UPDATE proofs SET code = ?, made = ?, tried = 0, last = 0,"
                   " was = ?, was_made = ?, ip = ?"
                   " WHERE uid = ? AND holder = ?",
                   (code, now, row[1], now, ip, uid, holder))
    else:
        code, holder = new_proof_code(), secrets.token_hex(16)
        spare = db.execute(
            "SELECT holder FROM proofs WHERE uid = ? ORDER BY made DESC"
            " LIMIT -1 OFFSET ?", (uid, PROOFS_EACH - 1)).fetchall()
        for (old,) in spare:
            db.execute("DELETE FROM proofs WHERE uid = ? AND holder = ?", (uid, old))
        db.execute("INSERT INTO proofs (uid, holder, code, made, tried, last, ip)"
                   " VALUES (?,?,?,?,0,0,?)", (uid, holder, code, now, ip))
    db.commit()
    db.close()
    return 200, {"code": code, "holder": holder, "until": now + PROOF_LIVES}


def mine_proof(db, uid, holder, ip):
    """The row that belongs to this asker: (holder, code, was, was_made, tried, last).

    Only the secret answers. Matching on the address the request came from was
    the obvious kindness to older mods, and it is not safe here: half of these
    phones sit behind the same few VPN exits, so "the same address" is not the
    same person. A mod that sends no secret cannot prove anything any more,
    and has to be updated.
    """
    if not isinstance(holder, str) or not re.fullmatch(r"[0-9a-f]{32}", holder or ""):
        return None
    return db.execute(
        "SELECT holder, code, was, was_made, tried, last FROM proofs"
        " WHERE uid = ? AND holder = ?", (uid, holder)).fetchone()


def prove_check(body, ip):
    """Read the account's own page and see the code there.

    The page says which id it belongs to, so a name is not taken on trust
    either: an account's bio proves that account and nothing else.
    """
    uid = body.get("uid", "")
    if not sane(uid):
        return 400, {"error": "that is not an account id"}
    # a name may come with the request, but only as a fallback: the id is what
    # is being proved, and TikTok will say which name it belongs to
    name = (body.get("name") or "").strip().lstrip("@")

    now = int(time.time())
    db = connect()
    # only the asker's own code counts. Somebody else's request for the same
    # account carries a different code, which is not the one in that bio
    row = mine_proof(db, uid, body.get("holder", ""), ip)
    if not row:
        db.close()
        if not body.get("holder"):
            return 403, {"error": "this mod is too old to prove anything"}
        return 410, {"error": "ask for a code first"}
    holder, tried, last = row[0], row[4], row[5]

    codes = []
    made = db.execute("SELECT made FROM proofs WHERE uid = ? AND holder = ?",
                      (uid, holder)).fetchone()
    if made and now - made[0] <= PROOF_LIVES and valid_proof_code(row[1]):
        codes.append(row[1])
    # the one before it, for as long as somebody could still be looking at it
    if (row[2] and now - row[3] <= PROOF_LIVES + PROOF_SPARE
            and valid_proof_code(row[2])):
        codes.append(row[2])
    if not codes:
        db.close()
        return 410, {"error": "ask for a code first"}
    if tried >= PROOF_TRIES:
        db.close()
        return 429, {"error": "too many tries, ask for a new code"}
    if now - last < 5:
        db.close()
        return 429, {"error": "too often", "wait": 5 - (now - last)}
    db.execute("UPDATE proofs SET tried = tried + 1, last = ?"
               " WHERE uid = ? AND holder = ?", (now, uid, holder))
    db.commit()
    db.close()

    if not a_read_to_spare():
        return 503, {"error": "too many at once, try again in a minute"}

    # the id is what is being proved, so the page is reached from the id
    # rather than from a name anybody typed. A name sent with the request is
    # only a fallback for the day the share link stops answering
    who = tiktok.behind(uid)
    if not who and tiktok.named(name):
        who = tiktok.profile(name)
    if not who:
        # some accounts have no page the share link can reach: it answers
        # with a sec_uid, and TikTok's web has nothing behind one. Those
        # people have to say what their name is, and the page it leads to is
        # still checked against the id
        if not tiktok.named(name):
            return 502, {"error": "tell me the name"}
        return 502, {"error": "tiktok did not answer"}
    if who.get("uid") != uid:
        return 403, {"error": "that name belongs to another account"}
    said = " ".join([who.get("about") or "", who.get("nickname") or ""]).lower()
    if not any(one in said for one in codes):
        return 400, {"error": "the code is not in that profile yet"}

    token = secrets.token_hex(16)
    db = connect()
    db.execute("INSERT INTO owner (uid, token, claimed, proved, proved_at, name)"
               " VALUES (?,?,?,1,?,?) ON CONFLICT(uid) DO UPDATE SET"
               " token = excluded.token, proved = 1, proved_at = excluded.proved_at,"
               " name = excluded.name",
               (uid, token, now, now, who.get("username") or name))
    # every outstanding code for this account goes: it is proved now
    db.execute("DELETE FROM proofs WHERE uid = ?", (uid,))
    db.commit()
    out = mine(uid)
    db.close()
    return 200, {"uid": uid, "token": token, "proved": True, "badges": out}


def too_soon(db, uid, ip):
    """Whether this account or this address has written recently."""
    now = int(time.time())
    row = db.execute("SELECT written FROM owner WHERE uid = ?", (uid,)).fetchone()
    if row and now - row[0] < EVERY:
        return EVERY - (now - row[0])
    row = db.execute("SELECT written FROM visitor WHERE ip = ?", (ip,)).fetchone()
    if row and now - row[0] < EVERY:
        return EVERY - (now - row[0])
    return 0


def wrote(db, uid, ip):
    now = int(time.time())
    db.execute("UPDATE owner SET written = ? WHERE uid = ?", (now, uid))
    db.execute("INSERT INTO visitor (ip, written) VALUES (?, ?) "
               "ON CONFLICT(ip) DO UPDATE SET written = ?", (ip, now, now))
    # an address matters only until its wait is over, and nothing was ever
    # taking these out again
    db.execute("DELETE FROM visitor WHERE written < ?", (now - EVERY * 10,))


def profile(body, ip):
    """Which of an account's badges to show, and in what order."""
    db = connect()
    uid = vouched(db, body)
    if not uid:
        db.close()
        return 403, {"error": "prove"}

    wait = too_soon(db, uid, ip)
    if wait:
        db.close()
        return 429, {"error": "too often", "wait": wait}

    order = body.get("order") or []
    told = body.get("hidden") or []
    if not words(order) or not words(told) or len(order) > MOST_BADGES:
        db.close()
        return 400, {"error": "that is not a list of badges"}
    hidden = set(told)

    held = {badge for (badge,) in db.execute(
        "SELECT badge FROM held WHERE uid = ?", (uid,))}
    if not order and not hidden:
        # a save with nothing in it is a screen that had not loaded yet, not a
        # decision to show everything. It used to be the latter, which turned
        # every badge back on for whoever tapped save too early
        db.close()
        return 200, {"badges": mine(uid)}

    # only what this account actually holds; a list naming anything else is
    # somebody trying to award themselves something
    place = 0
    for badge in order:
        if badge not in held:
            continue
        db.execute("UPDATE held SET place = ?, shown = ? WHERE uid = ? AND badge = ?",
                   (place, 0 if badge in hidden else 1, uid, badge))
        place += 1
    # a badge the list did not mention keeps whatever it was, unless it was
    # named as hidden
    for badge in held:
        if badge not in order and badge in hidden:
            db.execute("UPDATE held SET shown = 0 WHERE uid = ? AND badge = ?",
                       (uid, badge))
    wrote(db, uid, ip)
    db.commit()
    out = mine(uid)
    db.close()
    return 200, {"badges": out}


# ----------------------------------------------------- what a supporter gets

def hexed(colour):
    """One colour, as six hex digits, or nothing."""
    if not isinstance(colour, str):
        return ""
    value = colour.strip().lstrip("#").upper()
    if len(value) != 6 or any(c not in "0123456789ABCDEF" for c in value):
        return ""
    return value


def waited(db, table, uid, how_long):
    """How long is left before this may be changed again, or zero."""
    row = db.execute("SELECT changed FROM %s WHERE uid = ?" % table, (uid,)).fetchone()
    if not row:
        return 0
    left = how_long - (int(time.time()) - int(row[0] or 0))
    return left if left > 0 else 0


def gradient(body, ip):
    """The colours somebody's name is drawn in, for everyone to see.

    Checked here and nowhere else: the supporter badge, and how long ago this
    changed. An apk anybody can edit cannot decide who is allowed what.
    """
    db = connect()
    uid = vouched(db, body)
    if not uid:
        db.close()
        return 403, {"error": "prove"}
    if not supporter(db, uid):
        db.close()
        return 403, {"error": "supporters only"}

    left = waited(db, "gradient", uid, GRADIENT_WAIT)
    if left:
        db.close()
        return 429, {"error": "too often", "wait": left}

    asked = body.get("colours")
    if asked is None:
        db.execute("DELETE FROM gradient WHERE uid = ?", (uid,))
        db.commit()
        db.close()
        return 200, {"colours": []}

    if not isinstance(asked, list) or len(asked) < 2 or len(asked) > MOST_COLOURS:
        db.close()
        return 400, {"error": "two to %d colours" % MOST_COLOURS}
    colours = [hexed(one) for one in asked]
    if not all(colours):
        db.close()
        return 400, {"error": "colours are six hex digits"}

    db.execute("INSERT INTO gradient (uid, colours, changed) VALUES (?,?,?)"
               " ON CONFLICT(uid) DO UPDATE SET colours = excluded.colours,"
               " changed = excluded.changed",
               (uid, ",".join(colours), int(time.time())))
    db.commit()
    db.close()
    return 200, {"colours": colours}


#: address -> (the hour it was last counted in, how many it sent in it)
CRASHED = {}


def verdict(body, ip):
    """Where marks were set from inside TikTok with the owner's token alone.

    Shut since 2.1.0: the admin inside TikTok asks for an approved phone as
    well, and marks go through it (admin_mod). Kept as a name so an older mod
    is told plainly rather than handed a 404.
    """
    return 410, {"error": "device"}


def crash(body, raw, ip):
    """A crash somebody agreed to tell us about.

    Kept as it came: the phone has already left out the account, the messages
    and the text of the error, and picking the report apart again here would
    only be a second place for that list to go out of date. What is pulled
    out is what the panel shows in a row -- which version, and what threw.
    """
    hour = int(time.time()) // 3600
    seen = CRASHED.get(ip)
    count = seen[1] + 1 if seen and seen[0] == hour else 1
    if len(CRASHED) > 5000:
        CRASHED.clear()
    CRASHED[ip] = (hour, count)
    if count > CRASH_EACH:
        return 429, {"error": "too often"}

    stack = body.get("stack")
    if not isinstance(stack, str) or not stack.strip():
        return 400, {"error": "no stack"}
    meta = body.get("meta") if isinstance(body.get("meta"), dict) else {}
    mod = meta.get("mod") if isinstance(meta.get("mod"), dict) else {}
    thrown = meta.get("crash") if isinstance(meta.get("crash"), dict) else {}
    version = str(mod.get("version") or body.get("version") or "")[:24]
    what = str(thrown.get("type") or stack.strip().split("\n", 1)[0])[:160]

    db = connect()
    db.execute("INSERT INTO crash (at, mod, what, body) VALUES (?,?,?,?)",
               (int(time.time()), version, what, raw))
    db.execute("DELETE FROM crash WHERE id NOT IN"
               " (SELECT id FROM crash ORDER BY id DESC LIMIT ?)", (CRASH_KEEP,))
    db.commit()
    db.close()
    return 200, {"ok": True}


def crashes(limit=60):
    """The latest reports, for the panel."""
    db = connect()
    rows = db.execute("SELECT id, at, mod, what, body FROM crash"
                      " ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    db.close()
    return [{"id": r[0], "at": r[1], "mod": r[2], "what": r[3], "body": r[4]}
            for r in rows]


#: one turn at a time, whoever it is for: two requests that both read a
#: balance before either wrote it would both be staking the same coins
DEP_TURN = threading.Lock()


def dep_play(body, ip):
    """A turn at the Dep Calculator, for an account that has proved itself."""
    db = connect()
    try:
        uid = vouched(db, body)
        if not uid:
            return 403, {"error": "prove"}
        with DEP_TURN:
            return dep.play(db, uid, body)
    finally:
        db.close()


def chat_badge(body, ip):
    """The badge given with Margy Chat, for an account that has proved itself and a code from there."""
    db = connect()
    try:
        uid = vouched(db, body)
        if not uid:
            return 403, {"error": "prove"}
        wait = too_soon(db, uid, ip)
        if wait:
            return 429, {"error": "too often", "wait": wait}
        wrote(db, uid, ip)
        code, out = margychat.claim(db, uid, body)
        db.commit()
        if code == 200:
            out["badges"] = mine(uid)
        return code, out
    finally:
        db.close()


def free(body, ip):
    """The badge anybody running the mod before the day gets, and nothing else.

    The badge is named here and not by the caller. A request cannot ask for
    `owner` because nothing it sends is used to choose which badge it gets.
    """
    now = int(time.time())
    if now >= FREE_UNTIL:
        return 410, {"error": "that one is over"}

    db = connect()
    uid = vouched(db, body)
    if not uid:
        db.close()
        return 403, {"error": "prove"}

    wait = too_soon(db, uid, ip)
    if wait:
        db.close()
        return 429, {"error": "too often", "wait": wait}

    db.execute("INSERT OR IGNORE INTO held (uid, badge, given_at) VALUES (?, ?, ?)",
               (uid, FREE, now))
    wrote(db, uid, ip)
    db.commit()
    out = mine(uid)
    db.close()
    return 200, {"badges": out}


# --------------------------------------------------------------- promo codes

#: letters, digits, underscore and dash: a code somebody can retype from a
#: card without wondering whether the font used a letter O or a zero
PROMO_SHAPE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")


def normalise_promo(raw):
    """A code as it is stored: trimmed and uppercased, or empty if unusable."""
    if not isinstance(raw, str):
        return ""
    code = raw.strip().upper()
    return code if PROMO_SHAPE.match(code) else ""


def create_promo(code, badge_id, max_uses=0, expires_at=0, active=True):
    """Create or update a code without touching the uses it has already spent.

    `max_uses` of zero means no limit. `expires_at` is an epoch second, zero
    for no expiry. The pair (code, uid) is recorded separately, so the same
    account cannot spend the same code twice even if its badge is taken away
    and given again.
    """
    normalised = normalise_promo(code)
    if not normalised:
        raise ValueError("a promo code is 3-64 letters, digits, _ or -")
    badge = str(badge_id or "").strip()
    if not named(badge):
        raise ValueError("that is not a badge id")
    try:
        limit = max(0, int(max_uses or 0))
        expires = max(0, int(expires_at or 0))
    except (TypeError, ValueError):
        raise ValueError("uses and expiry must be whole numbers") from None
    db = connect()
    try:
        db.execute(
            "INSERT INTO promo_codes (code, badge_id, max_uses, used_count,"
            " expires_at, active, created_at) VALUES (?,?,?,0,?,?,?)"
            " ON CONFLICT(code) DO UPDATE SET badge_id=excluded.badge_id,"
            " max_uses=excluded.max_uses, expires_at=excluded.expires_at,"
            " active=excluded.active",
            (normalised, badge, limit, expires, 1 if active else 0, int(time.time())))
        db.commit()
    finally:
        db.close()
    return normalised


def promo_rows():
    """Every code, for the command line and the panel."""
    db = connect()
    rows = db.execute(
        "SELECT code, badge_id, max_uses, used_count, expires_at, active, created_at"
        " FROM promo_codes ORDER BY created_at DESC, code").fetchall()
    db.close()
    return [{"code": row[0], "badge_id": row[1], "max_uses": row[2],
             "used_count": row[3], "expires_at": row[4], "active": bool(row[5]),
             "created_at": row[6]} for row in rows]


def set_promo_active(code, active):
    """Turn a code on or off without losing what it has already spent."""
    normalised = normalise_promo(code)
    if not normalised:
        return False
    db = connect()
    try:
        changed = db.execute("UPDATE promo_codes SET active = ? WHERE code = ?",
                             (1 if active else 0, normalised)).rowcount
        db.commit()
    finally:
        db.close()
    return changed > 0


def delete_promo(code):
    """Forget a code and who has used it."""
    normalised = normalise_promo(code)
    if not normalised:
        return False
    db = connect()
    try:
        db.execute("DELETE FROM promo_uses WHERE code = ?", (normalised,))
        changed = db.execute("DELETE FROM promo_codes WHERE code = ?",
                             (normalised,)).rowcount
        db.commit()
    finally:
        db.close()
    return changed > 0


def promo_redeem(body, ip):
    """Give the badge a code names, once per account and within its limit.

    A token is optional: the code itself is the credential, so a phone that
    has not proved its account can still redeem what somebody handed it. When
    a token *is* sent it is checked, and a bad one is refused rather than
    ignored. If the account already holds the badge the code is not spent --
    nothing was gained, so charging the limit would be wrong.
    """
    uid = body.get("uid", "")
    if not sane(uid):
        return 400, {"error": "that is not an account id"}
    code = normalise_promo(body.get("code", ""))
    if not code:
        return 400, {"error": "that is not a promo code"}

    db = connect()
    try:
        if body.get("token") and not vouched(db, body):
            return 403, {"error": "prove"}

        # Hold the write turn while the limit and the per-account use are
        # checked, so two requests cannot both take the last activation.
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT badge_id, max_uses, used_count, expires_at, active"
            " FROM promo_codes WHERE code = ?", (code,)).fetchone()
        if not row:
            return 404, {"error": "no such promo code"}
        badge, max_uses, used_count, expires_at, active = row
        now = int(time.time())
        if not active:
            return 410, {"error": "promo inactive"}
        if expires_at and now >= expires_at:
            return 410, {"error": "promo expired"}
        if not db.execute("SELECT 1 FROM badge WHERE id = ?", (badge,)).fetchone():
            return 409, {"error": "promo badge missing"}
        if db.execute("SELECT 1 FROM promo_uses WHERE code = ? AND uid = ?",
                      (code, uid)).fetchone():
            return 409, {"error": "promo already used"}
        if db.execute("SELECT 1 FROM held WHERE uid = ? AND badge = ?",
                      (uid, badge)).fetchone():
            db.rollback()
            return 200, {"ok": True, "code": code, "badge": badge,
                         "already": True, "badges": mine(uid)}
        if max_uses and used_count >= max_uses:
            return 409, {"error": "promo exhausted"}

        db.execute("INSERT INTO held (uid, badge, given_at) VALUES (?, ?, ?)",
                   (uid, badge, now))
        db.execute("UPDATE promo_codes SET used_count = used_count + 1"
                   " WHERE code = ?", (code,))
        db.execute("INSERT INTO promo_uses (code, uid, used_at) VALUES (?,?,?)",
                   (code, uid, now))
        db.commit()
        left = max(0, max_uses - used_count - 1) if max_uses else None
        return 200, {"ok": True, "code": code, "badge": badge,
                     "used": used_count + 1, "remaining": left,
                     "badges": mine(uid)}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


#: the endpoint's old short name, for anything importing it directly
promo = promo_redeem


def promo_cli(argv):
    """`badges.py promo ...`: make, list, switch off and delete codes."""
    parser = argparse.ArgumentParser(prog="badges.py promo",
                                     description="Manage badge promo codes.")
    sub = parser.add_subparsers(dest="action", required=True)

    def when(text):
        if not text:
            return 0
        if text.strip().isdigit():
            return int(text.strip())
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                moment = datetime.datetime.strptime(text.strip(), fmt)
                return int(moment.replace(tzinfo=datetime.timezone.utc).timestamp())
            except ValueError:
                continue
        raise argparse.ArgumentTypeError(
            "expiry is an epoch second or YYYY-MM-DD[THH:MM[:SS]]")

    def add_common(one):
        one.add_argument("--badge", required=True, help="badge id, e.g. pulse_femboy")
        one.add_argument("--uses", "--max-uses", dest="uses", type=int, default=0,
                         help="activation limit; 0 means unlimited")
        one.add_argument("--expires", type=when, default=0,
                         help="epoch second or YYYY-MM-DD[THH:MM[:SS]]; empty means never")
        one.add_argument("--inactive", action="store_true", help="create it switched off")

    make = sub.add_parser("new", aliases=["create", "add"], help="create or update a code")
    make.add_argument("code")
    add_common(make)
    edit = sub.add_parser("set", aliases=["edit"], help="change an existing code")
    edit.add_argument("code")
    add_common(edit)
    listing = sub.add_parser("list", aliases=["ls"], help="show every code")
    listing.set_defaults(action="list")
    for name in ("on", "enable"):
        one = sub.add_parser(name, help="switch a code on")
        one.add_argument("code")
    for name in ("off", "disable"):
        one = sub.add_parser(name, help="switch a code off")
        one.add_argument("code")
    for name in ("delete", "remove", "rm"):
        one = sub.add_parser(name, help="delete a code")
        one.add_argument("code")

    args = parser.parse_args(argv)
    prepare()
    action = args.action
    if action in ("new", "create", "add", "set", "edit"):
        code = create_promo(args.code, args.badge, args.uses, args.expires,
                            not args.inactive)
        print("%s -> %s (limit %s, expires %s, %s)"
              % (code, args.badge, args.uses or "unlimited",
                 args.expires or "never", "off" if args.inactive else "on"))
        return 0
    if action in ("list", "ls"):
        rows = promo_rows()
        if not rows:
            print("no promo codes")
        for row in rows:
            print("%-24s %-16s %3d/%-3s expires=%-10s %s"
                  % (row["code"], row["badge_id"], row["used_count"],
                     row["max_uses"] or "inf", row["expires_at"] or "never",
                     "on" if row["active"] else "off"))
        return 0
    if action in ("on", "enable", "off", "disable"):
        active = action in ("on", "enable")
        if not set_promo_active(args.code, active):
            print("no such promo code", file=sys.stderr)
            return 1
        print("%s: %s" % (normalise_promo(args.code), "on" if active else "off"))
        return 0
    if action in ("delete", "remove", "rm"):
        if not delete_promo(args.code):
            print("no such promo code", file=sys.stderr)
            return 1
        print("%s: deleted" % normalise_promo(args.code))
        return 0
    return 2



def sane(uid):
    return isinstance(uid, str) and uid.isdigit() and 6 <= len(uid) <= 24


#: what an id may be made of, for a badge and for a plugin alike. It ends up
#: in a file name and in a Location header, and neither wants a slash or a
#: line break in it
NAMED = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def named(which):
    return isinstance(which, str) and bool(NAMED.match(which)) and ".." not in which


def words(said):
    """A list of short strings, which is what a list of badge ids is.

    Anything else came from something other than the mod, and the shape of
    what it sent should not be the thing that decides whether this answers or
    drops the connection.
    """
    return (isinstance(said, list) and len(said) <= MOST_BADGES
            and all(isinstance(one, str) and 0 < len(one) <= 64 for one in said))


# --------------------------------------------------------------- the plugins

#: file name -> (when it was last changed, its sha256). A plugin is megabytes
#: and the list is asked for by every phone that opens the store.
DIGESTS = {}


def digest_of(name):
    """The sha256 of a stored plugin, worked out once per version of the file."""
    path = os.path.join(PLUGINS, os.path.basename(name))
    try:
        changed = os.path.getmtime(path)
    except OSError:
        return ""
    known = DIGESTS.get(name)
    if known and known[0] == changed:
        return known[1]
    with open(path, "rb") as handle:
        value = hashlib.sha256(handle.read()).hexdigest()
    if len(DIGESTS) > 500:
        DIGESTS.clear()
    DIGESTS[name] = (changed, value)
    return value


def plugins():
    """Everything the store offers, newest first.

    Each entry carries the hash of its file: the phone checks what it was
    handed against it before it lets the plugin anywhere near the app.
    """
    db = connect()
    rows = db.execute(
        "SELECT id, name, version, author, about, tiktok, file, icon, size"
        " FROM plugin ORDER BY added DESC").fetchall()
    db.close()
    return {"plugins": [
        {"id": r[0], "name": r[1], "version": r[2], "author": r[3], "about": r[4],
         "tiktok": r[5], "url": "/plugin/" + r[6], "icon": ("/picture/" + r[7])
         if r[7] else "", "size": r[8], "sha256": digest_of(r[6])}
        for r in rows]}


def take_plugin(raw, name):
    """Read a packed plugin, keep it, and remember what its manifest says.

    The store shows what the plugin says about itself, so the manifest is read
    here rather than typed into a form: a name and an author that disagree with
    what the phone will load are worse than none.
    """
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(raw)) as pack:
        try:
            said = json.loads(pack.read("manifest.json").decode("utf-8"))
        except KeyError:
            raise ValueError("no manifest.json in that file")
        icon = b""
        for at in ("icon.png", "icon.webp", "icon.jpg"):
            try:
                icon = pack.read(at)
                break
            except KeyError:
                continue

    which = str(said.get("id") or "").strip()
    if not named(which):
        raise ValueError("the manifest has no usable id")

    os.makedirs(PLUGINS, exist_ok=True)
    file = which + ".mtp"
    with open(os.path.join(PLUGINS, file), "wb") as handle:
        handle.write(raw)

    picture = ""
    if icon:
        picture = which + ".png"
        with open(os.path.join(ICONS, picture), "wb") as handle:
            handle.write(icon)

    db = connect()
    db.execute(
        "INSERT INTO plugin (id, name, version, author, about, tiktok, file, icon,"
        " size, added) VALUES (?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(id) DO UPDATE SET name=excluded.name, version=excluded.version,"
        " author=excluded.author, about=excluded.about, tiktok=excluded.tiktok,"
        " file=excluded.file, icon=excluded.icon, size=excluded.size,"
        " added=excluded.added",
        (which, str(said.get("name") or which), str(said.get("version") or "?"),
         str(said.get("author") or "?"), str(said.get("description") or ""),
         str(said.get("tiktok") or ""), file, picture, len(raw), int(time.time())))
    db.commit()
    db.close()
    return which


def drop_plugin(which):
    db = connect()
    row = db.execute("SELECT file, icon FROM plugin WHERE id = ?", (which,)).fetchone()
    if row:
        for folder, name in ((PLUGINS, row[0]), (ICONS, row[1])):
            if name:
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass
    db.execute("DELETE FROM plugin WHERE id = ?", (which,))
    db.commit()
    db.close()


#: avatars fetched lately -- mark -> (when, kind, bytes). Several requests
#: land at once on a busy minute, so the map is only touched under its lock
FACES = {}
FACES_LOCK = threading.Lock()
FACE_KEEPS = 15 * 60

#: as many avatars as are worth holding in memory at once
FACE_MANY = 200

#: where an avatar may come from, and nowhere else
FACE_HOSTS = (".tiktokcdn.com", ".tiktokcdn-eu.com", ".tiktokcdn-us.com",
              ".tiktokcdn-in.com", ".byteimg.com", ".ibyteimg.com")

BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
           " (KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def face_named(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def face_told(url):
    """What telegram calls this avatar, if it has been told about it.

    Telegram will not fetch a picture from this server -- it refuses plain
    http on a bare address, and there is no domain to put a certificate on
    -- so the bot hands it the bytes once and keeps the name it gets back.
    That name can be used in an answer for as long as it lasts, with no
    fetching by anybody.
    """
    db = connect()
    row = db.execute("SELECT told FROM face WHERE id = ?",
                     (face_named(url),)).fetchone()
    db.close()
    return row[0] if row and row[0] else ""


def face_tell(url, told):
    now = int(time.time())
    db = connect()
    db.execute("INSERT INTO face (id, url, seen, told) VALUES (?,?,?,?)"
               " ON CONFLICT(id) DO UPDATE SET seen = excluded.seen,"
               " told = excluded.told", (face_named(url), url, now, told))
    db.execute("DELETE FROM face WHERE seen < ?", (now - 7 * 86400,))
    db.commit()
    db.close()


def face_link(url):
    """Where somebody else can fetch a tiktok avatar.

    Telegram will not fetch one from tiktok -- the CDN does not serve
    whoever telegram is -- so it is fetched here and passed on.

    The address is kept here and the link carries only a short name for it.
    Putting the address in the link does not work for a fetcher that tidies
    up what it is about to fetch: an address with an escaped address inside
    it arrives cut at the first question mark.

    Telegram is not the reader of this -- it will not fetch from plain http
    on a bare address at all, which is what `face_told` is for. This is for
    anything that will, and for when there is a domain here.

    Only the hosts avatars come from, and only an address that was handed
    to this service on purpose: there is no way to make it fetch whatever
    anybody names.
    """
    if not (urlparse(url).hostname or "").lower().endswith(FACE_HOSTS):
        return ""
    which = face_named(url)
    now = int(time.time())
    db = connect()
    db.execute("INSERT INTO face (id, url, seen) VALUES (?,?,?)"
               " ON CONFLICT(id) DO UPDATE SET seen = excluded.seen",
               (which, url, now))
    db.execute("DELETE FROM face WHERE seen < ?", (now - 7 * 86400,))
    db.commit()
    db.close()
    return "/face/%s.jpg" % which


def face(which):
    now = time.time()
    with FACES_LOCK:
        for stale in [key for key, (when, _k, _b) in list(FACES.items())
                      if now - when > FACE_KEEPS]:
            FACES.pop(stale, None)
        kept = FACES.get(which)
    if kept:
        return kept[1], kept[2]

    db = connect()
    row = db.execute("SELECT url FROM face WHERE id = ?", (which,)).fetchone()
    db.close()
    if not row:
        return None, None
    url = row[0]
    if not (urlparse(url).hostname or "").lower().endswith(FACE_HOSTS):
        return None, None

    try:
        request = urllib.request.Request(url, headers={
            "User-Agent": BROWSER, "Referer": "https://www.tiktok.com/",
            "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
        with urllib.request.urlopen(request, timeout=20) as answer:
            kind = (answer.headers.get("Content-Type") or "").split(";")[0]
            if not kind.startswith("image/"):
                return None, None
            blob = answer.read(4 * 1024 * 1024)
    except Exception:
        return None, None
    if not blob:
        return None, None
    with FACES_LOCK:
        FACES[which] = (now, kind, blob)
        while len(FACES) > FACE_MANY:
            FACES.pop(next(iter(FACES)), None)
    return kind, blob


class Handler(BaseHTTPRequestHandler):
    server_version = "margyt"
    sys_version = ""

    #: a connection that says nothing for this long is dropped, so a socket
    #: held open on purpose costs one thread rather than a thread for good
    timeout = 30

    #: a HEAD is answered with the headers and nothing else
    headless = False

    def log_message(self, *args):
        pass   # nginx keeps the log; this would only duplicate it

    def push(self, data):
        if not self.headless:
            self.wfile.write(data)

    def do_HEAD(self):
        """The same answer as a GET, minus the body.

        Telegram asks HEAD before it fetches a picture somebody named, and
        an unanswered HEAD is a 501 with an html body -- which it reads as
        the address not being a picture at all, and refuses it.
        """
        self.headless = True
        try:
            self.do_GET()
        finally:
            self.headless = False

    def who(self):
        # nginx is in front, so the address that matters is the one it passes
        return self.headers.get("X-Real-IP") or self.client_address[0]

    def answer(self, code, body, kind="application/json; charset=utf-8", raw=None):
        data = raw if raw is not None else json.dumps(
            body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        if code == 200 and raw is None:
            tag = '"%s"' % hashlib.sha256(data).hexdigest()[:32]
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "public, max-age=30")
            if self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                self.send_header("ETag", tag)
                self.end_headers()
                return
        self.end_headers()
        self.push(data)

    # ------------------------------------------------------------- the panel

    def signed_in(self):
        return panel.allowed(self.headers.get("Cookie", ""))

    def html(self, body, code=200, cookie=None):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.push(body)

    def go(self, where, cookie=None):
        self.send_response(303)
        # a header ends at a line break, so nothing that reaches one may hold
        # one, whoever it came from
        self.send_header("Location", where.replace("\r", " ").replace("\n", " "))
        # one cookie or several: signing in sets two
        for one in ([cookie] if isinstance(cookie, str) else cookie or []):
            self.send_header("Set-Cookie", one)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def form(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 32 * 1024 * 1024:
            return {}
        raw = self.rfile.read(length)
        return {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()}

    def panel_get(self, path, query):
        if not self.signed_in():
            self.html(panel.sign_in_page())
            return

        if path == "/admin":
            db = connect()
            badges = [
                {"id": r[0], "colour": r[1], "image": r[2].split("?")[0],
                 "text": r[4] or r[3], "worn": r[5]}
                for r in db.execute(
                    "SELECT b.id, b.colour, b.image, b.title, b.text, COUNT(h.uid)"
                    " FROM badge b LEFT JOIN held h ON h.badge = b.id"
                    " GROUP BY b.id ORDER BY b.id")]
            colours = [{"uid": r[0], "colours": r[1].split(","), "changed": r[2]}
                       for r in db.execute(
                           "SELECT uid, colours, changed FROM gradient"
                           " ORDER BY changed DESC")]
            verdicts = [{"uid": r[0], "good": bool(r[1]), "reason": r[2], "at": r[3]}
                        for r in db.execute("SELECT uid, good, reason, at FROM verdict"
                                            " ORDER BY at DESC")]
            db.close()
            self.html(panel.main_page(badges, plugins()["plugins"], colours,
                                      query.get("said", [""])[0], crashes(), verdicts, frames_for_panel()))
            return

        if path == "/admin/badge":
            which = query.get("id", [""])[0]
            db = connect()
            row = db.execute(
                "SELECT id, colour, image, text FROM badge WHERE id = ?",
                (which,)).fetchone()
            if not row:
                db.close()
                self.go("/admin?said=нет такого значка")
                return
            wearers = db.execute(
                "SELECT h.uid, h.shown, COALESCE(o.proved, 0) FROM held h"
                " LEFT JOIN owner o ON o.uid = h.uid"
                " WHERE h.badge = ? ORDER BY h.given_at DESC",
                (which,)).fetchall()
            db.close()
            self.html(panel.badge_page(
                {"id": row[0], "colour": row[1], "image": row[2].split("?")[0],
                 "text": row[3]}, wearers))
            return

        if path == "/admin/devices":
            db = connect()
            rows = admin_mod.devices_all(db)
            db.close()
            self.html(panel.devices_page(rows, query.get("said", [""])[0]))
            return

        if path == "/admin/out":
            self.go("/admin", panel.cookie(""))
            return

        self.answer(404, {"error": "no such page"})

    def panel_post(self, path):
        if not guard.same_site(self.headers):
            self.answer(403, {"error": "not from here"})
            return

        if path == "/admin/in":
            said = self.form()
            ip = self.who()
            seen = guard.device(self.headers.get("Cookie", ""))
            # asked before the password is so much as looked at: somebody
            # shut out learns nothing from trying, not even that it was wrong
            left = guard.wait(ip, seen)
            if left:
                self.html(panel.sign_in_page(
                    "слишком много неверных попыток, вход закрыт ещё на %s"
                    % panel.span(left)), 429)
                return
            if panel.admit(said.get("user", ""), said.get("password", "")):
                cookies = [panel.cookie(panel.ticket())]
                fresh = guard.passed(ip, seen)
                if fresh:
                    cookies.append(panel.seen_cookie(fresh))
                self.go("/admin", cookies)
            else:
                guard.failed(ip, seen)
                self.html(panel.sign_in_page("не подошло"))
            return

        if not self.signed_in():
            self.html(panel.sign_in_page())
            return

        if path == "/admin/password":
            said = self.form()
            now = said.get("now", "")
            fresh = said.get("fresh", "")
            if not panel.admit(panel.who(), now):
                self.go("/admin?said=старый пароль не подошёл")
                return
            if len(fresh) < 10:
                self.go("/admin?said=новый пароль короче десяти знаков")
                return
            panel.set_password(panel.who(), fresh)
            # the key the cookies are signed with changed with it, so every
            # browser that was in is out; this one is let straight back
            guard.forget_everyone()
            cookies = [panel.cookie(panel.ticket())]
            again = guard.passed(self.who(), "")
            if again:
                cookies.append(panel.seen_cookie(again))
            self.go("/admin?said=пароль сменён, остальные браузеры выкинуты", cookies)
            return

        if path == "/admin/badge/new":
            # a form with a file in it is read whole rather than as a query
            # string, so the picture arrives the same way a plugin does
            try:
                form = cgi.FieldStorage(
                    fp=self.rfile, headers=self.headers,
                    environ={"REQUEST_METHOD": "POST",
                             "CONTENT_TYPE": self.headers.get("Content-Type", "")})
            except Exception as trouble:
                self.go("/admin?said=не вышло: %s" % trouble)
                return

            def field(name):
                try:
                    return (form.getfirst(name) or "").strip()
                except Exception:
                    return ""

            which = field("id")
            if not named(which):
                self.go("/admin?said=id: буквы, цифры, точка, дефис")
                return

            picture = ""
            try:
                item = form["picture"]
                raw = item.file.read() if item.filename else b""
            except Exception:
                raw = b""
            if raw:
                picture = which + ".png"
                with open(os.path.join(ICONS, picture), "wb") as handle:
                    handle.write(raw)

            # the name heads the popup, the text is the sentence under it.
            # Badges used to take the base brand's name here; the fallback is
            # the badge's own id now.
            db = connect()
            db.execute(
                "INSERT INTO badge (id, colour, image, title, title_ru, title_uk,"
                " text, text_ru, text_uk, button) VALUES (?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(id) DO UPDATE SET colour=excluded.colour,"
                " image=excluded.image, title=excluded.title,"
                " title_ru=excluded.title_ru, title_uk=excluded.title_uk,"
                " text=excluded.text, text_ru=excluded.text_ru,"
                " text_uk=excluded.text_uk",
                (which, field("colour").lstrip("#"), picture,
                 field("title") or which, field("title_ru"), field("title_uk"),
                 field("text"), field("text_ru"), field("text_uk"), "Got it"))
            db.commit()
            db.close()
            self.go("/admin?said=значок %s готов" % which)
            return

        if path == "/admin/badge/give":
            said = self.form()
            which = said.get("id", "")
            given = 0
            db = connect()
            if db.execute("SELECT 1 FROM badge WHERE id = ?", (which,)).fetchone():
                now = int(time.time())
                for uid in (said.get("uids") or "").replace(",", " ").split():
                    if sane(uid):
                        db.execute("INSERT OR IGNORE INTO held (uid, badge, given_at)"
                                   " VALUES (?, ?, ?)", (uid, which, now))
                        given += 1
                db.commit()
            db.close()
            self.go("/admin/badge?id=%s" % which)
            return

        if path == "/admin/badge/take":
            said = self.form()
            db = connect()
            db.execute("DELETE FROM held WHERE uid = ? AND badge = ?",
                       (said.get("uid", ""), said.get("id", "")))
            db.commit()
            db.close()
            self.go("/admin/badge?id=%s" % said.get("id", ""))
            return

        if path in ("/admin/frame/give", "/admin/frame/take"):
            said = self.form()
            which = said.get("id", "")
            db = connect()
            if db.execute("SELECT 1 FROM frame WHERE id = ?", (which,)).fetchone():
                for uid in (said.get("uids") or "").replace(",", " ").split():
                    if not sane(uid):
                        continue
                    if path.endswith("give"):
                        db.execute("INSERT OR IGNORE INTO frame_given (uid, frame, given_at) VALUES (?,?,?)",
                                   (uid, which, int(time.time())))
                    else:
                        db.execute("DELETE FROM frame_given WHERE uid = ? AND frame = ?", (uid, which))
                db.commit()
            db.close()
            self.go("/admin")
            return

        if path == "/admin/device/forget":
            said = self.form()
            db = connect()
            admin_mod.forget(db, said.get("id", ""))
            db.close()
            self.go("/admin/devices?said=устройство отключено")
            return

        if path == "/admin/gradient/drop":
            said = self.form()
            uid = said.get("uid", "")
            if sane(uid):
                db = connect()
                db.execute("DELETE FROM gradient WHERE uid = ?", (uid,))
                db.commit()
                db.close()
            self.go("/admin?said=градиент снят")
            return

        if path == "/admin/verdict/set":
            said = self.form()
            uids = [uid for uid in (said.get("uids") or "").replace(",", " ").split() if sane(uid)]
            reason = " ".join((said.get("reason") or "").split())[:300]
            if not uids:
                self.go("/admin?said=айди: только цифры")
                return
            good = 1 if said.get("good") == "1" else 0
            db = connect()
            now = int(time.time())
            for uid in uids:
                db.execute("INSERT INTO verdict (uid, good, reason, at) VALUES (?, ?, ?, ?)"
                           " ON CONFLICT(uid) DO UPDATE SET good=excluded.good,"
                           " reason=excluded.reason, at=excluded.at", (uid, good, reason, now))
            db.commit()
            db.close()
            self.go("/admin?said=%s: %d" % ("рекомендуемые" if good else "не рекомендуемые", len(uids)))
            return

        if path == "/admin/verdict/drop":
            said = self.form()
            db = connect()
            db.execute("DELETE FROM verdict WHERE uid = ?", (said.get("uid", ""),))
            db.commit()
            db.close()
            self.go("/admin?said=пометка снята")
            return

        if path == "/admin/plugin/drop":
            said = self.form()
            drop_plugin(said.get("id", ""))
            self.go("/admin?said=плагин убран")
            return

        if path == "/admin/plugin/add":
            try:
                form = cgi.FieldStorage(
                    fp=self.rfile, headers=self.headers,
                    environ={"REQUEST_METHOD": "POST",
                             "CONTENT_TYPE": self.headers.get("Content-Type", "")})
                item = form["file"]
                which = take_plugin(item.file.read(), item.filename or "plugin.mtp")
                self.go("/admin?said=плагин %s в магазине" % which)
            except Exception as trouble:
                self.go("/admin?said=не вышло: %s" % trouble)
            return

        self.answer(404, {"error": "no such page"})

    def do_GET(self):
        parts = urlparse(self.path)
        path = parts.path
        if path.startswith("/admin"):
            self.panel_get(path, parse_qs(parts.query))
            return
        if path.startswith("/plugin/"):
            name = os.path.basename(path[len("/plugin/"):])
            file = os.path.join(PLUGINS, name)
            if not name.endswith(".mtp") or not os.path.isfile(file):
                self.answer(404, {"error": "no such plugin"})
                return
            with open(file, "rb") as handle:
                self.answer(200, None, "application/octet-stream", handle.read())
            return
        if path == "/plugins":
            self.answer(200, plugins())
            return
        if path == "/sb":
            ids = (parse_qs(parts.query).get("ids") or [""])[0].split(",")
            code, out = sponsor.segments(ids)
            self.answer(code, out)
            return
        if path == "/sb/prints":
            try:
                since = int((parse_qs(parts.query).get("since") or ["0"])[0])
            except ValueError:
                since = 0
            code, out = sponsor.prints(since)
            self.answer(code, out)
            return
        if path.startswith("/picture/"):
            name = os.path.basename(path[len("/picture/"):])
            file = os.path.join(ICONS, name)
            if not os.path.isfile(file):
                self.answer(404, {"error": "no such picture"})
                return
            with open(file, "rb") as handle:
                self.answer(200, None, "image/png", handle.read())
            return
        if path == "/badges":
            data = json.dumps(public(), ensure_ascii=False).encode("utf-8")
            tag = '"%s"' % hashlib.sha256(data).hexdigest()[:32]
            if self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                self.send_header("ETag", tag)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "public, max-age=30")
            self.end_headers()
            self.push(data)
            return

        if path.startswith("/icon/"):
            name = os.path.basename(path[len("/icon/"):])
            if not name.endswith(".png") or "/" in name:
                self.answer(404, {"error": "no"})
                return
            file = os.path.join(ICONS, name)
            if not os.path.isfile(file):
                self.answer(404, {"error": "no such picture"})
                return
            with open(file, "rb") as handle:
                self.answer(200, None, "image/png", handle.read())
            return

        if path.startswith("/face/"):
            which = os.path.basename(path[len("/face/"):])
            if which.endswith(".jpg"):
                which = which[:-len(".jpg")]
            kind, blob = (None, None)
            if len(which) == 16 and all(c in "0123456789abcdef" for c in which):
                kind, blob = face(which)
            if not blob:
                self.answer(404, {"error": "no such face"})
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Cache-Control", "public, max-age=900")
            self.end_headers()
            self.push(blob)
            return

        if path == "/health":
            self.answer(200, {"ok": True})
            return

        # the patcher app: who has signed in, and what is early
        if path == "/patcher/login/check":
            code, out = patcher.check((parse_qs(parts.query).get("code") or [""])[0])
            self.answer(code, out)
            return
        if path == "/patcher/me":
            code, out = patcher.me(self.headers.get("Authorization"))
            self.answer(code, out)
            return
        if path == "/patcher/beta":
            code, out = patcher.beta(self.headers.get("Authorization"))
            self.answer(code, out)
            return

        self.answer(404, {"error": "no such thing"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path.startswith("/admin"):
            self.panel_post(path)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length < 0:
                self.answer(400, {"error": "unreadable"})
                return
            if length > (CRASH_MOST if path == "/crash" else 196608 if path == "/sb/report" else 8192):
                self.answer(413, {"error": "that is a lot of json"})
                return
            raw = self.rfile.read(length) or b"{}"
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError
        except Exception:
            self.answer(400, {"error": "unreadable"})
            return

        ip = self.who()
        if path == "/claim":
            code, out = claim(body.get("uid", ""), ip)
        elif path == "/prove":
            code, out = prove(body, ip)
        elif path == "/prove/check":
            code, out = prove_check(body, ip)
        elif path == "/frame":
            code, out = wear(body, ip)
        elif path == "/profile":
            code, out = profile(body, ip)
        elif path == "/old":
            code, out = free(body, ip)
        elif path in ("/promo", "/promo/redeem"):
            code, out = promo_redeem(body, ip)
        elif path == "/dep":
            code, out = dep_play(body, ip)
        elif path == "/margychat":
            code, out = chat_badge(body, ip)
        elif path == "/verdict":
            code, out = verdict(body, ip)
        elif path == "/mod/device":
            code, out = admin_mod.device(body)
        elif path == "/mod/admin":
            code, out = admin_mod.act(body)
        elif path == "/gradient":
            code, out = gradient(body, ip)
        elif path == "/sb/report":
            code, out = sponsor.report(body, ip)
        elif path == "/crash":
            code, out = crash(body, raw.decode("utf-8", "replace"), ip)
        elif path == "/patcher/login/start":
            code, out = patcher.start(ip)
        elif path.startswith("/mc/"):
            # the game server's, with a key only it has
            code, out = mc.handle(path, body, self.headers.get("X-MC-Key", ""))
        elif path == "/patches":
            # 1.x asked here for fixes that travel without an apk. There are
            # none any more, and "nothing new" keeps those phones quiet
            code, out = 200, {}
        else:
            code, out = 404, {"error": "no such thing"}
        self.answer(code, out)


# ------------------------------------------------------------ the plumbing

READY_LOCK = threading.Lock()
_ready_for = None


def ready():
    """Prepare the database and the shared hooks once per database.

    Both the built-in server and a WSGI host call this before answering.
    Keying it on the database path means a test or a second virtual host that
    points `DB` somewhere else gets its own tables rather than the first
    host's.
    """
    global _ready_for
    with READY_LOCK:
        if _ready_for == DB:
            return
        admin_mod.use.update(connect=connect, vouched=vouched, sane=sane)
        prepare()
        sponsor.use.update(connect=connect, vouched=vouched)
        db = connect()
        sponsor.prepare(db)
        db.close()
        _ready_for = DB


class _WSGIFile(object):
    """A request's output, captured so WSGI can send it on itself."""

    def __init__(self):
        self.data = bytearray()

    def write(self, data):
        self.data.extend(data)

    def flush(self):
        pass


def _wsgi_headers(environ):
    from email.message import Message
    headers = Message()
    for key, value in environ.items():
        if key.startswith("HTTP_"):
            headers[key[5:].replace("_", "-").title()] = value
    for key, name in (("CONTENT_TYPE", "Content-Type"),
                      ("CONTENT_LENGTH", "Content-Length")):
        if environ.get(key):
            headers[name] = environ[key]
    return headers


def _wsgi_call(method, target, headers, body, ip):
    # The ordinary handler already owns all the routes, the panel, the ETags
    # and the files. Instantiating it without BaseHTTPRequestHandler.__init__
    # gives it a request it can read and a stream it can write to, so there
    # is no second router to drift away from the first.
    handler = Handler.__new__(Handler)
    handler.rfile = io.BytesIO(body)
    handler.wfile = _WSGIFile()
    handler.headers = headers
    handler.command = method
    handler.path = target
    handler.requestline = "%s %s HTTP/1.1" % (method, target)
    handler.request_version = "HTTP/1.1"
    handler.protocol_version = "HTTP/1.1"
    handler.close_connection = True
    handler.client_address = (ip, 0)
    handler.headless = False
    if method == "HEAD":
        handler.do_HEAD()
    elif method == "POST":
        handler.do_POST()
    elif method == "GET":
        handler.do_GET()
    else:
        handler.answer(405, {"error": "method not allowed"})
    return bytes(handler.wfile.data)


def _wsgi_split(raw):
    """The status line, headers and body of what the handler wrote."""
    if not raw:
        return "500 Internal Server Error", [], b""
    head, separator, body = raw.partition(b"\r\n\r\n")
    lines = head.split(b"\r\n")
    status = "500 Internal Server Error"
    if lines:
        parts = lines[0].decode("latin-1").split(" ", 1)
        if len(parts) == 2:
            status = parts[1]
    headers = []
    for line in lines[1:]:
        if not line or b":" not in line:
            continue
        name, value = line.split(b":", 1)
        headers.append((name.decode("latin-1"), value.strip().decode("latin-1")))
    return status, headers, body if separator else b""


def application(environ, start_response):
    """WSGI entry point for PythonAnywhere and any other WSGI host.

    A WSGI file needs only:

        import sys
        sys.path.insert(0, "/home/<user>/TikTok_pulse/server")
        from badges import application

    Everything else stays the same: the same SQLite file, the same routes and
    the same short-lived pure-standard-library server for running by hand.
    """
    ready()
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    path = environ.get("PATH_INFO") or "/"
    query = environ.get("QUERY_STRING") or ""
    target = path + ("?" + query if query else "")
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        length = 0
    stream = environ.get("wsgi.input")
    body = stream.read(length) if stream is not None and length > 0 else b""
    headers = _wsgi_headers(environ)
    ip = (environ.get("HTTP_X_REAL_IP") or environ.get("REMOTE_ADDR")
          or "127.0.0.1")
    try:
        raw = _wsgi_call(method, target, headers, body, ip)
    except Exception as trouble:
        body = ("badges: %s" % trouble).encode("utf-8")
        start_response("500 Internal Server Error", [
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Length", str(len(body)))])
        return [body]
    status, out, payload = _wsgi_split(raw)
    start_response(status, out)
    return [b"" if method == "HEAD" else payload]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "promo":
        return promo_cli(argv[1:])
    if argv and argv[0] in ("serve", "run"):
        argv = argv[1:]
    if argv:
        print("usage: badges.py [serve] | badges.py promo ...", file=sys.stderr)
        return 2
    ready()
    server = ThreadingHTTPServer(("127.0.0.1", 8080), Handler)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
