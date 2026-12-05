"""The Pulse badges over the real HTTP handler, on a database of their own.

Nothing here touches `server/badges.db` or `server/icons/`: every test gets a
fresh SQLite file and a temporary icon folder.  The badge endpoints themselves
are exercised through `ThreadingHTTPServer`, not by calling their functions
directly, so the JSON shape, ETag and content types are covered too.

`admin_mod` imports `cryptography` at module level.  The badge paths do not use
it, so when the optional dependency is missing this module stands in for it
just long enough to import the server.  The stand-in is removed again before
the tests run; it is not a substitute for testing `admin_mod` itself.
"""

from __future__ import annotations

import base64
import http.client
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVER = ROOT / "server"
sys.path.insert(0, str(SERVER))

PULSE_IDS = {
    "pulse_femboy", "pulse_dumbass", "pulse_creator",
    "pulse_supporter", "pulse_first", "pulse_tester",
}
LEGACY_IDS = {"calculator", "margychat"}
BADGE_FIELDS = {
    "id", "colour", "image", "title", "title_ru", "title_uk",
    "text", "text_ru", "text_uk", "button", "users",
}
PULSE_IMAGE = re.compile(r"^pulse_[a-z_]+\.png\?v=[0-9a-f]{8}$")

# The same rows the live database carries.  Kept here so the test does not
# depend on the contents of server/badges.db.
PULSE_ROWS = (
    ("pulse_femboy", "B07CD8", "pulse_femboy.png",
     "Femboy", "Фембой", "Фембой",
     "Wears the bow, sets the vibe.",
     "Носит бант и задаёт вайб.",
     "Носить бант і задає вайб.", "Got it", 0),
    ("pulse_dumbass", "8E6BB8", "pulse_dumbass.png",
     "Dumbass", "Долбоёб", "Довбень",
     "The cap fits, and it is worn with pride.",
     "Колпак по размеру, и носится с гордостью.",
     "Ковпак за розміром, і носиться з гордістю.", "Got it", 0),
    ("pulse_creator", "7C52B5", "pulse_creator.png",
     "Creator", "Создатель", "Творець",
     "Made TikTok Pulse and keeps it alive.",
     "Сделал «ТикТок Пульс» и держит его живым.",
     "Зробив «ТікТок Пульс» і тримає його живим.", "Got it", 0),
    ("pulse_supporter", "A98BD6", "pulse_supporter.png",
     "Supporter", "Саппортер", "Саппортер",
     "Backed TikTok Pulse with support, ideas or a kind word.",
     "Поддержал «ТикТок Пульс» делом, идеей или добрым словом.",
     "Підтримав «ТікТок Пульс» ділом, ідеєю або добрим словом.", "Got it", 0),
    ("pulse_first", "9A72CD", "pulse_first.png",
     "One of the first", "Один из первых", "Один із перших",
     "Was here from the start, before there was a crowd.",
     "Был здесь с самого начала, до того как стало людно.",
     "Був тут від самого початку, до того як стало людно.", "Got it", 0),
    ("pulse_tester", "E8DDF7", "pulse_tester.png",
     "Beta tester", "Бета-тестер", "Бета-тестер",
     "Tried early builds and told us what broke.",
     "Пробовал ранние сборки и рассказывал, что сломалось.",
     "Пробував ранні збірки й розповідав, що зламалося.", "Got it", 0),
)

# A valid 1x1 PNG, used only if the checked-in Pulse pictures are absent.
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2ZQAAAABJRU5ErkJggg=="
)

TOKEN = "test-token"
UID = "7000000000000000001"
UID2 = "7000000000000000002"
UID3 = "7000000000000000003"
UID4 = "7000000000000000004"


