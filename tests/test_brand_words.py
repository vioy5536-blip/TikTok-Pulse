"""The fork's visible name in badge/frame copy written for the base.

The server's helper runs on the list it serves; the phone runs the same
replacement on the answer it receives (live or from its disk cache), because
the badge service is not part of the apk and can still be the inherited one.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

import words  # noqa: E402  (the server module has no third-party imports)

CASES = {
    "found a bug in MargyT and said so": "found a bug in TikTok Pulse and said so",
    "нашёл баг в MargyT и рассказал о нём": "нашёл баг в TikTok Pulse и рассказал о нём",
    "толстопузая маргиТ": "толстопузая TikTok Pulse",
    "The finest coder in all of MargyT": "The finest coder in all of TikTok Pulse",
    "a friend of the author of MargyT": "a friend of the author of TikTok Pulse",
    "Владелец Margy и MargyT": "Владелец TikTok Pulse",
    "The owner of Margy and MargyT": "The owner of TikTok Pulse",
}


class BrandWordsTest(unittest.TestCase):
    def test_server_output(self):
        for old, new in CASES.items():
            self.assertEqual(words.pulse(old), new, old)
        for kept in words.KEEP:
            self.assertEqual(words.pulse("about " + kept), "about " + kept, kept)
        self.assertEqual(words.pulse(""), "")
        self.assertIsNone(words.pulse(None))
        # a service already moved to the fork's name is left alone
        self.assertEqual(words.pulse("Made TikTok Pulse and keeps it alive."),
                         "Made TikTok Pulse and keeps it alive.")

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK required")
    def test_phone_output(self):
        java = ROOT / "inject/java/cat/narezany/margyt"
        with tempfile.TemporaryDirectory() as room:
            sources = pathlib.Path(room)
            (sources / "cat/narezany/margyt").mkdir(parents=True)
            (sources / "cat/narezany/margyt/Brand.java").write_text(
                "package cat.narezany.margyt;final class Brand {static final String NAME=\"TikTok Pulse\";}",
                encoding="utf-8")
            shutil.copy(java / "Words.java", sources / "cat/narezany/margyt/Words.java")
            (sources / "Check.java").write_text(
                "package cat.narezany.margyt;public class Check{"
                "public static void main(String[] a){"
                "String[][] cases={"
                "{\"found a bug in MargyT and said so\",\"found a bug in TikTok Pulse and said so\"},"
                "{\"толстопузая маргиТ\",\"толстопузая TikTok Pulse\"},"
                "{\"Владелец Margy и MargyT\",\"Владелец TikTok Pulse\"},"
                "{\"The owner of Margy and MargyT\",\"The owner of TikTok Pulse\"},"
                "{\"about Margy Chat\",\"about Margy Chat\"},"
                "{\"about MargyCraft\",\"about MargyCraft\"},"
                "{\"about Margy ID\",\"about Margy ID\"},"
                "{\"about MargyCode\",\"about MargyCode\"},"
                "{\"Made TikTok Pulse and keeps it alive.\",\"Made TikTok Pulse and keeps it alive.\"}"
                "};"
                "for(String[] c:cases)if(!c[1].equals(Words.of(c[0])))"
                "throw new AssertionError(c[0]+\" -> \"+Words.of(c[0]));"
                "if(!\"\".equals(Words.of(null)))throw new AssertionError(\"null\");"
                "}}",
                encoding="utf-8")
            build = subprocess.run(
                ["javac", "-encoding", "UTF-8", "-d", room,
                 str(sources / "Check.java"), str(sources / "cat/narezany/margyt/Brand.java"),
                 str(sources / "cat/narezany/margyt/Words.java")],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run(["java", "-cp", room, "cat.narezany.margyt.Check"],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
