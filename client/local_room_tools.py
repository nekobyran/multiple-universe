# -*- coding: utf-8 -*-
"""Eight recovered room phrases, room passwords and owner mute entry."""

from __future__ import unicode_literals

_PHRASES = (
    u"前方有危险！", u"当心敌人绕后！", u"当心侧翼危险！", u"当心高台危险！",
    u"集合，到我这里来！", u"进攻，向前推进！",
    u"防守，保护该区域！", u"我需要帮助！",
)
_PRIVATE = {}
_PENDING = []
_ROOM_PANEL = [None]
_JOIN_PANEL = [None]
_JOIN = [None]

RACE_CUSTOM_MATCH_TYPE = 1004
RACE_SETTING_KEYS = ("race_laps", "race_armed")


def _pf():
    import local_private_features
    return local_private_features


def is_room_owner():
    import xgame.module as module
    panel = _ROOM_PANEL[0]
    owner = getattr(panel, "_local_room_owner_id", None)
    if owner is None:
        owner = module.custom_room.room_owner_id
    return bool(owner and module.hero_data.get_hero_id() == owner)


def _private():
    try:
        return _pf()._is_private_endpoint()
    except Exception:
        return False


def _notify(text):
    try:
        _pf()._notify(text)
    except Exception as error:
        print("[room-tools] notification failed: %s" % error)


