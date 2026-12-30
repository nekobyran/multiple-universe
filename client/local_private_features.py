# -*- coding: utf-8 -*-
"""私服战队入口及局内人员操作。

客户端只显示服务端的快照与回执。Game2002 携带私服命名空间 JSON，
Game1502 的保留键携带响应；操作者与权限由服务端判定。
"""

from __future__ import unicode_literals

import json
import unicodedata

_SCOPE = "astracraft.private.v1"
_EVENT_KEY = "__astracraft_private__"
_FONT = "ui/font/regular.ttf"
_MAX_GUID = 9223372036854775807
_MEMBERS_PER_PAGE = 6
_VOICE_ROWS = {}
_VOICE_PANEL = [None]
_VOICE_FOOTER = [None]
_VOICE_CLEARING = [False]
_DUEL_PEERS = set()
_FEATURES = set()
_PENDING_VOTES = set()
_FRIEND_PANEL = []
_CLAN_TAB = [None]
_SESSION = [None]
_PROMPTS = []
_CURRENT_PROMPT = []
_PROMPT_SCHEDULED = [False]
_CLAN = [None]
_CLAN_LOADED = [False]
_CLAN_SEARCH = [""]
_CLAN_INPUT = [None]

try:
    _UNICODE = unicode  # noqa: F821 - Python 2
    _INTEGER = long  # noqa: F821 - Python 2
except NameError:
    _UNICODE = str
    _INTEGER = int


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return _UNICODE(value)


def _engine_text(value):
    value = _text(value)
    if _UNICODE is not str and not isinstance(value, str):
        return value.encode("utf-8")
    return value


def _is_private_endpoint():
    try:
        import local_identity
        return local_identity._on_custom_endpoint()
    except Exception as error:
        print("[private-features] endpoint unavailable: %s" % error)
        return False


def _guid(value):
    if isinstance(value, bool):
        return None
    try:
        text = _UNICODE(value)
        if not text or any(ch not in "0123456789" for ch in text):
            return None
        number = _INTEGER(text)
        if number <= 0 or number > _MAX_GUID:
            return None
        return str(number)
    except (TypeError, ValueError, OverflowError):
        return None


def _own_guid():
    try:
        import xgame.module as module
        return _guid(module.hero_data.get_hero_id())
    except Exception as error:
        print("[private-features] own player unavailable: %s" % error)
        return None


def _notify(text):
    try:
        from common.message import message
        message.show_custom_message(_engine_text(text))
    except Exception as error:
        print("[private-features] notification failed: %s" % error)


def _vote_id(value):
    if not isinstance(value, (_UNICODE, str)) or not value:
        return None
    if any(ch not in "0123456789" for ch in value) or not any(ch != "0" for ch in value):
        return None
    return value


def _send(op, target_guid=None, accept=None, quiet=False, vote_id=None, fields=None):
    if not _is_private_endpoint():
        if not quiet:
            _notify("请先连接私服")
        return False
    if op != "features_get":
        _sync_session()
        required = "clans" if op.startswith("clan_") else {
            "duel_invite": "duels",
            "duel_answer": "duels",
            "duel_stop": "duels",
            "vote_kick": "vote_kick",
            "vote_cast": "vote_kick",
        }.get(op)
        if required is not None and required not in _FEATURES:
            if not quiet:
                _notify("当前服务器尚未确认该功能")
            return False
        if op in ("duel_invite", "duel_answer", "duel_stop") and not _in_free_build():
            if not quiet:
                _notify("单挑仅可在多人创造中使用")
            return False
    payload = {"scope": _SCOPE, "op": op}
    if fields:
        payload.update(fields)
    if target_guid is not None:
        target = _guid(target_guid)
        if target is None:
            _notify("目标玩家无效")
            return False
        payload["target_guid"] = target
    if accept is not None:
        payload["accept"] = bool(accept)
    if op == "vote_cast" and vote_id is None:
        _notify("投票编号无效")
        return False
    if vote_id is not None:
        vote = _vote_id(vote_id)
        if vote is None:
            _notify("投票编号无效")
            return False
        payload["vote_id"] = vote
    try:
        import client2game
        client2game.s_record_lobby_op(json.dumps(payload, separators=(",", ":")))
        return True
    except Exception as error:
        print("[private-features] send %s failed: %s" % (op, error))
        if not quiet:
            _notify("请求发送失败，请检查连接")
        return False


def _sync_session():
    try:
        from common import session_data
        key = (session_data.get_server_id(), _own_guid())
    except Exception as error:
        print("[private-features] session unavailable: %s" % error)
        return
    if _SESSION[0] == key:
        return
    _SESSION[0] = key
    _FEATURES.clear()
    _DUEL_PEERS.clear()
    _PENDING_VOTES.clear()
    _PROMPTS[:] = []
    _CLAN[0] = None
    _CLAN_LOADED[0] = False
    _CLAN_SEARCH[0] = ""
    _close_clan_input()
    if _CLAN_TAB[0] is not None:
        _CLAN_TAB[0].get_widget().setVisible(False)
    _refresh_voice_rows()


def _request_features():
    _sync_session()
    _send("features_get", quiet=True)


def _schedule_prompt():
    if _PROMPT_SCHEDULED[0]:
        return
    try:
        from common.message import confirm
        _PROMPT_SCHEDULED[0] = True

        def retry():
            _PROMPT_SCHEDULED[0] = False
            _drain_prompts()

        confirm.timer.delay(0.5, retry)
    except Exception as error:
        _PROMPT_SCHEDULED[0] = False
        print("[private-features] prompt scheduling failed: %s" % error)
        _notify("无法显示服务器提示，请稍后重试")


def _queue_prompt(content, right_label, right_cb, left_label, left_cb,
                  key=None, close_left=True):
    _PROMPTS.append((content, right_label, right_cb, left_label, left_cb, key, close_left))
    _drain_prompts()


