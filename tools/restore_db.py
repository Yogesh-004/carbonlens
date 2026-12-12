"""Restore a CarbonLens SQLite backup to a target path (safe, verified).

Usage:
  python -m tools.restore_db --from backups/carbonlens-YYYYMMDD-HHMMSS.db \
      --to backend/carbonlens.db [--force]

Refuses to overwrite an existing target unless --force is given. The restore
is written via the SQLite online backup API to a temporary file, integrity
checked, then atomically renamed into place. Stop the backend first.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path


def restore_database(source: Path, target: Path, force: bool = False) -> Path:
    source, target = Path(source), Path(target)
    if not source.exists():
        raise SystemExit(f"Backup not found: {source}")
    if target.exists() and not force:
        raise SystemExit(f"Target already exists (use --force to replace): {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".restore-tmp")
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(source)
    try:
        dst = sqlite3.connect(tmp)
        try:
            with dst:
                src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    check = sqlite3.connect(tmp)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if result != "ok":
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"Restore integrity check failed: {result}")
    shutil.move(str(tmp), str(target))
    print(f"Restored: {target} (integrity ok)")
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Restore a CarbonLens SQLite backup.")
    parser.add_argument("--from", dest="source", required=True)
    parser.add_argument("--to", dest="target", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    restore_database(Path(args.source), Path(args.target), force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
