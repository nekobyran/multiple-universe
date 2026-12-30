# -*- coding: utf-8 -*-
"""Online-lobby entry for the original client's main lobby panel.

The original game runs on Python 2.7. This module keeps the entry wiring free
of engine imports. Game1200 with selector 0 asks the private server for the
permanent public party. Its response loads the playable party scene. The
engine-facing widget lives in ``local_lobby_ui`` and is imported lazily.
"""

from __future__ import unicode_literals

_INSTALLED = []
_AUTO_ENTERED = False
_AUTO_PENDING = False
_STARTUP_QUERY = None
_STARTUP_OVERRIDE = None
_MAIN_PANEL = None


def input_panel():
    from ui import ui_mgr
    from staticdata import cocos_const
    arena = ui_mgr.get_panel(cocos_const.PANEL_ID_IO_MAIN)
    for panel in (arena, _MAIN_PANEL):
        if panel is not None and not panel._is_deleted and not panel.is_hiding():
            return panel


def is_private_entry():
    """The embedded and custom servers both use the local negative IDs."""
    import local_identity
    return local_identity._on_custom_endpoint()


def open_rooms():
    """Open the shared room browser without changing the current scene."""
    if not is_private_entry():
        return False
    global _STARTUP_QUERY
    _STARTUP_QUERY = None
    try:
        import local_online_rooms
        local_online_rooms.open_panel()
        return True
    except Exception as error:
        print("[local-lobby] room browser unavailable: %s" % error)
        import local_private_features
        local_private_features._notify("房间列表暂不可用")
        return False


def reset_startup():
    """Allow the next login to apply the configured startup mode."""
    global _AUTO_ENTERED, _AUTO_PENDING, _STARTUP_QUERY, _STARTUP_OVERRIDE
    _STARTUP_QUERY = None
    _STARTUP_OVERRIDE = None
    _AUTO_ENTERED = False
    _AUTO_PENDING = False


def startup_scene_entered(scene_party_config):
    global _AUTO_PENDING
    import json
    try:
        config = json.loads(scene_party_config)
    except (TypeError, ValueError):
        return
    if isinstance(config, dict) and "local_lobby_statue" in config:
        _AUTO_PENDING = False


def startup_failed():
    global _AUTO_PENDING
    if _AUTO_PENDING:
        _AUTO_PENDING = False
        import local_private_features
        local_private_features._notify("自动进入联机大厅失败，请重试")


def startup_mode():
    import local_lobby_content
    value = _STARTUP_OVERRIDE or local_lobby_content.setting("startup_mode", "both")
    if value not in ("main", "lobby", "both"):
        print("[local-lobby] invalid startup_mode: %r" % value)
        return "both"
    return value


def _design_size(frame):
    """Design size of the lobby panel root, in the engine's logical units."""
    size = frame.get_widget().getContentSize()
    return float(size.width), float(size.height)


class OnlineLobby(object):
    """Attaches the native multiplayer-lobby entry to one main panel."""

    def __init__(self, panel):
        self.panel = panel
        self.width, self.height = _design_size(panel._frame)
        self._view = None

    def attach_entry(self):
        self._ensure_view().attach_entry()

    def attach_rooms(self):
        self._ensure_view().attach_rooms()

    def set_entries(self, lobby_enabled, rooms_enabled):
        self._ensure_view().set_entries(lobby_enabled, rooms_enabled)

    def _ensure_view(self):
        if self._view is None:
            import local_lobby_ui
            self._view = local_lobby_ui.OnlineLobbyView(
                self.panel, self.width, self.height, self.open)
        return self._view

    def open(self):
        """Send the native Game1200 request for the party lobby."""
        global _AUTO_ENTERED, _STARTUP_QUERY
        import client2game
        _STARTUP_QUERY = None
        _AUTO_ENTERED = True
        client2game.s_match_request(0)


def _apply_entry(lobby, mode, auto):
    global _AUTO_ENTERED, _AUTO_PENDING
    lobby.attach_rooms()
    if mode != "main":
        lobby.attach_entry()
    lobby.set_entries(mode != "main", True)
    if auto and getattr(lobby, "home_lobby", None):
        enter = lobby.home_lobby
        lobby.home_lobby = None
        enter()
        return
    if auto and mode == "lobby" and not _AUTO_ENTERED:
        _AUTO_PENDING = True
        try:
            lobby.open()
        except Exception:
            _AUTO_ENTERED = False
            _AUTO_PENDING = False
            raise


def _entry_from_server(lobby):
    import local_online_transport as transport
    import local_online_guest
    global _STARTUP_QUERY
    phase = local_online_guest.status()
    if phase in ("connecting", "enter_requested", "joined"):
        return
    auto = phase != "returning"
    if _STARTUP_OVERRIDE is not None or _AUTO_ENTERED:
        _apply_entry(lobby, startup_mode(), auto)
        return
    _apply_entry(lobby, startup_mode(), False)
    token = object()
    _STARTUP_QUERY = token
    target = transport.selected()

    def received(result):
        global _STARTUP_QUERY, _STARTUP_OVERRIDE
        if _STARTUP_QUERY is not token:
            return
        _STARTUP_QUERY = None
        panel = lobby.panel
        if (getattr(panel, "_is_deleted", False) or panel.is_hiding()
                or not is_private_entry() or target != transport.selected()):
            return
        mode = result.get("startup_mode")
        _STARTUP_OVERRIDE = mode if mode in ("main", "lobby", "both") else ""
        if result.get("error"):
            print("[local-lobby] startup query failed, using client setting")
        _apply_entry(lobby, startup_mode(), auto)

    try:
        transport.submit(target, {"op": "status"}, received)
    except (RuntimeError, ImportError, ValueError) as error:
        received({"error": type(error).__name__})


def install_lobby():
    """Wrap the lobby main panel hook once; safe to call repeatedly."""
    if _INSTALLED:
        return
    from xgame.panel.lobby import main_panel

    original = main_panel.Panel._after_loaded
    if getattr(original, "_astracraft_online_lobby", False):
        _INSTALLED.append(True)
        return

    def _after_loaded(self):
        global _MAIN_PANEL
        original(self)
        _MAIN_PANEL = self
        # The entry is optional: a failure inside it must not abort main-panel
        # loading and leave the player without any UI.
        try:
            lobby = getattr(self, "_online_lobby", None)
            if lobby is None:
                lobby = OnlineLobby(self)
                self._online_lobby = lobby
            if not is_private_entry():
                lobby.attach_entry()
                lobby.set_entries(True, False)
                return
            import local_lobby_content
            local_lobby_content.reload_lobby()
            import local_offline_home
            local_offline_home.attach_garage(lobby)
            _entry_from_server(lobby)
        except Exception:
            import traceback
            print("[local-lobby] entry unavailable")
            traceback.print_exc()
            return

    _after_loaded._astracraft_online_lobby = True
    main_panel.Panel._after_loaded = _after_loaded
    _INSTALLED.append(True)
