# -*- coding: utf-8 -*-
"""Room browser for the original landscape client. All coordinates are design units."""
from __future__ import unicode_literals

import local_native_ui as ui
import local_online_transport as transport
from local_lobby_widgets import (
    NAVY, DARK, SKY, PALE, WHITE, JADE, MINT, PEACH,
    _short, _box, _label, _center, _button, _choice,
)
from local_online_rooms import _MODES, _CREATIVE, _LIMITS

W, H = 1120, 646
MAPS = {
    0: ("随机地图", "party"),
    236: ("试验场", "train"), 220: ("马萨拉遗迹", "io"),
    221: ("落尘之地", "battleroyale"), 222: ("远征中转站", "energy"),
    223: ("红石科考站", "energy_02"), 245: ("来兮城", "battleroyale_02"),
    247: ("盖亚禅院", "energy_03"), 240: ("无限擂台", "infinity_arena"),
    241: ("无限擂台", "infinity_arena"), 243: ("远征中转站", "energy"),
    250: ("赛车场", "race_2"),
}
RULES = ("一起搭建、试驾和改造机械", "在擂台中击破更多对手",
         "进入激斗擂台，争夺击破数", "占领目标点，率先完成占领",
         "驾驶赛车，率先冲过终点")
ROUTES = {"direct": "直连", "tunnel": "穿透", "relay": "中继"}


def _mode_name(mode):
    return next((name for name, key, _ in _MODES if key == mode), "玩法 %s" % mode)


def _location(view):
    if view.endpoint == transport.LOCAL:
        return "本机离线服"
    if view.endpoint == transport.selected():
        return _short(view.status.get("server_name") or view.endpoint[0], 16)
    return "%s  ·  %s" % (ROUTES.get(view.route, "访客"), _short(view.endpoint[0], 24))


def _photo(parent, scene, x, y, w, h):
    name, asset = MAPS.get(scene, ("地图 %s" % scene, "train"))
    ui.image(parent, "loading/image_mode_" + asset, w, h, x + w * .5, y + h * .5)
    if not scene:
        ui.image(parent, "icon/icon_random", 52, 52, x + w * .5, y + (h + 38) * .5)
    _box(parent, x, y, w, 38, DARK, opacity=205)
    _label(parent, name, x + 16, y + 19, 20, WHITE)


def _list_item(view, panel, row, index):
    tile = _box(panel, 12, 318 - index * 87, 660, 79, WHITE)
    if "room_id" not in row:
        address = (row["host"], row["port"])
        ui.image(tile, "icon/icon_room_middle", 48, 48, 46, 40)
        _label(tile, "%s:%d" % address, 93, 53, 22)
        _label(tile, "支持指纹配对" if row.get("tls_port") else "未提供加密端口",
               93, 24, 17, ui.SUBTLE)
        _button(tile, "查看房间", 580, 40, 146, 55, lambda: view.select(address, row.get("tls_port")))
        return
    mode, scene = row.get("mode"), row.get("map_id")
    count = row.get("players", row.get("members", 0))
    limit = row.get("capacity")
    full = limit is not None and count >= limit
    directory = view.tab == "directory"
    endpoint = (row.get("host"), row.get("port")) if directory else view.endpoint
    login = row.get("join") == "server" and endpoint != transport.selected()
    if scene in MAPS and scene:
        ui.image(tile, "loading/image_mode_" + MAPS[scene][1], 120, 67, 66, 39)
    else:
        ui.image(tile, "icon/icon_room_middle", 46, 46, 66, 39)
    _label(tile, "%s    %s" % (_mode_name(mode), MAPS.get(scene, ("",))[0]), 142, 53, 20)
    source = _short(row.get("provider_id", ""), 9) if directory else ""
    if row.get("password_required"):
        source = "需要密码"
    _label(tile, "房号 %s   %s" % (_short(row["room_id"], 10), source), 142, 24, 16, ui.SUBTLE)
    _center(tile, "%s / %s" % (count, limit if limit is not None else "—"),
            456, 40, 20, ui.ALERT if full else JADE)
    action = view.from_directory if directory else view.enter
    caption = "已满" if full else "须先登录" if login else "加入"
    _button(tile, caption, 582, 40, 128, 56, lambda: action(row), enabled=not full and not login)


