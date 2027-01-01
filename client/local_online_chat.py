# -*- coding: utf-8 -*-
"""Private-server room commands, member selection and report receipts."""
from __future__ import unicode_literals

_PANEL = [None]
_VIEW = [None]
_MEMBERS = []
_HISTORY = []
_MEMBER_PAGE = [0]
_HISTORY_OFFSET = [0]
_UNREAD = [0]
_SESSION = [None]
_ROOM = [""]
_CHANNEL = [None]
_HOST = [None]
_REPORT_ID = [None]
_LINE_COUNT = 11
_MEMBER_COUNT = 6


def _pf():
    import local_private_features
    return local_private_features


def _sync_session():
    pf = _pf()
    pf._sync_session()
    key = pf._SESSION[0]
    if key != _SESSION[0]:
        _SESSION[0] = key
        _MEMBERS[:] = []
        _HISTORY[:] = []
        _MEMBER_PAGE[0] = 0
        _HISTORY_OFFSET[0] = 0
        _UNREAD[0] = 0
        _ROOM[0] = ""
        _CHANNEL[0] = None
        _REPORT_ID[0] = None


def _record(message, sender=None, message_id=None):
    _sync_session()
    text = _pf()._text(message)
    paragraphs = text.split("、") if text.startswith("/help、") else text.splitlines()
    lines = [line[i:i + 27] for line in paragraphs for i in range(0, len(line), 27)]
    if not lines:
        return
    _HISTORY.append({"lines": lines, "sender": _pf()._text(sender) if sender else None,
                     "message_id": message_id})
    if len(_HISTORY) > 200:
        del _HISTORY[:-200]
    if _HISTORY_OFFSET[0]:
        _HISTORY_OFFSET[0] = min(_HISTORY_OFFSET[0] + len(lines),
                                 max(0, sum(len(e["lines"]) for e in _HISTORY) - _LINE_COUNT))
        _UNREAD[0] += 1
    if _VIEW[0] is not None and _pf()._CLAN_INPUT[0] is None:
        _draw()


def _send_command(text):
    return _pf()._send("online_command", fields={"text": _pf()._text(text)})


def _input(title, submit):
    _sync_session()
    panel = _PANEL[0]
    if panel is None:
        _pf()._notify("请从房间成员面板打开")
        return
    # The shared keyboard is attached to the native panel, below this overlay.
    restore = _VIEW[0] is not None
    origin = (_SESSION[0], _ROOM[0])
    if restore:
        _close()

    def resume():
        if (restore and _PANEL[0] is panel and _VIEW[0] is None
                and not getattr(panel, "_is_deleted", False)):
            _draw()

    def accepted(value):
        _sync_session()
        if origin != (_SESSION[0], _ROOM[0]) or _PANEL[0] is not panel:
            _pf()._notify("房间已变更，消息未发送")
            return
        resume()
        submit(_pf()._text(value).strip())

    _pf()._clan_input(title, "", accepted, resume, panel)
    if _pf()._CLAN_INPUT[0] is None:
        resume()


def _whisper(member):
    def submit(text):
        if text:
            _send_command("/w #%s %s" % (member["guid"], text))
    _input("向 %s 私聊" % member["name"], submit)


def _report(member):
    def submit(reason):
        if not reason:
            _pf()._notify("请填写举报原因")
        else:
            _pf()._send("online_report", target_guid=member["guid"], fields={"reason": reason})
    _input("本服房间 %s 举报 %s，填写原因" % (_ROOM[0], member["name"]), submit)


def report_message(target_guid, reason, message_id):
    """Submit a report from a message when its stable ID is available."""
    return _pf()._send("online_report", target_guid=target_guid,
                       fields={"reason": reason, "message_id": message_id})


def _report_message(entry):
    def submit(reason):
        if reason:
            report_message(entry["sender"], reason, entry["message_id"])
        else:
            _pf()._notify("请填写举报原因")
    _input("本服房间 %s 举报 #%s，填写原因" % (_ROOM[0], entry["sender"]), submit)


