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
              CREATE TABLE IF NOT EXISTS grok_log (
                turn TEXT PRIMARY KEY, profile TEXT, ts INTEGER NOT NULL, model TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', ms INTEGER, voice_timeout INTEGER NOT NULL DEFAULT 0,
                http_status INTEGER, response_id TEXT, input_tokens INTEGER, output_tokens INTEGER,
                total_tokens INTEGER, cached_tokens INTEGER, prompt TEXT, utterance TEXT, output TEXT
              );
              CREATE INDEX IF NOT EXISTS provider_day ON provider_calls(day);
              CREATE INDEX IF NOT EXISTS facts_ts ON facts(ts);
              CREATE INDEX IF NOT EXISTS transcript_ts ON transcript(ts);
              CREATE INDEX IF NOT EXISTS grok_log_ts ON grok_log(ts DESC);
              CREATE INDEX IF NOT EXISTS grok_log_profile ON grok_log(profile);
            """)
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                row = db.execute("SELECT body FROM settings WHERE id=1").fetchone()
                if row:
                    saved = json.loads(row[0])
                    if saved.get("name") == "Мой помощник":
                        saved["name"] = DEFAULTS["name"]
                        db.execute("UPDATE settings SET body=? WHERE id=1", (json.dumps(saved, ensure_ascii=False),))
                db.execute("PRAGMA user_version=1")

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

    @staticmethod
    def read_settings(db):
        row = db.execute("SELECT body FROM settings WHERE id=1").fetchone()
        return DEFAULTS | (json.loads(row[0]) if row else {})

    def settings(self):
        with self.db() as db:
            return self.read_settings(db)

    def save_settings(self, data):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            data = self.read_settings(db) | data
            db.execute("INSERT INTO settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                       (json.dumps(data, ensure_ascii=False),))
            if not (data["capture_payloads"] and data["transcripts"]):
                db.execute("UPDATE grok_log SET prompt=NULL, utterance=NULL, output=NULL WHERE prompt IS NOT NULL")
            return data

    @staticmethod
    def cutoff(days):
        return int(time.time()) - days * 86400

    def prune(self, days):
        cutoff = self.cutoff(days)
        with self.db() as db:
            db.execute("DELETE FROM facts WHERE ts < ?", (cutoff,))
            db.execute("DELETE FROM transcript WHERE ts < ?", (cutoff,))
            db.execute("DELETE FROM grok_log WHERE ts < ?", (cutoff,))
            db.execute("UPDATE grok_log SET prompt=NULL, utterance=NULL, output=NULL WHERE prompt IS NOT NULL AND ts < ?",
                       (self.cutoff(min(days, 7)),))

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
            db.execute("BEGIN IMMEDIATE")
            if not self.read_settings(db)["transcripts"]:
                return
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
            db.execute("DELETE FROM grok_log WHERE profile=?", (profile,))

    def export_profile(self, profile, days):
        with self.db() as db:
            params = (profile, self.cutoff(days))
            return {"profile": profile, "facts": [dict(r) for r in db.execute(
                        "SELECT ts,text FROM facts WHERE profile=? AND ts>=? ORDER BY ts", params)],
                    "dialogues": [{"ts": r[0], "phrase": r[1], "reply": json.loads(r[2])} for r in db.execute(
                        "SELECT ts,phrase,reply FROM transcript WHERE profile=? AND ts>=? ORDER BY ts,rowid", params)],
                    "model_calls": [self.present_call(dict(r), days) for r in db.execute(
                        "SELECT * FROM grok_log WHERE profile=? AND ts>=? ORDER BY ts,rowid", params)]}

    def recent_messages(self, days, profile=None, page=1):
        with self.db() as db:
            return [{**dict(row), "reply": json.loads(row["reply"])} for row in db.execute(
                "SELECT profile,turn,ts,phrase,reply FROM transcript "
                "WHERE ts>=? AND (? IS NULL OR profile=?) ORDER BY ts DESC,rowid DESC LIMIT 51 OFFSET ?",
                (self.cutoff(days), profile, profile, 50 * (page - 1)))]

    def recent_calls(self, days, profile=None, page=1):
        with self.db() as db:
            return [dict(row) for row in db.execute(
                "SELECT turn,profile,ts,model,status,ms,voice_timeout,http_status,total_tokens,input_tokens,"
                "output_tokens,cached_tokens FROM grok_log WHERE ts>=? AND (? IS NULL OR profile=?) "
                "ORDER BY ts DESC,rowid DESC LIMIT 51 OFFSET ?", (self.cutoff(days), profile, profile, 50 * (page - 1)))]

    def present_call(self, item, days):
        if item["ts"] < self.cutoff(min(days, 7)):
            for key in ("prompt", "utterance", "output"):
                item[key] = None
        return item

    def get_call(self, turn, days):
        with self.db() as db:
            row = db.execute("SELECT * FROM grok_log WHERE turn=? AND ts>=?", (turn, self.cutoff(days))).fetchone()
        return self.present_call(dict(row), days) if row else None

    def profiles(self, days):
        cutoff = self.cutoff(days)
        with self.db() as db:
            return [dict(row) for row in db.execute("""
                SELECT profile, sum(facts) AS facts, sum(turns) AS turns, sum(calls) AS calls, max(ts) AS latest
                FROM (SELECT profile,ts,1 AS facts,0 AS turns,0 AS calls FROM facts WHERE ts>=?
                      UNION ALL SELECT profile,ts,0,1,0 FROM transcript WHERE ts>=?
                      UNION ALL SELECT profile,ts,0,0,1 FROM grok_log WHERE profile IS NOT NULL AND ts>=?)
                GROUP BY profile ORDER BY latest DESC,profile
            """, (cutoff, cutoff, cutoff))]

    @staticmethod
    def day():
        return datetime.now(timezone(timedelta(hours=3))).date().isoformat()

    def calls_today(self):
        with self.db() as db:
            return db.execute("SELECT count(*) FROM provider_calls WHERE day=?", (self.day(),)).fetchone()[0]

    def reserve_call(self, turn, limit, profile, model, prompt, utterance):
        day = self.day()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM provider_calls WHERE day<?", (day,))
            used = db.execute("SELECT count(*) FROM provider_calls WHERE day=?", (day,)).fetchone()[0]
            if used >= limit or db.execute("SELECT 1 FROM grok_log WHERE turn=?", (turn,)).fetchone():
                return False
            if not db.execute("INSERT OR IGNORE INTO provider_calls VALUES(?,?)", (turn, day)).rowcount:
                return False
            settings = self.read_settings(db)
            capture = profile is not None and settings["transcripts"] and settings["capture_payloads"]
            db.execute("INSERT INTO grok_log(turn,profile,ts,model,prompt,utterance) VALUES(?,?,?,?,?,?) "
                       "ON CONFLICT(turn) DO NOTHING",
                       (turn, profile, int(time.time()), model, prompt if capture else None,
                        utterance if capture else None))
            return True

    def voice_timeout(self, turn):
        with self.db() as db:
            db.execute("UPDATE grok_log SET voice_timeout=1 WHERE turn=?", (turn,))

    def finish_call(self, turn, ms, reply):
        with self.db() as db:
            db.execute(
                "UPDATE grok_log SET status=?, ms=?, http_status=?, response_id=?, input_tokens=?, output_tokens=?, "
                "total_tokens=?, cached_tokens=?, output=CASE WHEN prompt IS NOT NULL THEN ? END WHERE turn=?",
                (reply.status, ms, reply.http_status, reply.response_id, reply.input_tokens, reply.output_tokens,
                 reply.total_tokens, reply.cached_tokens, reply.text, turn))
