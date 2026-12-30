# -*- coding: utf-8 -*-
"""Persistent custom-endpoint editor for the original server list.

Python 2.7 / 3 source compatible. Uses only confirmed original client APIs:
  * common.login_panel.Panel._frame / _node_account / _node_server
  * WidgetBase.clone(owner_panel), add_child(widget_obj, zorder, name)
  * WidgetBase.__getitem__ ("FrameBase/FrameUrs", "TextField")
  * WidgetTextField.init_widget_border / register_event / set_place_holder
  * ComponentUIEvent.reg_click_cb(callback)

It builds the editor widgets from the original login controls, persists a
custom endpoint, and merges it into the official server list. No account
credentials are read, written or sent.
"""

from __future__ import unicode_literals

import os

import game3d
import ui
import ui.ui_const
import common.login_panel
import common.login_mgr
import common.server_mgr
import common.session_data
import common.configuration
import common.message.message
import auth.state_mgr
import auth.states.const
import local_endpoints

login_panel = common.login_panel
login_mgr = common.login_mgr
server_mgr = common.server_mgr
session_data = common.session_data
configuration = common.configuration
message_ui = common.message.message
auth_state_mgr = auth.state_mgr
auth_const = auth.states.const
ui_const = ui.ui_const
EndpointStore = local_endpoints.EndpointStore

_STORE_NAME = "local-servers.json"
_Z_LAYER = 100
_ROW_GAP = 62
_STORE = []
_INSTALLED = []
_INSTALLING = []
_LOGIN_PANEL = []
_PENDING_SELECTION = []
_SELECTING_FROM_EDITOR = []
_home_destination = None

_UNICODE_TYPE = type(u"")


def _engine_str(value):
    """Engine (Py2) wants a UTF-8 byte ``str``; keep text on Py3."""
    if _UNICODE_TYPE is not str and isinstance(value, _UNICODE_TYPE):
        return value.encode("utf-8")
    return value


def _text(value):
    """Normalize engine byte text to unicode on Py2 so JSON stays UTF-8."""
    if _UNICODE_TYPE is not str and isinstance(value, str):
        return value.decode("utf-8")
    return value


def _get_store():
    if not _STORE:
        _STORE.append(EndpointStore(os.path.join(game3d.get_doc_dir(), _STORE_NAME)))
    return _STORE[0]


def _inject_all():
    """Merge stored endpoints into the live official ``g_servers`` mapping."""
    servers = server_mgr.get_servers()
    if servers is None:
        return
    for server_id, entry in _get_store().get_servers().items():
        servers[server_id] = {
            "server_id": server_id,
            "name": _engine_str(entry["name"]),
            "ip": _engine_str(entry["ip"]),
            "auth_port": entry["auth_port"],
            "delay_port": entry["delay_port"],
            "status": 1,
        }


def _select(server_id):
    """Make a stored endpoint selectable and remember it as last_server."""
    _inject_all()
    if server_mgr.get_servers() is None:
        _PENDING_SELECTION[:] = [(server_id, session_data.get_server_id())]
    else:
        _PENDING_SELECTION[:] = []
        session_data.set_server_id(server_id)
    configuration.set_key_value(
        configuration.SERVER_CONFIG_KEY, server_id, configuration.SERVER_CONFIG_SECTION
    )
    configuration.save()
    _start_selected_embedded(server_id)
    try:
        import local_identity
        read_back = None
        for name in ("get_key_value", "get_value", "get"):
            reader = getattr(configuration, name, None)
            if reader is None:
                continue
            try:
                read_back = reader(
                    configuration.SERVER_CONFIG_KEY,
                    configuration.SERVER_CONFIG_SECTION,
                )
            except Exception:
                continue
            break
        local_identity._trace(
            "select id=%r key=%r section=%r read_back=%r session=%r"
            % (server_id, configuration.SERVER_CONFIG_KEY,
               configuration.SERVER_CONFIG_SECTION, read_back,
               getattr(session_data, "get_server_id", lambda: None)()))
    except Exception:
        pass


