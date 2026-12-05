#!/usr/bin/env python3
"""memguard - memory monitor and safe cache cleanup for TikTok Pulse.

The mod itself runs inside TikTok on an Android device, so the two things
worth watching are:

  * the host that runs the APK build / test suite (the Python `margyt` tool
    and the JVM dex cache under ``~/.cache/margyt-dex``), and
  * the modded TikTok process on a connected device, read over ``adb``.

This tool never runs destructive system commands (no ``drop_caches``, no
``sysctl``), never kills processes it did not start, and by default only
*reports*. Cleanup is dry-run unless ``--yes`` is passed and only ever
touches paths this project owns.

Usage
-----
  python3 memguard.py watch                 # watch host memory, log warnings
  python3 memguard.py watch --android       # watch TikTok on the device
  python3 memguard.py watch --pid 1234      # watch one host process tree
  python3 memguard.py watch --once          # single sample, then exit
  python3 memguard.py clean                 # dry-run: show reclaimable caches
  python3 memguard.py clean --yes           # actually prune project caches

Thresholds are percentages of total memory (host) or of the device's
reported memory. Override with --warn / --crit. Log to --log FILE.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

REPO = os.path.dirname(os.path.abspath(__file__))
# Kept under the base line's name so existing build caches survive.
DEX_CACHE = os.environ.get("DOLBOEBA_CACHE") or os.environ.get("MARGYT_CACHE") or os.path.join(
    os.path.expanduser("~"), ".cache", "tiktok-dolboeba-dex"
)
DEFAULT_INTERVAL = 5.0
DEFAULT_WARN = 75.0
DEFAULT_CRIT = 90.0
# A device is only "full" near the top of its heap; PSS is the honest number.
ANDROID_PKG = "com.zhiliaoapp.musically"


# --------------------------------------------------------------------------- log

class Log:
    """Tiny timestamped logger: stderr + optional rotating file."""

    def __init__(self, path: Optional[str] = None, limit: int = 2_000_000) -> None:
        self.file = None
        if path:
            try:
                if os.path.exists(path) and os.path.getsize(path) > limit:
                    shutil.move(path, path + ".1")
                self.file = open(path, "a", encoding="utf-8")
            except OSError as error:
                sys.stderr.write("memguard: cannot open log %s: %s\n" % (path, error))

    def __call__(self, level: str, message: str) -> None:
        line = "%s [%s] %s" % (
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            level,
            message,
        )
        sys.stderr.write(line + "\n")
        if self.file:
            try:
                self.file.write(line + "\n")
                self.file.flush()
            except OSError:
                pass

    def close(self) -> None:
        if self.file:
            try:
                self.file.close()
            except OSError:
                pass


# ---------------------------------------------------------------------- sampling

@dataclass
class Sample:
    used_pct: float
    detail: str


def _read_meminfo() -> dict:
    info = {}
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            for line in handle:
                key, _, rest = line.partition(":")
                parts = rest.split()
                if parts:
                    info[key] = int(parts[0])  # kB
    except OSError:
        pass
    return info


def sample_host(pid: Optional[int] = None) -> Sample:
    """Host memory, or the RSS of one process tree as a share of total."""
    info = _read_meminfo()
    total = info.get("MemTotal", 0)
    available = info.get("MemAvailable", info.get("MemFree", 0))
    if total <= 0:
        return Sample(0.0, "meminfo unavailable")
    used_pct = 100.0 * (total - available) / total
    detail = "host used %.0f%% of %.1f GiB (%.1f GiB free)" % (
        used_pct,
        total / 1024.0 / 1024.0,
        available / 1024.0 / 1024.0,
    )
    if pid is not None:
        rss = _tree_rss_kb(pid)
        pct = 100.0 * rss / total if total else 0.0
        detail += " | pid %d tree RSS %.0f MiB (%.1f%%)" % (
            pid,
            rss / 1024.0,
            pct,
        )
        return Sample(max(used_pct, pct), detail)
    return Sample(used_pct, detail)


def _tree_rss_kb(pid: int) -> int:
    """Sum RSS of a pid and its descendants from /proc (no external tools)."""
    children = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open("/proc/%s/task/%s/children" % (entry, entry), encoding="ascii") as fh:
                for child in fh.read().split():
                    children.setdefault(int(entry), []).append(int(child))
        except OSError:
            continue
    total = 0
    stack = [pid]
    seen = set()
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        total += _rss_kb(current)
        stack.extend(children.get(current, []))
    return total


def _rss_kb(pid: int) -> int:
    try:
        with open("/proc/%d/statm" % pid, encoding="ascii") as fh:
            pages = int(fh.read().split()[1])
        return pages * (os.sysconf("SC_PAGE_SIZE") // 1024)
    except (OSError, ValueError, IndexError):
        return 0


def sample_android(pkg: str) -> Sample:
    """Total PSS (KB) of the modded app from `adb shell dumpsys meminfo`."""
    try:
        out = subprocess.run(
            ["adb", "shell", "dumpsys", "meminfo", pkg],
            capture_output=True, text=True, timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        return Sample(0.0, "adb unavailable: %s" % error)
    match = re.search(r"TOTAL\s+(\d+)", out)
    if not match:
        return Sample(0.0, "no meminfo for %s (is it running?)" % pkg)
    pss = int(match.group(1))
    return Sample(0.0, "%s PSS %.0f MiB" % (pkg, pss / 1024.0))


# ----------------------------------------------------------------------- cleanup

def _dir_size(path: str) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def _human(num: int) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if num < 1024 or unit == "TiB":
            return "%.1f %s" % (num, unit)
        num /= 1024.0
    return "%d B" % num


def reclaimable() -> list:
    """Project-owned caches safe to prune, with their sizes."""
    targets = []
    if os.path.isdir(DEX_CACHE):
        targets.append((DEX_CACHE, _dir_size(DEX_CACHE), "dex build cache"))
    tools = os.path.join(REPO, "tools")
    if os.path.isdir(tools):
        targets.append((tools, _dir_size(tools), "downloaded build tooling"))
    pycache = []
    for root, dirs, _ in os.walk(REPO):
        if ".git" in root.split(os.sep):
            continue
        for name in list(dirs):
            if name == "__pycache__":
                pycache.append(os.path.join(root, name))
    if pycache:
        size = sum(_dir_size(p) for p in pycache)
        targets.append(("__pycache__ dirs", size, "%d bytecode caches" % len(pycache)))
    return targets


def clean(dry_run: bool, log: Log) -> int:
    targets = reclaimable()
    if not targets:
        log("INFO", "nothing to reclaim")
        return 0
    total = sum(size for _, size, _ in targets)
    log("INFO", "reclaimable: %s across %d targets" % (_human(total), len(targets)))
    for path, size, note in targets:
        log("INFO", "  %s -> %s (%s)" % (_human(size), path, note))
    if dry_run:
        log("INFO", "dry-run: pass --yes to delete the above")
        return 0

    # 1) dex cache: use the project's own pruner (respects KEEP_DAYS).
    try:
        sys.path.insert(0, REPO)
        from margyt import dexcache  # type: ignore
        dexcache.prune()
        log("INFO", "pruned dex cache via margyt.dexcache.prune()")
    except Exception as error:  # noqa: BLE001 - cleanup must never crash the tool
        log("WARN", "dexcache prune skipped: %s" % error)

    # 2) build tooling + bytecode: only inside the repo / project cache.
    for path, _, note in targets:
        if path == DEX_CACHE:
            continue
        try:
            if path == "__pycache__ dirs":
                for root, dirs, _ in os.walk(REPO):
                    if ".git" in root.split(os.sep):
                        continue
                    for name in list(dirs):
                        if name == "__pycache__":
                            shutil.rmtree(os.path.join(root, name), ignore_errors=True)
            else:
                shutil.rmtree(path, ignore_errors=True)
            log("INFO", "removed %s" % note)
        except OSError as error:
            log("WARN", "could not remove %s: %s" % (path, error))
    log("INFO", "cleanup done")
    return 0


# ------------------------------------------------------------------------ watch

def watch(args: argparse.Namespace, log: Log) -> int:
    warned = False
    while True:
        if args.android:
            sample = sample_android(args.pkg)
            # Android PSS has no meaningful host %; alert on absolute MiB.
            pss = float(re.search(r"([\d.]+) MiB", sample.detail).group(1)) \
                if "MiB" in sample.detail else 0.0
            level = "INFO"
            if args.crit_mb and pss >= args.crit_mb:
                level = "CRIT"
            elif args.warn_mb and pss >= args.warn_mb:
                level = "WARN"
            log(level, sample.detail)
        else:
            sample = sample_host(args.pid)
            level = "INFO"
            if sample.used_pct >= args.crit:
                level = "CRIT"
            elif sample.used_pct >= args.warn:
                level = "WARN"
            log(level, sample.detail)
            if level == "CRIT" and not warned:
                warned = True
                log("CRIT", "memory critical; run `python3 memguard.py clean --yes` "
                            "to reclaim project caches")
            elif level == "INFO":
                warned = False

        if args.once:
            return 0
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            log("INFO", "stopped")
            return 0


# ------------------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Memory monitor and safe cache cleanup for TikTok Pulse."
    )
    sub = parser.add_subparsers(dest="command")

    watch_p = sub.add_parser("watch", help="sample memory until interrupted")
    watch_p.add_argument("--pid", type=int, default=None,
                         help="watch this host process tree instead of the host")
    watch_p.add_argument("--android", action="store_true",
                         help="watch the modded app on a connected device via adb")
    watch_p.add_argument("--pkg", default=ANDROID_PKG,
                         help="android package to watch (default %s)" % ANDROID_PKG)
    watch_p.add_argument("--interval", type=float, default=DEFAULT_INTERVAL,
                         help="seconds between samples (default " + str(int(DEFAULT_INTERVAL)) + ")")
    watch_p.add_argument("--warn", type=float, default=DEFAULT_WARN,
                         help="host warn threshold, %% (default " + str(int(DEFAULT_WARN)) + ")")
    watch_p.add_argument("--crit", type=float, default=DEFAULT_CRIT,
                         help="host critical threshold, %% (default " + str(int(DEFAULT_CRIT)) + ")")
    watch_p.add_argument("--warn-mb", type=float, default=None,
                         help="android warn threshold in MiB PSS")
    watch_p.add_argument("--crit-mb", type=float, default=None,
                         help="android critical threshold in MiB PSS")
    watch_p.add_argument("--once", action="store_true", help="one sample then exit")
    watch_p.add_argument("--log", default=None, help="also append to this log file")

    clean_p = sub.add_parser("clean", help="reclaim project-owned caches")
    clean_p.add_argument("--yes", action="store_true",
                         help="actually delete (default is dry-run)")
    clean_p.add_argument("--log", default=None, help="also append to this log file")
    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    log = Log(getattr(args, "log", None))
    try:
        if args.command == "clean":
            return clean(dry_run=not args.yes, log=log)
        return watch(args, log)
    finally:
        log.close()


if __name__ == "__main__":
    raise SystemExit(main())