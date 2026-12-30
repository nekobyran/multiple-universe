# -*- coding: utf-8 -*-
"""Room discovery HTTP requests. Engine callbacks run on the UI timer."""
from __future__ import unicode_literals

import json
import socket
import threading

LOCAL = ("127.0.0.1", 59114)
_pending = []


def selected():
    from local_identity import _selected_custom_endpoint
    custom, entry = _selected_custom_endpoint()
    if not custom or not entry or entry.get("source") == "embedded":
        return LOCAL
    return entry["ip"], entry.get("lobby_port", 31004)


def request(endpoint, payload):
    try:
        from httplib import HTTPConnection, HTTPException
    except ImportError:
        from http.client import HTTPConnection, HTTPException
    host, port = endpoint
    # The local connection selector can try three routes in sequence.
    timeout = 15 if payload["op"] in ("connect", "guest_bridge", "guest_request") else 7
    connection = HTTPConnection(host, port, timeout=2 if payload["op"] == "status" else timeout)
    try:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        connection.request("POST", "/online", body, {
            "Content-Type": "application/json", "Connection": "close"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("房间服务返回 HTTP %d" % response.status)
        result = json.loads(response.read().decode("utf-8"))
        if not isinstance(result, dict):
            raise ValueError("房间服务返回格式不正确")
        return result
    except (socket.error, HTTPException) as exc:
        raise ValueError("无法连接 %s:%d (%s)" % (host, port, exc))
    finally:
        connection.close()


def submit(endpoint, payload, callback):
    from utils import timer
    completed = []
    job = {}

    def worker():
        try:
            result = request(endpoint, payload)
        except Exception as exc:
            reason = exc.args[0] if exc.args else type(exc).__name__
            if isinstance(reason, bytes):
                reason = reason.decode("utf-8", "replace")
            result = {"ok": False, "error": "%s" % reason}
        completed.append(result)

    def poll():
        if completed:
            _pending.remove(job)
            callback(completed.pop())
        else:
            job["timer"] = timer.once(0.08, poll)

    thread = threading.Thread(target=worker)
    thread.daemon = True
    thread.start()
    # The embedded scheduler holds weak references to its Python callbacks.
    job["poll"] = poll
    _pending.append(job)
    poll()
