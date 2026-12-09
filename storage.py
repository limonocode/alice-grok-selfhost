"""Local SQLite storage. No raw Yandex identifier enters the database."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import time

from settings import DEFAULTS


class Storage:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
              CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS facts (profile TEXT NOT NULL, text TEXT NOT NULL, ts INTEGER NOT NULL,
                                                PRIMARY KEY(profile,text));
              CREATE TABLE IF NOT EXISTS transcript (profile TEXT NOT NULL, turn TEXT NOT NULL, ts INTEGER NOT NULL,
                                                      phrase TEXT NOT NULL, reply TEXT NOT NULL,
                                                      PRIMARY KEY(profile,turn));
              CREATE TABLE IF NOT EXISTS provider_calls (turn TEXT PRIMARY KEY, day TEXT NOT NULL);
              CREATE INDEX IF NOT EXISTS provider_day ON provider_calls(day);
              CREATE INDEX IF NOT EXISTS facts_ts ON facts(ts);
              CREATE INDEX IF NOT EXISTS transcript_ts ON transcript(ts);
            """)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=1)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA secure_delete=ON")
            with conn:
                yield conn
        finally:
            conn.close()

    def settings(self):
        with self.db() as db:
            row = db.execute("SELECT body FROM settings WHERE id=1").fetchone()
        return DEFAULTS | (json.loads(row[0]) if row else {})

    def save_settings(self, data):
        with self.db() as db:
            db.execute("INSERT INTO settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                       (json.dumps(data, ensure_ascii=False),))

    @staticmethod
    def cutoff(days):
        return int(time.time()) - days * 86400

    def prune(self, days):
        cutoff = self.cutoff(days)
        with self.db() as db:
            db.execute("DELETE FROM facts WHERE ts < ?", (cutoff,))
            db.execute("DELETE FROM transcript WHERE ts < ?", (cutoff,))

    def remember(self, profile, text):
        with self.db() as db:
            db.execute("INSERT INTO facts VALUES(?,?,?) ON CONFLICT(profile,text) DO UPDATE SET ts=excluded.ts",
                       (profile, text, int(time.time())))
            db.execute("DELETE FROM facts WHERE profile=? AND rowid NOT IN "
                       "(SELECT rowid FROM facts WHERE profile=? ORDER BY ts DESC,rowid DESC LIMIT 32)", (profile, profile))

    def facts(self, profile, days):
        with self.db() as db:
            return [r[0] for r in db.execute("SELECT text FROM facts WHERE profile=? AND ts>=? "
                       "ORDER BY ts DESC,rowid DESC LIMIT 8", (profile, self.cutoff(days)))]

    def log(self, profile, turn, phrase, reply):
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO transcript VALUES(?,?,?,?,?)",
                       (profile, turn, int(time.time()), phrase, reply))
            db.execute("DELETE FROM transcript WHERE profile=? AND rowid NOT IN "
                       "(SELECT rowid FROM transcript WHERE profile=? ORDER BY ts DESC,rowid DESC LIMIT 200)",
                       (profile, profile))

    def replay(self, profile, turn, days):
        with self.db() as db:
            row = db.execute("SELECT reply FROM transcript WHERE profile=? AND turn=? AND ts>=?",
                             (profile, turn, self.cutoff(days))).fetchone()
        return json.loads(row[0]) if row else None

    def delete_profile(self, profile):
        with self.db() as db:
            db.execute("DELETE FROM facts WHERE profile=?", (profile,))
            db.execute("DELETE FROM transcript WHERE profile=?", (profile,))

    def export_profile(self, profile, days):
        with self.db() as db:
            params = (profile, self.cutoff(days))
            return {"profile": profile, "facts": [dict(r) for r in db.execute(
                        "SELECT ts,text FROM facts WHERE profile=? AND ts>=? ORDER BY ts", params)],
                    "dialogues": [{"ts": r[0], "phrase": r[1], "reply": json.loads(r[2])} for r in db.execute(
                        "SELECT ts,phrase,reply FROM transcript WHERE profile=? AND ts>=? ORDER BY ts,rowid", params)]}

    def profiles(self, days):
        cutoff = self.cutoff(days)
        with self.db() as db:
            return [dict(row) for row in db.execute("""
                SELECT profile, sum(is_fact) AS facts, count(*)-sum(is_fact) AS turns, max(ts) AS latest
                FROM (SELECT profile,ts,1 AS is_fact FROM facts WHERE ts>=?
                      UNION ALL SELECT profile,ts,0 FROM transcript WHERE ts>=?)
                GROUP BY profile ORDER BY latest DESC,profile
            """, (cutoff, cutoff))]

    @staticmethod
    def day():
        return datetime.now(timezone(timedelta(hours=3))).date().isoformat()

    def calls_today(self):
        with self.db() as db:
            return db.execute("SELECT count(*) FROM provider_calls WHERE day=?", (self.day(),)).fetchone()[0]

    def reserve_call(self, turn, limit):
        day = self.day()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM provider_calls WHERE day<?", (day,))
            used = db.execute("SELECT count(*) FROM provider_calls WHERE day=?", (day,)).fetchone()[0]
            return used < limit and bool(db.execute("INSERT OR IGNORE INTO provider_calls VALUES(?,?)", (turn, day)).rowcount)
