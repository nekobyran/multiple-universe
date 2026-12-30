# -*- coding: utf-8 -*-
"""Request an embedded-server retry and wait for its same-process result."""

from __future__ import unicode_literals

import os
import socket
import time

import game3d

REQUEST = "embedded-server-start.request"
RESULT = "embedded-server-start.result"
_PENDING = []
_TIMERS = []
_COUNTER = [0]


def _message(text):
    from common.message import message
    if isinstance(text, type(u"")) and type(u"") is not str:
        text = text.encode("utf-8")
    message.show_custom_message(text)


def _result():
    try:
        with open(os.path.join(game3d.get_doc_dir(), RESULT), "rb") as stream:
            values = stream.read(256).decode("ascii").splitlines()
        if len(values) == 3 and values[0] == str(os.getpid()):
            return values[1], values[2]
    except (IOError, OSError, UnicodeError):
        pass
    return None, None


def _listening(entry):
    if entry.get("ip") != "127.0.0.1":
        return False
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.settimeout(0.1)
        return probe.connect_ex(("127.0.0.1", int(entry["auth_port"]))) == 0
    finally:
        probe.close()


def _ready(entry):
    _, state = _result()
    return state == "ready" and _listening(entry)


def _schedule(job):
    from common import login_panel

    def poll():
        try:
            _poll(job)
        finally:
            _TIMERS.remove(poll)

    _TIMERS.append(poll)
    login_panel.timer.delay(0.25, poll)


def _poll(job):
    if not _PENDING or _PENDING[0] is not job:
        return
    token, state = _result()
    if token == job["token"] and state == "ready" and _listening(job["entry"]):
        _PENDING[:] = []
        if job["callback"] is not None:
            job["callback"]()
        return
    if (token == job["token"] and state == "error") or time.time() >= job["deadline"]:
        _PENDING[:] = []
        _message(u"本机离线服务启动失败，请稍后重试。")
        return
    _schedule(job)


def ensure(entry, on_ready=None):
    """Return True when ready, or resume the callback after a retry succeeds."""
    if _ready(entry):
        return True
    if _PENDING:
        if on_ready is not None:
            # Several login triggers while one startup is pending represent
            # one login, so retain only its latest route-checked callback.
            _PENDING[0]["callback"] = on_ready
        return False
    _COUNTER[0] += 1
    token = "%d-%d" % (int(time.time() * 1000), _COUNTER[0])
    root = game3d.get_doc_dir()
    temporary = os.path.join(root, REQUEST + ".tmp")
    try:
        with open(temporary, "wb") as stream:
            stream.write(("%d\n%s\n" % (os.getpid(), token)).encode("ascii"))
        os.rename(temporary, os.path.join(root, REQUEST))
    except (IOError, OSError):
        _message(u"无法请求启动本机离线服务。")
        return False
    job = {"token": token, "entry": entry, "deadline": time.time() + 45.0,
           "callback": on_ready}
    _PENDING[:] = [job]
    _schedule(job)
    return False
