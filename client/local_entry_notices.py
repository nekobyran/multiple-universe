# -*- coding: utf-8 -*-
"""Read public bulletins from the selected server, never its admin API."""
from __future__ import unicode_literals

import local_identity
import local_online_transport as transport

_cache = {}
_pending = set()


def _target():
    custom, entry = local_identity._selected_custom_endpoint()
    if not custom or not entry:
        return None
    if entry["source"] in ("embedded", "guest"):
        return transport.LOCAL
    return entry["ip"], entry.get("lobby_port", 31004)


def _rows(data):
    rows = []
    if data["maintenance"]:
        rows.append(("维护通知", data["message"] or "服务器维护中，请稍后再试"))
    if data["motd"]:
        rows.append(("服务器公告", data["motd"]))
    rows.extend((item["title"], item["content"]) for item in data["notices"])
    # The native sidebar splits title and date at a single ASCII hyphen.
    return [{b"title": title.replace("-", "－").encode("utf-8"),
             b"content": text.encode("utf-8")} for title, text in rows]


def _open(target, panel_module):
    if target in _pending:
        return
    _pending.add(target)

    def received(result):
        _pending.remove(target)
        if _target() != target:
            return
        if result.get("ok"):
            _cache[target] = _rows(result)
        elif target in _cache:
            local_identity._show("刷新失败，显示上次收到的公告")
        else:
            local_identity._show(result.get("error") or "公告暂时不可用")
            return
        panel = panel_module.ui_mgr.show_panel(
            panel_module.cocos_const.PANEL_ID_ANNOUNCEMENT_PANEL)
        panel.fill_content(_cache[target])

    transport.submit(target, {"op": "entry_notices"}, received)


def _bind(owner, method, panel_module):
    original = getattr(owner, method)
    if getattr(original, "_local_notices", False):
        return

    def pressed(self, widget):
        target = _target()
        if target is None:
            return original(self, widget)
        return _open(target, panel_module)

    pressed._local_notices = True
    setattr(owner, method, pressed)


def _bind_login(owner):
    original = owner.on_login_pressed
    if getattr(original, "_local_notices", False):
        return
    checking = set()

    def login(node, event):
        custom, entry = local_identity._selected_custom_endpoint()
        if not custom or not entry or entry["source"] == "guest":
            return original(node, event)
        key = local_identity._endpoint_key(entry)
        if key in checking:
            return
        checking.add(key)
        target = transport.selected()

        def checked(result):
            checking.remove(key)
            active, current = local_identity._selected_custom_endpoint()
            if not active or not current or local_identity._endpoint_key(current) != key:
                return
            if result.get("ok"):
                _cache[target] = _rows(result)
                if result["maintenance"]:
                    local_identity._show(result["message"] or "服务器维护中，请稍后再试")
                    return
            else:
                # Older servers enforce admission only during authentication.
                print("[entry-notices] server admission will decide maintenance")
            original(node, event)

        transport.submit(target, {"op": "entry_notices"}, checked)

    login._local_notices = True
    owner.on_login_pressed = login


def install():
    from common import login_panel
    _bind(login_panel.NodeButtons, "on_notice_pressed", login_panel)
    _bind_login(login_panel.NodeServer)
    from xgame.panel.lobby import main_panel
    _bind(main_panel.Panel, "_on_click_announce", main_panel)