def _start_selected_embedded(server_id):
    entry = _get_store().get_servers().get(server_id)
    if entry is not None and entry.get("source") == "embedded":
        import local_embedded_start
        local_embedded_start.ensure(entry)


def _open_server_list(panel):
    import local_identity
    local_identity._hide_account_dialog()
    local_identity.reset_custom_auth()
    _inject_all()
    _SELECTING_FROM_EDITOR[:] = [panel]
    auth_state_mgr.enter(auth_const.STATE_CHOOSE_SERVER)


def _sync_settings_button(panel):
    button = getattr(panel, "_local_settings_button", None)
    if button is None:
        return
    button.set_visible(
        not panel._local_endpoint_editor._visible
        and panel._state not in (login_mgr.STATE_ACCOUNT, login_mgr.STATE_QUEUE,
                                 login_mgr.STATE_SERVER_LIST)
    )


class _LanSearch(object):
    def _end_search(self):
        if self.lan_socket is not None:
            self.lan_socket.close()
            self.lan_socket = None
        self.lan_button["TextName"].set_string(_engine_str(u"同网搜服"))

    def _on_new(self, _widget=None):
        self.editing_id = None
        self.host.set_string(_engine_str(u""))
        self.port.set_string(_engine_str(u""))

    def _find_lan(self, _widget=None):
        import os
        import socket
        if self.lan_socket is not None:
            return
        if self.lan_index < len(self.lan_results):
            self._show_lan()
            return
        self.lan_results = []
        self.lan_index = 0
        self.lan_nonce = os.urandom(12)
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.lan_socket = sock
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setblocking(False)
            sock.sendto(b"ASTRA-LAN-1?" + self.lan_nonce + b"\x00\x00",
                        ("255.255.255.255", 31004))
        except socket.error as error:
            print("[lan] discovery unavailable: %s" % error)
            self._end_search()
            message_ui.show_custom_message(_engine_str(u"同网搜索不可用，请手动输入地址"))
            return
        from utils import timer
        self.lan_button["TextName"].set_string(_engine_str(u"正在搜索"))
        self.lan_callback = lambda: self._collect_lan(sock)
        self.lan_timer = timer.once(1.2, self.lan_callback)

    def _collect_lan(self, sock):
        import socket
        import errno
        import struct
        if sock is not self.lan_socket:
            return
        try:
            for _ in range(64):
                data, source = sock.recvfrom(27)
                if len(data) != 26 or source[1] != 31004 or data[:24] != b"ASTRA-LAN-1!" + self.lan_nonce:
                    continue
                first, second = [int(n) for n in source[0].split(".")[:2]]
                private = (first == 10 or first == 172 and 16 <= second <= 31
                           or first == 192 and second == 168)
                port = struct.unpack("!H", data[24:])[0]
                result = (source[0], port)
                if private and port and result not in self.lan_results:
                    self.lan_results.append(result)
        except socket.error as error:
            if error.args[0] not in (errno.EAGAIN, errno.EWOULDBLOCK):
                print("[lan] discovery receive failed: %s" % error)
                message_ui.show_custom_message(_engine_str(u"同网搜索失败，请检查网络"))
                return
        finally:
            self._end_search()
        if self.lan_results:
            self._show_lan()
        else:
            message_ui.show_custom_message(_engine_str(u"未发现同网服务器，可手动填写地址"))

    def _show_lan(self):
        host, port = self.lan_results[self.lan_index]
        self.lan_index += 1
        self.editing_id = None
        self.host.set_string(_engine_str(host))
        self.port.set_string(_engine_str(str(port)))
        more = self.lan_index < len(self.lan_results)
        self.lan_button["TextName"].set_string(_engine_str(u"下一个" if more else u"重新搜索"))
        message_ui.show_custom_message(_engine_str(
            u"同网服务器 %d/%d，请核对地址后保存" % (self.lan_index, len(self.lan_results))))


