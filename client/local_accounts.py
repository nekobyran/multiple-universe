# -*- coding: utf-8 -*-
"""Recent private-server accounts for the original client login dialog.

Only the mailbox is persisted. The private server still needs the password on
every login, so this file never stores a password, ticket or credential: after
a restart the player picks a mailbox and types the password again.

Python 2.7 / 3 compatible: the original NeoX engine runs Python 2.7 while the
host test toolchain runs Python 3.
"""

from __future__ import unicode_literals

import io
import json
import os
import time

try:  # Py2: unicode text is not ``str``; Py3: bytes/text split.
    _TEXT_TYPES = (basestring,)  # noqa: F821
except NameError:
    _TEXT_TYPES = (str,)

try:  # Py2: json.dumps may return a ``str`` (bytes) chunk.
    _JSON_TEXT_TYPE = unicode  # noqa: F821
except NameError:
    _JSON_TEXT_TYPE = str

try:
    _INTEGER_TYPES = (int, long)  # noqa: F821
except NameError:
    _INTEGER_TYPES = (int,)

FILE_NAME = "local-accounts.json"
_VERSION = 1

# The login dialog shows the newest few; the file keeps a short history so a
# mailbox does not disappear when the player alternates between accounts.
MAX_ACCOUNTS = 20


def path_for(doc_dir):
    return os.path.join(doc_dir, FILE_NAME)


def open_store(doc_dir):
    return AccountStore(path_for(doc_dir))


def _check_email(value):
    """Normalize a mailbox; returns None when it is not a usable list entry."""
    if not isinstance(value, _TEXT_TYPES):
        return None
    value = value.strip().lower()
    if not value or len(value) > 254:
        return None
    for char in value:
        if ord(char) <= 32 or ord(char) >= 127:
            return None
    return value


def _check_time(value):
    if isinstance(value, bool) or not isinstance(value, _INTEGER_TYPES):
        return None
    if value < 0:
        return None
    return value


class AccountStore(object):
    """Newest-first mailbox history read from ``local-accounts.json``."""

    def __init__(self, path):
        if not isinstance(path, _TEXT_TYPES):
            raise ValueError("path must be a string")
        self.path = path
        self._accounts = []
        self._load()

    def _load(self):
        self._accounts = []
        if not os.path.isfile(self.path):
            return
        try:
            with io.open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (IOError, ValueError):
            # A damaged convenience list must never block a login.
            return
        if not isinstance(data, dict):
            return
        version = data.get("version")
        if isinstance(version, bool) or version != _VERSION:
            return
        items = data.get("accounts")
        if not isinstance(items, list):
            return
        loaded = []
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            email = _check_email(item.get("email"))
            used_at = _check_time(item.get("last_used_at"))
            if email is None or used_at is None or email in seen:
                continue
            seen.add(email)
            loaded.append({"email": email, "last_used_at": used_at})
        loaded.sort(key=lambda entry: -entry["last_used_at"])
        self._accounts = loaded[:MAX_ACCOUNTS]

    def accounts(self):
        return [dict(entry) for entry in self._accounts]

    def emails(self, limit=None):
        emails = [entry["email"] for entry in self._accounts]
        return emails if limit is None else emails[:limit]

    def last_used(self):
        return self._accounts[0]["email"] if self._accounts else None

    def remember(self, email, now=None):
        """Move a mailbox to the front; returns the normalized mailbox."""
        email = _check_email(email)
        if email is None:
            return None
        if now is None:
            now = int(time.time())
        remaining = [entry for entry in self._accounts if entry["email"] != email]
        remaining.insert(0, {"email": email, "last_used_at": now})
        remaining.sort(key=lambda entry: -entry["last_used_at"])
        self._accounts = remaining[:MAX_ACCOUNTS]
        self.save()
        return email

    def remove(self, email):
        email = _check_email(email)
        if email is None:
            return False
        kept = [entry for entry in self._accounts if entry["email"] != email]
        if len(kept) == len(self._accounts):
            return False
        self._accounts = kept
        self.save()
        return True

    def save(self):
        payload = {
            "version": _VERSION,
            "accounts": [
                {"email": entry["email"], "last_used_at": entry["last_used_at"]}
                for entry in self._accounts
            ],
        }
        directory = os.path.dirname(self.path)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)
        # Serialize fully to text first: on Py2 the incremental encoder emits
        # ``str`` (bytes) punctuation into a unicode stream.
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        if not isinstance(text, _JSON_TEXT_TYPE):
            text = text.decode("utf-8")
        with io.open(self.path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
