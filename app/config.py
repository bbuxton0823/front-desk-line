"""Where the app keeps its settings.

Everything is saved from the setup screen into a small database file, so
nobody has to edit a settings file. Environment variables with the same
names still work and are used when the setup screen hasn't saved a value.
"""
import hashlib
import os
import secrets
import sqlite3
import time
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DATA_DIR / "frontdesk.db", timeout=10)
    con.row_factory = sqlite3.Row
    return con


with db() as _c:
    _c.executescript(
        """
        CREATE TABLE IF NOT EXISTS calls(
          sid TEXT PRIMARY KEY, direction TEXT, number TEXT, started_at TEXT, ended INTEGER DEFAULT 0,
          outcome TEXT, duration INTEGER DEFAULT 0,
          recording TEXT DEFAULT '', transcript TEXT DEFAULT '', summary TEXT DEFAULT '',
          details TEXT DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS followups(
          id INTEGER PRIMARY KEY AUTOINCREMENT, call_sid TEXT, number TEXT, note TEXT,
          created_at TEXT, done INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, expires INTEGER);
        """
    )
    for _k, _v in {"cell": os.getenv("OWNER_CELL", ""), "announce": "1", "assistant": "0"}.items():
        _c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (_k, _v))


def setting(key: str) -> str:
    with db() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row and row["value"] else ""


def set_setting(key: str, value: str) -> None:
    with db() as c:
        c.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, value))


def conf(name: str) -> str:
    """A value saved from the setup screen, else the environment variable of the same name."""
    return setting(name.lower()) or os.getenv(name.upper(), "")


# ---------------------------------------------------------------- password ---
def _hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def has_password() -> bool:
    return bool(os.getenv("DASHBOARD_PASSWORD") or setting("password_hash"))


def set_password(password: str) -> None:
    salt = secrets.token_hex(16)
    set_setting("password_hash", f"{salt}${_hash(password, salt)}")


def check_password(password: str) -> bool:
    env = os.getenv("DASHBOARD_PASSWORD", "")
    if env:
        return secrets.compare_digest(password.encode(), env.encode())
    stored = setting("password_hash")
    if "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    return secrets.compare_digest(_hash(password, salt), digest)


# ---------------------------------------------------------------- sign-in ---
SESSION_DAYS = 30


def new_session() -> str:
    """Start a signed-in session and return its token (kept in the browser as a cookie)."""
    token = secrets.token_urlsafe(32)
    expires = int(time.time()) + SESSION_DAYS * 86400
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))
        c.execute("INSERT INTO sessions(token_hash, expires) VALUES(?, ?)",
                  (hashlib.sha256(token.encode()).hexdigest(), expires))
    return token


def valid_session(token: str) -> bool:
    if not token:
        return False
    with db() as c:
        row = c.execute("SELECT expires FROM sessions WHERE token_hash=?",
                        (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    return bool(row) and row["expires"] > time.time()


def end_session(token: str) -> None:
    with db() as c:
        c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256((token or "").encode()).hexdigest(),))


def webhook_token() -> str:
    """The secret on the end of every address the phone company calls. Made once, then kept."""
    token = conf("WEBHOOK_TOKEN")
    if not token:
        token = secrets.token_urlsafe(32)
        set_setting("webhook_token", token)
    return token