def _empty(view, panel):
    if view.pending:
        title, help_text = "正在查找", view.message
    elif view.message:
        title, help_text = "未能更新房间", "请检查下方提示，或切换来源重新查找"
    elif view.tab == "lan":
        title, help_text = "附近没有可用设备", "请让同伴开启房间服务，并连接到同一网络"
    elif view.tab == "directory":
        title, help_text = "公共目录还没有房间", "房主公开房间并登记成功后，房间会显示在这里"
    elif view.status.get("enabled") is False:
        title, help_text = "房间服务尚未开启", "可选择其他设备，或由服主开启房间服务"
    else:
        title, help_text = "暂时没有公开房间", "知道房间号就可以直接加入，也可以创建自己的房间"
    ui.image(panel, "ui_image/image_status_empty", 130, 130, 342, 313)
    _center(panel, title, 342, 222, 25)
    _center(panel, help_text, 342, 181, 18, ui.SUBTLE)
    if view.tab == "lan":
        _button(panel, "输入设备地址", 342, 119, 202, 58, lambda: view.keypad(True))
    elif view.tab == "directory":
        _button(panel, "查看局域网", 342, 119, 202, 58, lambda: view.switch("lan"))
    else:
        _button(panel, "输入房间号", 342, 119, 202, 58, lambda: view.keypad(False))


def _browser(view, root, provider):
    panel = _box(root, 24, 70, 684, 486, SKY)
    bar = _box(panel, 0, 423, 684, 63, DARK)
    for i, pair in enumerate((("current", "当前服"), ("lan", "局域网"), ("directory", "公共目录"))):
        key, name = pair
        active = key == view.tab or (key == "lan" and view.tab == "remote")
        tab = _box(bar, i * 165, 0, 165, 63, NAVY if active else DARK, lambda k=key: view.switch(k))
        _center(tab, name, 82, 32, 21, MINT if active else SKY)
        if active:
            _box(tab, 15, 0, 135, 4, PEACH)
    refresh = _box(bar, 535, 0, 149, 63, DARK, view.refresh)
    _center(refresh, "刷新  ·  %d" % len(view.rows), 74, 32, 17, WHITE)
    if view.rows:
        for i, row in enumerate(view.rows[view.page * 4:view.page * 4 + 4]):
            _list_item(view, panel, row, i)
        pages = (len(view.rows) + 3) // 4
        if pages > 1:
            _button(panel, "上一页", 370, 34, 120, 46, lambda: view.choose("page", view.page - 1),
                    enabled=view.page > 0)
            _center(panel, "%d / %d" % (view.page + 1, pages), 490, 34)
            _button(panel, "下一页", 605, 34, 120, 46, lambda: view.choose("page", view.page + 1),
                    enabled=view.page + 1 < pages)
        if view.tab != "directory":
            manual = view.tab == "lan"
            _button(panel, "输入设备地址" if manual else "输入房间号", 122, 34, 200, 50,
                    lambda: view.keypad(manual))
    else:
        _empty(view, panel)
    right = _box(root, 726, 70, 370, 486, WHITE)
    _photo(right, view.scene_id, 0, 278, 370, 208)
    _box(right, 0, 278, 5, 38, PEACH)
    _label(right, _MODES[view.mode][0], 19, 246, 26)
    _label(right, "%d 人  ·  %s" % (_LIMITS[view.limit], "公开" if view.public else "私有"),
           350, 245, 18, JADE, 1)
    _label(right, RULES[view.mode], 20, 207, 18, ui.SUBTLE)
    _choice(right, "选择玩法与地图", 18, 128, 334, 54, False, lambda: view.screen_for("config"))
    _launch(view, right, 185, 82, 346)
    _center(right, "建房位置  ·  %s" % _location(view), 185, 25, 16, ui.SUBTLE)
    if transport.selected() == transport.LOCAL:
        action = _box(root, 857, 11, 239, 48, NAVY, lambda: view.screen_for("provider"))
        _box(action, 14, 18, 12, 12, MINT if provider else SKY)
        _center(action, "本机服务  ·  " + ("已开启" if provider else "设置"), 128, 24, 18, WHITE)


