# -*- coding: utf-8 -*-
"""Offline home shared by the login scene and the local garage."""
from __future__ import unicode_literals

import cc
import ccui
import local_native_ui as ui
from local_lobby_widgets import _box, _label, _button, DARK, WHITE, MINT, PEACH


def _layer(frame, name, order):
    root = frame.get_widget()
    size = root.getContentSize()
    layer = ccui.Layout.create()
    layer.setContentSize(size)
    root.addChild(layer, order, name)
    return layer


def _card(parent, x, y, width, title, detail, asset, action):
    panel = _box(parent, x, y, width, 152, DARK, action)
    ui.image(panel, "loading/image_mode_" + asset, width, 152, width / 2., 76)
    _box(panel, 0, 0, width, 69, DARK, opacity=226)
    _box(panel, 0, 0, 5, 69, MINT)
    _label(panel, title, 21, 46, 24, WHITE)
    _label(panel, detail, 21, 18, 16, (192, 220, 231, 255))
    _label(panel, ">", width - 19, 35, 25, MINT, 1)


class Home(object):
    def __init__(self, panel, launch, alternate, alternate_title):
        self.panel = panel
        self.launch = launch
        self.layer = _layer(panel._frame, "LocalOfflineHome", 94)
        size = self.layer.getContentSize()
        width, height = size.width, size.height
        _box(self.layer, 0, 0, width, height, DARK)
        scale = max(width / 1280., height / 768.)
        ui.image(self.layer, "loading/image_loading_1", 1280 * scale, 768 * scale,
                 width / 2., height / 2.)
        _box(self.layer, 0, 0, width, height, DARK, opacity=35)
        canvas = ccui.Layout.create()
        canvas.setContentSize(cc.Size(1280, 720))
        canvas.setAnchorPoint(cc.Vec2(.5, .5))
        canvas.setPosition(width / 2., height / 2.)
        canvas.setScale(min(width / 1280., height / 720.))
        self.layer.addChild(canvas)
        bar = _box(canvas, 0, 642, 1280, 78, DARK)
        _box(bar, 36, 20, 6, 38, MINT)
        _label(bar, "MULTIPLE UNIVERSE", 57, 40, 26, WHITE)
        _label(bar, "离线版", 354, 40, 21, MINT)
        _button(bar, "房间服务", 761, 39, 172, 57, lambda: launch("provider"))
        import client_update
        self.update = _button(bar, "版本更新", 936, 39, 172, 57, self.show_update)
        self.update.setVisible(client_update.has_update())
        _button(bar, alternate_title, 1145, 39, 210, 57, alternate)
        _box(canvas, 0, 639, 1280, 3, MINT)
        hero = _box(canvas, 42, 275, 424, 278, DARK, opacity=232)
        _box(hero, 0, 270, 110, 8, PEACH)
        _label(hero, "本地存档    /    GARAGE", 31, 233, 18, MINT)
        _label(hero, "我的车库", 28, 176, 48, WHITE)
        _label(hero, "改造机械、试驾，选择创造或对战", 31, 122, 20, WHITE)
        _button(hero, "进入车库", 210, 57, 370, 78,
                lambda: launch("garage"), True)
        _box(canvas, 42, 199, 144, 42, DARK, opacity=226)
        _label(canvas, "联机玩法", 59, 220, 23, WHITE)
        _box(canvas, 186, 199, 1052, 2, MINT, opacity=180)
        _card(canvas, 42, 38, 384, "联机房间", "查找本机、局域网或公开房间",
              "energy", lambda: launch("rooms"))
        _card(canvas, 448, 38, 384, "创建房间", "选择玩法、地图和人数",
              "battleroyale_02", lambda: launch("config"))
        _card(canvas, 854, 38, 384, "联机大厅", "驾驶探索，进入匹配光圈",
              "party", lambda: launch("lobby"))
        self.layer.setTouchEnabled(True)

    def show_update(self):
        import client_update
        self.update.setVisible(False)
        client_update.open_updates()

    def visible(self, enabled):
        import client_update
        self.update.setVisible(client_update.has_update())
        self.layer.setVisible(enabled)
        self.layer.setTouchEnabled(enabled)


def attach_login(panel):
    import local_client_ui as client

    def servers():
        panel._home_servers = True
        client._home_destination = None
        sync_login(panel)

    def home():
        panel._home_servers = False
        sync_login(panel)

    def launch(destination):
        entry = client._ensure_embedded_entry()
        if client.session_data.get_server_id() != entry["server_id"]:
            client._select(entry["server_id"])
            panel.set_server(client._engine_str(entry["name"]), 1)
        client._home_destination = destination
        panel._node_server.on_login_pressed(None)

    panel._home_servers = False
    panel._offline_home = Home(panel, launch, servers, "服务器与账号")
    link = _layer(panel._frame, "LocalReturnHome", 95)
    _button(link, "返回离线主页", 130, link.getContentSize().height - 50, 218, 58, home)
    panel._home_link = link
    sync_login(panel)


def sync_login(panel):
    from common import login_mgr
    available = panel._state not in (login_mgr.STATE_QUEUE, login_mgr.STATE_SERVER_LIST)
    panel._offline_home.visible(available and not panel._home_servers)
    panel._home_link.setVisible(available and panel._home_servers)


def attach_garage(lobby):
    import local_client_ui as client
    import local_online_rooms
    import local_identity
    _, entry = local_identity._selected_custom_endpoint()
    if not entry or entry.get("source") != "embedded":
        client._home_destination = None
        return
    destination = client._home_destination
    client._home_destination = None
    panel = lobby.panel

    def garage():
        panel._offline_home.visible(False)

    def launch(name):
        if name == "garage":
            garage()
        elif name == "lobby":
            import local_lobby
            if local_lobby.startup_mode() == "main":
                local_identity._show("本服未开放联机大厅")
                return
            garage()
            lobby.open()
        else:
            local_online_rooms.open_panel("browse" if name == "rooms" else name)

    def home():
        panel._offline_home.visible(True)

    if not hasattr(panel, "_offline_home"):
        panel._offline_home = Home(panel, launch, garage, "返回车库")
        link = _layer(panel._frame, "LocalGarageHome", 91)
        _button(link, "离线主页", lobby.width - 159, lobby.height * .315 + 73,
                230, 60, home)
    panel._offline_home.visible(destination in ("rooms", "config", "provider", "lobby"))
    if destination == "lobby":
        lobby.home_lobby = lambda: launch("lobby")
    elif destination in ("rooms", "config", "provider"):
        launch(destination)
