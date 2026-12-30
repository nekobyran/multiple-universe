# -*- coding: utf-8 -*-
"""Persistent custom endpoint store for the original client.

Python 2.7 / 3 compatible: the original NeoX engine runs Python 2.7 while the
host test toolchain runs Python 3. JSON only, UTF-8, no SDK account data.

The store owns its own JSON file and never mutates the game's official
``server_mgr`` list. ``server_id`` values are custom negative integers that
decrease monotonically so they can never collide with official (positive) ids.
"""

from __future__ import unicode_literals

import io
import json
import os

try:  # Py2: unicode text is not ``str``; Py3: bytes/text split.
    _TEXT_TYPES = (basestring,)  # noqa: F821
except NameError:
    _TEXT_TYPES = (str,)

try:  # Py2: json.dumps may return a ``str`` (bytes) chunk for ASCII payloads.
    _JSON_TEXT_TYPE = unicode  # noqa: F821
except NameError:
    _JSON_TEXT_TYPE = str


def _is_port(value):
    # bool is an int subclass; reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return 1 <= value <= 65535


class EndpointStore(object):
    def __init__(self, path):
        if not isinstance(path, _TEXT_TYPES):
            raise ValueError("path must be a string")
        self.path = path
        self._servers = {}
        self._next_id = -1
        self._load()

    def _load(self):
        if not os.path.exists(self.path):
            return
        with io.open(self.path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("endpoint file must contain a JSON object")
        if "servers" not in data or "next_server_id" not in data:
            raise ValueError("endpoint file has invalid structure")
        servers = data["servers"]
        next_id = data["next_server_id"]
        if not isinstance(servers, dict):
            raise ValueError("endpoint file has invalid structure")
        if isinstance(next_id, bool) or not isinstance(next_id, int) or next_id >= 0:
            raise ValueError("next_server_id must be a negative integer")
        loaded = {}
        for key, entry in servers.items():
            server_id = int(key)
            if server_id >= 0:
                raise ValueError("server_id must be negative")
            if not isinstance(entry, dict) or entry.get("server_id") != server_id:
                raise ValueError("server_id key/entry mismatch")
            loaded[server_id] = self._validate(entry, server_id)
        lowest = min(loaded) if loaded else 0
        self._servers = loaded
        self._next_id = min(next_id, lowest - 1)

    def _validate(self, entry, server_id):
        if not isinstance(entry, dict):
            raise ValueError("server entry must be an object")
        name = self._check_text(entry.get("name"), "name")
        ip = self._check_text(entry.get("ip"), "ip")
        auth_port = entry.get("auth_port")
        delay_port = entry.get("delay_port")
        if not _is_port(auth_port) or not _is_port(delay_port):
            raise ValueError("ports must be integers in 1..65535")
        source = entry.get("source", "external")
        if source not in ("external", "embedded"):
            raise ValueError("unknown endpoint source")
        return {
            "server_id": server_id,
            "name": name,
            "ip": ip,
            "auth_port": auth_port,
            "delay_port": delay_port,
            "status": 1,
            "source": source,
        }

    def _check_text(self, value, label):
        if not isinstance(value, _TEXT_TYPES):
            raise ValueError("%s must be a string" % label)
        if len(value) == 0:
            raise ValueError("%s must not be empty" % label)
        if "\x00" in value:
            raise ValueError("%s must not contain NUL" % label)
        return value

    def save(self, name, ip, auth_port, delay_port, server_id=None, source=None):
        self._check_text(name, "name")
        self._check_text(ip, "ip")
        if not _is_port(auth_port):
            raise ValueError("auth_port must be an integer in 1..65535")
        if not _is_port(delay_port):
            raise ValueError("delay_port must be an integer in 1..65535")
        if server_id is None:
            # Reuse an identical external endpoint instead of appending a new
            # row every time the same host/port is saved from the zone panel.
            for existing_id, existing in self._servers.items():
                if (
                    source != "embedded"
                    and existing.get("source") == "external"
                    and existing.get("name") == name
                    and existing.get("ip") == ip
                    and existing.get("auth_port") == auth_port
                    and existing.get("delay_port") == delay_port
                ):
                    server_id = existing_id
                    break
            else:
                server_id = self._next_id
                self._next_id -= 1
        else:
            if isinstance(server_id, bool) or not isinstance(server_id, int):
                raise ValueError("server_id must be an integer")
            if server_id >= 0:
                raise ValueError("custom server_id must be negative")
            if server_id not in self._servers:
                raise ValueError("unknown server_id: %r" % (server_id,))
        if source is None:
            source = self._servers[server_id]["source"] if server_id in self._servers else "external"
        if source not in ("external", "embedded"):
            raise ValueError("unknown endpoint source")
        entry = {
            "server_id": server_id,
            "name": name,
            "ip": ip,
            "auth_port": auth_port,
            "delay_port": delay_port,
            "status": 1,
            "source": source,
        }
        self._servers[server_id] = entry
        self._flush()
        return dict(entry)

    def remove(self, server_id):
        if server_id not in self._servers:
            raise KeyError("unknown server_id: %r" % (server_id,))
        del self._servers[server_id]
        self._flush()

    def get_servers(self):
        result = {}
        for server_id, entry in self._servers.items():
            result[server_id] = dict(entry)
        return result

    def _flush(self):
        payload = {
            "next_server_id": self._next_id,
            "servers": dict(
                (str(server_id), entry)
                for server_id, entry in self._servers.items()
            ),
        }
        directory = os.path.dirname(self.path)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)
        # Small JSON file. Serialize fully to text first: on Py2, json.dump's
        # iterencoder emits ``str`` (bytes) punctuation chunks into a unicode
        # stream and raises TypeError. Writing one complete text document
        # avoids that. I/O errors propagate (never swallowed).
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        if not isinstance(text, _JSON_TEXT_TYPE):
            text = text.decode("utf-8")
        with io.open(self.path, "w", encoding="utf-8") as handle:
            handle.write(text)