def _drain_prompts():
    if not _PROMPTS or _CLAN_INPUT[0] is not None:
        return
    try:
        from common.message import confirm
        if _CURRENT_PROMPT and confirm.g_showing_id is None:
            _CURRENT_PROMPT[:] = []
        if _CURRENT_PROMPT or confirm.g_showing_id is not None:
            _schedule_prompt()
            return
        content, right_label, right_cb, left_label, left_cb, key, close_left = _PROMPTS.pop(0)

        def finish(callback):
            _CURRENT_PROMPT[:] = []
            if callback is not None:
                callback()
            if _PROMPTS:
                _schedule_prompt()

        def right():
            finish(right_cb)

        def left():
            finish(left_cb)

        # Keep callbacks alive while the engine's weak-callable wrappers use them.
        _CURRENT_PROMPT[:] = [right, left, key, None]
        reference = confirm.show_confirm(
            151,
            right_label=_engine_text(right_label), right_cb=right,
            left_label=_engine_text(left_label), left_cb=left,
            close_action=(confirm.CLOSE_ACTION_LEFT if close_left
                          else confirm.CLOSE_ACTION_NOTHING),
        )
        dialog = reference() if reference is not None else None
        if dialog is None:
            raise RuntimeError("确认窗口未创建")
        _CURRENT_PROMPT[3] = dialog
        dialog.set_content(_engine_text(content))
    except Exception as error:
        _CURRENT_PROMPT[:] = []
        print("[private-features] prompt failed: %s" % error)
        _notify("无法显示服务器提示，请稍后重试")
        if _PROMPTS:
            _schedule_prompt()


def _clear_vote_prompt(vote_id):
    key = ("vote", vote_id)
    _PENDING_VOTES.discard(vote_id)
    _PROMPTS[:] = [prompt for prompt in _PROMPTS if prompt[5] != key]
    if _CURRENT_PROMPT and _CURRENT_PROMPT[2] == key:
        dialog = _CURRENT_PROMPT[3]
        _CURRENT_PROMPT[:] = []
        if dialog is not None:
            try:
                dialog.hide()
            except Exception as error:
                print("[private-features] vote dialog close failed: %s" % error)
        if _PROMPTS:
            _schedule_prompt()


def _answer_vote(vote_id, target, accept):
    if vote_id not in _PENDING_VOTES:
        return
    if _send("vote_cast", target, accept, vote_id=vote_id):
        _PENDING_VOTES.discard(vote_id)


def _close_clan_input():
    state = _CLAN_INPUT[0]
    _CLAN_INPUT[0] = None
    if state is None:
        return
    for key in ("field", "border"):
        widget = state.get(key)
        if widget is not None:
            try:
                widget.destroy()
            except Exception as error:
                print("[private-features] clan input cleanup failed: %s" % error)
    node = state.get("node")
    if node is not None:
        try:
            import local_native_ui as native
            native.dismiss(node)
        except Exception as error:
            print("[private-features] clan input removal failed: %s" % error)
    if _PROMPTS:
        _schedule_prompt()


def _clan_input(title, initial, on_submit, on_cancel, panel=None):
    """Create an independent form using the client's normal text-field wrapper."""
    panel = panel or (_FRIEND_PANEL[0] if _FRIEND_PANEL else None)
    if panel is None:
        _notify("无法打开输入框")
        return
    _close_clan_input()
    state = {}
    _CLAN_INPUT[0] = state
    try:
        import cc
        import ccui
        from ui import ui_const
        root = panel.get_frame().get_widget()
        frame_size = root.getContentSize()
        width = min(560, frame_size.width - 32)
        height = 270
        if width < 240 or frame_size.height < height:
            raise RuntimeError("输入区域空间不足")
        import local_native_ui as native
        box = native.surface(root, width, height, frame_size.width / 2.0,
                             frame_size.height / 2.0, "PrivateClanInput")
        state["node"] = box

        label = ccui.Text.create()
        label.setFontName(_engine_text(_FONT))
        label.setFontSize(20)
        label.setString(_engine_text(title))
        label.setTextColor(cc.Color4B(*native.INK))
        label.setPosition(width / 2.0, height - 34)
        box.addChild(label)

        background = ccui.Layout.create()
        background.setContentSize(cc.Size(width - 48, 48))
        background.setAnchorPoint(cc.Vec2(0.5, 0.5))
        background.setPosition(width / 2.0, 141)
        background.setBackGroundColorType(ccui.LAYOUT_BACKGROUNDCOLORTYPE_SOLID)
        background.setBackGroundColor(cc.Color3B(245, 245, 245))
        background.setOpacity(255)
        box.addChild(background)

        border_node = ccui.Button.create()
        border_node.ignoreContentAdaptWithSize(False)
        border_node.setContentSize(cc.Size(width - 48, 48))
        border_node.setPosition(width / 2.0, 141)
        box.addChild(border_node)
        field_node = ccui.TextField.create()
        field_node.setFontName(_engine_text(_FONT))
        field_node.setFontSize(20)
        field_node.ignoreContentAdaptWithSize(False)
        field_node.setContentSize(cc.Size(width - 64, 40))
        field_node.setPosition((width - 48) / 2.0, 24)
        border_node.addChild(field_node)
        state["border"] = panel.create_widget_obj(border_node, None)
        state["field"] = panel.create_widget_obj(field_node, ui_const.WIDGET_TEXTFIELD)
        field = state["field"]
        field_node.setTextColor(cc.Color4B(*native.INK))
        field.set_place_holder(_engine_text("点击输入"))
        field.init_widget_border(state["border"])
        field.register_event(field.get_place_holder(), ui_const.KB_INPUT_TYPE_NORMAL,
                             inplace_mode=False)
        field.set_string(_engine_text(initial))

        def submit():
            value = _text(field.get_string())
            _close_clan_input()
            on_submit(value)

        def cancel():
            _close_clan_input()
            if on_cancel is not None:
                on_cancel()

        confirm_button = _new_voice_button(box, "确定", submit, 174, native.PRIMARY)
        confirm_button.setPosition(width / 2.0 + 92, 56)
        cancel_button = _new_voice_button(box, "取消", cancel, 174, native.NORMAL)
        cancel_button.setPosition(width / 2.0 - 92, 56)
    except Exception as error:
        print("[private-features] clan input unavailable: %s" % error)
        _close_clan_input()
        _notify("无法打开输入框")


