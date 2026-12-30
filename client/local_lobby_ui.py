# -*- coding: utf-8 -*-
"""Engine-side party-lobby entry for the original NeoX client.

Only this module touches ``cc``/``ccui``. The entry uses the client's own
lobby-button texture (``resources/ui_btn/image_lobby_right.cbk`` in the
resource pack, addressed through the native ``ui/resources/...png`` path).
"""

from __future__ import unicode_literals

_FONT = "ui/font/regular.ttf"
_ENTRY_TEXTURE = "ui/resources/ui_btn/image_lobby_right.png"

try:
    _UNICODE = unicode  # noqa: F821 - Python 2 builtin
except NameError:
    _UNICODE = str

_TEXT = (232, 241, 245, 255)
_TAP_SLOP = 30.0


def _engine_text(value):
    value = _UNICODE(value)
    if _UNICODE is not str and not isinstance(value, str):
        return value.encode("utf-8")
    return value


def _text(value, font_size, anchor_x, anchor_y, color=_TEXT):
    import cc
    import ccui

    label = ccui.Text.create()
    label.setFontName(_engine_text(_FONT))
    label.setFontSize(font_size)
    label.setString(_engine_text(value))
    label.setAnchorPoint(cc.Vec2(anchor_x, anchor_y))
    label.setTextColor(cc.Color4B(*color))
    return label


def _touch_point(touch):
    if touch is None:
        return None
    getter = getattr(touch, "getLocation", None)
    if getter is not None:
        try:
            point = getter()
        except Exception:
            return None
    else:
        point = touch
    if point is None:
        return None
    try:
        return float(point.x), float(point.y)
    except AttributeError:
        try:
            return float(point[0]), float(point[1])
        except (TypeError, IndexError, KeyError):
            return None


def _moved_beyond(start, point):
    if start is None or point is None:
        return False
    dx = point[0] - start[0]
    dy = point[1] - start[1]
    return dx * dx + dy * dy > _TAP_SLOP * _TAP_SLOP


def _bind_click(node, callback):
    """Fire ``callback`` once for a completed tap, ignoring drags."""
    import ccui

    began = getattr(ccui, "WIDGET_TOUCHEVENTTYPE_BEGAN", 0)
    moved = getattr(ccui, "WIDGET_TOUCHEVENTTYPE_MOVED", 1)
    ended = getattr(ccui, "WIDGET_TOUCHEVENTTYPE_ENDED", 2)
    canceled = getattr(ccui, "WIDGET_TOUCHEVENTTYPE_CANCELED", 3)
    state = {"start": None, "dragged": False, "pressed": False}
    node.setTouchEnabled(True)

    def _on_touch(widget, touch, event=None):
        if event is None:
            event = touch
            position_getter = {
                began: "getTouchBeganPosition",
                moved: "getTouchMovePosition",
                ended: "getTouchEndPosition",
            }.get(event)
            point = (_touch_point(getattr(widget, position_getter)())
                     if position_getter else None)
        else:
            point = _touch_point(touch)
        if event == began:
            state["start"] = point
            state["dragged"] = False
            state["pressed"] = True
            return
        if event == moved:
            if _moved_beyond(state["start"], point):
                state["dragged"] = True
            return
        if event == canceled:
            state["start"] = None
            state["dragged"] = False
            state["pressed"] = False
            return
        if event != ended:
            return
        pressed = state["pressed"]
        start = state["start"]
        dragged = state["dragged"]
        state["start"] = None
        state["dragged"] = False
        state["pressed"] = False
        if not pressed or dragged or _moved_beyond(start, point):
            return
        callback()

    node.addTouchEventListener(_on_touch)


def _place(node, x, y, anchor_x=0.5, anchor_y=0.5):
    import cc

    node.setAnchorPoint(cc.Vec2(anchor_x, anchor_y))
    node.setPosition(cc.Vec2(x, y))
    return node


class OnlineLobbyView(object):
    """Native-styled multiplayer-lobby entry on the original main panel."""

    def __init__(self, panel, width, height, on_open):
        self.panel = panel
        self.width = float(width)
        self.height = float(height)
        self._on_open = on_open
        self._entry = None
        self._rooms = None

    def attach_entry(self):
        if self._entry is not None and self._entry.getParent() is not None:
            return
        import cc
        import ccui

        width = 268.0
        height = 74.0
        entry = ccui.ImageView.create()
        entry.loadTexture(_engine_text(_ENTRY_TEXTURE))
        entry.setScale9Enabled(True)
        entry.setContentSize(cc.Size(width, height))
        _place(entry, self.width - 159.0, self.height * 0.315)

        title = _text(u"联机大厅", 26.0, 0.5, 0.5, (14, 58, 74, 255))
        title.setPosition(cc.Vec2(width * 0.55, height * 0.5))
        import local_native_ui as native
        native.image(entry, "icon/icon_friend", 34, 34, 55, height * .5)
        entry.addChild(title)

        _bind_click(entry, self._on_open)
        self.panel._frame.get_widget().addChild(entry, 90, "OnlineLobbyEntry")
        self._entry = entry

    def attach_rooms(self):
        if self._rooms is not None and self._rooms.getParent() is not None:
            return
        import cc
        import ccui
        import local_lobby
        import local_native_ui as native

        button = ccui.Button.create()
        native.style(button, native.OUTLINE, 256, 72)
        native.image(button, "icon/icon_room_small", 34, 34, 52, 36)
        title = _text("联机房间", 23.0, .5, .5)
        title.setPosition(cc.Vec2(143, 36))
        button.addChild(title)
        button.setPosition(self.width - 159, self.height * .315 - 75)
        _bind_click(button, local_lobby.open_rooms)
        self.panel._frame.get_widget().addChild(button, 90, "LocalOnlineRoomsEntry")
        self._rooms = button

    def set_entries(self, lobby_enabled, rooms_enabled):
        for node, enabled in ((self._entry, lobby_enabled), (self._rooms, rooms_enabled)):
            if node is not None:
                node.setVisible(enabled)
                node.setTouchEnabled(enabled)
