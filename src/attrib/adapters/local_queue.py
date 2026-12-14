"""Durable queue, DLQ and delivery log on SQLite (WAL). Local and single-box mode.

Same semantics as the Pub/Sub setup in production: fan-out to one subscription per destination,
lease (ack deadline), exponential backoff with jitter, max attempts, then dead letter.
"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from attrib.domain.events import EnrichedEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  subscription TEXT NOT NULL,
  body BLOB NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  visible_at REAL NOT NULL,
  created_at REAL NOT NULL,
  last_error TEXT
);
CREATE INDEX IF NOT EXISTS messages_ready ON messages (subscription, visible_at);
CREATE TABLE IF NOT EXISTS dead_letters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  subscription TEXT NOT NULL,
  body BLOB NOT NULL,
  attempts INTEGER NOT NULL,
  error TEXT,
  failed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
  destination TEXT NOT NULL,
  event_id TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('claimed', 'sent')),
  updated_at REAL NOT NULL,
  PRIMARY KEY (destination, event_id)
);
"""


@dataclass(frozen=True, slots=True)
class Leased:
    id: int
    subscription: str
    body: bytes
    attempts: int


class LocalQueue:
    def __init__(
        self,
        path: Path,
        subscriptions: Sequence[str],
        *,
        max_attempts: int = 5,
        lease_seconds: float = 60.0,
        backoff_base: float = 10.0,
        backoff_max: float = 600.0,
        claim_ttl_seconds: float = 300.0,
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=30)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        self._lock = threading.Lock()
        self.subscriptions = tuple(subscriptions)
        self.max_attempts = max_attempts
        self.lease_seconds = lease_seconds
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self.claim_ttl = claim_ttl_seconds
        self._now = time.time

    # EventQueue
    def publish(self, events: Sequence[EnrichedEvent]) -> None:
        now = self._now()
        rows = [(sub, e.model_dump_json().encode(), now, now) for e in events for sub in self.subscriptions]
        with self._lock:
            self._db.executemany(
                "INSERT INTO messages (subscription, body, visible_at, created_at) VALUES (?, ?, ?, ?)", rows
            )

    # Consumer side
    def pull(self, subscription: str, max_messages: int = 100) -> list[Leased]:
        now = self._now()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                rows = self._db.execute(
                    "SELECT id, body, attempts FROM messages WHERE subscription = ? AND visible_at <= ? ORDER BY id LIMIT ?",
                    (subscription, now, max_messages),
                ).fetchall()
                self._db.executemany(
                    "UPDATE messages SET visible_at = ? WHERE id = ?",
                    [(now + self.lease_seconds, r[0]) for r in rows],
                )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return [Leased(r[0], subscription, r[1], r[2]) for r in rows]

    def ack(self, message_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM messages WHERE id = ?", (message_id,))

    def backoff(self, attempts: int) -> float:
        """Equal jitter: random between half and all of min(max, base * 2^attempts)."""
        cap = min(self.backoff_max, self.backoff_base * (2**attempts))
        return random.uniform(cap / 2, cap)  # noqa: S311 - jitter, not security

    def nack(self, msg: Leased, error: str) -> bool:
        """Schedules a retry. Returns True if the message went to the DLQ instead."""
        attempts = msg.attempts + 1
        now = self._now()
        with self._lock:
            if attempts >= self.max_attempts:
                self._db.execute("BEGIN IMMEDIATE")
                self._db.execute(
                    "INSERT INTO dead_letters (subscription, body, attempts, error, failed_at) VALUES (?, ?, ?, ?, ?)",
                    (msg.subscription, msg.body, attempts, error[:1000], now),
                )
                self._db.execute("DELETE FROM messages WHERE id = ?", (msg.id,))
                self._db.execute("COMMIT")
                return True
            self._db.execute(
                "UPDATE messages SET attempts = ?, visible_at = ?, last_error = ? WHERE id = ?",
                (attempts, now + self.backoff(attempts), error[:1000], msg.id),
            )
        return False

    def depth(self, subscription: str) -> int:
        with self._lock:
            row = self._db.execute("SELECT count(*) FROM messages WHERE subscription = ?", (subscription,)).fetchone()
        return int(row[0])

    # DeadLetterSink
    def dead_letter(self, destination: str, body: bytes, error: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO dead_letters (subscription, body, attempts, error, failed_at) VALUES (?, ?, 0, ?, ?)",
                (destination, body, error[:1000], self._now()),
            )

    def dead_letters(self, subscription: str | None = None) -> list[tuple[int, str, str]]:
        sql = "SELECT id, subscription, coalesce(error, '') FROM dead_letters"
        args: tuple[str, ...] = ()
        if subscription:
            sql += " WHERE subscription = ?"
            args = (subscription,)
        with self._lock:
            return [(r[0], r[1], r[2]) for r in self._db.execute(sql + " ORDER BY id", args)]

    def requeue_dead(self, subscription: str | None = None) -> int:
        now = self._now()
        where, args = ("WHERE subscription = ?", (subscription,)) if subscription else ("", ())
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute(
                f"INSERT INTO messages (subscription, body, visible_at, created_at) SELECT subscription, body, ?, ? FROM dead_letters {where}",  # noqa: S608 - fixed clause
                (now, now, *args),
            )
            n = self._db.execute(f"DELETE FROM dead_letters {where}", args).rowcount  # noqa: S608
            self._db.execute("COMMIT")
        return int(n)

    # DeliveryLog
    def claim(self, destination: str, event_id: str) -> bool:
        now = self._now()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute(
                "SELECT state, updated_at FROM deliveries WHERE destination = ? AND event_id = ?",
                (destination, event_id),
            ).fetchone()
            if row is not None and (row[0] == "sent" or now - row[1] < self.claim_ttl):
                self._db.execute("COMMIT")
                return False
            self._db.execute(
                "INSERT OR REPLACE INTO deliveries (destination, event_id, state, updated_at) VALUES (?, ?, 'claimed', ?)",
                (destination, event_id, now),
            )
            self._db.execute("COMMIT")
        return True

    def mark_sent(self, destination: str, event_id: str) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE deliveries SET state = 'sent', updated_at = ? WHERE destination = ? AND event_id = ?",
                (self._now(), destination, event_id),
            )

    def release(self, destination: str, event_id: str) -> None:
        with self._lock:
            self._db.execute(
                "DELETE FROM deliveries WHERE destination = ? AND event_id = ? AND state = 'claimed'",
                (destination, event_id),
            )

    def purge_deliveries(self, older_than_seconds: float) -> int:
        with self._lock:
            cur = self._db.execute("DELETE FROM deliveries WHERE updated_at < ?", (self._now() - older_than_seconds,))
        return int(cur.rowcount)

    def close(self) -> None:
        self._db.close()
