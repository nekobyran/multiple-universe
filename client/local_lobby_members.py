# -*- coding: utf-8 -*-
"""Responsive member browser for the currently loaded online scene."""
from __future__ import unicode_literals


def _members(room_only=False):
    from xgame import entity
    import xgame.module as module
    from xgame.scene import scene_mgr

    scene = scene_mgr.get_server_scene()
    room = getattr(module, "custom_room", None)
    owner = getattr(room, "room_owner_id", None)
    team_info = getattr(module, "team_info", None)
    rows = []
    hero_guid = module.hero_data.get_hero_id()
    hero = getattr(entity, "tank_hero", None)
    if room_only:
        guids = set(getattr(room, "member_guids", ()))
        guids.update(getattr(room, "watcher_guids", ()))
        players = [(guid, entity.get(guid)) for guid in guids]
    else:
        players = [(hero_guid, hero)]
        players.extend((player.id, player) for player in list(entity._entities.values())
                       if player is not hero and player.has_tag("player")
                       and player.id != hero_guid and player.get_scene() is scene)
    for guid, player in players:
        relation = getattr(module, "relation", None)
        info = relation.get_player_info(guid) if relation is not None else None
        info = info if isinstance(info, dict) else {}
        name = module.hero_data.get_hero_name() if guid == hero_guid else None
        if not name and team_info is not None:
            name = team_info._multi_user_data.get(guid)
        name = name or info.get("name") or getattr(player, "name", None)
        game_team = getattr(hero, "game_team", None)
        if not name and game_team is not None:
            name = game_team.get_member_name(guid)
        if not name:
            name = str(guid)
        team = team_info.get_player_team_id(guid) if team_info is not None else None
        if team == -1:
            team = None
        portrait = info.get("head_type_id")
        if portrait is None and guid == hero_guid:
            portrait = getattr(getattr(module, "portrait", None), "cur_image", None)
        rows.append({"id": guid, "name": name, "team": team, "portrait": portrait,
                     "owner": bool(owner and owner == guid), "self": guid == hero_guid,
                     "watching": room_only and guid in getattr(room, "watcher_guids", ())})
    return rows


