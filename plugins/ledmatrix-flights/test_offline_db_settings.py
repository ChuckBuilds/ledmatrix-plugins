#!/usr/bin/env python3
"""Regression test: the offline aircraft database honours its two settings.

offline_database_auto_update and offline_database_update_interval_days were
stored by the manager and never passed on: AircraftDatabase always re-downloaded
on a fixed 30-day schedule. Now the interval sets the age that triggers a
download, and auto-update off keeps an existing database however old (a
missing or empty one is still downloaded, since lookups need it).

No network: update_database is replaced before each database is built.
"""

import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import aircraft_database  # noqa: E402
from aircraft_database import AircraftDatabase  # noqa: E402


def _build(tmp, age_days, rows=1, **kwargs):
    calls = []
    original = AircraftDatabase.update_database
    AircraftDatabase.update_database = lambda self, force=False: calls.append(force) or True
    try:
        # Lay down a database of the given age before the real constructor runs.
        probe = AircraftDatabase.__new__(AircraftDatabase)
        probe.cache_dir = Path(tmp) / "aircraft_db"
        probe.cache_dir.mkdir(parents=True, exist_ok=True)
        probe.db_path = probe.cache_dir / "aircraft.db"
        probe._init_database()
        conn = sqlite3.connect(probe.db_path)
        conn.execute("DELETE FROM aircraft")
        for i in range(rows):
            conn.execute("INSERT INTO aircraft (icao24) VALUES (?)", (f"a{i}",))
        conn.commit()
        conn.close()
        stamp = probe.cache_dir / "last_update.txt"
        stamp.write_text("x")
        old = time.time() - age_days * 86400
        os.utime(stamp, (old, old))
        AircraftDatabase(tmp, **kwargs)
    finally:
        AircraftDatabase.update_database = original
    return bool(calls)


def check(name, got, want):
    ok = got == want
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: downloaded={got}")
    return ok


def main():
    aircraft_database.logger.disabled = True
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        results.append(check("40 days old, default 30-day interval", _build(tmp, 40), True))
    with tempfile.TemporaryDirectory() as tmp:
        results.append(check("40 days old, 60-day interval",
                             _build(tmp, 40, refresh_interval_days=60), False))
    with tempfile.TemporaryDirectory() as tmp:
        results.append(check("10 days old, 7-day interval",
                             _build(tmp, 10, refresh_interval_days=7), True))
    with tempfile.TemporaryDirectory() as tmp:
        results.append(check("400 days old, auto-update off",
                             _build(tmp, 400, auto_update=False), False))
    with tempfile.TemporaryDirectory() as tmp:
        results.append(check("empty database, auto-update off",
                             _build(tmp, 1, rows=0, auto_update=False), True))

    src = open(os.path.join(HERE, "manager.py"), encoding="utf-8").read()
    wired = ("refresh_interval_days=self.offline_db_update_interval_days" in src
             and "auto_update=self.offline_db_auto_update" in src)
    print(f"  [{'PASS' if wired else 'FAIL'}] manager passes both settings to AircraftDatabase")
    results.append(wired)

    if all(results):
        print("All tests passed.")
        return 0
    print(f"{results.count(False)} test(s) failed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