def _close():
    import local_native_ui as native
    if _VIEW[0] is not None:
        native.dismiss(_VIEW[0])
        _VIEW[0] = None


def _member_page(delta):
    maximum = max(0, (len(_MEMBERS) - 1) // _MEMBER_COUNT)
    _MEMBER_PAGE[0] = min(maximum, max(0, _MEMBER_PAGE[0] + delta))
    _draw()


def _history_page(delta):
    maximum = max(0, sum(len(item["lines"]) for item in _HISTORY) - _LINE_COUNT)
    _HISTORY_OFFSET[0] = min(maximum, max(0, _HISTORY_OFFSET[0] + delta))
    if not _HISTORY_OFFSET[0]:
        _UNREAD[0] = 0
    _draw()


def _lookup_report():
    if _REPORT_ID[0]:
        _send_command("/status %s" % _REPORT_ID[0])
    else:
        _input("查询本服举报编号", lambda number: _send_command("/status " + number.lstrip("#")))


def _compose(text):
    if not text:
        return
    if text.startswith("/"):
        _send_command(text)
        return
    from common.chat import chat_mgr
    from share import share_const
    import local_room_tools
    waiting = (_CHANNEL[0] == 4 if _CHANNEL[0] is not None
               else _PANEL[0] is local_room_tools._ROOM_PANEL[0])
    channel = share_const.CHANNEL_ROOM if waiting else share_const.CHANNEL_SCENE
    if chat_mgr.send_chat(int(channel), _pf()._engine_text(text)) is False:
        _pf()._notify("发送未成功，请检查聊天限制")


def _draw():
    panel = _PANEL[0]
    if panel is None:
        return
    import local_native_ui as native
    import local_lobby_widgets as w
    import local_online_rooms
    _close()
    root = _HOST[0] or panel.get_frame().get_widget()
    size = root.getContentSize()
    width, height = 1120, 646
    view = native.surface(root, width, height, size.width * .5, size.height * .5,
                          "LocalOnlineChat", 1150)
    view.setScale(min(1., (size.width - 32.) / width, (size.height - 28.) / height))
    _VIEW[0] = view
    w._label(view, "房间聊天", 40, 613, 27, native.TEAL)
    if _ROOM[0]:
        w._label(view, "本服房间  %s" % _ROOM[0], 1025, 613, 18, native.SUBTLE, 1)
    native.close_button(view, _close, width, height)
    own = _pf()._own_guid()
    members = w._box(view, 22, 91, 386, 470, w.WHITE)
    w._box(members, 0, 415, 386, 55, w.NAVY)
    w._label(members, "成员  %d" % len(_MEMBERS), 18, 442, 21, w.WHITE)
    w._button(members, "刷新", 324, 443, 102, 46, lambda: _pf()._send("online_members"))
    first = _MEMBER_PAGE[0] * _MEMBER_COUNT
    for i, member in enumerate(_MEMBERS[first:first + _MEMBER_COUNT]):
        top = 394 - i * 58
        w._label(members, w._short(member["name"], 10), 18, top, 18)
        w._label(members, "#%s" % member["guid"], 18, top - 24, 15, native.SUBTLE)
        if member["guid"] == own:
            w._center(members, "本人", 293, top - 12, 17, w.JADE)
        else:
            w._choice(members, "私聊", 206, top - 34, 78, 45, False, lambda m=member: _whisper(m))
            w._choice(members, "举报", 292, top - 34, 78, 45, False, lambda m=member: _report(m))
    if len(_MEMBERS) > _MEMBER_COUNT:
        maximum = (len(_MEMBERS) - 1) // _MEMBER_COUNT
        w._button(members, "上一页", 77, 34, 136, 49, lambda: _member_page(-1), enabled=first > 0)
        w._center(members, "%d / %d" % (_MEMBER_PAGE[0] + 1, maximum + 1), 193, 34, 17)
        w._button(members, "下一页", 309, 34, 136, 49, lambda: _member_page(1),
                  enabled=_MEMBER_PAGE[0] < maximum)
    else:
        w._center(members, "同名时请核对角色编号", 193, 34, 17, native.SUBTLE)
    log = w._box(view, 424, 91, 674, 470, w.WHITE)
    w._box(log, 0, 415, 674, 55, w.DARK)
    w._label(log, "消息记录", 20, 442, 21, w.WHITE)
    w._label(log, "新消息  %d" % _UNREAD[0] if _UNREAD[0] else "最近 %d 条" % len(_HISTORY),
             650, 442, 17, w.MINT, 1)
    lines = [(entry, line, n == 0) for entry in _HISTORY
             for n, line in enumerate(entry["lines"])]
    end = len(lines) - _HISTORY_OFFSET[0]
    start = max(0, end - _LINE_COUNT)
    if not lines:
        w._center(log, "还没有聊天消息", 337, 268, 24)
        w._center(log, "点击成员旁的私聊，或向房间发送消息", 337, 218, 18, native.SUBTLE)
    for index, (entry, line, first_line) in enumerate(lines[start:end]):
        y = 391 - index * 31
        tint = w.JADE if line.startswith(("[私聊]", "举报 #", "/")) else native.INK
        w._label(log, line, 20 if first_line else 36, y, 18, tint)
        if first_line and entry["sender"] and entry["message_id"] and entry["sender"] != own:
            w._choice(log, "举报", 568, y - 14, 94, 28, False, lambda e=entry: _report_message(e))
    if len(lines) > _LINE_COUNT:
        w._button(log, "更早", 104, 34, 162, 48, lambda: _history_page(_LINE_COUNT), enabled=start > 0)
        w._button(log, "较新", 304, 34, 162, 48, lambda: _history_page(-_LINE_COUNT),
                  enabled=_HISTORY_OFFSET[0] > 0)
        w._button(log, "回到最新", 535, 34, 223, 48, lambda: _history_page(-_HISTORY_OFFSET[0]),
                  enabled=_HISTORY_OFFSET[0] > 0)
    w._button(view, "指令帮助", 114, 45, 181, 56, lambda: _send_command("/help"))
    w._button(view, "举报进度", 312, 45, 181, 56, _lookup_report)
    if local_online_rooms.has_session():
        import local_room_tools
        w._button(view, "房间管理", 538, 45, 192, 56, local_room_tools.open_room_manager)
    w._button(view, "发送消息或命令", 912, 45, 371, 67, lambda: _input("房间消息或命令", _compose), True)


def open_panel(panel, host=None):
    _HOST[0] = host
    _sync_session()
    _PANEL[0] = panel
    _draw()
    _pf()._send("online_members")


def close_panel():
    _close()


def refresh_room_controls():
    if _VIEW[0] is not None and _pf()._CLAN_INPUT[0] is None:
        _draw()


def set_scene_panel(panel):
    _sync_session()
    if _PANEL[0] is not panel:
        _close()
        _HOST[0] = None
        _CHANNEL[0] = None
    _PANEL[0] = panel
    _pf()._send("online_members", quiet=True, fields={"silent": True})


def handle_event(event):
    # Native events use UTF-8 byte strings. Decode before formatting or clipping names.
    event = {key: (_pf()._text(value) if isinstance(value, bytes) else value)
             for key, value in event.items()}
    kind = event.get("event")
    if kind == "online_password_required":
        import local_online_rooms
        local_online_rooms.password_requested(event)
        return True
    if kind == "online_room_left":
        import local_online_rooms
        local_online_rooms.native_left(event.get("room_id"))
        if _ROOM[0] == _pf()._text(event.get("room_id")):
            _close()
            _PANEL[0] = None
            _CHANNEL[0] = None
            _MEMBERS[:] = []
        return True
    if kind == "online_members":
        members = event.get("members")
        if not isinstance(members, list):
            _pf()._notify("成员列表不可用")
            return True
        _sync_session()
        _MEMBERS[:] = [{"guid": _pf()._text(member["guid"]),
                        "name": _pf()._text(member["name"])}
                       for member in members if hasattr(member, "get")
                       and member.get("guid") and member.get("name")]
        room = _pf()._text(event.get("room_id") or "")
        if _ROOM[0] and room != _ROOM[0]:
            _HISTORY[:] = []
            _HISTORY_OFFSET[0] = 0
            _UNREAD[0] = 0
            _REPORT_ID[0] = None
        _ROOM[0] = room
        _CHANNEL[0] = event.get("channel")
        _MEMBER_PAGE[0] = 0
        if _VIEW[0] is not None:
            _draw()
        elif not event.get("silent"):
            _pf()._notify("成员列表已更新，请从房间面板选择")
        return True
    if kind == "online_room_chat":
        if event.get("room_id") and _ROOM[0] and _pf()._text(event["room_id"]) != _ROOM[0]:
            return True
        message = "%s：%s" % (event.get("name", ""), event.get("message", ""))
        if event.get("channel") == 5 and event.get("from"):
            import local_lobby_hud
            local_lobby_hud.public_speech(event["from"], event.get("name"),
                                          event.get("message", ""))
        _record(message, event.get("from"), event.get("message_id"))
        return True
    if kind == "online_whisper":
        message = "[私聊] %s #%s：%s" % (event.get("name", ""), event.get("from", ""),
                                         event.get("message", ""))
    elif kind == "online_report":
        _REPORT_ID[0] = event.get("id")
        message = "举报 #%s 已由%s受理%s" % (event.get("id", ""), event.get("receiver", "房间服务"),
                                           "（关联已有记录）" if event.get("duplicate") else "")
    elif kind == "online_report_status":
        state = event.get("status", "")
        label = {"open": "待处理", "resolved": "已处理", "rejected": "已驳回"}.get(state, state)
        message = "举报 #%s · %s %s" % (event.get("id", ""), label, event.get("resolution") or "")
    elif kind in ("online_notice", "online_error"):
        message = event.get("message") or "服务器未返回结果"
    else:
        return False
    # A failed room lookup before joining does not belong to the next room.
    if kind != "online_error" or _ROOM[0]:
        _record(message)
    if _VIEW[0] is None or kind != "online_notice":
        _pf()._notify(message)
    return True


def _install_lobby_history():
    from xgame.panel.lobby import chat_panel
    cls = chat_panel.Panel
    original = cls._evt_chat_event
    if getattr(original, "_local_online_history", False):
        return

    def on_chat(self, message):
        result = original(self, message)
        try:
            from xgame import module
            if (_CHANNEL[0] != 4 and _pf()._is_private_endpoint() and getattr(message, "channel", None) == 4
                    and not module.chat.is_blocked(getattr(message, "src_id", 0))):
                sender = _pf()._text(getattr(message, "src_name", ""))
                content = _pf()._text(getattr(message, "msg", ""))
                if content:
                    _record("%s：%s" % (sender, content))
        except Exception as error:
            print("[online-chat] room history unavailable: %s" % error)
        return result

    on_chat._local_online_history = True
    cls._evt_chat_event = on_chat


def install():
    from common.chat import chat_mgr
    if getattr(chat_mgr.send_chat, "_local_online_commands", False):
        return
    original = chat_mgr.send_chat

    def send_chat(*args, **kwargs):
        channel = args[0] if args else kwargs.get("channel")
        value = args[1] if len(args) > 1 else kwargs.get("msg", "")
        text = _pf()._text(value).strip()
        if _pf()._is_private_endpoint() and channel in (4, 5, 6) and text.startswith("/"):
            if text == "/members" and _PANEL[0] is not None:
                open_panel(_PANEL[0])
                return True
            return _send_command(text)
        return original(*args, **kwargs)

    send_chat._local_online_commands = True
    chat_mgr.send_chat = send_chat
    _install_lobby_history()
