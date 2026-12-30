# -*- coding: utf-8 -*-
"""Private-server administrator rows in the original player avatar menu.

``tools/build_admin_menu_patch.py`` appends this call to the original
``xgame/panel/lobby/lobby_player_menu_mgr.nxs`` module:

    from local_admin_menu import install
    install(globals())

``install`` only edits the module's existing ``_BTN_FUNC``/``_SYS_BTN``
tables.  The original menu renderer and CSB layout stay untouched.  The
server remains authoritative: these rows are a UI convenience and the
server must validate every Game1000 order.

Admin flag
----------
``c_player_data(1502)`` carries ``json_data`` and the original client stores
it in ``xgame.module.relation.player_info``.  The private server puts the
current account's level in the own-player record:

    {"<own_guid>": {"admin_level": 3, ...}, ...}

``admin_level()`` is the single client-side read point; a top-level
``{"admin_level": n}`` record is also accepted.  No original server sends
this key, so the rows stay hidden there.
"""

import json

OPT_MUTE = 31
OPT_BAN = 32
OPT_KICK = 33
OPT_SPECTATE = 34

_DEFAULT_MUTE_SECONDS = 600
_DEFAULT_BAN_SECONDS = 86400

_BUTTON_ROWS = (
    (OPT_MUTE, "禁言", "_check_mute", "_click_mute"),
    (OPT_BAN, "封号", "_check_admin", "_click_ban"),
    (OPT_KICK, "强制踢出", "_check_admin", "_click_kick"),
    (OPT_SPECTATE, "强制观战", "_check_admin", "_click_spectate"),
)

_CATEGORY_NAMES = (
    "PLAYER_MENU_CATEGORY_TEAM",
    "PLAYER_MENU_CATEGORY_FRIEND",
    "PLAYER_MENU_CATEGORY_CHAT",
    "PLAYER_MENU_CATEGORY_ROOM",
    "PLAYER_MENU_CATEGORY_ROOM_OWNER",
    "PLAYER_MENU_CATEGORY_RANKLIST",
)


def _player_info():
    try:
        import xgame.module as module
        return getattr(getattr(module, "relation", None), "player_info", None)
    except Exception:
        return None


def _own_guid():
    try:
        import xgame.module as module
        return int(module.hero_data.get_hero_id())
    except Exception:
        return 0


def _as_guid(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_level(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def admin_level():
    """Return the local account's server-provided admin level (0 = none)."""
    info = _player_info()
    if info is None or not hasattr(info, "get"):
        return 0
    own_guid = _own_guid()
    for key in (own_guid, str(own_guid)):
        if not key:
            continue
        entry = info.get(key)
        if entry is not None and hasattr(entry, "get"):
            level = entry.get("admin_level")
            if level is not None:
                return _as_level(level)
    level = info.get("admin_level")
    return _as_level(level) if level is not None else 0


def _notify(text):
    try:
        from common.message import message
        message.show_custom_message(text)
    except Exception:
        pass


def build_order(action, target, duration=None, scope=None):
    """Build the Game1000 ``order`` string for one administrator action.

    Game1000 has a single string field.  ``$$`` is the prefix the original
    debug wizard already puts on server commands; the JSON body is this
    private server's command grammar.  The server must still validate the
    actor and target.  ``duration`` is seconds and is converted to the two
    absolute timestamps used by Game1680 on the server side.
    """
    payload = {"v": 1, "action": action, "target": _as_guid(target)}
    if duration is not None:
        payload["duration"] = int(duration)
    if scope:
        payload["scope"] = scope
    return "$$" + json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _submit(action, target, label, duration=None, scope=None):
    guid = _as_guid(target)
    if not guid or guid < 0:
        _notify("提交失败：目标玩家无效")
        return
    order = build_order(action, guid, duration, scope)
    try:
        import client2game
        client2game.s_gm_order(order)
    except Exception:
        _notify("提交失败：网络未就绪")
        return
    _notify("已提交：%s（%s）" % (label, guid))


def _check_admin(guid):
    if admin_level() <= 0:
        return False
    own_guid = _own_guid()
    target = _as_guid(guid)
    return not (own_guid and target == own_guid)


def _check_mute(guid):
    if admin_level() > 0:
        return _check_admin(guid)
    try:
        import local_room_tools
        return bool(local_room_tools.is_room_owner()
                    and _as_guid(guid) not in (None, _own_guid()))
    except Exception:
        return False


def _click_mute(guid, category, extra_info):
    if admin_level() > 0:
        _submit("mute", guid, "禁言", _DEFAULT_MUTE_SECONDS, "all")
        return
    try:
        import local_room_tools
        if local_room_tools.send_room_mute(guid, _DEFAULT_MUTE_SECONDS):
            _notify("已提交房间禁言")
    except Exception:
        _notify("房间禁言不可用")


def _click_ban(guid, category, extra_info):
    _submit("ban", guid, "封号", _DEFAULT_BAN_SECONDS, "account")


def _click_kick(guid, category, extra_info):
    _submit("kick", guid, "强制踢出")


def _click_spectate(guid, category, extra_info):
    _submit("spectate", guid, "强制观战")


def _install(namespace):
    """Idempotently add the administrator rows to one loaded menu module."""
    if namespace.get("_local_admin_menu_installed"):
        return
    try:
        btn_func = namespace["_BTN_FUNC"]
        sys_btn = namespace["_SYS_BTN"]
        const = namespace["const"]
    except KeyError:
        return

    namespace["_check_admin"] = _check_admin
    namespace["_check_mute"] = _check_mute
    namespace["_click_mute"] = _click_mute
    namespace["_click_ban"] = _click_ban
    namespace["_click_kick"] = _click_kick
    namespace["_click_spectate"] = _click_spectate

    for opt_code, label, check_name, click_name in _BUTTON_ROWS:
        btn_func[opt_code] = (label, check_name, click_name)

    for const_name in _CATEGORY_NAMES:
        category = getattr(const, const_name, None)
        if category is None or category not in sys_btn:
            continue
        rows = list(sys_btn[category])
        for opt_code, _label, _check_name, _click_name in _BUTTON_ROWS:
            if opt_code not in rows:
                rows.append(opt_code)
        sys_btn[category] = rows

    namespace["_local_admin_menu_installed"] = True


def install(namespace):
    """Patch one menu module without letting a failure break its original rows."""
    try:
        _install(namespace)
    except Exception:
        print("[local-admin] menu injection failed")