class _Editor(_LanSearch):
    """Two host/port inputs plus a save button, cloned from the login panel."""

    def __init__(self, panel):
        self.panel = panel
        self._visible = False
        self.editing_id = None
        account = panel._node_account
        # Clone the whole input container so the border, background and the
        # inner TextField all come from the original login artwork.
        self.host_box = account._widget["FrameBase/FrameUrs"].clone(panel)
        self.port_box = account._widget["FrameBase/FrameUrs"].clone(panel)
        self.host = self.host_box["TextField"]
        self.port = self.port_box["TextField"]
        self.button = panel._node_server._widget["ButtonServer"].clone(panel)
        self.caption = self.button["TextName"]
        self.new_button = panel._node_server._widget["ButtonServer"].clone(panel)
        self.embedded_button = panel._node_server._widget["ButtonServer"].clone(panel)
        self.original_servers_button = panel._node_server._widget["ButtonServer"].clone(panel)
        self.lan_button = panel._node_server._widget["ButtonServer"].clone(panel)
        self.lan_socket = None
        self.lan_results = []
        self.lan_index = 0
        self.widgets = (self.lan_button, self.host_box, self.port_box, self.button, self.new_button,
                        self.embedded_button, self.original_servers_button)
        self._build()

    def _build(self):
        frame = self.panel._frame
        center_x = frame.get_width() * 0.5
        center_y = frame.get_height() * 0.5
        base_y = center_y + 148
        self.host_box.set_position(center_x, base_y)
        self.port_box.set_position(center_x, base_y - _ROW_GAP)
        self.button.set_position(center_x, base_y - _ROW_GAP * 2)
        self.new_button.set_position(center_x, base_y - _ROW_GAP * 3)
        self.embedded_button.set_position(center_x, base_y - _ROW_GAP * 4)
        self.original_servers_button.set_position(center_x, base_y - _ROW_GAP * 5)
        self.lan_button.set_position(center_x, base_y - _ROW_GAP * 6)
        self.lan_button["TextName"].set_string(_engine_str(u"同网搜服"))
        self.lan_button.goc_event.reg_click_cb(self._find_lan)
        frame.add_child(self.lan_button, _Z_LAYER, "LocalLanDiscovery")

        self.host_box["Text0"].set_string(_engine_str(u"地址："))
        self.port_box["Text0"].set_string(_engine_str(u"端口："))

        self.host.set_place_holder(_engine_str(u"服务器 IP 或域名"))
        self.host.init_widget_border(self.host_box)
        self.host.register_event(
            self.host.get_place_holder(), ui_const.KB_INPUT_TYPE_EMAILADDRESS,
            inplace_mode=False,
        )
        self.port.set_place_holder(_engine_str(u"认证端口"))
        self.port.init_widget_border(self.port_box)
        self.port.register_event(
            self.port.get_place_holder(), ui_const.KB_INPUT_TYPE_NUMBER,
            inplace_mode=False,
        )
        self.caption.set_string(_engine_str(u"保存服务器"))
        self.button.goc_event.reg_click_cb(self._on_save)
        self.new_button["TextName"].set_string(_engine_str(u"新增服务器"))
        self.new_button.goc_event.reg_click_cb(self._on_new)
        self.embedded_button["TextName"].set_string(_engine_str(u"选择离线服"))
        self.embedded_button.goc_event.reg_click_cb(self._on_embedded)
        self.original_servers_button["TextName"].set_string(_engine_str(u"原服列表"))
        self.original_servers_button.goc_event.reg_click_cb(self._on_original_servers)

        frame.add_child(self.host_box, _Z_LAYER, "LocalHostBox")
        frame.add_child(self.port_box, _Z_LAYER, "LocalPortBox")
        frame.add_child(self.button, _Z_LAYER, "LocalSaveButton")
        frame.add_child(self.new_button, _Z_LAYER, "LocalNewButton")
        frame.add_child(self.embedded_button, _Z_LAYER, "LocalEmbeddedButton")
        frame.add_child(self.original_servers_button, _Z_LAYER, "LocalOriginalServersButton")
        self.set_visible(False)

    def set_visible(self, visible):
        if not visible:
            self._end_search()
            self.lan_results = []
            self.lan_index = 0
        self._visible = visible
        for widget in self.widgets:
            widget.set_visible(visible)
        self.panel._node_server._widget["ButtonServer"].set_visible(not visible)
        _sync_settings_button(self.panel)

    def show_with_current(self):
        import local_identity
        local_identity._hide_account_dialog()
        store = _get_store()
        servers = store.get_servers()
        last_id = configuration.get_int(
            configuration.SERVER_CONFIG_KEY, configuration.SERVER_CONFIG_SECTION, 0
        )
        if last_id in servers:
            entry = servers[last_id]
            protected = entry.get("source") == "embedded"
            self.editing_id = None if protected else last_id
            self.host.set_string(_engine_str(entry["ip"]))
            self.port.set_string(_engine_str(str(entry["auth_port"])))
        else:
            self.editing_id = None
            self.host.set_string(_engine_str(u""))
            self.port.set_string(_engine_str(u""))
        self.set_visible(True)

    def _on_save(self, _widget=None):
        host = _text(self.host.get_string()).strip()
        port_text = _text(self.port.get_string()).strip()
        if not host:
            message_ui.show_custom_message(_engine_str(u"请填写服务器 IP 或域名"))
            return
        if not port_text.isdigit():
            message_ui.show_custom_message(_engine_str(u"认证端口必须是数字"))
            return
        port = int(port_text)
        if port < 1 or port > 65535:
            message_ui.show_custom_message(_engine_str(u"认证端口需在 1-65535 之间"))
            return
        entry = _get_store().save(
            host, host, port, port, server_id=self.editing_id
        )
        self.editing_id = entry["server_id"]
        _select(entry["server_id"])
        self.set_visible(False)
        self.panel.set_server(_engine_str(host), 1)

    def _on_original_servers(self, _widget=None):
        self.set_visible(False)
        _open_server_list(self.panel)

    def _on_embedded(self, _widget=None):
        entry = _ensure_embedded_entry()
        _select(entry["server_id"])
        self.set_visible(False)
        self.panel.set_server(_engine_str(entry["name"]), 1)


