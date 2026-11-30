"""Caller sessions and upload links, persisted in SQLite as JSON.
Progress is saved after every answer, so a dropped call resumes cleanly."""

import json
import os
import secrets
import sqlite3
import threading
import time

DB_PATH = os.getenv("MALA_DB", "mala.db")
UPLOAD_DIR = os.getenv("MALA_UPLOAD_DIR", "uploads")
LINK_TTL = 24 * 3600
_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.execute("CREATE TABLE IF NOT EXISTS sessions (phone TEXT PRIMARY KEY, data TEXT, updated REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS links (token TEXT PRIMARY KEY, phone TEXT, doc TEXT, kind TEXT, "
              "expires REAL, used INTEGER DEFAULT 0)")
    return c


def new_session(phone: str) -> dict:
    return {"phone": phone, "lang": None, "stage": "lang", "sub": None, "profile": {}, "asked": [],
            "eligible": [], "scheme": None, "form": {}, "field_i": 0, "pending": None, "chunks": [],
            "retries": 0, "silences": 0, "docs": {}, "doc_i": 0, "wait_turns": 0, "fix_field": None,
            "applications": [], "callbacks": 0, "done": False, "calls": 0}


def load(phone: str) -> dict:
    with _lock, _conn() as c:
        row = c.execute("SELECT data FROM sessions WHERE phone=?", (phone,)).fetchone()
    return json.loads(row[0]) if row else new_session(phone)


def save(session: dict) -> None:
    with _lock, _conn() as c:
        c.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?)",
                  (session["phone"], json.dumps(session, ensure_ascii=False), time.time()))


def all_sessions() -> list[dict]:
    with _lock, _conn() as c:
        return [json.loads(r[0]) for r in c.execute("SELECT data FROM sessions ORDER BY updated DESC")]


def create_link(phone: str, doc: str, kind: str = "upload") -> str:
    token = secrets.token_urlsafe(12)
    with _lock, _conn() as c:
        c.execute("INSERT INTO links (token, phone, doc, kind, expires) VALUES (?,?,?,?,?)",
                  (token, phone, doc, kind, time.time() + LINK_TTL))
    return token


def get_link(token: str) -> dict | None:
    with _lock, _conn() as c:
        row = c.execute("SELECT phone, doc, kind, expires, used FROM links WHERE token=?", (token,)).fetchone()
    if not row:
        return None
    phone, doc, kind, expires, used = row
    if time.time() > expires or (kind == "upload" and used):
        return None
    return {"phone": phone, "doc": doc, "kind": kind}


def mark_used(token: str) -> None:
    with _lock, _conn() as c:
        c.execute("UPDATE links SET used=1 WHERE token=?", (token,))