def _choice_panel(panel):
    import local_garage_archive as garage
    import local_native_ui as native
    frame = panel._frame.get_widget()
    size = frame.getContentSize()
    width = min(832, size.width - 48)
    height = min(460, size.height - 40)
    content = native.surface(frame, width, height, size.width * .5, size.height * .5,
                             "LocalRoomQuickPhrases")

    def close():
        native.dismiss(content)

    def send(phrase):
        close()
        _send_phrase(phrase)

    garage._raw_text(content, "战术短语", 28, 120, height - 33, native.TEAL)
    native.close_button(content, close, width, height)
    row_height = (height - 94) * .25
    for index, phrase in enumerate(_PHRASES):
        garage._raw_button(
            content, phrase, lambda phrase=phrase: send(phrase),
            width * (.265 + .47 * (index % 2)),
            height - 80 - row_height * (index // 2 + .5),
            width * .44, row_height - 10, 23, native.OUTLINE)


def _send_phrase(text):
    try:
        from share import share_const
        from common.chat import chat_mgr
        chat_mgr.send_chat(int(share_const.CHANNEL_ROOM),
                           _pf()._engine_text(text))
    except Exception as error:
        print("[room-tools] phrase send failed: %s" % error)
        _notify("战术短语发送失败")


def _input(panel, title, initial, submit):
    pf = _pf()
    def done(value):
        submit(pf._text(value).strip())
    pf._clan_input(title, initial, done, None, panel)
    state = pf._CLAN_INPUT[0]
    if state is None:
        return
    try:
        state["field"].set_place_holder(pf._engine_text("请输入房间密码"))
    except Exception:
        pass


def _set_password(panel):
    if not is_room_owner():
        _notify("只有房主可以设置房间密码")
        return

    def submit(value):
        if len(value) > 32 or any(ord(char) < 32 for char in value):
            _notify("房间密码需为 0-32 个字")
        elif not _pf()._send(
                "room_password_set", fields={"password": value}):
            _notify("房间密码设置失败")

    _input(panel, "房间密码（留空关闭）", "", submit)


def send_room_mute(target, duration=600):
    if not is_room_owner():
        _notify("只有房主可以禁言")
        return False
    try:
        return _pf()._send(
            "room_mute", target, fields={"duration": int(duration)})
    except Exception as error:
        print("[room-tools] room mute failed: %s" % error)
        return False


def _required(room_info):
    for setting in room_info.get("room_settings", ()):
        if setting.get("key") == "password_required":
            return str(setting.get("value")).lower() in ("1", "true")
    return False


def _ask_join(args, kwargs):
    try:
        from ui import ui_mgr
        from staticdata import cocos_const
        panel = ui_mgr.get_panel(cocos_const.PANEL_ID_JOIN_CUSTOM_ROOM)
    except Exception:
        panel = None
    panel = panel or _JOIN_PANEL[0] or _ROOM_PANEL[0]
    if panel is None:
        _notify("无法打开密码输入框")
        return
    _PENDING[:] = [args, kwargs]
    _input(panel, "输入房间密码", "", _submit_join)


def _submit_join(password):
    if not _PENDING:
        return
    room_id = _PENDING[0][1] if len(_PENDING[0]) > 1 else _PENDING[1].get("room_id")
    if not password or len(password) > 32:
        _notify("请输入 1-32 位房间密码")
        _PENDING[:] = []
        return
    if not _pf()._send("room_password_auth", fields={
            "room_id": str(room_id), "password": password}):
        _PENDING[:] = []


def handle_private_event(event):
    kind = event.get("event") if hasattr(event, "get") else None
    if kind == "online_room_grant":
        import local_online_rooms
        local_online_rooms.accept_grant(event)
        return True
    if kind and kind.startswith("online_"):
        import local_online_chat
        return local_online_chat.handle_event(event)
    if kind == "room_password_ok" and _PENDING:
        args, kwargs = _PENDING[0], _PENDING[1]
        _PENDING[:] = []
        original = _JOIN[0]
        if original is not None:
            original(*args, **kwargs)
        return True
    if kind == "room_password_error":
        if _PENDING:
            _PENDING[:] = []
            _notify(event.get("message") or "房间密码错误")
        return True
    if kind in ("room_password_set_ok", "room_mute_ok"):
        _notify("房间密码已更新" if kind == "room_password_set_ok"
                else "房间禁言已生效")
        return True
    if kind == "error" and _PENDING:
        _PENDING[:] = []
        return True
    return False


def _buttons(panel):
    from local_lobby_widgets import waiting_tool
    import local_online_rooms
    root = panel._frame.get_widget()
    buttons = getattr(panel, "_private_room_buttons", None)
    if _private() and (buttons is None or buttons[0].getParent() is None):
        tactical = waiting_tool(root, 2, "短语", "icon/image_chat", lambda: _choice_panel(panel))
        password = waiting_tool(root, 3, "密码", "icon/icon_lock", lambda: _set_password(panel))
        chat = waiting_tool(root, 1, "聊天", "icon/image_chat", lambda: _open_online_chat(panel))
        panel._private_room_buttons = (tactical, password, chat)
        buttons = panel._private_room_buttons
    if buttons is not None:
        for button in buttons:
            button.setVisible(_private())
        if _private():
            buttons[1].setVisible(is_room_owner())
    manager = getattr(panel, "_local_online_room_manager", None)
    available = local_online_rooms.has_session()
    if available and (manager is None or manager.getParent() is None):
        manager = waiting_tool(root, 4, "管理", "icon/icon_setting", open_room_manager)
        panel._local_online_room_manager = manager
    if manager is not None:
        manager.setVisible(available)


def _open_online_chat(panel):
    import local_online_chat
    local_online_chat.open_panel(panel)


def open_room_manager():
    import local_online_rooms
    if not local_online_rooms.has_session():
        _refresh_online_room_controls()
        _notify("当前没有可管理的房间")
        return
    import local_online_chat
    local_online_chat.close_panel()
    panel = _ROOM_PANEL[0]
    button = getattr(panel, "_local_online_room_manager", None) if panel else None
    if button is not None:
        button.setVisible(False)
    try:
        local_online_rooms.open_panel()
    except Exception as error:
        print("[room-tools] room manager failed: %s" % error)
        _refresh_online_room_controls()
        _notify("无法打开房间管理")


def _refresh_online_room_controls():
    panel = _ROOM_PANEL[0]
    if panel is not None and not panel.is_hiding() and not panel._is_deleted:
        _buttons(panel)
    import local_online_chat
    local_online_chat.refresh_room_controls()


def _install_room_manager_refresh():
    import local_online_rooms
    cls = local_online_rooms.Browser
    original = cls.close
    if getattr(original, "_local_room_controls_refresh", False):
        return

    def close(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        try:
            _refresh_online_room_controls()
        except Exception as error:
            print("[room-tools] room control refresh failed: %s" % error)
        return result

    close._local_room_controls_refresh = True
    cls.close = close


def _install_online_chat():
    import local_online_chat
    local_online_chat.install()


def _install_room():
    from xgame.panel.lobby import main_custom_room_panel, main_party_custom_room_panel
    for cls in (main_party_custom_room_panel.Panel, main_custom_room_panel.Panel):
        _install_room_panel(cls)


def _install_room_panel(cls):
    if getattr(cls, "_local_room_tools_wrapped", False):
        return
    original_loaded = cls.loaded
    original_owner = cls.on_room_owner_change

    def loaded(self, *args, **kwargs):
        result = original_loaded(self, *args, **kwargs)
        _ROOM_PANEL[0] = self
        _buttons(self)
        if _private():
            import local_online_chat
            local_online_chat.set_scene_panel(self)
        return result

    def on_room_owner_change(self, room_owner_id):
        result = original_owner(self, room_owner_id)
        self._local_room_owner_id = room_owner_id
        if _ROOM_PANEL[0] is self and not self.is_hiding() and not self._is_deleted:
            _buttons(self)
        return result

    cls.loaded = loaded
    cls.on_room_owner_change = on_room_owner_change
    cls._local_room_tools_wrapped = True


def _install_search():
    from xgame.panel.lobby import join_custom_room_panel
    cls = join_custom_room_panel.Panel
    if getattr(cls, "_local_room_password_search", False):
        return
    original = cls.show_search_result

    def show_search_result(self, find_room, room_info=None):
        _JOIN_PANEL[0] = self
        if find_room and room_info:
            room_id = int(room_info["room_id"])
            if _required(room_info):
                _PRIVATE[room_id] = True
            else:
                _PRIVATE.pop(room_id, None)
        return original(self, find_room, room_info)

    cls.show_search_result = show_search_result
    cls._local_room_password_search = True


def _install_join():
    from utils import party_utils
    if getattr(party_utils.joint_room, "_local_room_password_join", False):
        return
    _JOIN[0] = party_utils.joint_room

    def joint_room(*args, **kwargs):
        room_id = args[1] if len(args) > 1 else kwargs.get("room_id")
        try:
            room_id = int(room_id)
        except (TypeError, ValueError):
            room_id = None
        if _private() and _PRIVATE.get(room_id):
            _ask_join(args, kwargs)
            return None
        return _JOIN[0](*args, **kwargs)

    joint_room._local_room_password_join = True
    party_utils.joint_room = joint_room


class _FirstEight(object):
    def __init__(self, data):
        self.data = data

    def values(self):
        return sorted(
            self.data.values(), key=lambda row: int(row.get("idx", 0)))[:8]


def _install_fast_chat():
    from xgame.panel.map import minimap_panel
    cls = minimap_panel.Panel
    if getattr(cls, "_local_room_fast_chat", False):
        return
    original = cls._init_fast_chat_word

    def init_fast_chat_word(self):
        if not _private():
            return original(self)
        import staticdata.info_chat_combat_fast_word as fast_word
        old = fast_word.DATA
        fast_word.DATA = _FirstEight(old)
        try:
            result = original(self)
        finally:
            fast_word.DATA = old
        try:
            import local_online_chat
            local_online_chat.set_scene_panel(self)
        except Exception as error:
            print("[room-tools] scene chat unavailable: %s" % error)
        return result

    cls._init_fast_chat_word = init_fast_chat_word
    cls._local_room_fast_chat = True


def _install_race_settings():
    """Add the private server's race rules to the native room settings."""
    if not _private():
        return
    from utils import lobby_utils
    config = getattr(lobby_utils, "CUSTOM_MATCH_ROOM_CONFIG_DATA", None)
    sort_config = getattr(lobby_utils, "CUSTOM_MATCH_SORT_KEYS", None)
    if not isinstance(config, dict) or not isinstance(sort_config, dict):
        print("[room-tools] native race setting tables unavailable")
        return
    race_config = config.get(RACE_CUSTOM_MATCH_TYPE)
    if not isinstance(race_config, dict):
        race_config = {}
        config[RACE_CUSTOM_MATCH_TYPE] = race_config
    race_config.update({
        "race_laps": {
            "room_setting": "race_laps",
            "type": ("1", "2", "3", "5"),
            "type_2_value": {"1": 1, "2": 2, "3": 3, "5": 5},
            "default_type": "1",
            "show_name": "圈数",
            "type_2_name": {
                "1": "1圈", "2": "2圈", "3": "3圈", "5": "5圈"},
        },
        "race_armed": {
            "room_setting": "race_armed",
            "type": ("pure", "armed"),
            "type_2_value": {"pure": 0, "armed": 1},
            "default_type": "pure",
            "show_name": "竞速模式",
            "type_2_name": {"pure": "纯竞速", "armed": "武装竞速"},
        },
    })
    # The original Python 2 list renderer calls str() on the title and
    # option labels. Supply the same UTF-8 bytes as its native data rows.
    for key in RACE_SETTING_KEYS:
        row = race_config[key]
        row["show_name"] = _pf()._engine_text(row["show_name"])
        row["type_2_name"] = dict(
            (choice, _pf()._engine_text(label))
            for choice, label in row["type_2_name"].items())
    keys = sort_config.get(RACE_CUSTOM_MATCH_TYPE)
    try:
        keys = list(keys or ())
    except TypeError:
        keys = []
    for key in RACE_SETTING_KEYS:
        if key not in keys:
            keys.append(key)
    sort_config[RACE_CUSTOM_MATCH_TYPE] = keys


def install():
    if _PRIVATE.get("__installed__"):
        return
    for installer in (
            _install_room, _install_search, _install_join, _install_fast_chat,
            _install_race_settings, _install_online_chat, _install_room_manager_refresh):
        try:
            installer()
        except Exception as error:
            print("[room-tools] install incomplete: %s" % error)
    _PRIVATE["__installed__"] = True