def _scalar_length(value):
    count = 0
    previous_high = False
    for character in _text(value):
        number = ord(character)
        if not (previous_high and 0xDC00 <= number <= 0xDFFF):
            count += 1
        previous_high = 0xD800 <= number <= 0xDBFF
    return count


def _text_glyphs(value):
    glyphs = []
    for character in _text(value):
        if (glyphs and 0xDC00 <= ord(character) <= 0xDFFF and
                0xD800 <= ord(glyphs[-1][-1]) <= 0xDBFF):
            glyphs[-1] += character
        else:
            glyphs.append(character)
    return glyphs


def _clan_description(description, back, page=0):
    glyphs = _text_glyphs(description or "暂无简介")
    pages = max(1, (len(glyphs) + 59) // 60)
    content = "".join(glyphs[page * 60:(page + 1) * 60])
    options = []
    if page + 1 < pages:
        options.append(("下一页", lambda: _clan_description(description, back, page + 1)))
    if page > 0:
        options.append(("上一页", lambda: _clan_description(description, back, page - 1)))
    options.append(("返回", back))
    _clan_choices("战队简介（%d/%d）\n%s" % (page + 1, pages, content), options)


def _clan_description_summary(value):
    glyphs = _text_glyphs(value or "暂无")
    return "".join(glyphs[:24]) + ("…" if len(glyphs) > 24 else "")


def _clan_name_input(title, initial, done, back, allow_empty=False):
    def accept(value):
        if allow_empty:
            done(value)
            return
        value = value.strip()
        if (not value or _scalar_length(value) > 7 or
                any(unicodedata.category(character) == "Cc" for character in value)):
            _notify("请输入不超过 7 个字符的战队名称")
            _clan_name_input(title, value, done, back, allow_empty)
            return
        done(value)
    _clan_input(title, initial, accept, back)


def _clan_text_input(title, initial, done, back):
    def accept(value):
        if _scalar_length(value) > 256:
            _notify("内容不能超过 256 个字符")
            _clan_text_input(title, value, done, back)
            return
        done(value.strip())
    _clan_input(title, initial, accept, back)


def _clan_permission(op, fields):
    clan = _CLAN[0]
    role = clan.get("viewer_role") if clan else None
    if not _CLAN_LOADED[0]:
        return False
    if op in ("clan_create", "clan_apply"):
        return clan is None
    if op == "clan_list":
        return True
    if clan is None or _guid(fields.get("clan_id")) != _guid(clan.get("id")):
        return False
    if op in ("clan_edit", "clan_pending", "clan_review"):
        return role in ("leader", "officer")
    if op == "clan_leave":
        return role in ("member", "officer")
    if op == "clan_disband":
        return role == "leader"
    if op in ("clan_remove", "clan_role", "clan_transfer"):
        target = _guid(fields.get("player_id"))
        own = _own_guid()
        member = next((item for item in clan["members"]
                       if _guid(item.get("player_id")) == target), None)
        if own is None or member is None or target == own or member.get("role") == "leader":
            return False
        if op == "clan_remove":
            return role == "leader" or (role == "officer" and member.get("role") == "member")
        return role == "leader"
    return False


def _clan_send(op, fields):
    payload = dict(fields)
    for key in ("clan_id", "player_id"):
        if key in payload:
            value = _guid(payload[key])
            if value is None:
                _notify("战队或玩家编号无效")
                return False
            payload[key] = value
    if not _clan_permission(op, payload):
        _notify("战队状态或权限已变化，请重新打开战队")
        return False
    return _send(op, fields=payload)


def _clan_confirm(content, op, fields):
    _queue_prompt(content, "确认", lambda: _clan_send(op, fields), "取消", None)


def _clan_choices(title, options, index=0):
    if not options:
        _notify("暂无可用操作")
        return
    label, callback = options[index]
    has_next = len(options) > 1
    _queue_prompt(
        "%s\n%d/%d · %s" % (title, index + 1, len(options), label),
        "选择", callback, "下一项" if has_next else "关闭",
        (lambda: _clan_choices(title, options, (index + 1) % len(options)))
        if has_next else None, close_left=False,
    )


def _clan_directory_request(query="", offset=0):
    _CLAN_SEARCH[0] = query
    if _clan_send("clan_list", {"query": query, "offset": offset}):
        _notify("正在读取战队列表")


def _clan_create():
    def entered_name(name):
        _clan_text_input(
            "输入战队简介，可留空", "",
            lambda description: _clan_confirm(
                "创建战队「%s」？" % name, "clan_create",
                {"name": name, "description": description}),
            lambda: _clan_create())
    _clan_name_input("输入战队名称，最多 7 个字符", "", entered_name, _clan_home)


def _clan_edit(clan):
    def entered_name(name):
        _clan_text_input(
            "输入战队简介，可留空", clan.get("description") or "",
            lambda description: _clan_confirm(
                "保存战队「%s」的资料？" % name, "clan_edit",
                {"clan_id": clan["id"], "name": name, "description": description}),
            lambda: _clan_edit(clan))
    _clan_name_input("编辑战队名称，最多 7 个字符", clan["name"], entered_name, _clan_home)


def _clan_apply(item):
    _clan_text_input(
        "填写申请留言，可留空", "",
        lambda message: _clan_confirm(
            "向「%s」提交入队申请？" % item["name"], "clan_apply",
            {"clan_id": item["id"], "message": message}),
        _clan_home)


def _clan_directory_item(item, back):
    title = "战队：%s\n成员：%s/50\n简介：%s" % (
        _text(item["name"]), item.get("member_count", 0),
        _clan_description_summary(item.get("description")))
    options = [("查看简介", lambda: _clan_description(
        item.get("description"), lambda: _clan_directory_item(item, back)))]
    if _CLAN_LOADED[0] and _CLAN[0] is None:
        options.append(("申请加入", lambda: _clan_apply(item)))
    options.append(("返回列表", back))
    _clan_choices(title, options)


def _handle_clan_directory(event):
    if not _FRIEND_PANEL:
        return
    items = event.get("items")
    if not isinstance(items, list):
        _notify("战队列表数据无效，请重试")
        return
    for item in items:
        if not hasattr(item, "get") or _guid(item.get("id")) is None or not item.get("name"):
            _notify("战队列表数据无效，请重试")
            return
    next_offset = event.get("next_offset")
    if next_offset is not None and (isinstance(next_offset, bool) or
                                    not isinstance(next_offset, (int, _INTEGER)) or next_offset < 0):
        _notify("战队列表分页数据无效，请重试")
        return
    title = "战队列表（共 %s 个）" % event.get("total", len(items))
    options = []
    for item in items:
        options.append(("%s · %s/50" % (_text(item["name"]), item.get("member_count", 0)),
                        lambda item=item: _clan_directory_item(
                            item, lambda: _handle_clan_directory(event))))
    if next_offset is not None:
        options.append(("下一页", lambda: _clan_directory_request(_CLAN_SEARCH[0], next_offset)))
    options.append(("返回战队", _clan_home))
    _clan_choices(title if items else "没有找到战队", options)


def _clan_member_actions(clan, member, back):
    role = clan["viewer_role"]
    target_role = member["role"]
    target = member["player_id"]
    own = _own_guid()
    fields = {"clan_id": clan["id"], "player_id": target}
    options = []
    if role == "leader" and own is not None and target_role != "leader" and _guid(target) != own:
        new_role = "member" if target_role == "officer" else "officer"
        label = "取消副队长" if new_role == "member" else "任命副队长"
        if new_role == "member" or sum(1 for item in clan["members"]
                                       if item["role"] == "officer") < 2:
            options.append((label, lambda: _clan_confirm(
                "%s：%s？" % (label, _text(member["name"])), "clan_role",
                dict(fields, role=new_role))))
        options.append(("转让队长", lambda: _clan_confirm(
            "确定将队长转让给 %s？" % _text(member["name"]), "clan_transfer", fields)))
    if (own is not None and target_role != "leader" and _guid(target) != own and
            (role == "leader" or (role == "officer" and target_role == "member"))):
        options.append(("移出成员", lambda: _clan_confirm(
            "确定将 %s 移出战队？" % _text(member["name"]), "clan_remove", fields)))
    options.append(("返回成员列表", back))
    labels = {"leader": "队长", "officer": "副队长", "member": "成员"}
    _clan_choices("%s · %s" % (_text(member["name"]), labels[target_role]), options)


def _clan_page(clan, page=0):
    if _CLAN[0] is not clan:
        _notify("战队状态已变化，请重新打开战队")
        return
    members = clan["members"]
    pages = max(1, (len(members) + _MEMBERS_PER_PAGE - 1) // _MEMBERS_PER_PAGE)
    start = page * _MEMBERS_PER_PAGE
    roles = {"leader": "队长", "officer": "副队长", "member": "成员"}
    lines = ["战队：%s（%d 人）" % (_text(clan["name"]), len(members))]
    lines.append("成员（%d/%d 页）：" % (page + 1, pages))
    for member in members[start:start + _MEMBERS_PER_PAGE]:
        lines.append("%s · %s" % (_text(member["name"]), roles[member["role"]]))
    if not members:
        lines.append("暂无成员")
    options = []
    if clan["viewer_role"] in ("leader", "officer"):
        for member in members[start:start + _MEMBERS_PER_PAGE]:
            options.append(("%s · %s" % (_text(member["name"]), roles[member["role"]]),
                            lambda member=member: _clan_member_actions(
                                clan, member, lambda: _clan_page(clan, page))))
    if page + 1 < pages:
        options.append(("下一页", lambda: _clan_page(clan, page + 1)))
    if page > 0:
        options.append(("上一页", lambda: _clan_page(clan, page - 1)))
    options.append(("返回战队", _clan_home))
    _clan_choices("\n".join(lines), options)


def _clan_pending_request(clan):
    if _clan_send("clan_pending", {"clan_id": clan["id"]}):
        _notify("正在读取入队申请")


def _handle_clan_pending(event):
    if not _FRIEND_PANEL:
        return
    clan = _CLAN[0]
    if (not _CLAN_LOADED[0] or clan is None or
            clan.get("viewer_role") not in ("leader", "officer") or
            _guid(event.get("clan_id")) != _guid(clan.get("id"))):
        _notify("战队状态已变化，请重新打开战队")
        return
    applications = event.get("applications")
    if not isinstance(applications, list):
        _notify("申请列表数据无效，请重试")
        return
    options = []
    for application in applications:
        if (not hasattr(application, "get") or _guid(application.get("player_id")) is None or
                not application.get("name")):
            _notify("申请列表数据无效，请重试")
            return
        def review(application=application):
            title = "申请人：%s\n留言：%s" % (
                _text(application["name"]), _text(application.get("message") or "无"))
            fields = {"clan_id": clan["id"], "player_id": application["player_id"]}
            _clan_choices(title, [
                ("同意申请", lambda: _clan_confirm(
                    "同意 %s 加入战队？" % _text(application["name"]),
                    "clan_review", dict(fields, approve=True))),
                ("拒绝申请", lambda: _clan_confirm(
                    "拒绝 %s 的申请？" % _text(application["name"]),
                    "clan_review", dict(fields, approve=False))),
                ("返回申请列表", lambda: _handle_clan_pending(event)),
            ])
        options.append((_text(application["name"]), review))
    options.append(("返回战队", _clan_home))
    _clan_choices("入队申请" if applications else "暂无入队申请", options)


def _clan_home():
    if not _CLAN_LOADED[0]:
        _request_clan()
        return
    clan = _CLAN[0]
    options = []
    if clan is None:
        title = "你尚未加入战队"
        options.append(("创建战队", _clan_create))
    else:
        role = clan["viewer_role"]
        labels = {"leader": "队长", "officer": "副队长", "member": "成员"}
        title = "战队：%s · %s\n简介：%s" % (
            _text(clan["name"]), labels[role], _clan_description_summary(clan.get("description")))
        options.append(("查看成员", lambda: _clan_page(clan)))
        options.append(("查看简介", lambda: _clan_description(clan.get("description"), _clan_home)))
        if role in ("leader", "officer"):
            options.append(("入队申请", lambda: _clan_pending_request(clan)))
            options.append(("编辑战队资料", lambda: _clan_edit(clan)))
        if role == "leader":
            options.append(("解散战队", lambda: _clan_confirm(
                "确定解散「%s」？所有成员将离开战队。" % _text(clan["name"]),
                "clan_disband", {"clan_id": clan["id"]})))
        else:
            options.append(("退出战队", lambda: _clan_confirm(
                "确定退出「%s」？" % _text(clan["name"]), "clan_leave",
                {"clan_id": clan["id"]})))
    options.append(("浏览战队", lambda: _clan_directory_request()))
    options.append(("搜索战队", lambda: _clan_name_input(
        "输入战队搜索词", _CLAN_SEARCH[0],
        lambda query: _clan_directory_request(query), _clan_home, allow_empty=True)))
    _clan_choices(title, options)


def _handle_clan(event):
    if "clan" not in event:
        _notify("战队数据无效，请重试")
        return
    clan = event["clan"]
    if clan is not None:
        if (not hasattr(clan, "get") or _guid(clan.get("id")) is None or
                not clan.get("name") or clan.get("viewer_role") not in ("leader", "officer", "member") or
                not isinstance(clan.get("members"), list)):
            _notify("战队数据无效，请重试")
            return
        for member in clan["members"]:
            if (not hasattr(member, "get") or _guid(member.get("player_id")) is None or
                    not member.get("name") or member.get("role") not in ("leader", "officer", "member")):
                _notify("战队成员数据无效，请重试")
                return
    _CLAN[0] = clan
    _CLAN_LOADED[0] = True
    if _FRIEND_PANEL:
        _clan_home()


def _event_peer(event):
    peer = _guid(event.get("peer_guid"))
    if peer is None:
        _notify("服务器返回的玩家信息无效")
    return peer


def _handle_event(event):
    if not hasattr(event, "get"):
        _notify("服务器返回的数据无效")
        return
    kind = event.get("event")
    if kind == "lobby_population":
        import local_lobby_hud
        local_lobby_hud.room_count(event["count"])
    elif kind == "features":
        features = event.get("features")
        if not isinstance(features, list):
            _notify("服务器返回的功能列表无效")
            return
        _FEATURES.clear()
        _FEATURES.update(feature for feature in features if feature in ("clans", "duels", "vote_kick"))
        peers = event.get("duel_peers")
        if isinstance(peers, list):
            _DUEL_PEERS.clear()
            _DUEL_PEERS.update(peer for peer in (_guid(value) for value in peers) if peer is not None)
        if _FRIEND_PANEL:
            try:
                _ensure_friends_button(_FRIEND_PANEL[0])
            except Exception as error:
                print("[private-features] clan button refresh failed: %s" % error)
        _refresh_voice_rows()
    elif kind == "clan_snapshot":
        _handle_clan(event)
    elif kind == "clan_directory":
        _handle_clan_directory(event)
    elif kind == "clan_pending":
        _handle_clan_pending(event)
    elif kind == "clan_result":
        _notify(event.get("message") or "战队操作已完成")
        _request_clan(quiet=True)
    elif kind == "duel_invite":
        peer = _event_peer(event)
        if peer is None:
            return
        name = event.get("peer_name") or peer
        _queue_prompt(
            "%s 邀请你单挑，是否接受？" % name, "接受",
            lambda: _send("duel_answer", peer, True), "拒绝",
            lambda: _send("duel_answer", peer, False),
        )
    elif kind == "duel_started":
        peer = _event_peer(event)
        if peer is not None:
            _DUEL_PEERS.add(peer)
            _refresh_voice_rows()
            _notify("已与 %s 开始单挑" % (event.get("peer_name") or peer))
    elif kind == "duel_rejected":
        _notify("%s 拒绝了单挑申请" % (event.get("peer_name") or "对方"))
    elif kind == "duel_ended":
        peer = _event_peer(event)
        if peer is not None:
            _DUEL_PEERS.discard(peer)
            _refresh_voice_rows()
            _notify("与 %s 的单挑已结束" % (event.get("peer_name") or peer))
    elif kind == "vote_opened":
        target = _guid(event.get("target_guid"))
        vote_id = _vote_id(event.get("vote_id"))
        if target is None or vote_id is None:
            _notify("服务器返回的投票信息无效")
            return
        if vote_id in _PENDING_VOTES:
            return
        _PENDING_VOTES.add(vote_id)
        name = event.get("target_name") or target
        _queue_prompt(
            "是否同意投票移出 %s？" % name, "同意",
            lambda: _answer_vote(vote_id, target, True), "反对",
            lambda: _answer_vote(vote_id, target, False), key=("vote", vote_id),
        )
    elif kind in ("vote_status", "vote_result", "error"):
        if kind == "vote_result":
            vote_id = _vote_id(event.get("vote_id"))
            if vote_id is not None:
                _clear_vote_prompt(vote_id)
        message = event.get("message")
        if message:
            _notify(message)
        else:
            _notify("请求未完成，请重试" if kind == "error" else "投票状态已更新")
    else:
        try:
            import local_room_tools
            if local_room_tools.handle_private_event(event):
                return
        except Exception as error:
            print("[private-features] room event failed: %s" % error)
        print("[private-features] unknown event: %s" % kind)


def _request_clan(quiet=False):
    if "clans" not in _FEATURES:
        return
    if _send("clan_get"):
        _CLAN_LOADED[0] = False
        if not quiet:
            _notify("正在读取战队信息")


def _start_vote(target):
    if "vote_kick" not in _FEATURES:
        return
    if _send("vote_kick", target):
        _notify("投票请求已发送，等待服务器确认")


def _request_duel(target):
    if "duels" not in _FEATURES:
        return
    if _send("duel_invite", target):
        _notify("单挑申请已发送")


def _stop_duel(target):
    if "duels" not in _FEATURES:
        return
    if _send("duel_stop", target):
        _notify("结束请求已发送，等待服务器确认")


def _in_free_build():
    try:
        import xgame.module as module
        return int(module.match_game.match_type) in (300, 301)
    except (ImportError, AttributeError, TypeError, ValueError) as error:
        print("[private-features] match type unavailable: %s" % error)
        return False


def _live_target(value):
    target = _guid(value)
    own = _own_guid()
    if target is None or own is None or target == own:
        return None
    try:
        from xgame import entity
        from xgame.scene import scene_mgr
        scene = scene_mgr.get_server_scene()
        player = entity.get(_INTEGER(target))
        if (scene is not None and player is not None and
                _guid(player.id) == target and player.has_tag("player") and
                player.get_scene() == scene):
            return target
    except (ImportError, AttributeError, TypeError, RuntimeError) as error:
        print("[private-features] scene players unavailable: %s" % error)
    return None


def _act_on_live_target(target, callback):
    if _live_target(target) is None:
        _notify("该玩家已不在当前场景")
        return
    callback(target)


def _voice_vote(state):
    target = _live_target(state["guid"])
    if target is None:
        _notify("该玩家已不在当前场景")
        return
    if "vote_kick" not in _FEATURES:
        return
    name = _text(state["name"]) if state["name"] else target
    _queue_prompt(
        "确定发起投票踢出 %s？" % name, "发起投票",
        lambda: _act_on_live_target(target, _start_vote), "取消", None,
    )


def _voice_duel(state):
    target = _live_target(state["guid"])
    if target is None:
        _notify("该玩家已不在当前场景")
        return
    if "duels" not in _FEATURES or not _in_free_build():
        return
    _act_on_live_target(target, _stop_duel if target in _DUEL_PEERS else _request_duel)


def _bind_button_release(button, callback):
    import ccui

    def on_touch(_sender, touch_or_event, event=None):
        if event is None:
            event = touch_or_event
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            callback()

    button.addTouchEventListener(on_touch)


def _new_voice_button(parent, label, callback, width=96, skin=None):
    import local_native_ui as native
    import ccui
    button = ccui.Button.create()
    native.style(button, skin or native.OUTLINE, width, 62 if skin else 40)
    button.setTitleText(_engine_text(label))
    button.setTitleFontSize(22 if skin else 18)

    _bind_button_release(button, callback)
    parent.addChild(button)
    return button


def _node_rect(node):
    rect = node.getBoundingBox()
    if hasattr(rect, "origin"):
        return (rect.origin.x, rect.origin.y, rect.size.width, rect.size.height)
    return (rect.x, rect.y, rect.width, rect.height)


def _voice_row_positions(widget, count):
    paths = ("NodeRankList/Frame/TextName", "NodeRankList/Frame/BtnShield",
             "NodeRankList/Frame/BtnReport", "NodeRankList/Frame/BtnAddFriends")
    try:
        nodes = [widget[path].get_widget() for path in paths]
        parent = nodes[0].getParent()
        if parent is None or any(node.getParent() != parent for node in nodes):
            return None
        size = parent.getContentSize()
        y = nodes[1].getPositionY()
        if y - 20 < 0 or y + 20 > size.height:
            return None
        occupied = []
        for node in nodes:
            x, _y, width, height = _node_rect(node)
            if width <= 0 or height <= 0:
                return None
            left, right = max(0, x - 4), min(size.width, x + width + 4)
            if left >= right:
                return None
            occupied.append((left, right))
        needed = count * 96 + (count - 1) * 8
        start = 0
        for left, right in sorted(occupied) + [(size.width, size.width)]:
            if left - start >= needed:
                return parent, [(start + 48 + index * 104, y) for index in range(count)]
            start = max(start, right)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        print("[private-features] player row bounds unavailable: %s" % error)
    return None


def _voice_candidates():
    candidates = []
    seen = set()
    for state in list(_VOICE_ROWS.values()):
        target = _live_target(state["guid"])
        if target is not None and target not in seen:
            candidates.append({"guid": target, "name": state["name"] or target})
            seen.add(target)
    return candidates


def _select_voice_candidate(footer, candidates, index):
    if _VOICE_FOOTER[0] is not footer:
        return
    candidate = candidates[index]

    def select():
        if _VOICE_FOOTER[0] is footer and _live_target(candidate["guid"]) is not None:
            footer["selected"] = candidate
            _refresh_voice_footer()
        else:
            _notify("该玩家已不在当前场景")

    has_next = len(candidates) > 1
    _queue_prompt(
        "选择玩家：%s（%d/%d）" % (_text(candidate["name"]), index + 1, len(candidates)),
        "选中", select, "下一位" if has_next else "取消",
        (lambda: _select_voice_candidate(footer, candidates, (index + 1) % len(candidates)))
        if has_next else None, close_left=False,
    )


def _choose_voice_candidate():
    footer = _VOICE_FOOTER[0]
    candidates = _voice_candidates()
    if footer is None:
        return
    if not candidates:
        _notify("暂无可选的同场玩家")
        return
    _select_voice_candidate(footer, candidates, 0)


def _footer_action(callback):
    footer = _VOICE_FOOTER[0]
    if footer is not None and footer["selected"] is not None:
        callback(footer["selected"])


def _make_voice_footer(panel):
    import cc
    nodes = [panel._list_view.get_widget(), panel._peo_list_view.get_widget()]
    parent = nodes[0].getParent()
    if parent is None or nodes[1].getParent() != parent:
        raise RuntimeError("人员列表不在同一操作区域")
    dimensions = []
    for node in nodes:
        size = node.getContentSize()
        anchor = node.getAnchorPoint()
        rect = _node_rect(node)
        if size.height <= 0 or rect[3] <= 0:
            raise RuntimeError("人员列表尺寸不可用")
        dimensions.append((node, size.width, size.height, node.getPositionX(),
                           node.getPositionY(), anchor.y, rect))
    left = max(item[6][0] for item in dimensions)
    right = min(item[6][0] + item[6][2] for item in dimensions)
    bottom = max(item[6][1] for item in dimensions)
    top = min(item[6][1] + item[6][3] for item in dimensions)
    if right - left < 208 or top - bottom <= 92:
        raise RuntimeError("人员列表没有足够的底部操作空间")

    footer = {"selected": None, "buttons": [], "dimensions": dimensions, "installing": True}
    _VOICE_FOOTER[0] = footer
    try:
        for node, width, height, x, y, anchor_y, rect in dimensions:
            shift = bottom + 92 - rect[1]
            node.setContentSize(cc.Size(width, height - shift * height / float(rect[3])))
            node.setPosition(x, y + shift * (1 - anchor_y))
        center = (left + right) / 2.0
        footer["select"] = _new_voice_button(parent, "选择玩家", _choose_voice_candidate,
                                             right - left - 8)
        footer["buttons"].append(footer["select"])
        footer["select"].setPosition(center, bottom + 68)
        footer["vote"] = _new_voice_button(parent, "投票踢出",
                                           lambda: _footer_action(_voice_vote))
        footer["buttons"].append(footer["vote"])
        footer["duel"] = _new_voice_button(parent, "单挑申请",
                                           lambda: _footer_action(_voice_duel))
        footer["buttons"].append(footer["duel"])
        footer["center"] = center
        footer["bottom"] = bottom
    except Exception:
        try:
            _remove_voice_footer(footer)
        finally:
            _VOICE_FOOTER[0] = None
        raise
    footer["installing"] = False
    return footer


def _remove_voice_footer(footer):
    import cc
    for button in footer["buttons"]:
        button.removeFromParent()
    for node, width, height, x, y, _anchor_y, _rect in footer["dimensions"]:
        node.setContentSize(cc.Size(width, height))
        node.setPosition(x, y)


def _refresh_voice_footer():
    footer = _VOICE_FOOTER[0]
    if _VOICE_CLEARING[0] or (footer is not None and footer.get("installing")):
        return
    needs_footer = any(state.get("footer") for state in _VOICE_ROWS.values())
    if footer is None and needs_footer and _VOICE_PANEL[0] is not None:
        footer = _make_voice_footer(_VOICE_PANEL[0])
        _VOICE_FOOTER[0] = footer
    if footer is None:
        return
    vote = _is_private_endpoint() and "vote_kick" in _FEATURES
    duel = _is_private_endpoint() and "duels" in _FEATURES and _in_free_build()
    selected = footer["selected"]
    if selected is not None and _live_target(selected["guid"]) is None:
        selected = None
        footer["selected"] = None
    if selected:
        # Keep the selected name inside the reserved footer, including on
        # Python 2 builds that represent non-BMP characters as surrogate pairs.
        text = _text(selected["name"]).replace("\n", " ").replace("\r", " ")
        glyphs = []
        for character in text:
            if (glyphs and 0xDC00 <= ord(character) <= 0xDFFF and
                    0xD800 <= ord(glyphs[-1][-1]) <= 0xDBFF):
                glyphs[-1] += character
            else:
                glyphs.append(character)
        limit = max(1, int(footer["select"].getContentSize().width / 18) - 4)
        name = "".join(glyphs[:limit]) + ("…" if len(glyphs) > limit else "")
        selection_label = "已选：%s" % name
    else:
        selection_label = "选择玩家"
    footer["select"].setTitleText(_engine_text(selection_label))
    footer["select"].setVisible(vote or duel)
    footer["vote"].setVisible(vote)
    footer["duel"].setVisible(duel)
    footer["vote"].setTouchEnabled(selected is not None and vote)
    footer["duel"].setTouchEnabled(selected is not None and duel)
    footer["duel"].setTitleText(_engine_text(
        "结束单挑" if selected is not None and selected["guid"] in _DUEL_PEERS else "单挑申请"))
    center, bottom = footer["center"], footer["bottom"]
    footer["vote"].setPosition(center - 52 if duel else center, bottom + 22)
    footer["duel"].setPosition(center + 52 if vote else center, bottom + 22)


def _refresh_voice_row(state):
    live = _is_private_endpoint() and _live_target(state["guid"]) is not None
    vote = live and "vote_kick" in _FEATURES
    duel = live and "duels" in _FEATURES and _in_free_build()
    actions = (["vote"] if vote else []) + (["duel"] if duel else [])
    layout = _voice_row_positions(state["widget"], len(actions)) if actions else None
    state["footer"] = bool(actions and layout is None)
    for kind, button in list(state["buttons"].items()):
        if layout is None or kind not in actions or button.getParent() != layout[0]:
            button.removeFromParent()
            del state["buttons"][kind]
    if layout is not None:
        parent, positions = layout
        for kind, position in zip(actions, positions):
            button = state["buttons"].get(kind)
            if button is None:
                callback = _voice_vote if kind == "vote" else _voice_duel
                button = _new_voice_button(parent, "投票踢出" if kind == "vote" else "单挑申请",
                                           lambda callback=callback: callback(state))
                state["buttons"][kind] = button
            if kind == "duel":
                button.setTitleText(_engine_text(
                    "结束单挑" if _guid(state["guid"]) in _DUEL_PEERS else "单挑申请"))
            button.setPosition(*position)


def _refresh_voice_rows():
    for state in list(_VOICE_ROWS.values()):
        try:
            _refresh_voice_row(state)
        except Exception as error:
            print("[private-features] player action refresh failed: %s" % error)
    try:
        _refresh_voice_footer()
    except Exception as error:
        print("[private-features] player footer refresh failed: %s" % error)


def _clear_voice_rows():
    _VOICE_CLEARING[0] = True
    try:
        for state in list(_VOICE_ROWS.values()):
            for button in state["buttons"].values():
                try:
                    button.removeFromParent()
                except Exception as error:
                    print("[private-features] player action removal failed: %s" % error)
        _VOICE_ROWS.clear()
        footer = _VOICE_FOOTER[0]
        _VOICE_FOOTER[0] = None
        _VOICE_PANEL[0] = None
        if footer is not None:
            try:
                _remove_voice_footer(footer)
            except Exception as error:
                print("[private-features] player footer removal failed: %s" % error)
    finally:
        _VOICE_CLEARING[0] = False


def _patch_voice_panel(namespace):
    cls = namespace.get("Panel")
    if cls is None or getattr(cls, "_local_private_voice_wrapped", False):
        return
    original_loaded = cls.loaded
    original_bind = cls.on_bp_btn_show
    original_close = cls.on_close

    def loaded(self):
        _clear_voice_rows()
        _VOICE_PANEL[0] = self
        result = original_loaded(self)
        if _is_private_endpoint():
            _request_features()
            _refresh_voice_rows()
        return result

    def bind(self, widget, guid, name):
        result = original_bind(self, widget, guid, name)
        if _VOICE_CLEARING[0] or not _is_private_endpoint():
            return result
        try:
            _VOICE_PANEL[0] = self
            state = _VOICE_ROWS.get(id(widget))
            if state is None:
                state = {"widget": widget, "buttons": {}}
                _VOICE_ROWS[id(widget)] = state
            state["guid"] = guid
            state["name"] = name
            _refresh_voice_row(state)
            _refresh_voice_footer()
        except Exception as error:
            print("[private-features] player action injection failed: %s" % error)
        return result

    def close(self, widget, event):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            _clear_voice_rows()
        return original_close(self, widget, event)

    cls.loaded = loaded
    cls.on_bp_btn_show = bind
    cls.on_close = close
    cls._local_private_voice_wrapped = True


class _ClanTabAction(object):
    def _request_clan_from_panel(self, _tab=None):
        _request_clan()


_CLAN_TAB_ACTION = _ClanTabAction()


def _new_friends_button(panel, anchor):
    source = anchor.get_widget()
    parent = source.getParent()
    if parent is None:
        raise RuntimeError("添加好友栏目没有父节点")
    button = anchor.clone(panel)
    button.set_text(_engine_text("战队"))
    button.set_click_cb(_CLAN_TAB_ACTION._request_clan_from_panel)
    node = button.get_widget()
    button.set_position(source.getPositionX(),
                        source.getPositionY() - source.getContentSize().height)
    button.set_select(False)
    button.set_visible(True)
    parent.addChild(node)
    return button


def _ensure_friends_button(panel):
    if "clans" not in _FEATURES:
        if _CLAN_TAB[0] is not None:
            _CLAN_TAB[0].get_widget().setVisible(False)
        return
    from staticdata import cocos_const
    import xgame.module as module
    tabs = module.social_frame_panel_mgr.frame_mgr.get_tabs()
    anchor = tabs[cocos_const.FRAME_TAB_INDEX_SOCIAL_ADDFRIEND]
    parent = anchor.get_widget().getParent()
    old = _CLAN_TAB[0]
    if old is not None:
        node = old.get_widget()
        old_parent = node.getParent()
        if old_parent == parent and parent is not None:
            node.setVisible(True)
            return
        if old_parent is not None:
            node.removeFromParent()
        _CLAN_TAB[0] = None
    _CLAN_TAB[0] = _new_friends_button(panel, anchor)


def _patch_friends_panel(namespace):
    cls = namespace.get("Panel")
    if cls is None or getattr(cls, "_local_private_clan_wrapped", False):
        return
    original = cls.loaded
    original_show = getattr(cls, "on_show", None)
    original_hide = getattr(cls, "on_hide", None)

    def loaded(self):
        result = original(self)
        if _is_private_endpoint():
            try:
                _FRIEND_PANEL[:] = [self]
                _request_features()
                _ensure_friends_button(self)
            except Exception as error:
                print("[private-features] clan button injection failed: %s" % error)
        return result

    cls.loaded = loaded
    if original_show is not None:
        def show(self):
            result = original_show(self)
            if _is_private_endpoint() and (not _FRIEND_PANEL or _FRIEND_PANEL[0] is not self):
                _FRIEND_PANEL[:] = [self]
                _request_features()
                try:
                    _ensure_friends_button(self)
                except Exception as error:
                    print("[private-features] clan button refresh failed: %s" % error)
            return result
        cls.on_show = show
    if original_hide is not None:
        def hide(self):
            if _FRIEND_PANEL and _FRIEND_PANEL[0] is self:
                _close_clan_input()
                _FRIEND_PANEL[:] = []
            return original_hide(self)
        cls.on_hide = hide
    cls._local_private_clan_wrapped = True


def _patch_relation(namespace):
    cls = namespace.get("Module")
    if cls is None:
        return
    original = cls.sync_relation_info
    if getattr(original, "_local_private_features_wrapped", False):
        return

    def sync(self, info):
        if _is_private_endpoint() and hasattr(info, "get") and _EVENT_KEY in info:
            clean = dict(info)
            event = clean.pop(_EVENT_KEY)
            # A standalone feature event carries no native player record.
            result = original(self, clean) if clean else None
            _sync_session()
            _handle_event(event)
            return result
        return original(self, info)

    sync._local_private_features_wrapped = True
    cls.sync_relation_info = sync


def install(namespace):
    if not _is_private_endpoint():
        return
    cls = namespace.get("Panel")
    if cls is not None:
        if hasattr(cls, "on_bp_btn_show") and hasattr(cls, "_update_rank_list_item"):
            _patch_voice_panel(namespace)
        elif hasattr(cls, "_after_init"):
            _patch_friends_panel(namespace)
    module = namespace.get("Module")
    if module is not None and hasattr(module, "sync_relation_info"):
        _patch_relation(namespace)
