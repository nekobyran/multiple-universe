# -*- coding: utf-8 -*-
"""Native room browser. A room session survives closing the browser."""
from __future__ import unicode_literals

import local_online_transport as transport

# info_custom_room supplies team layouts for custom variants, not queue IDs.
_MODES = (("派对创造", 301, 236), ("标准擂台", 702, 240),
          ("激斗擂台", 703, 241), ("单点占领", 602, 243), ("自定义赛道", 1004, 250))
_CREATIVE = (236, 220, 221, 222, 223, 245, 247, 0)
_LIMITS = (2, 4, 6)
_view = None
_session = None
_provider_info = None
_parked = {}


def _select_identity():
    """Do not reuse another server's room token, even for the same role ID."""
    global _session
    if _session is None and not _parked:
        return
    from local_private_features import _own_guid
    import local_online_guest
    if local_online_guest.status() in ("connecting", "enter_requested", "joined", "returning"):
        return
    player = _own_guid()
    if not player:
        return
    current = transport.selected(), str(player)
    if _session is not None:
        owner = _session["origin"], str(_session["player_id"])
        if owner == current:
            return
        _parked[owner] = _session
    _session = _parked.pop(current, None)


def has_session():
    _select_identity()
    return _session is not None


def room_requirements(settings):
    """Translate workbench manifests to the room provider's capability check."""
    import local_rotary
    required = dict(settings("required_capabilities", {}))
    mods = []
    for manifest in settings("mods", []):
        paired = manifest.get("side", "client") != "client" or manifest.get("requires_peer", False)
        mod_id = manifest["mod_id"]
        mods.append({"id": mod_id, "requires_server": paired})
        if paired and mod_id == local_rotary.CAPABILITY:
            required[mod_id] = manifest.get("protocol_version", 1)
        for capability in manifest.get("required_capabilities", []):
            name = capability["id"]
            version = capability["protocol_version"]
            if name in required and required[name] != version:
                raise ValueError("运行能力版本冲突 · %s" % name)
            required[name] = version
    return {"mods": mods, "required_capabilities": required,
            "capabilities": {local_rotary.CAPABILITY: local_rotary.PROTOCOL}}


def native_left(room_id):
    global _session
    if _session and not _session.get("guest") and str(_session["room_id"]) == str(room_id):
        _session = None
        if _view and not _view.pending:
            _view.switch("current")


def password_requested(event):
    import local_lobby
    import local_online_guest
    import local_private_features as features
    room = _session
    if not room or str(room["room_id"]) != str(event.get("room_id")):
        return

    def cancel():
        if room.get("guest"):
            local_online_guest.leave()
        elif room is _session:
            open_panel()

    def send(value):
        if room is not _session:
            return
        password = features._text(value).strip()
        if not password or len(password) > 32:
            features._notify("请输入 1 到 32 位房间密码")
            cancel()
            return
        if not features._send("online_enter", fields={"room_id": room["room_id"], "password": password}):
            cancel()

    panel = local_lobby.input_panel()
    if panel is None:
        features._notify("当前场景尚未加载完成，请重新入房")
        cancel()
        return
    title = "密码错误，请重新输入" if event.get("retry") else "房间 %s 需要密码" % room["room_id"]
    features._clan_input(title, "", send, cancel, panel)
    if features._CLAN_INPUT[0] is None:
        cancel()


def accept_grant(event):
    if _view is not None and _view.authorization:
        _view.authorization(event.get("grant"))


def open_panel(screen="browse"):
    global _view
    import cc
    _select_identity()
    scene = cc.Director.getInstance().getRunningScene()
    if _view and _view.scene == scene and _view.node is not None:
        return
    _view = Browser(scene)
    if _session:
        _view.show()
    elif screen == "provider":
        _view.screen_for("provider")
    else:
        _view.screen = screen
        _view.show()


