"""Database layer. SQLite by default; PostgreSQL when DATABASE_URL is set. SQL is written once with '?' placeholders."""
import os
import re
import sqlite3
from contextlib import contextmanager

DATABASE_URL = os.getenv("DATABASE_URL", "")
IS_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))
DB_PATH = os.getenv("NEURO_DB", "data/neurolearn.db")
SERIAL = {"users", "attempts", "chats", "docs", "chunks", "topics", "affect", "classes", "qcache"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL, pw_hash TEXT NOT NULL,
  language TEXT DEFAULT 'English', xp INTEGER DEFAULT 0, streak INTEGER DEFAULT 0,
  last_active TEXT, show_on_leaderboard INTEGER DEFAULT 0, created_at TEXT,
  email_verified INTEGER DEFAULT 0, role TEXT DEFAULT 'student', consented_at TEXT, daily_goal INTEGER DEFAULT 10);
CREATE TABLE IF NOT EXISTS mastery(
  user_id INTEGER, concept TEXT, p REAL, attempts INTEGER DEFAULT 0, correct INTEGER DEFAULT 0,
  last_practiced TEXT, PRIMARY KEY(user_id, concept));
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, user_id INTEGER, concept TEXT, correct INTEGER, difficulty REAL,
  seconds REAL, mastery_after REAL, qkey TEXT, ts TEXT);
CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts(user_id, id);
CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, user_id INTEGER, role TEXT, content TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, user_id INTEGER, name TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, doc_id INTEGER, user_id INTEGER, text TEXT);
CREATE INDEX IF NOT EXISTS idx_chunks_user ON chunks(user_id);
CREATE TABLE IF NOT EXISTS affect(id INTEGER PRIMARY KEY, user_id INTEGER, state TEXT, ts TEXT);
CREATE INDEX IF NOT EXISTS idx_affect_user ON affect(user_id, ts);
CREATE TABLE IF NOT EXISTS topics(id INTEGER PRIMARY KEY, user_id INTEGER, goal TEXT, name TEXT, prereq TEXT, created_at TEXT);
CREATE INDEX IF NOT EXISTS idx_topics_user ON topics(user_id, id);
CREATE TABLE IF NOT EXISTS quizzes(id TEXT PRIMARY KEY, user_id INTEGER, payload TEXT, issued REAL);
CREATE TABLE IF NOT EXISTS classes(id INTEGER PRIMARY KEY, teacher_id INTEGER, name TEXT, code TEXT UNIQUE, created_at TEXT);
CREATE TABLE IF NOT EXISTS class_members(class_id INTEGER, user_id INTEGER, joined_at TEXT, PRIMARY KEY(class_id, user_id));
CREATE TABLE IF NOT EXISTS qcache(id INTEGER PRIMARY KEY, subject TEXT, concept TEXT, lang TEXT, label TEXT, qkey TEXT,
  payload TEXT, uses INTEGER DEFAULT 0, reports INTEGER DEFAULT 0, created_at TEXT);
CREATE INDEX IF NOT EXISTS idx_qcache ON qcache(concept, lang, label);
CREATE TABLE IF NOT EXISTS exams(id TEXT PRIMARY KEY, user_id INTEGER, subject TEXT, payload TEXT, started REAL, minutes INTEGER, finished INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS qreports(user_id INTEGER, qkey TEXT, ts TEXT, PRIMARY KEY(user_id, qkey));
"""

_pool = None


def _q(sql: str) -> str:
    return sql.replace("?", "%s")


def _get_pool():
    global _pool
    if _pool is None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        _pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=int(os.getenv("DB_POOL", "10")),
                               kwargs={"row_factory": dict_row}, open=True)
    return _pool


class _PGConn:
    def __init__(self, c):
        self.c = c

    def execute(self, sql, args=()):
        return self.c.execute(_q(sql), args)

    def executemany(self, sql, seq):
        with self.c.cursor() as cur:
            cur.executemany(_q(sql), seq)


@contextmanager
def conn():
    if IS_PG:
        with _get_pool().connection() as c:
            yield _PGConn(c)
        return
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def backend() -> str:
    return "postgresql" if IS_PG else "sqlite"


def _columns(table: str):
    if IS_PG:
        return {r["column_name"] for r in rows("SELECT column_name FROM information_schema.columns WHERE table_name=?", (table,))}
    with conn() as c:
        return {r["name"] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}


def _migrate():
    """Upgrade databases created by older versions without losing data."""
    cols = _columns("users")
    if "email_verified" not in cols:
        run("ALTER TABLE users ADD COLUMN email_verified INTEGER DEFAULT 0")
        run("UPDATE users SET email_verified=1")          # existing users are grandfathered in
    if "role" not in cols:
        run("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'student'")
    if "consented_at" not in cols:
        run("ALTER TABLE users ADD COLUMN consented_at TEXT")
    if "daily_goal" not in cols:
        run("ALTER TABLE users ADD COLUMN daily_goal INTEGER DEFAULT 10")


def init():
    if IS_PG:
        schema = SCHEMA.replace("id INTEGER PRIMARY KEY", "id BIGSERIAL PRIMARY KEY").replace(" REAL", " DOUBLE PRECISION")
        with _get_pool().connection() as c:
            for st in [s.strip() for s in schema.split(";") if s.strip()]:
                c.execute(st)
    else:
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
        with conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
    _migrate()


def rows(sql, args=()):
    if IS_PG:
        with _get_pool().connection() as c:
            return [dict(r) for r in c.execute(_q(sql), args).fetchall()]
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(sql, args=()):
    if IS_PG:
        with _get_pool().connection() as c:
            r = c.execute(_q(sql), args).fetchone()
            return dict(r) if r else None
    with conn() as c:
        r = c.execute(sql, args).fetchone()
        return dict(r) if r else None


def run(sql, args=()):
    if IS_PG:
        m = re.match(r"\s*INSERT INTO (\w+)", sql, re.I)
        ret = bool(m and m.group(1).lower() in SERIAL)
        with _get_pool().connection() as c:
            cur = c.execute(_q(sql) + (" RETURNING id" if ret else ""), args)
            return cur.fetchone()["id"] if ret else None
    with conn() as c:
        return c.execute(sql, args).lastrowid
