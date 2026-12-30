# -*- coding: utf-8 -*-
"""Native controls shared by multiplayer dialogs."""
from __future__ import unicode_literals

import cc
import ccui
import local_native_ui as ui
from local_lobby_ui import _bind_click, _text

NAVY = (23, 60, 76, 255)
DARK = (16, 47, 64, 255)
SKY = (207, 227, 237, 255)
PALE = (239, 247, 251, 255)
WHITE = (255, 255, 255, 255)
JADE = (1, 121, 128, 255)
MINT = (70, 248, 218, 255)
PEACH = (255, 169, 70, 255)
def _short(value, length):
    value = "%s" % value
    return value if len(value) <= length else value[:length - 1] + "…"


def _box(parent, x, y, w, h, color, action=None, opacity=255):
    box = ccui.Layout.create()
    box.setContentSize(cc.Size(w, h))
    box.setAnchorPoint(cc.Vec2(0, 0))
    box.setPosition(x, y)
    box.setBackGroundColorType(ccui.LAYOUT_BACKGROUNDCOLORTYPE_SOLID)
    box.setBackGroundColor(cc.Color3B(*color[:3]))
    if opacity != 255:
        box.setOpacity(opacity)
    if action:
        _bind_click(box, action)
    parent.addChild(box)
    return box


def _label(parent, title, x, y, size=19, color=ui.INK, anchor=0):
    label = _text(title, size, anchor, .5, color)
    label.setPosition(cc.Vec2(x, y))
    parent.addChild(label)
    return label


def _center(parent, title, x, y, size=19, color=ui.INK):
    return _label(parent, title, x, y, size, color, .5)


def _button(parent, title, x, y, w, h, action, strong=False, enabled=True):
    button = ccui.Button.create()
    skin = ui.PRIMARY if strong else ui.NORMAL
    ui.style(button, skin if enabled else ui.DISABLED, w, h)
    button.setPosition(x, y)
    _center(button, title, w * .5, h * .5, 21 if strong else 18, WHITE)
    if enabled:
        _bind_click(button, action)
    else:
        button.setTouchEnabled(False)
    parent.addChild(button)
    return button


def _choice(parent, title, x, y, w, h, selected, action):
    tile = _box(parent, x, y, w, h, JADE if selected else PALE, action)
    if selected:
        _box(tile, 0, 0, w, 4, PEACH)
    _center(tile, title, w * .5, h * .5, 19, WHITE if selected else ui.SUBTLE)




def waiting_tool(root, column, title, icon, callback):
    """Keep the original room title, leave button and native seat area clear."""
    size = root.getContentSize()
    available = min(664., size.width - 601.)
    if available >= 475:
        step = available / 5.
        x = size.width - 253 - available + column * step
        y = size.height - 62
    else:
        step = min(111., (size.width - 48.) / 5.)
        x = size.width - 23 - (5 - column) * step
        y = size.height - 116
    width = step - 4
    box = _box(root, x, y, width, 47, JADE if column == 4 else NAVY, callback)
    _box(box, 0, 0, width, 3, PEACH if column == 4 else MINT)
    if width > 97:
        ui.image(box, icon, 26, 26, 22, 24)
        _center(box, title, (width + 27) * .5, 24, 17, WHITE)
    else:
        _center(box, title, width * .5, 24, 16, WHITE)
    return box
