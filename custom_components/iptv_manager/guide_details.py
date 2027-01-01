"""Program details (description, episode, categories, "new") from a full guide, kept in
SQLite (parsed by epg.details_of). No Home Assistant imports.

A full guide has ~190,000 programmes; their descriptions would take tens of MB of memory.
So the guide download writes them to a small SQLite file per playlist (in Home
Assistant's cache folder) and the guide's pop-up looks one up when it opens. Titles and
times stay in the in-memory Guide (epg.py).
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import sqlite3
from typing import Any

BATCH = 2000          # rows per insert


class DetailsWriter:
    """Writes one guide download's details to `<path>.new`; close() swaps it in, so the
    old file keeps answering until the new one is complete. Not thread safe: the reader
    calls it from one executor job at a time."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.tmp = self.path.with_name(self.path.name + ".new")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            self.tmp.unlink()
        self._db = sqlite3.connect(self.tmp, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=OFF")
        self._db.execute("PRAGMA synchronous=OFF")
        self._db.execute(
            "CREATE TABLE details (channel TEXT NOT NULL, start INTEGER NOT NULL, descr TEXT,"
            " subtitle TEXT, episode TEXT, category TEXT, new INTEGER, PRIMARY KEY (channel, start))"
            " WITHOUT ROWID"
        )
        self._rows: list[tuple[Any, ...]] = []
        self.count = 0

    def add(self, channel: str, start: float, details: tuple[str, str, str, str, int]) -> None:
        self._rows.append((channel, int(start), *details))
        if len(self._rows) >= BATCH:
            self._flush()

    def _flush(self) -> None:
        if self._rows:
            # The first file / first entry wins for a programme listed twice.
            self._db.executemany("INSERT OR IGNORE INTO details VALUES (?, ?, ?, ?, ?, ?, ?)", self._rows)
            self.count += len(self._rows)
            self._rows = []

    def close(self) -> None:
        self._flush()
        self._db.commit()
        self._db.close()
        os.replace(self.tmp, self.path)

    def abort(self) -> None:
        with contextlib.suppress(Exception):
            self._db.close()
        with contextlib.suppress(FileNotFoundError):
            self.tmp.unlink()


def lookup(path: Path, channel: str, start: float) -> dict[str, Any] | None:
    """The details of one programme, or None (no file, or nothing for it)."""
    path = Path(path)
    if not path.exists():
        return None
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    try:
        row = db.execute(
            "SELECT descr, subtitle, episode, category, new FROM details WHERE channel = ? AND start = ?",
            (channel, int(start)),
        ).fetchone()
    except sqlite3.DatabaseError:
        return None
    finally:
        db.close()
    if row is None:
        return None
    desc, subtitle, episode, category, new = row
    return {
        "desc": desc or "",
        "subtitle": subtitle or "",
        "episode": episode or "",
        "category": category or "",
        "new": bool(new),
    }


def remove(path: Path) -> None:
    for p in (Path(path), Path(path).with_name(Path(path).name + ".new")):
        with contextlib.suppress(FileNotFoundError):
            p.unlink()
