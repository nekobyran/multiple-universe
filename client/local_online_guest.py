# -*- coding: utf-8 -*-
"""Temporary native guest login through the room's loopback bridge.

connect() schedules a login; status() reports its progress. The pairing is
kept in memory and is never copied into the normal account or endpoint store.
"""
from __future__ import unicode_literals

import local_identity

try:
    _INTEGER_TYPES = (int, long)
    _TEXT_TYPES = (basestring,)
except NameError:
    _INTEGER_TYPES = (int,)
    _TEXT_TYPES = (str,)

_ACTIVE = [None]
_LAST_STATUS = ["idle"]
_RESUME = [None]
_RETURN = [None]
_CLEANUPS = []
_LAST_CLEANUP = ["idle"]
_HEX = "0123456789abcdefABCDEF"
_HOST = "127.0.0.1"


def _positive(value, maximum):
    return (not isinstance(value, bool) and isinstance(value, _INTEGER_TYPES)
            and 0 < value <= maximum)


def _contract(bridge, session):
    if not isinstance(bridge, dict) or not isinstance(session, dict):
        raise ValueError("访客代理或房间会话格式无效")
    ports = {}
    for key in ("auth_port", "login_port", "game_port"):
        value = bridge.get(key)
        if not _positive(value, 65535):
            raise ValueError("访客代理端口无效")
        ports[key] = value
    room_id = session.get("room_id")
    native_id = session.get("native_player_id")
    pairing = session.get("pairing")
    if (session.get("guest") is not True or session.get("game_join_ready") is False
            or not _positive(room_id, (1 << 63) - 1)
            or not _positive(native_id, (1 << 63) - 1)
            or not isinstance(pairing, dict)):
        raise ValueError("访客房间会话尚未准备好")
    player = pairing.get("local_player_id")
    credential = pairing.get("local_credential")
    if (player != native_id or not _positive(player, (1 << 63) - 1)
            or not isinstance(credential, _TEXT_TYPES) or len(credential) != 64
            or any(char not in _HEX for char in credential)):
        raise ValueError("临时访客配对资料无效")
    return ports, room_id, {"local_player_id": player, "local_credential": credential}


def status():
    """Return a state name, never credentials or session tokens."""
    return _ACTIVE[0]["phase"] if _ACTIVE[0] is not None else _LAST_STATUS[0]


def cleanup_status():
    return _LAST_CLEANUP[0]


def _cleanup_details(session):
    endpoint = session.get("endpoint")
    token = session.get("session")
    actor = session.get("player_id")
    if (not isinstance(endpoint, (list, tuple)) or len(endpoint) != 2
            or not isinstance(endpoint[0], _TEXT_TYPES) or not endpoint[0]
            or not _positive(endpoint[1], 65535)
            or not _positive(actor, (1 << 63) - 1)
            or not isinstance(token, _TEXT_TYPES) or not token):
        return None
    return {"host": endpoint[0], "port": endpoint[1], "session": token,
            "player_id": actor, "room_id": session["room_id"]}


def _selected_guest():
    state = _ACTIVE[0]
    if state is None:
        return None
    from common import session_data
    return state if session_data.get_server_id() == state["entry"]["server_id"] else None


def _replace(state, owner, name, wrapper):
    original = getattr(owner, name)
    setattr(owner, name, wrapper(original))
    state["hooks"].append((owner, name, original, getattr(owner, name)))


def _install_routes(state):
    from common import configuration, session_data
    import local_lobby

    def get_int(original):
        def get(key, *args, **kwargs):
            section = kwargs.get("section", args[0] if args else None)
            guest = _selected_guest()
            if (guest is not None and key == configuration.SERVER_CONFIG_KEY
                    and section == configuration.SERVER_CONFIG_SECTION):
                return guest["entry"]["server_id"]
            return original(key, *args, **kwargs)
        return get

    def set_key(original):
        def set_value(key, value, *args, **kwargs):
            section = kwargs.get("section", args[0] if args else None)
            guest = _selected_guest()
            if (guest is not None and key == configuration.SERVER_CONFIG_KEY
                    and section == configuration.SERVER_CONFIG_SECTION
                    and value == guest["entry"]["server_id"]):
                return None
            return original(key, value, *args, **kwargs)
        return set_value

    def login_data(original):
        def set_data(data):
            guest = _selected_guest()
            if guest is not None:
                if not isinstance(data, dict):
                    raise ValueError("访客登录地址格式无效")
                data = dict(data)
                data["external_ip"] = _HOST
                data["external_port"] = guest["ports"]["login_port"]
            return original(data)
        return set_data

    def gateway(original):
        def set_address(address):
            guest = _selected_guest()
            if guest is not None:
                address = (_HOST, guest["ports"]["game_port"])
            result = original(address)
            if guest is not None:
                guest["handshake_completed"] = True
            return result
        return set_address

    def startup_mode(original):
        def mode():
            if _selected_guest() is not None:
                return "main"
            return original()
        return mode

    _replace(state, configuration, "get_int", get_int)
    _replace(state, configuration, "set_key_value", set_key)
    _replace(state, session_data, "set_login_dat", login_data)
    _replace(state, session_data, "set_gateway_addr", gateway)
    _replace(state, local_lobby, "startup_mode", startup_mode)


