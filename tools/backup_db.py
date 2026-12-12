"""Safe SQLite backup using the online backup API (no file copying mid-write).

Usage:
  python -m tools.backup_db [--source PATH] [--dest-dir DIR]

Writes backups/carbonlens-YYYYMMDD-HHMMSS.db next to the repo (override with
--dest-dir), verifies integrity, and prints counts. Uploaded documents are
listed in the printed manifest count only; back up the uploads directory
separately (it is not copied here).
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "backend" / "carbonlens.db"
DEFAULT_DEST_DIR = ROOT / "backups"


def backup_database(source: Path, dest: Path) -> Path:
    source = Path(source)
    dest = Path(dest)
    if not source.exists():
        raise SystemExit(f"Source database not found: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(source)
    try:
        dst = sqlite3.connect(dest)
        try:
            with dst:
                src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    check = sqlite3.connect(dest)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
        tables = [r[0] for r in check.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        counts = {}
        for table in tables:
            if table.startswith("sqlite_"):
                continue
            counts[table] = check.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    finally:
        check.close()
    if result != "ok":
        dest.unlink(missing_ok=True)
        raise SystemExit(f"Backup integrity check failed: {result}")
    print(f"Backup written: {dest}")
    print(f"Integrity: {result}")
    print(f"Tables: {counts}")
    return dest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Back up the CarbonLens SQLite database safely.")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--dest-dir", default=str(DEFAULT_DEST_DIR))
    args = parser.parse_args(argv)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = Path(args.dest_dir) / f"carbonlens-{stamp}.db"
    backup_database(Path(args.source), dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
