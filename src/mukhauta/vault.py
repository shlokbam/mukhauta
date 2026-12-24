"""Real values on disk, encrypted with one key per user.

vault.db  encrypted values and the safe log. Can be backed up.
keys.db   one key per user, locked with the master key. Must never be backed
          up: destroying a user's key is what makes delete work.
"""
import base64
import binascii
import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .types import now

_KEYS_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS users (who BLOB PRIMARY KEY, ref TEXT NOT NULL UNIQUE, locked_key BLOB NOT NULL);
"""
_VAULT_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    ref TEXT NOT NULL, chat BLOB NOT NULL, label TEXT NOT NULL, type TEXT NOT NULL,
    fingerprint BLOB NOT NULL, value BLOB NOT NULL, added TEXT NOT NULL,
    PRIMARY KEY (ref, chat, label), UNIQUE (ref, chat, fingerprint));
CREATE TABLE IF NOT EXISTS counts (
    ref TEXT NOT NULL, chat BLOB NOT NULL, type TEXT NOT NULL, last INTEGER NOT NULL,
    PRIMARY KEY (ref, chat, type));
CREATE TABLE IF NOT EXISTS log (
    id INTEGER PRIMARY KEY, time TEXT NOT NULL, ref TEXT NOT NULL,
    action TEXT NOT NULL, label TEXT NOT NULL, type TEXT NOT NULL, why TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS log_ref ON log (ref);
"""


_LOG = ("time", "action", "label", "type", "why", "app", "tool")


class VaultError(Exception):
    """The vault could not be opened or read. Never contains a stored value."""