def _install_room_hooks(state):
    from xgame.module import custom_room
    from xgame.panel.lobby import main_custom_room_panel, main_party_custom_room_panel

    def joined(original):
        def on_join(room, info, *args, **kwargs):
            result = original(room, info, *args, **kwargs)
            guest = _selected_guest()
            if guest is not None and guest["phase"] == "enter_requested":
                if str(getattr(room, "room_id", None)) == str(guest["room_id"]):
                    guest["phase"] = "joined"
                    _cancel_timeout(guest)
            return result
        return on_join

    def exited(original):
        def exit_room(panel, *args, **kwargs):
            result = original(panel, *args, **kwargs)
            guest = _selected_guest()
            if guest is not None and guest["phase"] == "joined":
                from utils import timer
                timer.once(0, leave)
            return result
        return exit_room

    _replace(state, custom_room.Module, "on_room_join_success", joined)
    for panel_class in (main_custom_room_panel.Panel, main_party_custom_room_panel.Panel):
        _replace(state, panel_class, "exit_room", exited)


def _scene_loaded(*_args, **_kwargs):
    guest = _selected_guest()
    if (guest is None or guest["phase"] != "connecting"
            or not guest["handshake_completed"]):
        return
    from common import session_data
    if str(session_data.get_login_guid()) != str(guest["player_id"]):
        return
    guest["scene_ready"] = True
    _try_enter(guest)


def _hero_created(*_args, **_kwargs):
    guest = _selected_guest()
    if guest is not None and guest["phase"] == "connecting" and guest["scene_ready"]:
        _try_enter(guest)


def _try_enter(guest):
    import local_private_features
    if local_private_features._own_guid() != str(guest["player_id"]):
        return
    guest["phase"] = "enter_requested"
    if not local_private_features._send("online_enter", fields={"room_id": guest["room_id"]}):
        _fail("无法发送访客入房请求")


def _start_guest(state):
    if _ACTIVE[0] is not state:
        return
    state["start_callback"] = None
    try:
        from channel import channel_mgr
        channel_mgr.login_sdk(user_initiated=True)
    except Exception as error:
        print("[online-guest] login failed (%s)" % type(error).__name__)
        _fail("访客登录无法启动")


def connect(bridge, session):
    """Schedule native guest login. True means scheduled, not joined."""
    if _ACTIVE[0] is not None:
        raise RuntimeError("已有访客会话，请先返回原入口")
    if _RESUME[0] is not None or _RETURN[0] is not None:
        raise RuntimeError("正在返回原入口，请稍后重试")
    ports, room_id, identity = _contract(bridge, session)
    from common import server_mgr, session_data
    from net import net_mgr
    from xgame import events
    from xgame.scene import scene_mgr
    import local_private_features

    origin = session_data.get_server_id()
    own = local_private_features._own_guid()
    if isinstance(origin, bool) or not isinstance(origin, _INTEGER_TYPES) or origin >= 0:
        raise ValueError("请从本机或私服入口加入访客房间")
    if own is None:
        raise ValueError("请先进入当前服务器的角色")
    if local_identity._RESET_AUTH[0] is None:
        raise RuntimeError("原生认证接口尚未初始化")
    origin_config = scene_mgr.get_scene_party_config()
    origin_lobby = isinstance(origin_config, dict) and "local_lobby_statue" in origin_config
    servers = server_mgr.get_servers()
    if not isinstance(servers, dict):
        raise RuntimeError("原生服务器列表尚未初始化")
    import local_client_ui
    stored = local_client_ui._get_store().get_servers()
    identifier = -1
    while identifier in servers or identifier in stored:
        identifier -= 1
    entry = {"server_id": identifier, "name": "临时访客", "ip": _HOST,
             "auth_port": ports["auth_port"], "delay_port": ports["auth_port"],
             "source": "guest"}
    state = {"phase": "connecting", "ports": ports, "entry": entry,
             "room_id": room_id, "player_id": identity["local_player_id"],
             "origin": origin, "hooks": [], "timeout": None, "listener": False,
             "start_callback": None, "timeout_callback": None,
             "transition_started": False, "scene_ready": False,
             "hero_listener": False, "origin_player": own,
             "handshake_completed": False, "origin_lobby": origin_lobby,
             "cleanup": _cleanup_details(session)}
    _ACTIVE[0] = state
    try:
        _install_routes(state)
        _install_room_hooks(state)
        state["server_row"] = {"server_id": identifier, "name": entry["name"],
                               "ip": _HOST, "auth_port": ports["auth_port"],
                               "delay_port": ports["auth_port"], "status": 1}
        servers[identifier] = state["server_row"]
        local_identity.reset_custom_auth()
        local_identity.set_guest_route(entry, identity)
        session_data.set_server_id(identifier)
        events.scene_loaded.add(_scene_loaded)
        state["listener"] = True
        events.tank_hero_created.add(_hero_created)
        state["hero_listener"] = True
        state["transition_started"] = True
        net_mgr.disconnect_game()
        from xgame import state_mgr
        state_mgr.enter_auth()
        from utils import timer
        state["timeout_callback"] = lambda: _timeout(state)
        state["start_callback"] = lambda: _start_guest(state)
        state["timeout"] = timer.once(90, state["timeout_callback"])
        timer.once(0, state["start_callback"])
    except Exception as error:
        print("[online-guest] setup failed (%s)" % type(error).__name__)
        _return_origin(state, "访客连接无法启动")
        raise RuntimeError("访客连接无法启动")
    return True