def open_members(root, room_only=False, panel=None):
    import cc
    import ccui
    import local_garage_archive as ui
    import local_native_ui as native
    from staticdata import cocos_const
    from ui import ui_mgr

    size = root.getContentSize()
    import local_lobby_widgets as w
    initial = _members(room_only)
    width = min(1040 if len(initial) > 6 else 876, size.width - 32)
    height = min(638 if len(initial) > 6 else 415, size.height - 32)
    box = native.surface(root, width, height, size.width / 2.0,
                         size.height / 2.0, "LocalLobbyMembers")
    ui._raw_text(box, "房间成员" if room_only else "大厅成员", 26, 95, height - 32, native.TEAL)
    count = w._label(box, "", width - 95, height - 33, 18, w.JADE, 1)
    native.close_button(box, lambda: native.dismiss(box), width, height)
    panel = panel or ui_mgr.get_panel(cocos_const.PANEL_ID_IO_MAIN)
    field_width = max(70, width - 186)
    field = ui._raw_search_field(panel, box, 20 + field_width / 2.0,
                                 height - 99, field_width)
    scroll = ccui.ScrollView.create()
    scroll.setContentSize(cc.Size(width - 40, height - 170))
    scroll.setPosition(20, 24)
    scroll.setDirection(1)
    scroll.setBounceEnabled(True)
    box.addChild(scroll)

    def render(snapshot=None):
        query = ui._field_text(field).strip().lower()
        snapshot = _members(room_only) if snapshot is None else snapshot
        count.setString(ui._engine_text("共 %d 人" % len(snapshot)))
        members = [row for row in snapshot
                   if query in ui._text(row["name"]).lower()
                   or query in str(row["id"]).lower()]
        members.sort(key=lambda row: (not row["owner"], row["watching"], ui._text(row["name"]).lower(), str(row["id"])))
        scroll.removeAllChildren()
        columns = max(1, int((width - 40) // 230))
        cell_width = (width - 40) / float(columns)
        rows = (len(members) + columns - 1) // columns
        inner_height = max(height - 170, rows * 106 + 8)
        scroll.setInnerContainerSize(cc.Size(width - 40, inner_height))
        for index, member in enumerate(members):
            name = ui._text(member["name"])
            x = cell_width * (index % columns)
            y = inner_height - 99 - index // columns * 106
            tile = w._box(scroll, x + 4, y, cell_width - 9, 94, w.WHITE,
                          lambda m=member: _member_details(root, panel, box, m))
            w._box(tile, 0, 0, 5, 94, w.PEACH if member["owner"] else w.JADE)
            marker = "房主" if member["owner"] else ("观战" if member["watching"] else "成员")
            if member["self"]:
                marker += " · 本人"
            if member["team"] is not None:
                marker += " · %s 队" % member["team"]
            w._label(tile, w._short(name, max(5, int((cell_width - 94) // 18))), 78, 71, 18)
            w._label(tile, marker, 78, 46, 15, w.JADE)
            w._label(tile, "#%s" % member["id"], 78, 21, 15, native.SUBTLE)
            icon = None
            if member["portrait"] is not None:
                from staticdata import info_lobby_items
                icon = info_lobby_items.DATA.get(member["portrait"], {}).get("icon")
            if icon:
                image = ccui.ImageView.create()
                image.loadTexture(ui._engine_text(icon))
                image.ignoreContentAdaptWithSize(False)
                image.setContentSize(cc.Size(50, 50))
                image.setPosition(42, 47)
                image.setTouchEnabled(False)
                tile.addChild(image)
            else:
                native.image(tile, "icon/icon_friend", 42, 42, 42, 47)
        if not members:
            ui._raw_text(scroll, "没有找到成员", 20, (width - 40) / 2.0,
                         inner_height - 30, native.SUBTLE)
        scroll.jumpToTop()

    ui._raw_button(box, "搜索", render, width - 132, height - 99,
                   74, 44, 20, native.NORMAL)
    ui._raw_button(box, "刷新", render, width - 49, height - 99,
                   74, 44, 20, native.NORMAL)
    render(initial)
    return box


def _member_details(root, panel, listing, member):
    import local_native_ui as native
    import local_lobby_widgets as w
    import local_admin_menu as admin
    import local_online_chat as chat
    import local_garage_archive as ui
    import local_private_features as features
    size = root.getContentSize()
    guid = member["id"]
    target = {"guid": features._text(guid), "name": ui._text(member["name"])}
    can_admin = admin._check_admin(guid)
    can_mute = admin._check_mute(guid)
    height = 420 if can_admin or can_mute else 289
    box = native.surface(root, 610, height, size.width * .5, size.height * .5, "LobbyPlayerActions", 245)
    def back():
        native.dismiss(box)

    def dismiss_all():
        back()
        native.dismiss(listing)

    def contact(callback):
        dismiss_all()
        chat._PANEL[0] = panel
        chat._HOST[0] = root
        callback(target)

    def confirm(title, callback):
        dialog = native.surface(root, 590, 260, size.width * .5, size.height * .5, "LobbyConfirmAction", 270)
        def apply():
            native.dismiss(dialog)
            dismiss_all()
            callback(guid, None, None)
        w._label(dialog, "确认操作", 36, 228, 22, w.JADE)
        w._center(dialog, "%s · %s" % (title, w._short(target["name"], 14)), 295, 154, 21)
        w._button(dialog, "取消", 151, 64, 211, 59, lambda: native.dismiss(dialog))
        w._button(dialog, "确认", 433, 64, 211, 59, apply, True)

    native.close_button(box, back, 610, height)
    w._label(box, "成员资料", 38, height - 32, 23, w.JADE)
    w._label(box, w._short(target["name"], 22), 38, height - 111, 25)
    w._label(box, "角色编号  %s" % guid, 38, height - 153, 17, native.SUBTLE)
    if member["self"]:
        w._button(box, "返回成员列表", 305, height - 224, 282, 67, back)
        return
    w._button(box, "私聊", 162, height - 219, 245, 66, lambda: contact(chat._whisper), True)
    w._button(box, "举报", 446, height - 219, 245, 66, lambda: contact(chat._report))
    controls = []
    if can_mute:
        controls.append(("禁言", admin._click_mute))
    if can_admin:
        controls.extend((("踢出", admin._click_kick), ("封禁", admin._click_ban),
                         ("观战", admin._click_spectate)))
    if controls:
        w._label(box, "管理操作", 38, 129, 17, native.SUBTLE)
        for i, (label, callback) in enumerate(controls):
            w._choice(box, label, 38 + i * 136, 39, 125, 60, False,
                      lambda title=label, fn=callback: confirm(title, fn))


def install_room_panels():
    """Add the same member browser to the native private waiting rooms."""
    from xgame.panel.lobby import main_custom_room_panel, main_party_custom_room_panel
    for panel_class in (main_custom_room_panel.Panel, main_party_custom_room_panel.Panel):
        _install_room_panel(panel_class)


def _install_room_panel(panel_class):
    original = panel_class.loaded
    if getattr(original, "_local_lobby_members", False):
        return

    def loaded(panel, *args, **kwargs):
        result = original(panel, *args, **kwargs)
        import local_lobby
        if not local_lobby.is_private_entry():
            return result
        root = panel._frame.get_widget()
        button = getattr(panel, "_local_members_button", None)
        if button is None or button.getParent() is None:
            from local_lobby_widgets import waiting_tool
            button = waiting_tool(root, 0, "成员", "icon/icon_friend",
                                  lambda: open_members(root, room_only=True, panel=panel))
            panel._local_members_button = button
        return result

    loaded._local_lobby_members = True
    panel_class.loaded = loaded