def _optional_stubs():
    """Let `badges` import on a box without cgi/cryptography; remove crypto after."""
    if "cgi" not in sys.modules:
        sys.modules["cgi"] = types.ModuleType("cgi")
    if importlib.util.find_spec("cryptography") is not None:
        return False

    crypto = types.ModuleType("cryptography")
    exceptions = types.ModuleType("cryptography.exceptions")
    hazmat = types.ModuleType("cryptography.hazmat")
    primitives = types.ModuleType("cryptography.hazmat.primitives")
    hashes = types.ModuleType("cryptography.hazmat.primitives.hashes")
    serialization = types.ModuleType("cryptography.hazmat.primitives.serialization")
    asymmetric = types.ModuleType("cryptography.hazmat.primitives.asymmetric")
    ec = types.ModuleType("cryptography.hazmat.primitives.asymmetric.ec")

    class InvalidSignature(Exception):
        pass

    class SHA256:
        pass

    class EllipticCurvePublicKey:
        pass

    class ECDSA:
        def __init__(self, *args, **kwargs):
            pass

    exceptions.InvalidSignature = InvalidSignature
    hashes.SHA256 = SHA256
    ec.EllipticCurvePublicKey = EllipticCurvePublicKey
    ec.ECDSA = ECDSA
    sys.modules.update({
        "cryptography": crypto,
        "cryptography.exceptions": exceptions,
        "cryptography.hazmat": hazmat,
        "cryptography.hazmat.primitives": primitives,
        "cryptography.hazmat.primitives.hashes": hashes,
        "cryptography.hazmat.primitives.serialization": serialization,
        "cryptography.hazmat.primitives.asymmetric": asymmetric,
        "cryptography.hazmat.primitives.asymmetric.ec": ec,
    })
    return True


class PulseBadgeContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._had_cgi = "cgi" in sys.modules
        cls._stubbed_crypto = _optional_stubs()
        import badges  # noqa: F401
        cls.badges = badges
        # admin_mod keeps references to the stand-ins; the badge paths never
        # call into it.  Removing the modules again keeps later test modules
        # (and a full discovery run) behaving as they did before this file.
        if cls._stubbed_crypto:
            for name in [name for name in sys.modules
                         if name == "cryptography" or name.startswith("cryptography.")]:
                del sys.modules[name]

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "_stubbed_crypto", False):
            sys.modules.pop("badges", None)
            sys.modules.pop("admin_mod", None)
        if not getattr(cls, "_had_cgi", True):
            sys.modules.pop("cgi", None)

    def setUp(self):
        self.room = tempfile.TemporaryDirectory()
        self.was = (self.badges.DB, self.badges.ICONS, self.badges.WHO)
        self.badges.DB = os.path.join(self.room.name, "badges.db")
        self.badges.ICONS = os.path.join(self.room.name, "icons")
        self.badges.WHO = os.path.join(self.room.name, "admin.json")
        self._icons()
        self.badges.prepare()
        self._seed()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.badges.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.badges.DB, self.badges.ICONS, self.badges.WHO = self.was
        self.room.cleanup()

    def _icons(self):
        os.makedirs(self.badges.ICONS)
        # every picture the real server ships, so the frames and the legacy
        # badges resolve exactly as they do in production
        for source in (ROOT / "server" / "icons").glob("*.png"):
            shutil.copyfile(source, pathlib.Path(self.badges.ICONS) / source.name)
        for row in PULSE_ROWS:
            name = row[2]
            target = pathlib.Path(self.badges.ICONS) / name
            if not target.is_file():
                target.write_bytes(PNG_1X1)

    def _seed(self):
        db = self.badges.connect()
        db.execute(
            "INSERT INTO owner (uid, token, claimed, written, proved, proved_at, name)"
            " VALUES (?,?,?,?,?,?,?)",
            (UID, TOKEN, 1, 0, 1, 1800000000, "pulse-tester"))
        for row in PULSE_ROWS:
            db.execute(
                "INSERT OR REPLACE INTO badge (id, colour, image, title, title_ru, title_uk,"
                " text, text_ru, text_uk, button, claimable) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                row)
        # A held badge drives the frame and the supporter-only gradient.
        for badge, place, shown in (
                ("pulse_supporter", 0, 1),
                ("pulse_creator", 1, 1),
                ("pulse_tester", 2, 1),
                ("pulse_first", 3, 1)):
            db.execute(
                "INSERT INTO held (uid, badge, shown, place, given_at) VALUES (?,?,?,?,?)",
                (UID, badge, shown, place, 1800000000))
        db.commit()
        db.close()

    def _allow_write(self):
        db = self.badges.connect()
        db.execute("UPDATE owner SET written = 0")
        db.execute("DELETE FROM visitor")
        db.commit()
        db.close()

    def _request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        headers = dict(headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(payload))
        try:
            conn.request(method, path, body=payload, headers=headers)
            answer = conn.getresponse()
            return answer.status, dict(answer.getheaders()), answer.read()
        finally:
            conn.close()

    def _promo_row(self, code):
        db = self.badges.connect()
        try:
            return db.execute(
                "SELECT badge_id, max_uses, used_count, expires_at, active"
                " FROM promo_codes WHERE code = ?", (code,)).fetchone()
        finally:
            db.close()

    def _held(self, uid, badge):
        db = self.badges.connect()
        try:
            return db.execute(
                "SELECT 1 FROM held WHERE uid = ? AND badge = ?",
                (uid, badge)).fetchone() is not None
        finally:
            db.close()

    def _redeem(self, uid, code):
        return self._request("POST", "/promo", {"uid": uid, "code": code})

    def _wsgi(self, method, path, body=b"", query="", content_type="application/json"):
        seen = {}

        def start_response(status, headers):
            seen["status"] = status
            seen["headers"] = headers

        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "REMOTE_ADDR": "127.0.0.1",
            "wsgi.input": io.BytesIO(body),
            "CONTENT_LENGTH": str(len(body)),
        }
        if body:
            environ["CONTENT_TYPE"] = content_type
        out = b"".join(self.badges.application(environ, start_response))
        return seen["status"], seen["headers"], out

    def test_public_contract_with_pulse_badges(self):
        data = self.badges.public()
        ids = [badge["id"] for badge in data["badges"]]
        self.assertEqual(ids, sorted(ids))
        self.assertTrue(LEGACY_IDS <= set(ids))
        self.assertTrue(PULSE_IDS <= set(ids))
        for badge in data["badges"]:
            self.assertEqual(set(badge), BADGE_FIELDS, badge["id"])
            self.assertIsInstance(badge["users"], list)
            if badge["id"] in PULSE_IDS:
                self.assertRegex(badge["image"], PULSE_IMAGE)
                self.assertRegex(badge["colour"], r"^[0-9A-F]{6}$")
                for field in ("title", "title_ru", "title_uk",
                              "text", "text_ru", "text_uk", "button"):
                    self.assertTrue(badge[field], (badge["id"], field))
        self.assertEqual(len([b for b in data["badges"] if b["id"] in PULSE_IDS]), 6)
        self.assertFalse({b["id"] for b in data["badges"]}
                         & {"pulse_owner", "pulse_artist", "pulse_chat"})

    def test_http_badges_etag_and_pulse_icon(self):
        # public() puts int(time.time()) in the answer; freeze it so the ETag
        # is stable across the two requests.
        with mock.patch.object(self.badges.time, "time", return_value=1800000000):
            code, headers, raw = self._request("GET", "/badges")
            self.assertEqual(code, 200)
            self.assertTrue(headers.get("ETag"))
            said = json.loads(raw.decode("utf-8"))
            self.assertTrue(PULSE_IDS <= {b["id"] for b in said["badges"]})

            code, headers, raw = self._request(
                "GET", "/badges", headers={"If-None-Match": headers["ETag"]})
            self.assertEqual(code, 304)
            self.assertEqual(raw, b"")

        code, headers, raw = self._request("GET", "/icon/pulse_creator.png")
        self.assertEqual(code, 200)
        self.assertTrue(headers.get("Content-Type", "").startswith("image/png"))
        self.assertGreater(len(raw), 0)

    def test_every_advertised_picture_is_served(self):
        """No name `/badges` hands out may be a 404: not a badge, not a frame,
        not a frame's per-shape variant."""
        data = self.badges.public()
        names = {badge["image"] for badge in data["badges"]}
        for frame in data["frames"]:
            names.add(frame["image"])
            names.update(frame["shapes"].values())
        self.assertTrue(names)
        for image in sorted(name for name in names if name):
            code, headers, raw = self._request("GET", "/icon/" + image)
            self.assertEqual(code, 200, image)
            self.assertTrue(headers.get("Content-Type", "").startswith("image/png"), image)
            self.assertGreater(len(raw), 0, image)

    def test_wsgi_application_serves_an_icon(self):
        """PythonAnywhere goes through `application`, not the little server:
        the same `/icon/<file>.png` has to answer there, `?v=` and all."""
        status, headers, out = self._wsgi(
            "GET", "/icon/pulse_creator.png", query="v=0123abcd")
        self.assertTrue(status.startswith("200"), status)
        self.assertEqual("image/png", dict(headers).get("Content-Type"))
        self.assertTrue(out.startswith(b"\x89PNG"), out[:8])

    def test_the_creator_sticker_is_served(self):
        """`manulik.png` is asked for by name by the profile overlay, so it is
        not in the `/badges` list and still has to answer on both transports."""
        code, headers, raw = self._request("GET", "/icon/manulik.png")
        self.assertEqual(200, code)
        self.assertEqual("image/png", dict(headers).get("Content-Type"))
        self.assertTrue(raw.startswith(b"\x89PNG"))
        status, headers, raw = self._wsgi("GET", "/icon/manulik.png")
        self.assertTrue(status.startswith("200"), status)
        self.assertEqual("image/png", dict(headers).get("Content-Type"))
        self.assertTrue(raw.startswith(b"\x89PNG"))

    def test_a_picture_that_is_gone_falls_back_to_the_note(self):
        db = self.badges.connect()
        db.execute("UPDATE badge SET image = 'gone.png' WHERE id = 'calculator'")
        db.commit()
        db.close()
        badge = next(b for b in self.badges.public()["badges"] if b["id"] == "calculator")
        self.assertTrue(badge["image"].startswith("note.png?v="), badge["image"])
        self.assertEqual(self._request("GET", "/icon/" + badge["image"])[0], 200)

    def test_claim_profile_frame_and_gradient(self):
        code, _headers, raw = self._request("POST", "/claim", {"uid": UID})
        self.assertEqual(code, 200)
        claimed = json.loads(raw.decode("utf-8"))
        self.assertTrue(claimed["proved"])
        self.assertIn("pulse_supporter", {b["id"] for b in claimed["badges"]})

        self._allow_write()
        code, _headers, raw = self._request("POST", "/profile", {
            "uid": UID, "token": TOKEN,
            "order": ["pulse_supporter", "pulse_creator"],
            "hidden": ["pulse_tester"],
        })
        self.assertEqual(code, 200)
        held = {b["id"]: b for b in json.loads(raw.decode("utf-8"))["badges"]}
        self.assertEqual((held["pulse_supporter"]["place"], held["pulse_supporter"]["shown"]),
                         (0, True))
        self.assertEqual((held["pulse_creator"]["place"], held["pulse_creator"]["shown"]),
                         (1, True))
        self.assertFalse(held["pulse_tester"]["shown"])

        self._allow_write()
        code, _headers, raw = self._request("POST", "/frame", {
            "uid": UID, "token": TOKEN, "frame": "supporter",
        })
        self.assertEqual(code, 200)
        framed = json.loads(raw.decode("utf-8"))
        self.assertEqual(framed["worn"], "supporter")
        self.assertIn("supporter", framed["frames"])

        self._allow_write()
        code, _headers, raw = self._request("POST", "/gradient", {
            "uid": UID, "token": TOKEN, "colours": ["7C52B5", "A98BD6"],
        })
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw.decode("utf-8"))["colours"], ["7C52B5", "A98BD6"])

    def test_the_named_account_holds_the_whole_set(self):
        """The owner account keeps all six badges, and a hidden one stays hidden."""
        uid = self.badges.WHOLE_SET[0]
        db = self.badges.connect()
        try:
            held = {row[0] for row in db.execute(
                "SELECT badge FROM held WHERE uid = ?", (uid,))}
            self.assertEqual(held, PULSE_IDS)
            self.assertTrue(self.badges.supporter(db, uid))
            db.execute("UPDATE held SET shown = 0 WHERE uid = ? AND badge = ?",
                       (uid, "pulse_tester"))
            db.commit()
        finally:
            db.close()

        self.badges.prepare()

        db = self.badges.connect()
        try:
            held = {row[0] for row in db.execute(
                "SELECT badge FROM held WHERE uid = ?", (uid,))}
            self.assertEqual(held, PULSE_IDS)
            self.assertEqual(db.execute(
                "SELECT shown FROM held WHERE uid = ? AND badge = ?",
                (uid, "pulse_tester")).fetchone()[0], 0)
        finally:
            db.close()

    def test_an_old_response_without_pulse_still_parses(self):
        db = self.badges.connect()
        db.execute("DELETE FROM held WHERE badge LIKE 'pulse_%'")
        db.execute("DELETE FROM badge WHERE id LIKE 'pulse_%'")
        db.commit()
        db.close()

        code, _headers, raw = self._request("GET", "/badges")
        self.assertEqual(code, 200)
        said = json.loads(raw.decode("utf-8"))
        ids = {b["id"] for b in said["badges"]}
        self.assertFalse(any(one.startswith("pulse_") for one in ids))
        self.assertTrue(LEGACY_IDS <= ids)
        for badge in said["badges"]:
            self.assertEqual(set(badge), BADGE_FIELDS)
            self.assertIsInstance(badge["users"], list)


    def test_proof_codes_are_pulse_and_digits(self):
        holder = "a" * 32
        status, _headers, raw = self._request("POST", "/prove", {"uid": UID, "holder": holder})
        self.assertEqual(status, 200)
        first = json.loads(raw.decode("utf-8"))
        self.assertRegex(first["code"], r"^pulse-\d{6}$")
        self.assertRegex(first["holder"], r"^[0-9a-f]{32}$")
        holder = first["holder"]

        # the same asker gets the same code back, still in the pulse format
        status, _headers, raw = self._request("POST", "/prove", {"uid": UID, "holder": holder})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw.decode("utf-8"))["code"], first["code"])

        # a fresh code is generated in the same shape
        status, _headers, raw = self._request(
            "POST", "/prove", {"uid": UID, "holder": holder, "fresh": True})
        self.assertEqual(status, 200)
        fresh = json.loads(raw.decode("utf-8"))["code"]
        self.assertRegex(fresh, r"^pulse-\d{6}$")
        self.assertNotEqual(fresh, first["code"])

    def test_an_old_style_proof_code_is_not_accepted(self):
        holder = "b" * 32
        status, _headers, raw = self._request("POST", "/prove", {"uid": UID, "holder": holder})
        self.assertEqual(status, 200)
        db = self.badges.connect()
        db.execute("UPDATE proofs SET code = ?, made = ? WHERE uid = ? AND holder = ?",
                   ("margyt-abcdef", int(time.time()), UID, holder))
        db.commit()
        db.close()
        status, _headers, _raw = self._request(
            "POST", "/prove/check", {"uid": UID, "holder": holder})
        self.assertEqual(status, 410)

    def test_a_promo_code_is_stored_normalised(self):
        code = self.badges.create_promo("  pulse-femboy  ", "pulse_femboy", max_uses=3)
        self.assertEqual(code, "PULSE-FEMBOY")
        row = self._promo_row(code)
        self.assertEqual(row[:3], ("pulse_femboy", 3, 0))
        self.assertEqual(row[4], 1)
        self.assertIn(code, {one["code"] for one in self.badges.promo_rows()})
        # creating the same code again changes the rules, not what it has spent
        self.badges.create_promo("pulse-femboy", "pulse_femboy", max_uses=4)
        self.assertEqual(self._promo_row(code)[1:3], (4, 0))

    def test_promo_activation_grants_the_badge_and_shows_in_badges(self):
        code = self.badges.create_promo("PULSE-FEMBOY", "pulse_femboy", max_uses=2)
        status, _headers, raw = self._redeem(UID2, "pulse-femboy")
        self.assertEqual(status, 200)
        said = json.loads(raw.decode("utf-8"))
        self.assertEqual(said["badge"], "pulse_femboy")
        self.assertIn("pulse_femboy", {one["id"] for one in said["badges"]})
        self.assertTrue(self._held(UID2, "pulse_femboy"))
        self.assertEqual(self._promo_row(code)[2], 1)

        status, _headers, raw = self._request("GET", "/badges")
        self.assertEqual(status, 200)
        public = json.loads(raw.decode("utf-8"))
        users = next(one["users"] for one in public["badges"]
                     if one["id"] == "pulse_femboy")
        self.assertIn(UID2, users)

    def test_the_same_account_cannot_spend_a_promo_twice(self):
        code = self.badges.create_promo("ONCE-ONLY", "pulse_femboy", max_uses=5)
        self.assertEqual(self._redeem(UID2, "once-only")[0], 200)
        status, _headers, raw = self._redeem(UID2, "ONCE-ONLY")
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw.decode("utf-8"))["error"], "promo already used")
        self.assertEqual(self._promo_row(code)[2], 1)

        # taking the badge away does not give the account another turn
        db = self.badges.connect()
        db.execute("DELETE FROM held WHERE uid = ? AND badge = ?", (UID2, "pulse_femboy"))
        db.commit()
        db.close()
        self.assertEqual(self._redeem(UID2, "ONCE-ONLY")[0], 409)
        self.assertEqual(self._promo_row(code)[2], 1)

    def test_a_promo_stops_at_its_limit(self):
        code = self.badges.create_promo("TWO-USES", "pulse_femboy", max_uses=2)
        self.assertEqual(self._redeem(UID2, "TWO-USES")[0], 200)
        self.assertEqual(self._redeem(UID3, "TWO-USES")[0], 200)
        status, _headers, raw = self._redeem(UID4, "TWO-USES")
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw.decode("utf-8"))["error"], "promo exhausted")
        self.assertEqual(self._promo_row(code)[2], 2)
        self.assertFalse(self._held(UID4, "pulse_femboy"))

    def test_a_held_badge_does_not_spend_the_code(self):
        code = self.badges.create_promo("OWNER-CODE", "pulse_creator", max_uses=1)
        # UID already wears pulse_creator from the seed
        status, _headers, raw = self._redeem(UID, "OWNER-CODE")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw.decode("utf-8"))["already"])
        self.assertEqual(self._promo_row(code)[2], 0)

        self.assertEqual(self._redeem(UID2, "OWNER-CODE")[0], 200)
        self.assertEqual(self._promo_row(code)[2], 1)
        self.assertEqual(self._redeem(UID3, "OWNER-CODE")[0], 409)

    def test_expired_inactive_unknown_and_bad_codes_are_refused(self):
        expired = self.badges.create_promo(
            "OLD-CODE", "pulse_tester", max_uses=0, expires_at=int(time.time()) - 60)
        status, _headers, raw = self._redeem(UID2, "OLD-CODE")
        self.assertEqual(status, 410)
        self.assertEqual(json.loads(raw.decode("utf-8"))["error"], "promo expired")
        self.assertEqual(self._promo_row(expired)[2], 0)
        self.assertFalse(self._held(UID2, "pulse_tester"))

        self.badges.create_promo("OFF-CODE", "pulse_tester", active=False)
        status, _headers, raw = self._redeem(UID2, "OFF-CODE")
        self.assertEqual(status, 410)
        self.assertEqual(json.loads(raw.decode("utf-8"))["error"], "promo inactive")

        status, _headers, raw = self._redeem(UID2, "NO-SUCH-CODE")
        self.assertEqual(status, 404)

        status, _headers, _raw = self._redeem(UID2, "!?")
        self.assertEqual(status, 400)

    def test_promo_cli_can_create_disable_and_delete(self):
        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(self.badges.main(
                ["promo", "new", "CLI-CODE", "--badge", "pulse_femboy",
                 "--uses", "1"]), 0)
        self.assertIsNotNone(self._promo_row("CLI-CODE"))
        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(self.badges.main(["promo", "off", "cli-code"]), 0)
        self.assertEqual(self._promo_row("CLI-CODE")[4], 0)
        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(self.badges.main(["promo", "delete", "CLI-CODE"]), 0)
        self.assertIsNone(self._promo_row("CLI-CODE"))

    def test_wsgi_application_serves_health_and_redeems_a_promo(self):
        status, headers, raw = self._wsgi("GET", "/health")
        self.assertTrue(status.startswith("200"), status)
        self.assertIn("application/json", dict(headers).get("Content-Type", ""))
        self.assertTrue(json.loads(raw.decode("utf-8"))["ok"])

        self.badges.create_promo("WSGI-CODE", "pulse_dumbass", max_uses=1)
        payload = json.dumps({"uid": UID2, "code": "wsgi-code"}).encode("utf-8")
        status, headers, raw = self._wsgi("POST", "/promo", payload)
        self.assertTrue(status.startswith("200"), (status, raw))
        said = json.loads(raw.decode("utf-8"))
        self.assertEqual(said["badge"], "pulse_dumbass")
        self.assertTrue(self._held(UID2, "pulse_dumbass"))


if __name__ == "__main__":
    unittest.main()
