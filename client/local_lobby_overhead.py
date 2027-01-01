# -*- coding: utf-8 -*-
"""Nameplates and public scene speech, owned by one lobby HUD."""
from __future__ import unicode_literals

import time


def _lines(text):
    words = " ".join(text.split())
    rows, line, width = [], "", 0
    for char in words:
        units = 1 if ord(char) < 128 else 2
        if width + units > 28:
            rows.append(line)
            if len(rows) == 3:
                rows[-1] = rows[-1][:-1] + "…"
                return rows
            line, width = "", 0
        line += char
        width += units
    if line:
        rows.append(line)
    return rows


class Plate(object):
    def __init__(self, root, name, local):
        import ccui
        import local_lobby_widgets as w
        self.node = ccui.Layout.create()
        root.addChild(self.node, -1)
        label = w._center(self.node, w._short(name, 18), 0, 14, 18,
                          w.MINT if local else w.WHITE)
        width = label.getContentSize().width + 22
        back = w._box(self.node, -width / 2, 0, width, 28, w.DARK, opacity=200)
        back.setLocalZOrder(-1)
        self.bubble = None
        self.started = None

    def speak(self, rows, started):
        import cc
        import local_lobby_widgets as w
        if self.bubble is not None:
            self.bubble.removeFromParent()
        self.bubble = None
        self.started = started
        if not rows:
            return
        height = 12 + len(rows) * 24
        box = w._box(self.node, 0, 38, 1, height, w.PALE)
        width = 0
        labels = []
        for i, row in enumerate(rows):
            label = w._center(box, row, 0, height - 18 - i * 24, 19, w.DARK)
            labels.append(label)
            width = max(width, label.getContentSize().width)
        width += 26
        box.setContentSize(cc.Size(width, height))
        box.setPosition(-width * .5, 38)
        for i, label in enumerate(labels):
            label.setPosition(width * .5, height - 18 - i * 24)
        tail = w._box(box, width * .5, 0, 10, 10, w.PALE)
        tail.setAnchorPoint(cc.Vec2(.5, .5))
        tail.setRotation(45)
        self.bubble = box

    def project(self, camera, size, point):
        import math3d
        from common import screen
        x, y, z = point
        head = math3d.vector(x, y + 5.0, z)
        if camera.world_to_camera(head).z <= 0:
            self.node.setVisible(False)
            return
        px, py = screen.screen_to_ui_coord(*camera.world_to_screen(head))
        visible = 0 <= px <= size.width and 0 <= py <= size.height
        self.node.setVisible(visible)
        if visible:
            self.node.setPosition(px, py)


class Overhead(object):
    def __init__(self):
        self.plates = {}
        self.messages = {}
        self.names = {}
        self.refresh_at = 0

    def receive(self, sender, name, text):
        rows = _lines(text)
        if rows:
            self.messages[str(sender)] = (rows, time.time(), name)

    def update(self, root, scene, actors):
        from local_lobby_members import _members
        from local_private_features import _text
        from local_online_chat import _MEMBERS
        now = time.time()
        if now >= self.refresh_at:
            self.names = {str(row["id"]): _text(row["name"]) for row in _members()}
            self.names.update((str(row["guid"]), row["name"]) for row in _MEMBERS)
            self.refresh_at = now + 1.0
        for key in list(self.messages):
            if now - self.messages[key][1] >= 5.0:
                del self.messages[key]
        size = root.getContentSize()
        present = set()
        for guid, visual in actors.items():
            key = str(guid)
            if visual.local:
                from xgame import module
                key = str(module.hero_data.get_hero_id())
            present.add(key)
            rows, started, sender = self.messages.get(key, (None, None, None))
            name = sender or self.names.get(key)
            if not name or visual.point is None:
                if key in self.plates:
                    self.plates[key][1].node.setVisible(False)
                continue
            item = self.plates.get(key)
            if item is None or item[0] != name:
                if item:
                    item[1].node.removeFromParent()
                item = self.plates[key] = (name, Plate(root, name, visual.local))
            plate = item[1]
            if plate.started != started:
                plate.speak(rows, started)
            plate.project(scene.active_camera, size, visual.point)
        for key in set(self.plates) - present:
            self.plates.pop(key)[1].node.removeFromParent()
            self.messages.pop(key, None)