class Vault:
    @staticmethod
    def new_master_key():
        """Make this once, and keep it in a secret manager, not beside the vault."""
        return base64.b64encode(secrets.token_bytes(32)).decode()

    def __init__(self, folder, master_key):
        master = _read_master_key(master_key)
        self._who_key = _derive(master, b"who")
        self._lock_key = AESGCM(_derive(master, b"lock"))
        self._folder = Path(folder)
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._mutex = Lock()
        self._keys = _open(self._folder / "keys.db", _KEYS_SCHEMA)
        self._vault = _open(self._folder / "vault.db", _VAULT_SCHEMA)
        self._add_new_columns()
        self._check_master_key()

    def _add_new_columns(self):
        """Vaults made before version 0.2 have no app or tool in the log."""
        with _change(self._vault) as db:
            have = {row[1] for row in db.execute("PRAGMA table_info(log)")}
            for column in {"app", "tool"} - have:
                db.execute(f"ALTER TABLE log ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")

    def labels_for(self, user, chat, items):
        """Labels for (type, normal form, value) items, storing the new ones."""
        with self._mutex:
            person = self._person(user, create=True)
            room = person.fingerprint("chat", chat)
            with _change(self._vault) as db:
                return [self._label(db, person, room, *item) for item in items]

    @staticmethod
    def _label(db, person, room, kind, normal, value):
        fingerprint = person.fingerprint("value", kind, normal)
        row = db.execute(
            "SELECT label FROM items WHERE ref = ? AND chat = ? AND fingerprint = ?", (person.ref, room, fingerprint)
        ).fetchone()
        if row:
            return row[0]
        [count] = db.execute(
            # Kept apart from the items, so a removed label's number is never used again.
            "INSERT INTO counts VALUES (?, ?, ?, 1) ON CONFLICT DO UPDATE SET last = last + 1 RETURNING last",
            (person.ref, room, kind),
        ).fetchone()
        label = f"{kind}_{count}"
        locked = person.lock(value, room, label)
        db.execute("INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (person.ref, room, label, kind, fingerprint, locked, now()))
        return label

    def values_of(self, user, chat, labels):
        with self._mutex:
            person = self._person(user)
            if person is None:
                return {}
            room, values = person.fingerprint("chat", chat), {}
            for label in dict.fromkeys(labels):
                row = self._vault.execute(
                    "SELECT value FROM items WHERE ref = ? AND chat = ? AND label = ?", (person.ref, room, label)
                ).fetchone()
                if row:
                    values[label] = person.unlock(row[0], room, label)
            return values

    def known(self, user, chat):
        """(type, value) for everything hidden so far in this chat."""
        with self._mutex:
            person = self._person(user)
            if person is None:
                return []
            room = person.fingerprint("chat", chat)
            rows = self._vault.execute("SELECT type, value, label FROM items WHERE ref = ? AND chat = ?", (person.ref, room))
            return [(kind, person.unlock(value, room, label)) for kind, value, label in rows]

    def record(self, user, action, entries, *, app="", tool=""):
        """Add (label, type, why) entries to the log. There is no place for a value."""
        with self._mutex:
            person = self._person(user)
            if person and entries:
                with _change(self._vault) as db:
                    db.executemany("INSERT INTO log (time, ref, action, label, type, why, app, tool)"
                                   " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                   [(now(), person.ref, action, *entry, app, tool) for entry in entries])

    def my_data(self, user):
        with self._mutex:
            return self._data(self._person(user))

    def _data(self, person):
        rows = person and self._vault.execute(
            "SELECT type, label, value, added, chat FROM items WHERE ref = ? ORDER BY rowid", (person.ref,))
        return [{"type": kind, "label": label, "value": person.unlock(value, chat, label), "added": added}
                for kind, label, value, added, chat in rows or []]

    def history(self, user):
        with self._mutex:
            person = self._person(user)
            rows = person and self._vault.execute(
                f"SELECT {', '.join(_LOG)} FROM log WHERE ref = ? ORDER BY id", (person.ref,))
            return [dict(zip(_LOG, row)) for row in rows or []]

    def clean_up(self, values_before, log_before):
        """Remove what is older than these times. Label numbers are not reused."""
        with self._mutex, _change(self._vault) as db:
            # A time of None compares as unknown, so nothing is removed.
            return {"values": db.execute("DELETE FROM items WHERE added < ?", (values_before,)).rowcount,
                    "log_entries": db.execute("DELETE FROM log WHERE time < ?", (log_before,)).rowcount}

    def delete(self, user, keep_log=False):
        """Destroy the user's key, then remove their rows. Returns a receipt."""
        return self._delete("who", self._who(user), keep_log)

    def _delete(self, column, wanted, keep_log):
        with self._mutex:
            receipt = {"deleted_at": now(), "key_destroyed": False, "values": 0, "log_entries": 0}
            with _change(self._keys) as db:
                row = db.execute(f"SELECT ref FROM users WHERE {column} = ?", (wanted,)).fetchone()
                if row is None:
                    return receipt
                db.execute("DELETE FROM users WHERE ref = ?", row)
            # From here on the values cannot be read, even if the next step fails.
            receipt["key_destroyed"] = True
            with _change(self._vault) as db:
                receipt["values"] = db.execute("DELETE FROM items WHERE ref = ?", row).rowcount
                db.execute("DELETE FROM counts WHERE ref = ?", row)
                if not keep_log:
                    receipt["log_entries"] = db.execute("DELETE FROM log WHERE ref = ?", row).rowcount
            return receipt

    # For the dashboard. The vault does not know who people are, so each one is a random code.

    def person_code(self, user):
        with self._mutex:
            row = self._keys.execute("SELECT ref FROM users WHERE who = ?", (self._who(user),)).fetchone()
            return row and row[0]

    def people(self, app=""):
        with self._mutex:
            codes = [code for [code] in self._keys.execute("SELECT ref FROM users")]
            values = dict(self._vault.execute("SELECT ref, COUNT(*) FROM items GROUP BY ref"))
            seen = dict(self._vault.execute(
                "SELECT ref, MAX(time) FROM log WHERE ? IN ('', app) GROUP BY ref", (app,)))
            people = [{"code": code, "values": values.get(code, 0), "last_seen": seen.get(code)}
                      for code in codes if code in seen or not app]
            return sorted(people, key=lambda p: p["last_seen"] or "", reverse=True)

    def data_of(self, code):
        """One person's real values, or None if there is no such person."""
        with self._mutex:
            row = self._keys.execute("SELECT locked_key FROM users WHERE ref = ?", (code,)).fetchone()
            return row and self._data(_Person(code, _unlock(self._lock_key, row[0], code.encode())))

    def delete_person(self, code, keep_log=True):
        return self._delete("ref", code, keep_log)

    def log(self, app="", before=None, limit=100):
        """The newest lines first."""
        with self._mutex:
            rows = self._vault.execute(
                f"SELECT id, ref, {', '.join(_LOG)} FROM log WHERE ? IN ('', app) AND id < ? ORDER BY id DESC LIMIT ?",
                (app, before or 2 ** 62, limit))
            return [dict(zip(("id", "person", *_LOG), row)) for row in rows]

    def totals(self, app=""):
        with self._mutex:
            return {
                "apps": [name for [name] in self._vault.execute("SELECT DISTINCT app FROM log WHERE app != '' ORDER BY app")],
                "hidden": [{"type": kind, "times": times} for kind, times in self._vault.execute(
                    "SELECT type, COUNT(*) FROM log WHERE action = 'masked' AND type != 'TEXT' AND ? IN ('', app)"
                    " GROUP BY type ORDER BY COUNT(*) DESC, type", (app,))],
                "tools": [{"tool": tool, "real": real, "labels": labels} for tool, real, labels in self._vault.execute(
                    "SELECT tool, SUM(action = 'given to tool'), SUM(action = 'kept from tool') FROM log"
                    " WHERE tool != '' AND ? IN ('', app) GROUP BY tool ORDER BY tool", (app,))],
            }

    def backup(self, folder):
        """Copy the vault only. Keys are left out on purpose."""
        target = Path(folder) / "vault.db"
        if target.exists():
            raise VaultError("there is already a vault.db in the backup folder")
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._mutex:
            copy = _open(target, "")
            try:
                self._vault.backup(copy)
            finally:
                copy.close()

    def _who(self, user):
        return hmac.digest(self._who_key, user.encode(), "sha256")

    def _person(self, user, create=False):
        who = self._who(user)
        query = "SELECT ref, locked_key FROM users WHERE who = ?"
        row = self._keys.execute(query, (who,)).fetchone()
        if row is None and create:
            ref, nonce = secrets.token_hex(16), os.urandom(12)
            locked = nonce + self._lock_key.encrypt(nonce, secrets.token_bytes(32), ref.encode())
            with _change(self._keys) as db:
                # Another process may have added this user a moment ago.
                db.execute("INSERT OR IGNORE INTO users VALUES (?, ?, ?)", (who, ref, locked))
                row = db.execute(query, (who,)).fetchone()
        if row is None:
            return None
        return _Person(row[0], _unlock(self._lock_key, row[1], row[0].encode()))

    def _check_master_key(self):
        nonce = os.urandom(12)
        with _change(self._keys) as db:
            db.execute("INSERT OR IGNORE INTO meta VALUES ('check', ?)",
                       (nonce + self._lock_key.encrypt(nonce, b"mukhauta", b"check"),))
            [check] = db.execute("SELECT value FROM meta WHERE name = 'check'").fetchone()
        try:
            _unlock(self._lock_key, check, b"check")
        except VaultError:
            wrong = True
        else:
            wrong = False
        if wrong:
            raise VaultError("this is not the master key that the vault was created with")


class _Person:
    """One user's random code and key, held only while a call runs."""

    def __init__(self, ref, key):
        self.ref = ref
        self._fingerprint_key = _derive(key, b"fingerprint")
        self._cipher = AESGCM(_derive(key, b"value"))

    def fingerprint(self, *parts):
        # Keyed, because a plain hash of an Aadhaar number can be guessed.
        return hmac.digest(self._fingerprint_key, "\0".join(parts).encode(), "sha256")

    def lock(self, value, room, label):
        nonce = os.urandom(12)
        return nonce + self._cipher.encrypt(nonce, value.encode(), room + label.encode())

    def unlock(self, locked, room, label):
        return _unlock(self._cipher, locked, room + label.encode()).decode()


def _unlock(cipher, locked, place):
    try:
        return cipher.decrypt(locked[:12], locked[12:], place)
    except (InvalidTag, ValueError):
        pass
    raise VaultError("a stored value was changed or damaged, so it was not opened")


def _derive(key, purpose):
    return hmac.digest(key, b"mukhauta/1/" + purpose, hashlib.sha256)


def _read_master_key(text):
    try:
        key = base64.b64decode(text, validate=True)
    except (TypeError, ValueError, binascii.Error):
        key = b""
    if len(key) != 32:
        raise VaultError("the master key must come from Vault.new_master_key()")
    return key


def _open(path, schema):
    path.touch(mode=0o600)
    db = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    db.execute("PRAGMA secure_delete = ON")  # overwrite deleted rows with zeros
    db.executescript(schema)
    return db


@contextmanager
def _change(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")
