# -*- coding: utf-8 -*-
"""Controls shown only in the private server's playable social lobby."""

from __future__ import unicode_literals

import json
import time
import local_lobby_content as content

_RADIUS = 245.0
_INTERVAL = 0.2
_JUMP_ICON = 1001
_FLY_ICON = 10010
_HUD = None


def enter(scene_party_config):
    """Select the lobby HUD from the scene's private-server marker."""
    global _HUD
    leave()
    try:
        config = json.loads(scene_party_config)
    except (TypeError, ValueError):
        return
    if not isinstance(config, dict) or "local_lobby_statue" not in config:
        return
    content.reload_lobby()
    position = config["local_lobby_statue"]
    try:
        import local_lobby_portals
        try:
            portals = local_lobby_portals.portals_from_config(
                config, position, {"map": content.setting("map", None)})
        except (TypeError, ValueError) as error:
            print("[lobby-hud] invalid portal configuration: %s" % error)
            import local_private_features
            local_private_features._notify("大厅光圈配置无效：%s" % error)
            portals = []
        hud = _LobbyHud(float(position[0]), float(position[2]), portals)
    except (IndexError, TypeError, ValueError) as error:
        print("[lobby-hud] invalid challenge position: %s" % error)
        return
    _HUD = hud
    try:
        hud.start()
    except Exception as error:
        _HUD = None
        print("[lobby-hud] start failed: %s" % error)


def leave():
    """Remove lobby controls and restore the native vehicle controls."""
    global _HUD
    hud, _HUD = _HUD, None
    if hud is not None:
        hud.close()


def public_speech(sender, name, text):
    if _HUD is not None:
        _HUD.overhead.receive(sender, name, text)


def project_players(scene):
    hud = _HUD
    if hud is None or hud.root is None or hud.owner_scene is not scene:
        return
    import local_lobby_display
    try:
        hud.overhead.update(hud.root, scene, local_lobby_display._actors)
        hud.plate_error = None
    except Exception as error:
        message = "玩家名称显示失败 %s" % error
        if hud.plate_error != message:
            print("[lobby-hud] %s" % message)
            hud.plate_error = message


def room_count(count):
    """Display the server-reported number of players in this lobby."""
    if _HUD is not None:
        _HUD.room_count(count)


def match_cleared(reason=None):
    if _HUD is not None:
        _HUD.queue.cleared(reason)


