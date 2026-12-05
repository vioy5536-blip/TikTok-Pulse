"""The project's visible brand, in one place.

`brand.json` is the only source of the user-facing name and the addresses the
app talks to. This module reads and validates it, and writes the Java mirror
(`Brand.java`) that the injected code compiles against.

Internal identifiers are deliberately not part of the rebrand yet: the package,
the preferences file and the provider suffix stay exactly as the base
spells them, so existing settings, plugins, patches and updates keep working.
That is why those values are locked here -- changing one in `brand.json` is a
build error rather than a silent rename.

    python3 -m margyt.brand            # validate and write Brand.java
    python3 -m margyt.brand --check    # validate only
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

FILE = "brand.json"
SCHEMA = 1

#: The base's identifiers. A fork may change the visible name at any time, but
#: these are what installed apps, plugins and patches already carry.
LOCKED = {
    "id": "margyt",
    "package": "cat.narezany.margyt",
    "prefs": "margyt",
    "authority_marker": ".margyt",
}

JAVA_PACKAGE = LOCKED["package"]
JAVA_CLASS = "Brand"


def location(root: str = ".") -> Path:
    """Where the brand file lives for a project rooted at `root`."""
    return Path(root) / FILE


def load(root: str = ".") -> Dict[str, Any]:
    """Read and validate `brand.json`, or explain exactly what is wrong."""
    path = location(root)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError("no brand file at %s" % path) from None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError("%s is not valid JSON: %s" % (path, error)) from None
    validate(data)
    return data


def _object(container: Dict[str, Any], key: str) -> Dict[str, Any]:
    value = container.get(key)
    if not isinstance(value, dict):
        raise ValueError("brand.json: '%s' must be an object" % key)
    return value


def _text(container: Dict[str, Any], key: str, where: str) -> str:
    value = container.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("brand.json: '%s.%s' must be a non-empty string" % (where, key))
    return value.strip()


def _https(container: Dict[str, Any], key: str, where: str) -> str:
    value = _text(container, key, where)
    if not value.startswith("https://"):
        raise ValueError("brand.json: '%s.%s' must start with https://" % (where, key))
    return value


def validate(data: Dict[str, Any]) -> None:
    """Check the shape, and refuse to let the locked identifiers drift."""
    if not isinstance(data, dict):
        raise ValueError("brand.json must contain an object")
    if data.get("schema") != SCHEMA:
        raise ValueError("brand.json: unsupported schema %r (expected %d)"
                         % (data.get("schema"), SCHEMA))

    brand = _object(data, "brand")
    for key in ("name", "short_name", "name_ru", "name_uk", "name_en",
                "tagline_ru", "tagline_uk", "tagline_en"):
        _text(brand, key, "brand")

    internal = _object(data, "internal")
    for key, expected in LOCKED.items():
        found = _text(internal, key, "internal")
        if found != expected:
            raise ValueError(
                "brand.json: internal.%s is locked to %r during the rebrand, not %r"
                % (key, expected, found))

    server = _object(data, "server")
    for key in ("base", "api", "legacy_base", "catalog", "version", "site"):
        _https(server, key, "server")

    telegram = _object(data, "telegram")
    for key in ("channel", "forum", "store"):
        _https(telegram, key, "telegram")

    author = _object(data, "author")
    _text(author, "name", "author")
    for key in ("source", "telegram", "tiktok"):
        _https(author, key, "author")

    base = _object(data, "base")
    _text(base, "name", "base")
    for key in ("source", "telegram", "tiktok"):
        _https(base, key, "base")


def _literal(value: str) -> str:
    """A Python string as a Java string literal, Unicode left readable."""
    return json.dumps(value, ensure_ascii=False)


def java_source(data: Dict[str, Any]) -> str:
    """The generated `Brand.java`, exactly as the build should write it."""
    brand = data["brand"]
    internal = data["internal"]
    server = data["server"]
    telegram = data["telegram"]
    author = data["author"]
    base = data["base"]

    rows = [
        ("SCHEMA", str(data["schema"]), "The brand file's format."),
        ("NAME", _literal(brand["name"]), "The visible name, in the phone's language where it has one."),
        ("SHORT_NAME", _literal(brand["short_name"]), None),
        ("NAME_RU", _literal(brand["name_ru"]), None),
        ("NAME_UK", _literal(brand["name_uk"]), None),
        ("NAME_EN", _literal(brand["name_en"]), None),
        ("TAGLINE_RU", _literal(brand["tagline_ru"]), None),
        ("TAGLINE_UK", _literal(brand["tagline_uk"]), None),
        ("TAGLINE_EN", _literal(brand["tagline_en"]), None),
        ("INTERNAL_ID", _literal(internal["id"]), "Locked while the fork is rebranded."),
        ("PACKAGE", _literal(internal["package"]), "Locked: plugins and patches know this name."),
        ("PREFS", _literal(internal["prefs"]), "Locked: every installed copy keeps its settings here."),
        ("AUTHORITY_MARKER", _literal(internal["authority_marker"]), "Locked: provider authorities already carry it."),
        ("SERVER", _literal(server["base"]), "The public server."),
        ("API", _literal(server["api"]), "The mod's API root."),
        ("LEGACY_SERVER", _literal(server["legacy_base"]), "Kept until every client has moved."),
        ("CATALOG", _literal(server["catalog"]), "Where the patcher reads its release list."),
        ("VERSION", _literal(server["version"]), "Where the mod reads its update metadata."),
        ("SITE", _literal(server["site"]), "The public site."),
        ("TELEGRAM_CHANNEL", _literal(telegram["channel"]), None),
        ("TELEGRAM_FORUM", _literal(telegram["forum"]), None),
        ("TELEGRAM_STORE", _literal(telegram["store"]), None),
        ("AUTHOR_NAME", _literal(author["name"]), "The fork's author. The base author stays below."),
        ("AUTHOR_SOURCE", _literal(author["source"]), None),
        ("AUTHOR_TELEGRAM", _literal(author["telegram"]), None),
        ("AUTHOR_TIKTOK", _literal(author["tiktok"]), None),
        ("BASE_AUTHOR_NAME", _literal(base["name"]), "The MargyT base author, kept for attribution."),
        ("BASE_AUTHOR_SOURCE", _literal(base["source"]), None),
        ("BASE_AUTHOR_TELEGRAM", _literal(base["telegram"]), None),
        ("BASE_AUTHOR_TIKTOK", _literal(base["tiktok"]), None),
    ]

    lines = [
        "package %s;" % JAVA_PACKAGE,
        "",
        "/**",
        " * Written by the build from brand.json. Do not edit.",
        " *",
        " * The visible name lives here; the identifiers below it are locked to the",
        " * MargyT base on purpose, so settings, plugins and patches keep working",
        " * while the fork is rebranded.",
        " */",
        "final class %s {" % JAVA_CLASS,
        "",
        "    private %s() {}" % JAVA_CLASS,
        "",
    ]
    for name, value, note in rows:
        if note:
            lines.append("    /** %s */" % note)
        lines.append("    static final %s %s = %s;"
                     % ("int" if name == "SCHEMA" else "String", name, value))
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def write_java(root: str = ".", data: Optional[Dict[str, Any]] = None) -> Path:
    """Write `inject/java/.../Brand.java`, returning the path written."""
    if data is None:
        data = load(root)
    target = Path(root) / "inject" / "java" / "cat" / "narezany" / "margyt" / (JAVA_CLASS + ".java")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(java_source(data), encoding="utf-8")
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="margyt.brand",
        description="Validate brand.json and write the Java mirror.",
    )
    parser.add_argument("--root", default=".", help="project root (default: .)")
    parser.add_argument("--check", action="store_true",
                        help="validate only, do not write Brand.java")
    args = parser.parse_args(argv)

    try:
        data = load(args.root)
        if args.check:
            print("brand.json is valid")
            return 0
        target = write_java(args.root, data)
    except (ValueError, OSError) as error:
        print("\033[1;31mbrand:\033[0m %s" % error, file=sys.stderr)
        return 1
    print("wrote %s" % os.path.relpath(str(target), args.root))
    return 0


if __name__ == "__main__":
    sys.exit(main())
