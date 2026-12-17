"""TikTok Pulse's command line.

    python3 -m margyt path/to/tiktok.apk
    python3 -m margyt --badge supporter 7000000000000000001
"""

from __future__ import annotations

import argparse
import os
import sys

from .build import Build
from .grant import grant
from .toolchain import Toolchain

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="margyt",
        description="Build TikTok Pulse from an official TikTok apk.",
    )
    parser.add_argument("apk", nargs="?",
                        help="a universal TikTok apk (type APK, not BUNDLE)")
    parser.add_argument("--badge", metavar="ID",
                        help="give accounts this badge from badges.json instead of "
                             "building: the ids follow, and the file is pushed")
    parser.add_argument("uids", nargs="*", metavar="UID",
                        help="the TikTok account ids to give it to")
    parser.add_argument("--no-push", action="store_true",
                        help="with --badge: edit badges.json but do not push it")
    parser.add_argument("-o", "--out", default=os.path.join(ROOT, "build", "margyt.apk"),
                        help="where the finished apk goes")
    parser.add_argument("--work", default=os.path.join(ROOT, "work"),
                        help="scratch space for the dex files being rewritten")
    parser.add_argument("--tools", default=os.path.join(ROOT, "tools"),
                        help="where the downloaded tools are kept")
    parser.add_argument("--test", action="store_true",
                        help="a build for the people who paid for it: their account id "
                             "faintly on screen, and the mod's settings closed to "
                             "anyone without the supporter badge")
    parser.add_argument("--version-code", type=int, default=None, metavar="N",
                        help="set the APK's numeric versionCode instead of inheriting "
                             "it from the base apk")
    parser.add_argument("--keystore", help="sign with this keystore instead of a debug key")
    parser.add_argument("--keystore-alias", default="androiddebugkey",
                        help="key alias (default: androiddebugkey)")
    parser.add_argument("--keystore-password",
                        default=os.environ.get("MARGYT_KEYSTORE_PASSWORD", "android"),  # public debug default
                        help="store password (default is Android's debug-key password; "
                             "or set MARGYT_KEYSTORE_PASSWORD)")
    parser.add_argument("--key-password",
                        default=os.environ.get("MARGYT_KEY_PASSWORD", "android"),  # public debug default
                        help="key password (default is Android's debug-key password; "
                             "or set MARGYT_KEY_PASSWORD)")
    parser.add_argument("--accent", metavar="RRGGBB",
                        help="bake this colour in where TikTok's pink is a picture rather "
                             "than code: vector icons, colour resources, selectors")
    parser.add_argument("--admin-uid", metavar="UID",
                        help="the TikTok account uid that may use the admin panel "
                             "(can also be set via MARGYT_ADMIN_UID env var)")
    parser.add_argument("--admin-sec-uid", metavar="SEC_UID",
                        help="the sec_uid for the admin account, if pinned "
                             "(can also be set via MARGYT_ADMIN_SEC_UID env var)")
    args = parser.parse_args(argv)

    if args.badge:
        # the apk is positional and greedy, so with --badge the first account
        # id lands in it -- it is an account id, not an apk, and belongs here
        uids = ([args.apk] if args.apk else []) + args.uids
        if not uids:
            parser.error("--badge wants at least one account id after it")
        print(grant(ROOT, args.badge, uids, push=not args.no_push))
        return 0

    if not args.apk:
        parser.error("a TikTok apk to build from, or --badge to hand one out")
    if not os.path.exists(args.apk):
        parser.error("no apk at %s" % args.apk)

    accent = None
    if args.accent:
        try:
            accent = 0xFF000000 | int(args.accent.lstrip("#"), 16)
        except ValueError:
            parser.error("--accent wants six hex digits, like 8DD1B0")

    if args.admin_uid:
        os.environ["MARGYT_ADMIN_UID"] = args.admin_uid
    if args.admin_sec_uid:
        os.environ["MARGYT_ADMIN_SEC_UID"] = args.admin_sec_uid

    tools = Toolchain(args.tools)
    build = Build(args.apk, args.out, ROOT, tools, args.work, args.keystore, accent,
                  args.keystore_alias, args.keystore_password, args.key_password,
                  test=args.test, version_code=args.version_code)
    try:
        build.run()
    except Exception as error:  # a build failure is a message, not a traceback
        print("\n\033[1;31mBuild failed:\033[0m %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