class _ZoneEditor(_LanSearch):
    """Server editor hosted by the original choose-zone panel."""

    def __init__(self, panel, login_panel):
        self.panel = panel
        self.login_panel = login_panel
        self._visible = False
        self.editing_id = None
        account = login_panel._node_account
        server = login_panel._node_server
        self.host_box = account._widget["FrameBase/FrameUrs"].clone(panel)
        self.port_box = account._widget["FrameBase/FrameUrs"].clone(panel)
        self.host = self.host_box["TextField"]
        self.port = self.port_box["TextField"]
        self.button = server._widget["ButtonServer"].clone(panel)
        self.new_button = server._widget["ButtonServer"].clone(panel)
        self.embedded_button = server._widget["ButtonServer"].clone(panel)
        self.close_button = server._widget["ButtonServer"].clone(panel)
        self.lan_button = server._widget["ButtonServer"].clone(panel)
        self.lan_socket = None
        self.lan_results = []
        self.lan_index = 0
        self.widgets = (self.lan_button, self.host_box, self.port_box, self.button,
                        self.new_button, self.embedded_button,
                        self.close_button)
        self._build()

    def _build(self):
        frame = self.panel._frame
        # Keep the editor on the right of the original illustration's pole.
        center_x = frame.get_width() * 0.5 + 118
        center_y = frame.get_height() * 0.5
        base_y = center_y + 120
        self.host_box.set_position(center_x, base_y)
        self.port_box.set_position(center_x, base_y - 58)
        self.button.set_position(center_x, base_y - 124)
        self.new_button.set_position(center_x, base_y - 182)
        self.embedded_button.set_position(center_x, base_y - 240)
        offset = (self.close_button.get_width() + 10) / 2.0
        self.close_button.set_position(center_x + offset, base_y - 298)
        self.lan_button.set_position(center_x - offset, base_y - 298)
        self.lan_button["TextName"].set_string(_engine_str(u"同网搜服"))
        self.lan_button.goc_event.reg_click_cb(self._find_lan)
        frame.add_child(self.lan_button, _Z_LAYER, "LocalZoneLanDiscovery")

        self.host_box["Text0"].set_string(_engine_str(u"地址："))
        self.port_box["Text0"].set_string(_engine_str(u"端口："))
        self.host.set_place_holder(_engine_str(u"服务器 IP 或域名"))
        self.host.init_widget_border(self.host_box)
        self.host.register_event(
            self.host.get_place_holder(), ui_const.KB_INPUT_TYPE_EMAILADDRESS,
            inplace_mode=False,
        )
        self.port.set_place_holder(_engine_str(u"认证端口"))
        self.port.init_widget_border(self.port_box)
        self.port.register_event(
            self.port.get_place_holder(), ui_const.KB_INPUT_TYPE_NUMBER,
            inplace_mode=False,
        )
        self.button["TextName"].set_string(_engine_str(u"保存服务器"))
        self.new_button["TextName"].set_string(_engine_str(u"新增服务器"))
        self.embedded_button["TextName"].set_string(_engine_str(u"选择离线服"))
        self.close_button["TextName"].set_string(_engine_str(u"关闭"))
        self.button.goc_event.reg_click_cb(self._on_save)
        self.new_button.goc_event.reg_click_cb(self._on_new)
        self.embedded_button.goc_event.reg_click_cb(self._on_embedded)
        self.close_button.goc_event.reg_click_cb(self._on_close)

        frame.add_child(self.host_box, _Z_LAYER, "LocalZoneHostBox")
        frame.add_child(self.port_box, _Z_LAYER, "LocalZonePortBox")
        frame.add_child(self.button, _Z_LAYER, "LocalZoneSaveButton")
        frame.add_child(self.new_button, _Z_LAYER, "LocalZoneNewButton")
        frame.add_child(self.embedded_button, _Z_LAYER, "LocalZoneEmbeddedButton")
        frame.add_child(self.close_button, _Z_LAYER, "LocalZoneCloseButton")
        self.set_visible(False)

    def set_visible(self, visible):
        if not visible:
            self._end_search()
            self.lan_results = []
            self.lan_index = 0
        self._visible = visible
        for widget in self.widgets:
            widget.set_visible(visible)
        button = getattr(self.panel, "_local_settings_button", None)
        if button is not None:
            button.set_visible(not visible)
        # The native choose-zone panel keeps the server list and its confirm
        # button on the right.  Hide that block while the editor is open so the
        # fields do not overlap the original rows.
        for attribute in ("panel_server", "panel_confirm", "list_server"):
            node = getattr(self.panel, attribute, None)
            if node is None:
                continue
            try:
                node.set_visible(not visible)
            except Exception:
                pass

    def show_with_current(self):
        import local_identity
        local_identity._hide_account_dialog()
        store = _get_store()
        servers = store.get_servers()
        last_id = configuration.get_int(
            configuration.SERVER_CONFIG_KEY, configuration.SERVER_CONFIG_SECTION, 0
        )
        if last_id in servers:
            entry = servers[last_id]
            protected = entry.get("source") == "embedded"
            self.editing_id = None if protected else last_id
            self.host.set_string(_engine_str(entry["ip"]))
            self.port.set_string(_engine_str(str(entry["auth_port"])))
        else:
            self.editing_id = None
            self.host.set_string(_engine_str(u""))
            self.port.set_string(_engine_str(u""))
        self.set_visible(True)

    def _choose(self, server_id):
        _select(server_id)
        self.panel._server_id = server_id
        self.set_visible(False)
        try:
            self.panel.refresh_servers()
        except Exception:
            pass

    def _on_save(self, _widget=None):
        host = _text(self.host.get_string()).strip()
        port_text = _text(self.port.get_string()).strip()
        if not host:
            message_ui.show_custom_message(_engine_str(u"请填写服务器 IP 或域名"))
            return
        if not port_text.isdigit():
            message_ui.show_custom_message(_engine_str(u"认证端口必须是数字"))
            return
        port = int(port_text)
        if port < 1 or port > 65535:
            message_ui.show_custom_message(_engine_str(u"认证端口需在 1-65535 之间"))
            return
        entry = _get_store().save(
            host, host, port, port, server_id=self.editing_id
        )
        self.editing_id = entry["server_id"]
        self._choose(entry["server_id"])
        self.login_panel.set_server(_engine_str(host), 1)

    def _on_embedded(self, _widget=None):
        entry = _ensure_embedded_entry()
        self._choose(entry["server_id"])
        self.login_panel.set_server(_engine_str(entry["name"]), 1)

    def _on_close(self, _widget=None):
        self.set_visible(False)