class Browser(object):
    def __init__(self, scene):
        self.scene = scene
        self.node = None
        self.endpoint = transport.selected()
        self.tls_port = None
        self.tab = "current"
        self.screen = "browse"
        self.status = {}
        self.mode = 0
        self.scene_id = 236
        self.public = False
        self.direct = False
        self.route = None
        self.block_close = False
        self.paired = False
        self.pair_origin = None
        self.profile_origin = None
        self.limit = 2
        self.page = 0
        self.rows = []
        self.pending = False
        self.message = ""
        self.authorization = None
        self.number = None
        self.certificate = None
        self.after_pairing = None

    def close(self):
        global _view
        import local_native_ui as native
        if self.block_close:
            return
        native.dismiss(self.node)
        self.node = None
        _view = None

    def call(self, payload, done, endpoint=None):
        if self.pending:
            return
        self.pending = True
        operation = payload.get("request", payload)["op"]
        requested_session = payload.get("request", payload).get("session")
        self.block_close = operation in ("create", "join", "leave", "publish", "guest_bridge", "provider")
        self.message = {"discover": "正在搜索同一网络中的设备…", "list": "正在更新房间…",
                        "create": "正在创建房间…", "join": "正在加入房间…"}.get(operation, "正在连接…")
        self.draw()

        def receive(result):
            global _session
            self.pending = False
            self.block_close = False
            if _view is not self:
                return
            if self.node is None or self.node.getParent() is None:
                return
            if requested_session and (not _session or requested_session != _session["session"]):
                if _session:
                    self.show()
                else:
                    self.switch("current")
                return
            self.message = result.get("error") or ""
            if not self.message and result.get("ok", True):
                done(result)
            else:
                self.message = self.message or "请求被拒绝"
                if result.get("code") == "session_expired":
                    _session = None
                    self.rows = []
            if _view is self and not self.pending:
                self.draw()

        try:
            transport.submit(endpoint or self.endpoint, payload, receive)
        except Exception as error:
            self.pending = False
            self.block_close = False
            self.message = "连接未启动 · %s" % type(error).__name__
            self.draw()

    def show(self):
        if _session:
            self.endpoint = _session["endpoint"]
            self.tls_port = _session.get("tls_port")
            self.route = _session.get("route")
            self.action("reconnect")
        else:
            self.refresh()

    def screen_for(self, name):
        if self.pending:
            return
        self.message = ""
        self.screen = name
        if name == "provider":
            self.provider_status()
        else:
            self.draw()

    def choose(self, key, value):
        if self.pending:
            return
        setattr(self, key, value)
        if key == "mode":
            self.scene_id = _MODES[value][2]
        self.draw()

    def switch(self, name):
        if self.pending:
            return
        self.tab = name
        self.profile_origin = None
        self.screen = "browse"
        self.endpoint = transport.selected()
        self.status = {}
        self.paired = False
        self.route = None
        self.tls_port = None
        self.rows = []
        self.page = 0
        self.refresh()

    def display(self, result):
        self.rows = result.get("providers", result.get("rooms", []))
        if self.tab == "directory":
            for row in self.rows:
                row["map_id"] = row.get("map")
        self.page = min(self.page, max(0, (len(self.rows) - 1) // 4))

    def refresh(self):
        if self.tab == "lan":
            self.call({"op": "discover"}, self.display, transport.LOCAL)
        elif self.tab == "directory":
            self.directory()
        elif self.tab == "remote" and self.paired:
            self.guest_request({"op": "list"}, self.display)
        else:
            def status(result):
                global _provider_info
                self.status = result
                if self.endpoint == transport.LOCAL:
                    _provider_info = result if result.get("listening") else None
                if result.get("public_rooms") is False:
                    self.public = False
                if self.tab == "remote":
                    self.tls_port = result.get("tls_port") or self.tls_port
                self.call({"op": "list"}, self.display)
            self.call({"op": "status"}, status)

    def directory(self):
        import local_lobby_content
        config = local_lobby_content.setting("room_directory", {})
        endpoint = transport.selected()
        operation = "directory_list"
        if config:
            endpoint = (config["host"], config["port"])
        elif endpoint == transport.LOCAL:
            operation = "directory_remote_list"
        self.call({"op": operation}, self.display, endpoint)

    def from_directory(self, row):
        current = transport.selected()
        if current != transport.LOCAL and (row.get("host"), row.get("port")) == current:
            self.endpoint = current
            self.enter(dict(row, room_id=int(row["room_id"])))
            return
        if row.get("join") == "server":
            self.message = "请先登录房间所属服务器"
            self.draw()
            return
        addresses = ("host", "port", "tls_port", "tunnel_host", "tunnel_port",
                     "tunnel_tls_port", "relay_host", "relay_port", "relay_tls_port")
        payload = dict((key, row[key]) for key in addresses if row.get(key))
        payload.update(op="connect", require_tls=True)

        def connected(result):
            self.endpoint = (result["host"], result["port"])
            self.tls_port = result["tls_port"]
            self.route = result["route"]
            self.paired = False
            self.enter(dict(row, room_id=int(row["room_id"])), result["fingerprint"])
        self.call(payload, connected, transport.LOCAL)

    def select(self, endpoint, tls_port=None):
        if self.pending:
            return
        self.tab = "remote"
        self.profile_origin = None
        self.endpoint = endpoint
        self.tls_port = tls_port
        self.paired = False
        self.route = "direct"
        self.rows = []
        self.status = {}
        self.refresh()

    def provider_status(self):
        def update(result):
            global _provider_info
            _provider_info = result if result.get("listening") else None
            if self.endpoint == transport.LOCAL:
                self.status = result
        self.call({"op": "provider_overview"}, update, transport.LOCAL)

    def provider(self, enabled):
        def changed(result):
            global _provider_info
            if enabled:
                _provider_info = result
                self.certificate = result["fingerprint"]
                self.message = "本机服务已开启，请向同伴提供房间端口 %s" % result["lan_port"]
            else:
                _provider_info = None
                self.message = "本机已停止对外提供房间"
            if self.endpoint == transport.LOCAL:
                self.status.update(enabled=enabled, listening=enabled)
            self.screen = "provider"
        self.call({"op": "provider", "enabled": enabled}, changed, transport.LOCAL)

    def certificate_for_host(self):
        if _provider_info:
            self.certificate = _provider_info["fingerprint"]
            self.draw()

    def guest_request(self, payload, done):
        host, port = self.endpoint[0], self.tls_port
        self.call({"op": "guest_request", "host": host, "port": port,
                   "request": payload}, done, transport.LOCAL)

    def pair(self, payload, done, fingerprint=None):
        if self.paired:
            self.guest_request(payload, done)
            return
        if fingerprint:
            self.certificate = fingerprint
            self.after_pairing = lambda: self.guest_request(payload, done)
            self.draw()
            return
        if not self.tls_port:
            def provisioned(status):
                self.tls_port = status.get("tls_port")
                if self.tls_port:
                    self.pair(payload, done)
                else:
                    self.message = "该提供方未开启加密访客连接"
            self.call({"op": "status"}, provisioned)
            return
        host, port = self.endpoint[0], self.tls_port

        def inspected(result):
            self.certificate = result["fingerprint"]
            self.after_pairing = lambda: self.guest_request(payload, done)
        self.call({"op": "guest_probe", "host": host, "port": port},
                  inspected, transport.LOCAL)

    def pair_home(self, current, resume):
        def status(info):
            if not info.get("tls_port"):
                self.message = "原服未开启加密房间服务，未传送角色资料"
                return
            origin = {"host": current[0], "port": info["tls_port"], "lobby_port": current[1]}

            def inspected(result):
                self.certificate = result["fingerprint"]
                self.pair_origin = origin
                self.after_pairing = resume

            self.call(dict(origin, op="guest_probe"), inspected, transport.LOCAL)
        self.call({"op": "status"}, status, current)

    def close_certificate(self):
        if self.after_pairing is not None:
            self.profile_origin = None
            if self.tab == "directory":
                self.endpoint = transport.selected()
                self.tls_port = None
                self.route = None
        self.pair_origin = None
        self.certificate = None
        self.after_pairing = None
        self.draw()

    def confirm(self):
        origin = self.pair_origin
        self.pair_origin = None
        host, port = ((origin["host"], origin["port"]) if origin
                      else (self.endpoint[0], self.tls_port))
        resume = self.after_pairing
        fingerprint = self.certificate
        self.certificate = None
        self.after_pairing = None
        def confirmed(_result):
            if origin:
                self.profile_origin = origin
            else:
                self.paired = True
            resume()
        self.call({"op": "guest_confirm", "host": host, "port": port,
                   "fingerprint": fingerprint, "confirmed": True},
                  confirmed, transport.LOCAL)

    def enter(self, room=None, fingerprint=None):
        if self.pending or _session:
            return
        from local_private_features import _own_guid
        player = _own_guid()
        if not player:
            self.message = "请先进入角色"
            self.draw()
            return
        player = int(player)
        selected = transport.selected()
        source = "local" if selected == transport.LOCAL else "server"
        if source == "server" and self.endpoint != selected:
            if (not self.profile_origin or
                    (self.profile_origin["host"], self.profile_origin["lobby_port"]) != selected):
                self.pair_home(selected, lambda: self.enter(room, fingerprint))
                return
        import local_lobby_content
        try:
            payload = room_requirements(local_lobby_content.setting)
        except (KeyError, ValueError, TypeError) as error:
            self.message = "模组声明无效 · %s" % error
            self.draw()
            return
        payload.update(player_id=player, source=source)
        if room is None:
            mode = _MODES[self.mode][1]
            payload.update(op="create", mode=mode, map_id=self.scene_id,
                           capacity=_LIMITS[self.limit], public=self.public)
        else:
            if "mode" in room and room["mode"] not in [mode[1] for mode in _MODES]:
                self.message = "此玩法没有可用的自建房分队配置"
                self.draw()
                return
            payload.update(op="join", room_id=room["room_id"])

        def joined(result):
            global _session
            _session = dict(result, endpoint=self.endpoint, player_id=player,
                            origin=selected, tls_port=self.tls_port, route=self.route,
                            profile_origin=self.profile_origin if selected != self.endpoint else None)
            self.rows = []
            self.screen = "browse"
            self.message = self.visibility(result) if result.get("public") else "已加入私有房间"
        if self.endpoint != selected:
            import xgame.module as module
            import local_rotary
            import local_rotary_play
            from local_private_features import _text
            payload["guest"] = True
            if local_rotary_play._selected_blueprint_has_rotary():
                payload["required_capabilities"].setdefault(
                    local_rotary.CAPABILITY, local_rotary.PROTOCOL)
            payload["display_name"] = _text(module.hero_data.get_hero_name())
            self.pair(payload, joined, fingerprint)
            return
        self.with_grant(lambda grant: self.call(dict(payload, grant=grant), joined))

    def with_grant(self, submit, profile=False):
        from local_private_features import _send
        from utils import timer

        def authorize(grant):
            if _view is not self or self.authorization is not authorize:
                return
            self.authorization = None
            self.pending = False
            if not grant:
                self.message = "未取得当前服务器的入房许可"
                self.draw()
                return
            submit(grant)

        self.authorization = authorize
        self.pending = True
        self.message = "正在向当前服务器确认角色…"
        self.draw()
        if _send("online_profile_grant" if profile else "online_room_grant"):
            self.expire_grant = lambda: authorize(None)
            self.grant_timer = timer.once(6, self.expire_grant)
        else:
            authorize(None)

    def visibility(self, result):
        if not result.get("public"):
            return result.get("directory_error") or "私有房间，仅凭房间号加入"
        if result.get("directory_published"):
            return "公共目录已收录"
        if result.get("directory_error"):
            return "本服已公开 · %s" % result["directory_error"]
        return "本服已公开"

    def action(self, op):
        if op == "leave" and _session.get("guest"):
            import local_online_guest
            if local_online_guest.status() == "joined":
                import local_room_tools
                panel = local_room_tools._ROOM_PANEL[0]
                if panel is not None and not panel._is_deleted and not panel.is_hiding():
                    self.close()
                    panel.exit_room()
                    return
            if local_online_guest.leave():
                self.close()
                return
        payload = {"op": op, "room_id": _session["room_id"],
                   "session": _session["session"], "player_id": _session["player_id"]}
        if op == "reconnect":
            import local_lobby_content
            try:
                payload.update(room_requirements(local_lobby_content.setting))
            except (KeyError, ValueError, TypeError) as error:
                self.message = "模组声明无效 · %s" % error
                self.draw()
                return
        if op == "publish":
            payload["public"] = not _session.get("public")

        def done(result):
            global _session
            if op == "leave":
                _session = None
                self.switch("current")
            else:
                _session.update(result)
                self.message = self.visibility(result)
        if _session.get("guest"):
            self.guest_request(payload, done)
        else:
            self.call(payload, done)

    def play(self):
        from local_private_features import _send, _own_guid
        if _session["mode"] not in [mode[1] for mode in _MODES]:
            self.message = "该房间不支持原生等待室，请选择自建房玩法"
            self.draw()
            return
        if _session["origin"] != transport.selected() or str(_session["player_id"]) != _own_guid():
            self.message = "角色已切换，请从原入口重新进入"
            self.draw()
            return
        if _session.get("guest"):
            import local_online_guest
            host, port = _session["endpoint"][0], _session["tls_port"]

            def start_guest(bridge):
                _session["native_player_id"] = bridge["native_player_id"]
                guest = dict(_session, endpoint=(host, port), pairing=bridge["pairing"],
                             game_join_ready=bridge["game_join_ready"])
                try:
                    local_online_guest.connect(bridge, guest)
                except Exception as error:
                    self.message = "访客登录未启动 · %s" % error
                else:
                    self.close()

            origin = _session.get("profile_origin")

            def connect(grant):
                request = {"op": "guest_bridge", "host": host, "port": port,
                           "player_id": _session["player_id"], "room_id": _session["room_id"],
                           "session": _session["session"]}
                if origin:
                    request.update(origin=origin, profile_grant=grant)
                else:
                    request["local_grant"] = grant
                self.call(request, start_guest, transport.LOCAL)
            self.with_grant(connect, profile=bool(origin))
        elif _send("online_enter", fields={"room_id": _session["room_id"]}):
            self.close()

    def cycle(self, key, count):
        setattr(self, key, (getattr(self, key) + 1) % count)
        self.draw()

    def keypad(self, direct):
        self.direct = direct
        self.number = ""
        self.message = ""
        self.draw()

    def input_number(self, digit):
        if digit == "加入" and self.direct:
            parts = self.number.split(":")
            octets = parts[0].split(".")
            valid = (len(parts) == 2 and len(octets) == 4 and
                     all(v.isdigit() and len(v) <= 3 and int(v) <= 255 for v in octets)
                     and parts[1].isdigit() and 0 < int(parts[1]) <= 65535)
            if valid:
                self.number = None
                self.select((parts[0], int(parts[1])))
                return
            self.message = "请按 IP 和房间端口输入，例如 192.168.1.10:31004"
        elif digit == "加入":
            if self.number and int(self.number) > 0:
                room = {"room_id": int(self.number)}
                self.number = None
                self.enter(room)
                return
            self.message = "请输入房间号"
        elif digit == "返回":
            self.number = None
        elif digit == "退格":
            self.number = self.number[:-1]
        else:
            self.number = ((self.number or "") + digit)[:21 if self.direct else 18]
            self.message = ""
        self.draw()

    def draw(self):
        import local_room_browser_ui
        local_room_browser_ui.render(self, _session, _provider_info)