class _LobbyHud(object):
    def __init__(self, x, z, portals):
        import local_lobby_portals
        from local_lobby_overhead import Overhead
        self.overhead = Overhead()
        self.plate_error = None
        self.x = x
        self.z = z
        self.root = None
        self.count_label = None
        self.count = None
        self.challenge = None
        self.choices = []
        self.menu_open = False
        self.near = False
        self.flying = False
        self.timer = None
        self.hidden = {}
        self.callbacks = []
        self.action_buttons = []
        self.action_icons = {}
        self.action_panel = None
        self.attack_down = False
        self.last_error = None
        self.portal_models = []
        self.owner_scene = None
        self.portal_buttons = []
        self.portal_callbacks = []
        self.queue_button = None
        self.pending_match = None
        self.shop_open = False
        self.shop_seen = False
        self.shop_started = 0.0
        self.portal_model_error = False
        self.queue = local_lobby_portals.PortalQueue(
            portals, self._request_match, self._cancel_match,
            self._match_changed, self._choose_portals, self._notify)

    def start(self):
        self._schedule()

    def _schedule(self):
        from utils import timer
        self.timer = timer.once(_INTERVAL, self._tick)

    def _tick(self):
        self.timer = None
        if _HUD is not self:
            return
        try:
            from xgame.scene import scene_mgr
            config = scene_mgr.get_scene_party_config()
            if isinstance(config, dict) and "local_lobby_statue" in config:
                if self.root is None:
                    try:
                        self._create()
                    except Exception:
                        if self.root is not None:
                            self.root.removeFromParent()
                        self.root = None
                        self.count_label = None
                        self.challenge = None
                        self.choices = []
                        self.callbacks[:] = []
                        raise
                self._hide_vehicle_controls()
                self._ensure_action_buttons()
                self._ensure_portal_models()
                self._refresh_proximity()
                self._refresh_shop()
                if self.pending_match is not None and not self.shop_open:
                    mode, deadline = self.pending_match
                    if time.time() >= deadline:
                        self.pending_match = None
                        import client2game
                        try:
                            client2game.s_match_request(mode)
                        except Exception as error:
                            self.queue.cleared("匹配失败 · %s" % error)
            elif self.root is not None:
                leave()
                return
            self.last_error = None
        except Exception as error:
            message = "%s: %s" % (type(error).__name__, error)
            if message != self.last_error:
                print("[lobby-hud] update failed: %s" % message)
                self.last_error = message
        if _HUD is self:
            self._schedule()

    def _create(self):
        from xgame.scene import scene_mgr
        self.owner_scene = scene_mgr.get_server_scene()
        import cc
        import ccui
        import local_native_ui as native
        import local_lobby_ui

        scene = cc.Director.getInstance().getRunningScene()
        size = scene.getContentSize()
        root = ccui.Layout.create()
        root.setContentSize(size)
        scene.addChild(root, 900, "LocalLobbyHud")
        self.root = root

        self.count_title, left, top, width, height, font = content.control(
            "population", "房间人数", 96, size.height - 28, 158, 36, 20)
        background = ccui.Layout.create()
        background.setContentSize(cc.Size(width, height))
        background.setAnchorPoint(cc.Vec2(0, 0.5))
        background.setPosition(left, top)
        background.setBackGroundColorType(ccui.LAYOUT_BACKGROUNDCOLORTYPE_SOLID)
        background.setBackGroundColor(cc.Color3B(5, 30, 36))
        background.setOpacity(190)
        root.addChild(background)

        label = ccui.Text.create()
        label.setFontName(local_lobby_ui._engine_text(native.FONT))
        label.setFontSize(font)
        label.setTextColor(cc.Color4B(235, 248, 249, 255))
        label.setPosition(width * .5, height * .5)
        background.addChild(label)
        self.count_label = label
        self._refresh_count()

        x = size.width - 175
        y = size.height * 0.58
        self.challenge = self._button("gate", "挑战入口", x, y, 145, 52,
                                      self._challenge_touch, native.PRIMARY)
        self.choices = [
            self._button("boss", "Boss 关卡", x - 170, y + 30, 145, 50,
                         self._boss_touch, native.OUTLINE),
            self._button("spar", "人机对练", x - 170, y - 30, 145, 50,
                         self._spar_touch, native.OUTLINE),
        ]
        self._show_menu()

        toolbar_y = size.height - 33
        toolbar_left = max(left + width + 42, size.width * .5 - 168)
        for index, (key, icon, callback) in enumerate((
                ("rooms", "icon/icon_room_small", self._rooms_touch),
                ("members", "icon/icon_friend", self._members_touch),
                ("chat", "icon/image_chat", self._chat_touch),
                ("shop", "icon/icon_lobby_shop", self._shop_touch),
                ("settings", "icon/icon_setting", self._settings_touch),
                ("home", "icon/icon_home", self._home_touch))):
            self._icon_button(key, icon, toolbar_left + index * 63,
                              toolbar_y, 58, 54, callback)
        self.queue_button = self._button(
            "queue", "取消匹配", size.width * .5, size.height - 94,
            250, 48, self._cancel_touch, native.PRIMARY)
        self._match_changed(self.queue.active)
        # The minimap can be hidden in a pedestrian lobby. Subscribe even
        # when its fast-chat controls have not been mounted.
        import local_online_chat
        if local_online_chat._CHANNEL[0] != 5:
            import local_private_features
            local_private_features._send("online_members", quiet=True,
                                         fields={"silent": True})

    def _ensure_portal_models(self):
        if self.portal_models or self.portal_model_error or not self.queue.portals:
            return
        import local_lobby_display as display
        # The party configuration arrives before the hero owns a live scene.
        if display._gate is None:
            return
        try:
            for portal in self.queue.portals.values():
                model = display._create(b"gateway_v2")
                self.portal_models.append(model)
                x, y, z = portal["position"]
                display._position(model, x, y, z, 0.0)
        except Exception as error:
            self._clear_portal_models()
            self.portal_model_error = True
            print("[lobby-hud] portal display failed: %s" % error)
            self._notify("大厅光圈显示不可用")

    def _clear_portal_models(self):
        for model in self.portal_models:
            try:
                model.destroy()
            except Exception as error:
                print("[lobby-hud] portal removal failed: %s" % error)
        self.portal_models[:] = []

    def _notify(self, message):
        import local_private_features
        local_private_features._notify(message)

    def _request_match(self, match_type):
        # Allow a player to cancel before the native scene handoff begins.
        self.pending_match = (match_type, time.time() + 3.0)

    def _cancel_match(self):
        import client2game
        client2game.s_match_cancel()

    def _match_changed(self, portal):
        if self.queue_button is None:
            return
        import local_lobby_ui
        self.queue_button.setVisible(portal is not None)
        self.queue_button.setTouchEnabled(portal is not None)
        if portal is not None:
            self.queue_button.setTitleText(local_lobby_ui._engine_text(
                "匹配中 %s  ·  取消" % portal["label"]))

    def _choose_portals(self, portals):
        for button in self.portal_buttons:
            button.removeFromParent()
        self.portal_buttons[:] = []
        for callback in self.portal_callbacks:
            self.callbacks.remove(callback)
        self.portal_callbacks[:] = []
        if not portals or self.root is None:
            return
        import local_native_ui as native
        size = self.root.getContentSize()
        for index, portal in enumerate(portals):
            identifier = portal["id"]
            def choose(_widget, event, identifier=identifier):
                import ccui
                if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
                    self.queue.select(identifier)
            button = self._button("portal_choice", portal["label"],
                                  size.width * .5 + (index % 3 - 1) * 170,
                                  size.height * .60 - (index // 3) * 58,
                                  160, 48, choose, native.OUTLINE)
            self.portal_buttons.append(button)
            self.portal_callbacks.append(choose)
        def cancel_choice(_widget, event):
            if self._ended(event):
                self.queue.cancel_choice()
        button = self._button("portal_cancel", "取消选择", size.width * .5,
                              size.height * .60 - ((len(portals) + 2) // 3) * 58,
                              160, 48, cancel_choice, native.NORMAL)
        self.portal_buttons.append(button)
        self.portal_callbacks.append(cancel_choice)

    def _ended(self, event):
        import ccui
        return event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED

    def _rooms_touch(self, _widget, event):
        if self._ended(event):
            import local_lobby
            local_lobby.open_rooms()

    def _members_touch(self, _widget, event):
        if self._ended(event):
            try:
                import local_lobby_members
                local_lobby_members.open_members(self.root)
            except Exception as error:
                print("[lobby-hud] member list failed: %s" % error)
                self._notify("成员列表暂不可用")

    def _chat_touch(self, _widget, event):
        if not self._ended(event):
            return
        from ui import ui_mgr
        from staticdata import cocos_const
        import local_online_chat
        panel = ui_mgr.get_panel(cocos_const.PANEL_ID_IO_MAIN)
        if panel is None:
            self._notify("请等待大厅加载完成")
            return
        local_online_chat.open_panel(panel, self.root)

    def _shop_touch(self, _widget, event):
        if self._ended(event):
            try:
                from ui import ui_mgr
                from staticdata import cocos_const
                ui_mgr.show_panel(cocos_const.PANEL_ID_SHOP_BOTTOM_FRAME)
                ui_mgr.show_panel(cocos_const.PANEL_ID_SHOP_BASE_FRAME)
                self.shop_open = True
                self.shop_seen = False
                self.shop_started = time.time()
                self.root.setVisible(False)
            except Exception as error:
                print("[lobby-hud] shop unavailable: %s" % error)
                self._notify("商店服务暂不可用")

    def _refresh_shop(self):
        if not self.shop_open:
            return
        from staticdata import cocos_const
        from ui import ui_mgr
        panels = (ui_mgr.get_panel(cocos_const.PANEL_ID_SHOP_BASE_FRAME),
                  ui_mgr.get_panel(cocos_const.PANEL_ID_SHOP_BOTTOM_FRAME))
        visible = any(panel is not None and not panel.is_hiding() for panel in panels)
        if visible:
            self.shop_seen = True
        elif self.shop_seen or time.time() - self.shop_started > 4.0:
            self.shop_open = False
            self.root.setVisible(True)
            if not self.shop_seen:
                self._notify("商店服务暂不可用")

    def _settings_touch(self, _widget, event):
        if self._ended(event):
            import xgame.module as module
            module.game_setting_panel_mgr.show()

    def _home_touch(self, _widget, event):
        if self._ended(event):
            import client2game
            leave()
            client2game.s_scene_request_leave()

    def _cancel_touch(self, _widget, event):
        if self._ended(event):
            if self.pending_match is not None:
                self.pending_match = None
                self.queue.cleared("匹配已取消，离开光圈后可再次进入")
            else:
                self.queue.cancel()

    def _ensure_action_buttons(self):
        from staticdata import cocos_const
        from ui import ui_mgr

        panel = ui_mgr.get_panel(cocos_const.PANEL_ID_INPUT_MOBILE_RIGHT)
        if panel is None or getattr(panel, "default_skill_btn", None) is None:
            return
        if self.action_panel is panel:
            return
        self._clear_action_buttons()
        size = self.root.getContentSize()
        width, height = float(size.width), float(size.height)
        state = self._avatar_state()
        character = state.character if state is not None else "newbie"
        attack_icon = self._attack_icon(character)
        try:
            self._action_button(panel, "attack", width - 102.0, 96.0,
                                112.0, 112.0, attack_icon, self._attack_touch)
            self._action_button(panel, "skill", width - 208.0, 148.0,
                                86.0, 86.0, "icon/icon_editor_skill",
                                self._skill_touch)
            self._action_button(panel, "dash", width - 214.0, 66.0,
                                74.0, 74.0, "icon/icon_run",
                                self._dash_touch)
            self._action_button(panel, "jump", width - 132.0, 216.0,
                                68.0, 68.0, _JUMP_ICON, self._jump_touch)
            self._action_button(panel, "fly", width - 52.0, 212.0,
                                68.0, 68.0, _FLY_ICON, self._fly_touch)
            self._icon_button("switch", "icon/icon_switch",
                              width - 42.0, height - 92.0,
                              56.0, 56.0, self._switch_touch)
        except Exception:
            self._clear_action_buttons()
            raise
        self.action_panel = panel

    def _icon_button(self, key, icon, x, y, width, height, callback):
        import ccui
        import local_lobby_ui
        import local_native_ui as native

        button = ccui.Button.create()
        native.style(button, native.OUTLINE, width, height)
        button.setTitleText(local_lobby_ui._engine_text(""))
        button.setTitleFontSize(1)
        button.setPosition(x, y)
        button.addTouchEventListener(callback)
        self.callbacks.append(callback)
        self.root.addChild(button)
        size = min(width, height) * 0.58
        native.image(button, icon, size, size, width * 0.5, height * 0.5, 1)
        return button

    def _action_button(self, panel, key, x, y, width, height, icon, callback):
        import cc
        import ccui
        from const import const_res
        import local_lobby_ui
        import local_native_ui as native

        title, x, y, width, height, font = content.control(
            key, key, x, y, width, height, 20)
        button = panel._clone_skill_btn(panel.default_skill_btn)
        node = button.get_widget()
        for path in ("NodeBtn/ImageEnergy", "NodeBtn/PanelNumberSkill",
                     "NodeBtn/ImageBan", "NodeBtn/PanelRace", "NodeBtn/ImageCd",
                     "NodeBtn/TextCD", "NodeBtn/NodeAutoFire", "NodeBtn/PanelCancel",
                     "NodeBtn/ImageSkill_Empty"):
            button[path].set_visible(False)
        image = button["NodeBtn/ImageSkill_Icon"]
        if isinstance(icon, int):
            image.load_texture(const_res.UI_ICON_SKILL_RES % icon)
        else:
            image.load_texture(native.texture(icon))
        image.set_visible(True)
        image.goc_shader.set_widget_skill_active(False)
        button.set_visible(True)
        button.set_touch_enabled(True)
        original_size = node.getContentSize()
        node.setAnchorPoint(cc.Vec2(0.5, 0.5))
        node.setScaleX(float(width) / original_size.width)
        node.setScaleY(float(height) / original_size.height)
        node.setPosition(x, y)

        def on_touch(widget, event):
            if event == ccui.WIDGET_TOUCHEVENTTYPE_BEGAN:
                try:
                    button["NodeBtn/NodeTap"].play_animation("AnimSkilltap", False)
                except Exception as error:
                    print("[lobby-hud] button animation failed: %s" % error)
            callback(widget, event)

        button.goc_event.reg_touch_cb(on_touch)
        self.root.addChild(node)
        self.action_buttons.append((button, node, on_touch))
        self.action_icons[key] = image
        return image

    def _clear_action_buttons(self):
        self._stop_flying()
        self._stop_attack()
        for button, node, _callback in self.action_buttons:
            try:
                button.destroy()
            except Exception as error:
                print("[lobby-hud] skill button cleanup failed: %s" % error)
            try:
                node.removeFromParent()
            except Exception as error:
                print("[lobby-hud] skill button removal failed: %s" % error)
        self.action_buttons[:] = []
        self.action_icons.clear()
        self.action_panel = None

    def _button(self, key, title, x, y, width, height, callback, skin):
        import ccui
        import local_lobby_ui
        import local_native_ui as native
        title, x, y, width, height, font = content.control(key, title, x, y, width, height, 20)
        button = ccui.Button.create()
        native.style(button, skin, width, height)
        button.setTitleText(local_lobby_ui._engine_text(title))
        button.setTitleFontSize(font)
        button.setPosition(x, y)
        button.addTouchEventListener(callback)
        self.callbacks.append(callback)
        self.root.addChild(button)
        return button

    def room_count(self, count):
        self.count = count
        if self.count_label is not None:
            self._refresh_count()

    def _refresh_count(self):
        import local_lobby_ui
        value = "--" if self.count is None else str(self.count)
        self.count_label.setString(local_lobby_ui._engine_text(self.count_title + " " + value))

    def _hide_vehicle_controls(self):
        from staticdata import cocos_const
        from ui import ui_mgr
        right = ui_mgr.get_panel(cocos_const.PANEL_ID_INPUT_MOBILE_RIGHT)
        if right is not None and right._frame is not None:
            self._hide_widget(right._frame)
        main = ui_mgr.get_panel(cocos_const.PANEL_ID_IO_MAIN)
        if main is not None:
            for name in ("button_modify", "btn_cleanup_root", "btn_safe_edit_root"):
                widget = getattr(main, name, None)
                if widget is not None:
                    self._hide_widget(widget)

    def _hide_widget(self, widget):
        node = widget.get_widget()
        key = id(node)
        if key not in self.hidden:
            self.hidden[key] = (node, node.isVisible())
        node.setVisible(False)

    def _refresh_proximity(self):
        from xgame import entity
        hero = getattr(entity, "tank_hero", None)
        near = False
        if hero is not None:
            position = hero.world_position
            self.queue.update(float(position.x), float(position.y), float(position.z))
            dx = position.x - self.x
            dz = position.z - self.z
            near = dx * dx + dz * dz <= _RADIUS * _RADIUS
        if near != self.near:
            self.near = near
            if not near:
                self.menu_open = False
            self._show_menu()

    def _show_menu(self):
        self.challenge.setVisible(self.near)
        self.challenge.setTouchEnabled(self.near)
        for choice in self.choices:
            visible = self.near and self.menu_open
            choice.setVisible(visible)
            choice.setTouchEnabled(visible)

    def _jump_touch(self, _widget, event):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_BEGAN:
            self._avatar_action("jump")

    def _fly_touch(self, _widget, event):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_BEGAN and not self.flying:
            self.flying = self._avatar_action("fly", True)
        elif event in (ccui.WIDGET_TOUCHEVENTTYPE_ENDED,
                       ccui.WIDGET_TOUCHEVENTTYPE_CANCELED):
            self._stop_flying()

    def _dash_touch(self, _widget, event):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_BEGAN:
            self._avatar_action("dash")

    def _attack_touch(self, _widget, event):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_BEGAN:
            self.attack_down = True
            self._avatar_action("attack", True)
        elif event in (ccui.WIDGET_TOUCHEVENTTYPE_ENDED,
                       ccui.WIDGET_TOUCHEVENTTYPE_CANCELED):
            self._stop_attack()

    def _stop_attack(self):
        if self.attack_down:
            self.attack_down = False
            self._avatar_action("attack", False)

    def _skill_touch(self, _widget, event):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_BEGAN:
            self._avatar_action("skill")

    def _switch_touch(self, _widget, event):
        import ccui
        if event != ccui.WIDGET_TOUCHEVENTTYPE_BEGAN:
            return
        self._stop_attack()
        try:
            import local_lobby_avatar
            character = local_lobby_avatar.switch_character()
        except Exception as error:
            print("[lobby-hud] character switch failed: %s" % error)
            character = None
        if character is not None:
            self._refresh_character_icon()

    def _avatar_state(self):
        try:
            import local_lobby_avatar
            return local_lobby_avatar.action_state()
        except Exception:
            return None

    def _attack_icon(self, character):
        try:
            import local_lobby_action
            return local_lobby_action.character_attack_icon(character)
        except Exception:
            return "icon_cube/115" if character == "newbie" else "icon_cube/10107"

    def _refresh_character_icon(self):
        node = self.action_icons.get("attack")
        state = self._avatar_state()
        if node is None or state is None:
            return
        import local_native_ui as native
        icon = self._attack_icon(state.character)
        try:
            node.load_texture(native.texture(icon))
        except Exception as error:
            print("[lobby-hud] character icon failed: %s" % error)

    def _stop_flying(self):
        if self.flying:
            self.flying = False
            self._avatar_action("fly", False)

    def _avatar_action(self, name, *args):
        try:
            import local_lobby_avatar
            return getattr(local_lobby_avatar, name)(*args) is not False
        except Exception as error:
            print("[lobby-hud] %s failed: %s" % (name, error))
            import local_private_features
            messages = {"jump": "跳跃失败", "fly": "飞行操作失败",
                        "dash": "冲刺失败", "attack": "攻击失败",
                        "skill": "技能不可用"}
            local_private_features._notify(messages.get(name, "操作失败"))
            return False

    def _challenge_touch(self, _widget, event):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            self._refresh_proximity()
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED and self.near:
            self.menu_open = not self.menu_open
            self._show_menu()

    def _boss_touch(self, _widget, event):
        self._choice_touch(event, "lobby_boss")

    def _spar_touch(self, _widget, event):
        self._choice_touch(event, "lobby_spar")

    def _choice_touch(self, event, operation):
        import ccui
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            self._refresh_proximity()
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED and self.near and self.menu_open:
            import local_private_features
            local_private_features._send(operation)
            self.menu_open = False
            self._show_menu()

    def close(self):
        from xgame.scene import scene_mgr
        if self.timer is not None:
            cancel = getattr(self.timer, "cancel", None)
            if cancel is not None:
                cancel()
            self.timer = None
        if self.owner_scene is not None and self.owner_scene is not scene_mgr.get_server_scene():
            # A server-initiated transition already disposed the scene's native objects.
            self.portal_models[:] = []
            self.hidden.clear()
            self.action_buttons[:] = []
            self.action_panel = None
            self.root = None
            self.callbacks[:] = []
            return
        try:
            self._stop_flying()
        except Exception as error:
            print("[lobby-hud] flight release failed: %s" % error)
        self._clear_action_buttons()
        self._clear_portal_models()
        for node, visible in self.hidden.values():
            try:
                node.setVisible(visible)
            except Exception as error:
                print("[lobby-hud] vehicle control restore failed: %s" % error)
        self.hidden.clear()
        if self.root is not None:
            self.root.removeFromParent()
            self.root = None
        self.callbacks[:] = []