def _find_login_panel():
    if _LOGIN_PANEL:
        return _LOGIN_PANEL[0]
    try:
        # Static-data modules become importable after the original login
        # modules have initialized.  Importing these at bootstrap time fails
        # before that point in the embedded Python 2 importer.
        import cocos_const
        import ui_mgr
        return ui_mgr.get_panel(cocos_const.PANEL_ID_LOGIN)
    except Exception:
        return None


def _install_zone_settings_button(panel):
    if getattr(panel, "_local_settings_button", None) is not None:
        return
    login_panel = _find_login_panel()
    if login_panel is None:
        return
    editor = _ZoneEditor(panel, login_panel)
    panel._local_zone_editor = editor
    button = login_panel._node_server._widget["ButtonServer"].clone(panel)
    button["TextName"].set_string(_engine_str(u"服务器设置"))
    button.set_position(panel._frame.get_width() - button.get_width() * 0.5 - 24,
                        button.get_height() * 0.5 + 24)
    button.goc_event.reg_click_cb(lambda _widget: editor.show_with_current())
    panel._frame.add_child(button, _Z_LAYER, "LocalSettingsButton")
    panel._local_settings_button = button


def _patch_loaded():
    original = login_panel.Panel.loaded

    def loaded(self):
        original(self)
        _LOGIN_PANEL[:] = [self]
        editor = _Editor(self)
        self._local_endpoint_editor = editor
        self._node_server._local_panel = self
        _sync_settings_button(self)
        if hasattr(self._frame, "get_widget"):
            import local_offline_home
            local_offline_home.attach_login(self)

    login_panel.Panel.loaded = loaded
    _INSTALLED.append(("loaded", original))


