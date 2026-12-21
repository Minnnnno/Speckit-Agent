"""Accounts for the app: who may sign in, and who is signed in. Standard library only.

This is a stand-in until SIT single sign-on is connected. Passwords are stored as scrypt hashes and sign-in
tokens as SHA-256 hashes, in data/ (not in the repository).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

LIFETIME = 12 * 3600  # seconds a sign-in lasts
MAX_TRIES, WAIT = 5, 60  # after 5 wrong passwords, wait a minute
USERNAME_RE = re.compile(r"[a-z0-9][a-z0-9._@-]{1,59}")


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def _token_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, folder: Path, code_needed: bool):
        self.folder, self.lock = folder, threading.Lock()
        self.users: dict = self._read("users.json")
        self.logins: dict = self._read("logins.json")
        self.tries: dict[str, list[float]] = {}
        # When other computers can reach the app, only someone who can read its console may make the first account.
        self.code = secrets.token_hex(4) if code_needed and not self.users else None

    def _read(self, name: str) -> dict:
        f = self.folder / name
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}

    def _write(self, name: str, data: dict):
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / (name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.folder / name)

    def public(self, username: str) -> dict:
        u = self.users[username]
        return {"username": username, "name": u["name"], "admin": u["admin"]}

    def people(self) -> list[dict]:
        return [self.public(u) for u in sorted(self.users)]

    def set_up(self, username: str, name: str, password: str, code: str):
        """Make the first account, which is the administrator."""
        with self.lock:
            if self.users:
                raise ValueError("The first account already exists. Sign in instead.")
            if self.code and not hmac.compare_digest(self.code.encode(), str(code or "").strip().encode()):
                raise ValueError("That setup code is not right. It is shown in the window where the app runs.")
            self._save_user(username, name, password, admin=True)
            self.code = None

    def add(self, username: str, name: str, password: str):
        with self.lock:
            if str(username or "").strip().lower() in self.users:
                raise ValueError("That username is taken.")
            self._save_user(username, name, password, admin=False)

    def set_password(self, username: str, password: str):
        """Also signs the person out everywhere."""
        with self.lock:
            u = self.users.get(str(username or "").strip().lower())
            if not u:
                raise ValueError("There is no account with that username.")
            username = username.strip().lower()
            self._save_user(username, u["name"], password, u["admin"])
            self.logins = {k: v for k, v in self.logins.items() if v["user"] != username}
            self._write("logins.json", self.logins)

    def _save_user(self, username: str, name: str, password: str, admin: bool):
        username, name = str(username or "").strip().lower(), str(name or "").strip()[:80]
        if not USERNAME_RE.fullmatch(username):
            raise ValueError("Use 2 to 60 letters, numbers, dots, dashes or @ for the username.")
        if not name:
            raise ValueError("Enter a name.")
        if not 10 <= len(str(password or "")) <= 200:
            raise ValueError("Use a password of at least 10 characters.")
        salt = secrets.token_bytes(16)
        self.users[username] = {"name": name, "admin": admin, "salt": salt.hex(), "hash": _hash(str(password), salt)}
        self._write("users.json", self.users)

    def sign_in(self, username: str, password: str) -> str:
        username, t = str(username or "").strip().lower()[:60], time.time()
        with self.lock:
            self.tries = {k: v for k, v in self.tries.items() if t - v[-1] < WAIT}
            recent = [x for x in self.tries.get(username, []) if t - x < WAIT]
            if len(recent) >= MAX_TRIES:
                raise ValueError("Too many tries. Wait a minute, then try again.")
            self.tries[username] = [*recent, t]
            u = self.users.get(username)
        # Hash even when the account does not exist, so the time taken does not reveal which usernames do.
        got = _hash(str(password or "")[:200], bytes.fromhex(u["salt"]) if u else b"0" * 16)
        if not u or not hmac.compare_digest(got, u["hash"]):
            raise ValueError("The username or password is not right.")
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.tries.pop(username, None)
            self.logins = {k: v for k, v in self.logins.items() if v["until"] > t}
            self.logins[_token_id(token)] = {"user": username, "until": t + LIFETIME}
            self._write("logins.json", self.logins)
        return token

    def who(self, token: str | None) -> str | None:
        login = self.logins.get(_token_id(token)) if token else None
        return login["user"] if login and login["until"] > time.time() and login["user"] in self.users else None

    def sign_out(self, token: str | None):
        with self.lock:
            if token and self.logins.pop(_token_id(token), None):
                self._write("logins.json", self.logins)