def _launch(view, parent, x, y, width):
    if view.tab in ("directory", "lan"):
        _button(parent, "返回当前服建房", x, y, width, 68, lambda: view.switch("current"))
    elif view.endpoint == transport.LOCAL and not view.status.get("listening"):
        _button(parent, "开启房间服务", x, y, width, 68, lambda: view.screen_for("provider"), True)
    elif view.status.get("maintenance"):
        _button(parent, "服务器维护中", x, y, width, 68, None, enabled=False)
    elif view.tab == "remote" and view.status.get("guest_login") is False:
        _button(parent, "须先登录此服", x, y, width, 68, None, enabled=False)
    elif view.status.get("create_rooms") is False or view.status.get("enabled") is False:
        _button(parent, "本服已关闭建房", x, y, width, 68, None, enabled=False)
    else:
        _button(parent, "创建公开房" if view.public else "创建私有房", x, y, width, 68, view.enter, True)


def _config(view, root):
    left = _box(root, 24, 69, 243, 487, DARK)
    _label(left, "选择玩法", 20, 451, 22, MINT)
    for index, mode in enumerate(_MODES):
        selected = index == view.mode
        option = _box(left, 0, 345 - index * 81, 243, 73, NAVY if selected else DARK,
                      lambda i=index: view.choose("mode", i))
        if selected:
            _box(option, 0, 0, 6, 73, PEACH)
        _label(option, "0%d" % (index + 1), 20, 36, 17, MINT if selected else SKY)
        _label(option, mode[0], 63, 36, 22, WHITE)
    panel = _box(root, 280, 69, 816, 487, WHITE)
    _label(panel, "地图", 20, 454, 22)
    _label(panel, RULES[view.mode], 792, 454, 18, ui.SUBTLE, 1)
    if view.mode == 0:
        for i, scene in enumerate(_CREATIVE):
            tile = _box(panel, 20 + 196 * (i % 4), 300 - 127 * (i // 4), 186, 119,
                        JADE if view.scene_id == scene else SKY,
                        lambda m=scene: view.choose("scene_id", m))
            _photo(tile, scene, 4, 4, 178, 111)
            if view.scene_id == scene:
                _box(tile, 0, 0, 186, 5, PEACH)
                mark = _box(tile, 116, 85, 70, 34, JADE)
                _center(mark, "已选", 35, 17, 16, WHITE)
    else:
        _photo(panel, view.scene_id, 20, 173, 438, 246)
        _label(panel, _MODES[view.mode][0], 491, 336, 26)
        _label(panel, "此玩法使用专属场景", 491, 291, 20, JADE)
        _label(panel, "建房后在等待室分队", 491, 248, 18, ui.SUBTLE)
    _label(panel, "人数上限", 20, 128, 20)
    for i, maximum in enumerate(_LIMITS):
        _choice(panel, "%d 人" % maximum, 148 + i * 128, 100, 118, 54, i == view.limit,
                lambda n=i: view.choose("limit", n))
    _label(panel, "可见范围", 20, 52, 20)
    _choice(panel, "仅凭房号", 148, 25, 164, 54, not view.public, lambda: view.choose("public", False))
    if view.status.get("public_rooms") is False:
        _label(panel, "本服不允许公开房间", 348, 52, 18, ui.SUBTLE)
    else:
        _choice(panel, "公开房间", 323, 25, 164, 54, view.public, lambda: view.choose("public", True))
        _label(panel, "建房后仍可切换", 515, 52, 17, ui.SUBTLE)
    _button(root, "返回列表", 128, 35, 210, 54, lambda: view.screen_for("browse"))
    _launch(view, root, 954, 35, 296)


def _provider(view, root, provider):
    current = _box(root, 24, 73, 438, 483, DARK)
    _label(current, "本机房间服务", 30, 433, 28, WHITE)
    _label(current, "正在提供房间" if provider else "尚未对外开放", 30, 374, 24, MINT if provider else SKY)
    _box(current, 30, 334, 378, 2, NAVY)
    if provider:
        for i, pair in enumerate((("房间端口", provider["lan_port"]), ("加密端口", provider["tls_port"]),
                                  ("访客连接", "允许" if provider.get("guest_login", True) else "关闭"))):
            _label(current, pair[0], 32, 289 - i * 57, 19, SKY)
            _label(current, "%s" % pair[1], 402, 289 - i * 57, 22, WHITE, 1)
        _button(current, "查看配对指纹", 219, 77, 358, 69, view.certificate_for_host, True)
    else:
        _label(current, "同一网络的玩家可发现这台设备", 30, 270, 20, WHITE)
        _label(current, "开启后会监听房间和加密访客端口", 30, 210, 18, SKY)
        _label(current, "仅在可信网络上开启", 30, 163, 18, PEACH)
        _button(current, "开启本机服务", 219, 77, 358, 69, lambda: view.provider(True), True)
    info = _box(root, 478, 73, 618, 483, WHITE)
    _label(info, "邀请朋友一起玩", 29, 433, 27)
    for i, pair in enumerate((("连接同一网络", "请同伴打开局域网页，也可输入设备 IP 和房间端口"),
                              ("核对配对指纹", "访客确认完整指纹后，使用自己的本地角色和蓝图"),
                              ("选择公开范围", "私有房只分享房号，公开房可登记至已配置的目录"))):
        y = 353 - 103 * i
        _label(info, "0%d" % (i + 1), 30, y, 23, JADE)
        _label(info, pair[0], 86, y, 21)
        _label(info, pair[1], 86, y - 38, 17, ui.SUBTLE)
    if provider:
        _button(info, "停止服务", 492, 44, 205, 55, lambda: view.screen_for("stop"))
    _button(root, "返回列表", 128, 35, 210, 54, lambda: view.switch("current"))


def _session_panel(view, root, room, provider):
    scene = room["map_id"]
    left = _box(root, 24, 71, 540, 485, DARK)
    _photo(left, scene, 0, 181, 540, 304)
    _label(left, _mode_name(room["mode"]), 24, 132, 29, WHITE)
    _label(left, "房号  %s" % room["room_id"], 24, 65, 25, MINT)
    _label(left, "%s / %d 人" % (room.get("members", "—"), room["capacity"]), 513, 65, 22, WHITE, 1)
    right = _box(root, 580, 71, 516, 485, WHITE)
    _label(right, "房主" if room["owner"] else "成员", 24, 444, 24, JADE)
    _label(right, "公开房间" if room["public"] else "仅凭房号", 489, 444, 20, ui.INK, 1)
    _box(right, 24, 407, 468, 2, SKY)
    _label(right, "访客连接" if room.get("guest") else "当前角色", 24, 373, 19, ui.SUBTLE)
    _label(right, _location(view), 490, 373, 19, ui.INK, 1)
    if room.get("profile_origin"):
        note = "带入原服选中蓝图，不转移权限和账号凭据"
    elif room.get("guest"):
        note = "带入当前本地蓝图，离开后不写回进度"
    elif room.get("source") == "server":
        note = "使用登录本服的角色与权限"
    else:
        note = "使用本地角色，房间不改变资料来源"
    _label(right, note, 24, 326, 19, ui.SUBTLE)
    _button(right, "刷新房间", 137, 253, 230, 60, lambda: view.action("reconnect"))
    if room["owner"]:
        _button(right, "撤回公开" if room["public"] else "公开房间",
                380, 253, 230, 60, lambda: view.action("publish"))
    if provider and view.endpoint == transport.LOCAL:
        _choice(right, "查看本机配对指纹", 24, 146, 468, 52, False, view.certificate_for_host)
    panel = _waiting_panel()
    _button(right, "返回等待室" if panel else "进入等待室",
            258, 72, 468, 82, view.close if panel else view.play, True)
    _button(root, "离开房间", 982, 35, 218, 54, lambda: view.screen_for("leave"))


def _waiting_panel():
    import local_room_tools
    panel = local_room_tools._ROOM_PANEL[0]
    if panel is not None and not panel._is_deleted and not panel.is_hiding():
        return panel


def _confirm(view, root):
    stopping = view.screen == "stop"

    def accept():
        if stopping:
            view.provider(False)
            return
        view.screen = "browse"
        panel = _waiting_panel()
        if panel:
            view.close()
            panel.exit_room()
        else:
            view.action("leave")

    panel = _box(root, 169, 114, 782, 406, WHITE)
    _center(panel, "停止本机服务" if stopping else "离开这个房间", 391, 313, 29)
    _center(panel, "房间将撤回公开，现有访客连接会中断" if stopping else "离开后如需返回，请重新加入",
            391, 232, 21, ui.SUBTLE)
    _button(panel, "取消", 229, 97, 277, 72,
            lambda: view.screen_for("provider" if stopping else "browse"))
    _button(panel, "确认停止" if stopping else "确认离开", 550, 97, 277, 72, accept, True)


def _keypad(view, root):
    details = _box(root, 24, 70, 510, 486, DARK)
    _label(details, "设备地址" if view.direct else "房间号", 28, 432, 26, MINT)
    _label(details, "输入 IP 和房间端口" if view.direct else "向房主索取完整房间号", 28, 358, 21, WHITE)
    _box(details, 28, 235, 454, 86, NAVY)
    hint = "192.168.1.10:31004" if view.direct else "等待输入"
    _center(details, view.number or hint, 255, 278, 30, WHITE if view.number else SKY)
    _label(details, "使用本地角色建立访客连接" if view.direct else "加入  ·  %s" % _location(view),
           28, 179, 19, SKY)
    _button(details, "返回", 130, 73, 202, 64, lambda: view.input_number("返回"))
    _button(details, "连接" if view.direct else "加入", 377, 73, 214, 64, lambda: view.input_number("加入"), True)
    pad = _box(root, 549, 70, 547, 486, WHITE)
    keys = list("123456789") + ([".", "0", ":"] if view.direct else ["", "0", "退格"])
    for i, key in enumerate(keys):
        if key:
            _choice(pad, key, 20 + (i % 3) * 172, 363 - (i // 3) * 95, 163, 85, False,
                    lambda k=key: view.input_number(k))
    if view.direct:
        _button(pad, "退格", 274, 39, 320, 54, lambda: view.input_number("退格"))


def _certificate(view, root):
    guest = view.after_pairing is not None
    panel = _box(root, 104, 76, 912, 480, WHITE)
    title = "核对提供方指纹" if guest else "本机配对指纹"
    note = "请逐行与房主核对，不一致时请取消" if guest else "请让访客核对全部四行，再确认连接"
    if view.pair_origin:
        title = "先核对原服指纹 · %s" % _short(view.pair_origin["host"], 25)
        note = "核对后再确认目标房主。进入等待室时只传送原服选中的蓝图"
    elif guest:
        title += " · %s" % _short(view.endpoint[0], 25)
    _center(panel, title, 456, 432, 27, JADE)
    _center(panel, note, 456, 387, 19, ui.SUBTLE)
    fields = view.certificate.split(":")
    _box(panel, 54, 116, 804, 234, DARK)
    for i in range(4):
        _label(panel, "0%d" % (i + 1), 91, 305 - 48 * i, 17, MINT)
        for j, value in enumerate(fields[i * 8:i * 8 + 8]):
            _center(panel, value, 180 + j * 87, 305 - 48 * i, 25, WHITE)
    if guest:
        _button(panel, "取消", 258, 60, 300, 68, view.close_certificate)
        _button(panel, "指纹一致，连接", 654, 60, 347, 68, view.confirm, True)
    else:
        _button(panel, "返回", 456, 60, 300, 68, view.close_certificate)


def render(view, session, provider):
    size = view.scene.getContentSize()
    if view.node is not None:
        ui.dismiss(view.node)
    root = ui.surface(view.scene, W, H, size.width * .5, size.height * .5, "OnlineRooms", 1100)
    view.node = root
    root.setScale(min(1., (size.width - 32.) / W, (size.height - 26.) / H))
    _label(root, "联机房间", 43, H - 33, 28, JADE)
    _label(root, _location(view), W - 89, H - 33, 18, ui.SUBTLE, 1)
    if not view.block_close:
        ui.close_button(root, view.close, W, H)
    if view.certificate:
        _certificate(view, root)
    elif view.number is not None:
        _keypad(view, root)
    elif view.screen in ("leave", "stop"):
        _confirm(view, root)
    elif session:
        _session_panel(view, root, session, provider)
    elif view.screen == "provider":
        _provider(view, root, provider)
    elif view.screen == "config":
        _config(view, root)
    else:
        _browser(view, root, provider)
    if view.pending:
        _box(root, 0, 0, W, H - 70, DARK, opacity=74).setTouchEnabled(True)
        _box(root, 277, 275, 566, 86, DARK)
        _center(root, view.message, 560, 318, 22, MINT)
    elif view.message:
        if view.screen in ("config", "provider"):
            _center(root, _short(view.message, 29), 520, 35, 17, ui.ALERT)
        else:
            _label(root, _short(view.message, 42), 30, 35, 17, ui.SUBTLE)