def _patch_choose_zone_panel(namespace=None):
    if namespace is not None:
        panel_class = namespace.get("Panel")
    else:
        try:
            from common import login_choose_zone_panel
            panel_class = login_choose_zone_panel.Panel
        except ImportError:
            return
    if panel_class is None or getattr(panel_class, "_local_zone_settings_installed", False):
        return
    original = panel_class.loaded

    def loaded(self):
        original(self)
        _install_zone_settings_button(self)

    panel_class.loaded = loaded
    panel_class._local_zone_settings_installed = True


def _patch_server_button():
    original = login_panel.NodeServer.on_servers_pressed

    def on_servers_pressed(self, _):
        if auth_state_mgr.in_state(auth_const.STATE_WAIT_SDK_LOGIN):
            panel = getattr(self, "_local_panel", None)
            if panel is not None:
                _open_server_list(panel)
                return
        original(self, _)

    login_panel.NodeServer.on_servers_pressed = on_servers_pressed
    _INSTALLED.append(("server_button", original))


def _patch_choose_server():
    from auth.states import choose_server
    original = choose_server.State.on_choose_done

    def on_choose_done(self, server_id):
        _start_selected_embedded(server_id)
        if not _SELECTING_FROM_EDITOR:
            return original(self, server_id)
        panel = _SELECTING_FROM_EDITOR.pop()
        _PENDING_SELECTION[:] = []
        session_data.set_server_id(server_id)
        configuration.set_key_value(
            configuration.SERVER_CONFIG_KEY, server_id, configuration.SERVER_CONFIG_SECTION
        )
        configuration.save()
        info = server_mgr.get_server_info(server_id)
        panel.set_server(_engine_str(info["name"]), info.get("status", 1))
        login_mgr.set_state(login_mgr.STATE_SERVER)
        auth_state_mgr.enter(auth_const.STATE_WAIT_SDK_LOGIN)

    choose_server.State.on_choose_done = on_choose_done
    _INSTALLED.append(("choose_server", original))


