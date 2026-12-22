"""Local article storage for a working feed during Supabase write outages."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from headlines import unpack_summary


CACHE_PATH = Path(__file__).resolve().parent / ".local-feed.sqlite3"


def ensure_schema(database: sqlite3.Connection) -> None:
    database.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            url TEXT PRIMARY KEY,
            channel TEXT NOT NULL,
            published REAL NOT NULL,
            seen REAL NOT NULL,
            payload TEXT NOT NULL,
            synced INTEGER NOT NULL DEFAULT 0
        )
    """)
    if "synced" not in {column[1] for column in database.execute("PRAGMA table_info(articles)")}:
        database.execute("ALTER TABLE articles ADD COLUMN synced INTEGER NOT NULL DEFAULT 0")
    database.execute("CREATE INDEX IF NOT EXISTS by_channel_time ON articles(channel, published DESC)")


def save_articles(items: list[dict]) -> int:
    if not items:
        return 0
    seen = datetime.now(timezone.utc).timestamp()
    with closing(sqlite3.connect(CACHE_PATH, timeout=10)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        ensure_schema(database)
        database.executemany("""
            INSERT INTO articles (url, channel, published, seen, payload) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                channel = excluded.channel,
                published = excluded.published,
                seen = excluded.seen,
                payload = excluded.payload,
                synced = CASE WHEN articles.payload = excluded.payload THEN articles.synced ELSE 0 END
            WHERE excluded.published >= articles.published
        """, [
            (
                item["url"], item["channel_name"],
                datetime.fromisoformat(item["published_at"]).timestamp(),
                seen, json.dumps(item, ensure_ascii=False),
            )
            for item in items
        ])
    return len(items)


def pending_articles() -> list[tuple[str, str, str]]:
    """Return channel, URL, and the exact local payload awaiting upload."""
    if not CACHE_PATH.is_file():
        return []
    with closing(sqlite3.connect(CACHE_PATH, timeout=10)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        ensure_schema(database)
        return database.execute(
            "SELECT channel, url, payload FROM articles WHERE synced = 0 ORDER BY published DESC, url"
        ).fetchall()


def mark_synced(items: list[tuple[str, str]]) -> None:
    with closing(sqlite3.connect(CACHE_PATH, timeout=10)) as database, database:
        database.executemany("UPDATE articles SET synced = 1 WHERE url = ? AND payload = ?", items)


def pending_count() -> int:
    if not CACHE_PATH.is_file():
        return 0
    with closing(sqlite3.connect(CACHE_PATH, timeout=5)) as database:
        if "synced" not in {column[1] for column in database.execute("PRAGMA table_info(articles)")}:
            return database.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        return database.execute("SELECT COUNT(*) FROM articles WHERE synced = 0").fetchone()[0]


def load_articles(limit: int, channels: tuple[str, ...]) -> list[dict]:
    if not channels or not CACHE_PATH.is_file():
        return []
    placeholders = ",".join("?" for _ in channels)
    with closing(sqlite3.connect(CACHE_PATH, timeout=5)) as database:
        records = database.execute(
            f"""SELECT rowid, payload FROM articles WHERE channel IN ({placeholders})
                ORDER BY published DESC, url ASC LIMIT ?""",
            (*channels, limit),
        ).fetchall()
    return [
        {**json.loads(payload), "id": f"local:{row_id}", "_local_only": True}
        for row_id, payload in records
    ]


def last_collection() -> datetime | None:
    if not CACHE_PATH.is_file():
        return None
    with closing(sqlite3.connect(CACHE_PATH, timeout=5)) as database:
        value = database.execute("SELECT MAX(seen) FROM articles").fetchone()[0]
    return datetime.fromtimestamp(value, timezone.utc) if value is not None else None


def merge_articles(remote: list[dict], local: list[dict], limit: int) -> list[dict]:
    def publication_time(row):
        try:
            parsed = datetime.fromisoformat(str(row.get("published_at")))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp()
        except (ValueError, OverflowError, OSError):
            return float("-inf")

    merged = {row.get("url") or f"id:{row['id']}": row for row in remote}
    for row in local:
        stored = merged.get(row["url"])
        if stored is None:
            merged[row["url"]] = row
            continue
        incoming_time, stored_time = publication_time(row), publication_time(stored)
        if incoming_time == stored_time:
            _, _, local_excerpt = unpack_summary(row.get("summary"))
            _, _, saved_excerpt = unpack_summary(stored.get("summary"))
            if len(local_excerpt) < len(saved_excerpt):
                continue
        if incoming_time >= stored_time:
            merged[row["url"]] = {**row, "id": stored["id"], "_local_only": False}
    return sorted(merged.values(), key=lambda row: (-publication_time(row), row.get("url") or row["id"]))[:limit]
