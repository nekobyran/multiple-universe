# -*- coding: utf-8 -*-
"""Game-side controls using the resources already loaded by the client."""
from __future__ import unicode_literals

from local_lobby_ui import _engine_text

INK = (28, 50, 62, 255)
TEAL = (0, 127, 134, 255)
SUBTLE = (63, 88, 100, 255)
ALERT = (164, 65, 23, 255)
FONT = "ui/font/regular.ttf"
NORMAL = "ui_btn/btn_com_normal"
PRIMARY = "ui_btn/btn_com_major"
OUTLINE = "ui_btn/btn_03"
CLOSE = "ui_btn/btn_close_black"
DISABLED = "ui_btn/btn_com_dis"


def texture(key):
    return _engine_text("ui/resources/%s.png" % key)


def image(parent, key, width, height, x, y, z=0):
    import cc
    import ccui
    node = ccui.ImageView.create()
    node.loadTexture(texture(key))
    node.ignoreContentAdaptWithSize(False)
    node.setContentSize(cc.Size(width, height))
    node.setPosition(x, y)
    node.setTouchEnabled(False)
    parent.addChild(node, z)
    return node


def surface(parent, width, height, x, y, name, z=220):
    import cc
    import ccui
    size = parent.getContentSize()
    layer = ccui.Layout.create()
    layer.setContentSize(size)
    layer.setTouchEnabled(True)
    shade = ccui.Layout.create()
    shade.setContentSize(size)
    shade.setBackGroundColorType(ccui.LAYOUT_BACKGROUNDCOLORTYPE_SOLID)
    shade.setBackGroundColor(cc.Color3B(5, 14, 26))
    shade.setOpacity(160)
    layer.addChild(shade)
    node = ccui.Layout.create()
    node.setContentSize(cc.Size(width, height))
    node.setAnchorPoint(cc.Vec2(0.5, 0.5))
    node.setPosition(x, y)
    node.setBackGroundColorType(ccui.LAYOUT_BACKGROUNDCOLORTYPE_SOLID)
    node.setBackGroundColor(cc.Color3B(231, 242, 249))
    node.setTouchEnabled(True)
    image(node, "ui_frame/image_frame_line_2", width, height, width / 2., height / 2.)
    image(node, "ui_frame/image_frame_title_bg", width * .52, 65, width * .26, height - 33)
    image(node, "ui_frame/image_frame_title1", width - 16, 48, width / 2., height - 43)
    image(node, "ui_frame/image_frame_bg_3", width - 24, 8, width / 2., height - 67)
    layer.addChild(node, 1)
    parent.addChild(layer, z, name)
    return node


def dismiss(node):
    layer = node.getParent()
    if layer is not None:
        layer.removeFromParent()


def style(button, key, width, height):
    import cc
    button.ignoreContentAdaptWithSize(False)
    button.loadTextureNormal(texture(key))
    button.setContentSize(cc.Size(width, height))
    button.setTitleFontName(_engine_text(FONT))
    button.setTouchEnabled(True)


def close_button(parent, on_close, width, height):
    import ccui
    button = ccui.Button.create()
    style(button, CLOSE, 32, 32)
    button.setPosition(width - 39, height - 32)

    def pressed(_sender, event):
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            on_close()

    button.addTouchEventListener(pressed)
    parent.addChild(button, 10)
    return button