def _patch_panel_state():
    original = login_panel.Panel.set_state

    def set_state(self, state):
        original(self, state)
        _sync_settings_button(self)
        if hasattr(self, "_offline_home"):
            import local_offline_home
            local_offline_home.sync_login(self)

    login_panel.Panel.set_state = set_state
    _INSTALLED.append(("panel_state", original))


def _patch_server_list():
    original = server_mgr.load_server_list

    def load_server_list(content):
        original(content)
        _inject_all()
        selected = session_data.get_server_id()
        last_id = configuration.get_int(
            configuration.SERVER_CONFIG_KEY, configuration.SERVER_CONFIG_SECTION, 0
        )
        pending = _PENDING_SELECTION[0] if _PENDING_SELECTION else None
        _PENDING_SELECTION[:] = []
        if ((pending is not None and pending == (last_id, selected))
                or (pending is None and selected in (None, 0))):
            if last_id in _get_store().get_servers():
                session_data.set_server_id(last_id)
        _repair_missing_selection()

    server_mgr.load_server_list = load_server_list
    _INSTALLED.append(("server_list", original))


def _repair_missing_selection():
    """Keep a live choice. Never replace a missing server with a random host."""
    servers = server_mgr.get_servers()
    if not servers:
        return
    selected = session_data.get_server_id()
    if selected in servers:
        return
    import local_identity
    if local_identity.has_guest_route():
        return
    saved = configuration.get_int(
        configuration.SERVER_CONFIG_KEY, configuration.SERVER_CONFIG_SECTION, 0)
    if saved in servers:
        if selected:
            local_identity.reset_custom_auth()
        session_data.set_server_id(saved)
        return
    if selected or saved:
        local_identity.reset_custom_auth()
        _select(_ensure_embedded_entry()["server_id"])


def install(_namespace=None):
    """Idempotently install the endpoint editor and server-list merge hook."""
    if _namespace is not None:
        _patch_choose_zone_panel(_namespace)
    if _INSTALLED or _INSTALLING:
        return
    _INSTALLING.append(True)
    try:
        _patch_loaded()
        _patch_choose_zone_panel()
        _patch_server_button()
        _patch_choose_server()
        _patch_panel_state()
        _patch_server_list()
        _ensure_default_endpoint()
        if server_mgr.get_servers() is not None:
            _inject_all()
            if session_data.get_server_id() in (None, 0):
                last_id = configuration.get_int(
                    configuration.SERVER_CONFIG_KEY, configuration.SERVER_CONFIG_SECTION, 0
                )
                if last_id in _get_store().get_servers():
                    session_data.set_server_id(last_id)
            _repair_missing_selection()
    finally:
        _INSTALLING[:] = []


def _ensure_embedded_entry():
    store = _get_store()
    for entry in store.get_servers().values():
        if entry.get("source") == "embedded":
            if entry["name"] != u"离线服":
                return store.save(u"离线服", entry["ip"], entry["auth_port"],
                                  entry["delay_port"], server_id=entry["server_id"],
                                  source="embedded")
            return entry
    return store.save(u"离线服", u"127.0.0.1", 59111, 59111, source="embedded")


def _ensure_default_endpoint():
    """Start offline unless the player already selected a server."""
    entry = _ensure_embedded_entry()
    selected = session_data.get_server_id()
    last_id = configuration.get_int(
        configuration.SERVER_CONFIG_KEY, configuration.SERVER_CONFIG_SECTION, 0
    )
    if selected not in (None, 0) or last_id not in (None, 0):
        return
    _select(entry["server_id"])