def _timeout(state):
    state["timeout_callback"] = None
    if _ACTIVE[0] is state and state["phase"] != "joined":
        _fail("访客登录或入房超时")


def _cancel_timeout(state):
    timeout, state["timeout"] = state["timeout"], None
    state["timeout_callback"] = None
    if timeout is not None:
        cancel = getattr(timeout, "cancel", None)
        if cancel is not None:
            cancel()


def _fail(message):
    state = _ACTIVE[0]
    if state is not None:
        _return_origin(state, message)


def authentication_failed():
    _fail("访客认证失败，请重新加入房间")


def leave():
    """End the guest route and reconnect through the original entry."""
    state = _ACTIVE[0]
    if state is None:
        return False
    _return_origin(state, None)
    return True


def _cleanup(label, operation):
    try:
        operation()
        return True
    except Exception as error:
        print("[online-guest] %s failed (%s)" % (label, type(error).__name__))
        return False


def _end_room_session(details):
    if details is None:
        _LAST_CLEANUP[0] = "unavailable"
        import local_private_features
        local_private_features._notify("访客已退出，房间会话缺少结束所需信息")
        return
    import local_online_transport as transport
    from utils import timer
    job = {"details": details, "attempts": 0}
    _CLEANUPS.append(job)
    _LAST_CLEANUP[0] = "pending"

    def finished(result):
        if result.get("ok") is True:
            _LAST_CLEANUP[0] = "closed"
            import local_online_rooms
            current = local_online_rooms._session
            if (isinstance(current, dict) and current.get("session") == details["session"]
                    and current.get("room_id") == details["room_id"]):
                local_online_rooms._session = None
                if local_online_rooms._view is not None:
                    local_online_rooms._view.draw()
        elif job["attempts"] < 6:
            delay = min(2 ** (job["attempts"] - 1), 8)
            timer.once(delay, job["send"])
            return
        else:
            _LAST_CLEANUP[0] = "failed"
            import local_private_features
            local_private_features._notify("访客已退出，房间会话未能结束")
        _CLEANUPS.remove(job)
        job.clear()

    def send():
        job["attempts"] += 1
        request = {"op": "leave", "room_id": details["room_id"],
                   "player_id": details["player_id"], "session": details["session"]}
        payload = {"op": "guest_request", "host": details["host"],
                   "port": details["port"], "request": request}
        try:
            transport.submit(transport.LOCAL, payload, finished)
        except Exception as error:
            print("[online-guest] room cleanup request failed (%s)" % type(error).__name__)
            finished({"ok": False})

    job["send"] = send
    job["finished"] = finished
    timer.once(0, job["send"])


def _origin_scene_loaded(*_args, **_kwargs):
    waiting = _RETURN[0]
    if waiting is None:
        return
    from common import session_data
    import local_private_features
    if session_data.get_server_id() != waiting["origin"]:
        _finish_return(False)
    elif (waiting["handshake_completed"]
          and str(session_data.get_login_guid()) == waiting["player"]
          and local_private_features._own_guid() == waiting["player"]):
        if not waiting["origin_lobby"]:
            _finish_return(True)
            return
        from xgame.scene import scene_mgr
        config = scene_mgr.get_scene_party_config()
        if isinstance(config, dict) and "local_lobby_statue" in config:
            _finish_return(True)
        elif not waiting["lobby_requested"]:
            import local_lobby
            waiting["lobby_requested"] = True
            if not local_lobby._AUTO_PENDING:
                try:
                    if local_lobby.startup_mode() == "lobby":
                        local_lobby._AUTO_ENTERED = True
                        local_lobby._AUTO_PENDING = True
                    import client2game
                    client2game.s_match_request(0)
                except Exception as error:
                    print("[online-guest] lobby return failed (%s)" % type(error).__name__)
                    _finish_return(False)
                    local_private_features._notify("返回原大厅失败，请从主界面重试")


def _finish_return(success):
    from common import session_data
    from xgame import events
    import local_lobby
    waiting = _RETURN[0]
    if waiting is not None:
        _cleanup("return listener cleanup", lambda: events.scene_loaded.remove(_origin_scene_loaded))
        if session_data.set_gateway_addr is waiting["gateway_wrapper"]:
            session_data.set_gateway_addr = waiting["gateway_original"]
        if local_lobby.startup_failed is waiting["startup_wrapper"]:
            local_lobby.startup_failed = waiting["startup_original"]
    _RETURN[0] = None
    _LAST_STATUS[0] = "returned" if success else "failed"


def _return_origin(state, message):
    if _ACTIVE[0] is not state:
        return
    from common import server_mgr, session_data
    from net import net_mgr
    from xgame import events

    state["phase"] = "returning"
    _cleanup("timer cleanup", lambda: _cancel_timeout(state))
    if state["listener"]:
        _cleanup("listener cleanup", lambda: events.scene_loaded.remove(_scene_loaded))
        state["listener"] = False
    if state["hero_listener"]:
        _cleanup("hero listener cleanup", lambda: events.tank_hero_created.remove(_hero_created))
        state["hero_listener"] = False
    local_identity.clear_guest_route()
    _cleanup("auth cleanup", local_identity.reset_custom_auth)
    for owner, name, original, wrapped in reversed(state["hooks"]):
        if getattr(owner, name, None) is wrapped:
            setattr(owner, name, original)
    servers = server_mgr.get_servers()
    if (isinstance(servers, dict)
            and servers.get(state["entry"]["server_id"]) is state.get("server_row")):
        servers.pop(state["entry"]["server_id"], None)
    restored = _cleanup("server restore", lambda: session_data.set_server_id(state["origin"]))
    state["start_callback"] = None
    _ACTIVE[0] = None
    _LAST_STATUS[0] = "failed" if message or not restored else "returning"
    if not state["transition_started"]:
        if message:
            import local_private_features
            local_private_features._notify(message)
        return
    _cleanup("game disconnect", net_mgr.disconnect_game)
    _cleanup("login disconnect", net_mgr.disconnect_login)
    _end_room_session(state["cleanup"])
    if restored:
        import local_lobby
        original_gateway = session_data.set_gateway_addr
        original_startup_failed = local_lobby.startup_failed
        def observe_origin_gateway(address):
            result = original_gateway(address)
            waiting = _RETURN[0]
            if waiting is not None and session_data.get_server_id() == waiting["origin"]:
                waiting["handshake_completed"] = True
            return result
        def observe_lobby_failure():
            result = original_startup_failed()
            waiting = _RETURN[0]
            if waiting is not None and waiting["lobby_requested"]:
                _finish_return(False)
                import local_private_features
                local_private_features._notify("返回原大厅失败，请从主界面重试")
            return result
        _RETURN[0] = {"origin": state["origin"], "player": state["origin_player"],
                      "handshake_completed": False, "gateway_original": original_gateway,
                      "gateway_wrapper": observe_origin_gateway,
                      "origin_lobby": state["origin_lobby"], "lobby_requested": False,
                      "startup_original": original_startup_failed,
                      "startup_wrapper": observe_lobby_failure}
        session_data.set_gateway_addr = observe_origin_gateway
        local_lobby.startup_failed = observe_lobby_failure
        if not _cleanup("return listener", lambda: events.scene_loaded.add(_origin_scene_loaded)):
            _RETURN[0] = None
            restored = False
    from xgame import state_mgr
    if not _cleanup("return to login", state_mgr.enter_auth):
        restored = False
    from utils import timer
    def resume():
        try:
            from channel import channel_mgr
            channel_mgr.login_sdk(user_initiated=True)
        finally:
            _RESUME[0] = None
    if restored:
        _RESUME[0] = resume
        if not _cleanup("resume scheduling", lambda: timer.once(0, _RESUME[0])):
            _RESUME[0] = None
            restored = False
    if not restored:
        _finish_return(False)
        _LAST_STATUS[0] = "failed"
        message = message or "未能自动返回原入口，请重新选择服务器"
    if message:
        import local_private_features
        local_private_features._notify(message)
