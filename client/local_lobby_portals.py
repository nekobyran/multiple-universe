# -*- coding: utf-8 -*-
"""Lobby portal configuration and one-shot matchmaking state."""
from __future__ import unicode_literals

import math


def portals_from_config(config, placement, settings):
    document = config.get("local_lobby_map")
    if document is None:
        document = settings.get("map")
    if document is None:
        # The social playground starts at (0, 0, 0). gateway_v2 has a 244-unit rim.
        document = {"modes": [700, 301, 1001], "entities": [
            {"id": "arena", "kind": "ring", "label": "无限擂台",
             "position": [0, 0, 440], "radius": 224, "mode": 700},
            {"id": "creative", "kind": "ring", "label": "多人创造",
             "position": [-530, 0, 380], "radius": 224, "mode": 301},
            {"id": "race", "kind": "ring", "label": "极速竞速",
             "position": [530, 0, 380], "radius": 224, "mode": 1001},
        ]}
    if not isinstance(document, dict):
        raise ValueError("大厅地图格式无效")
    rows = document.get("entities")
    modes = document.get("modes")
    if not isinstance(rows, list):
        raise ValueError("地图实体必须是列表")
    if not isinstance(modes, list):
        raise ValueError("地图模式必须是列表")
    result = []
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("地图实体无效")
        if row.get("kind") != "ring":
            continue
        identifier = row.get("id")
        position = row.get("position")
        if not identifier or identifier in ids:
            raise ValueError("光圈编号缺失或重复")
        if not isinstance(position, (list, tuple)) or len(position) != 3:
            raise ValueError("光圈位置无效")
        radius = float(row.get("radius", 100))
        coords = [float(value) for value in position]
        if (radius <= 0 or math.isnan(radius) or math.isinf(radius)
                or any(math.isnan(value) or math.isinf(value) for value in coords)):
            raise ValueError("光圈半径无效")
        ids.add(identifier)
        if not isinstance(row.get("enabled", True), bool):
            raise ValueError("光圈启用状态无效")
        if row.get("enabled", True) is False:
            continue
        rules = row.get("rules")
        if rules is None:
            rules = [{"event": "enter", "actions": [{"type": "match"}]}]
        if not isinstance(rules, list) or not rules:
            raise ValueError("光圈规则无效")
        actions = []
        for rule in rules:
            if not isinstance(rule, dict) or rule.get("event") != "enter":
                raise ValueError("光圈进入规则无效")
            conditions = rule.get("conditions", [])
            if not isinstance(conditions, list):
                raise ValueError("光圈条件无效")
            if not isinstance(rule.get("enabled", True), bool):
                raise ValueError("规则启用状态无效")
            available = rule.get("enabled", True) and all(
                _condition(value, modes) for value in conditions)
            rule_actions = rule.get("actions")
            if not isinstance(rule_actions, list) or not rule_actions:
                raise ValueError("光圈动作无效")
            for action in rule_actions:
                parsed = _action(action, row.get("mode"), modes)
                if available:
                    actions.append(parsed)
        if sum(action["type"] == "match" for action in actions) > 1:
            raise ValueError("一次进入不能发起多个匹配")
        if not actions:
            continue
        match_modes = [action["mode"] for action in actions if action["type"] == "match"]
        label = row.get("label") or ("模式 %s" % match_modes[0] if match_modes else identifier)
        result.append({"id": identifier, "label": label,
                       "position": coords,
                       "radius": radius, "actions": actions})
    return result


def _condition(value, modes):
    if isinstance(value, bool):
        return value
    if not isinstance(value, dict):
        raise ValueError("光圈条件无效")
    kind = value.get("type")
    if kind == "always":
        return True
    if kind == "enabled" and isinstance(value.get("value"), bool):
        return value["value"]
    if kind == "mode_available":
        mode = value.get("mode")
        if isinstance(mode, bool) or not isinstance(mode, int) or mode < 0:
            raise ValueError("模式条件无效")
        return mode in modes
    raise ValueError("不支持的光圈条件")


def _action(value, default_mode, modes):
    if not isinstance(value, dict):
        raise ValueError("光圈动作无效")
    if value.get("type") == "message":
        text = value.get("text")
        if not isinstance(text, (str, type(u""))):
            raise ValueError("光圈消息无效")
        return {"type": "message", "text": text}
    if value.get("type") == "match":
        mode = value.get("mode", default_mode)
        if isinstance(mode, bool) or not isinstance(mode, int) or mode not in modes or not 1 <= mode <= 65535:
            raise ValueError("光圈匹配模式无效")
        return {"type": "match", "mode": mode}
    raise ValueError("不支持的光圈动作")


class PortalQueue(object):
    """Issue once on entry and require a fresh entry after cancel or failure."""

    def __init__(self, portals, request, cancel, changed, choose, notify):
        self.portals = dict((portal["id"], portal) for portal in portals)
        self.request = request
        self.cancel_request = cancel
        self.changed = changed
        self.choose = choose
        self.notify = notify
        self.inside = set()
        self.blocked = set()
        self.choices = set()
        self.active = None
        self.cancel_pending = False
        self.deferred = set()
        self.position = None

    def update(self, x, y, z):
        position = (x, y, z)
        start = self.position
        self.position = position
        inside = set()
        intervals = []
        for identifier, portal in self.portals.items():
            pos = portal["position"]
            dx, dy, dz = x - pos[0], y - pos[1], z - pos[2]
            if dx * dx + dy * dy + dz * dz < portal["radius"] ** 2:
                inside.add(identifier)
            if start is not None:
                interval = _crossing(start, position, pos, portal["radius"])
                if interval is not None:
                    intervals.append((interval[0], interval[1], identifier))
        entered = inside - self.inside
        entered.update(identifier for _, _, identifier in intervals
                       if identifier not in self.inside)
        self.inside = inside
        self.blocked.intersection_update(inside)
        self.deferred.intersection_update(inside)
        if self.choices:
            return
        if self.active is not None:
            return
        entered.difference_update(self.blocked)
        if self.cancel_pending:
            self.deferred.update(entered.intersection(inside))
            return
        if not entered:
            return
        if not intervals:
            self._enter(inside - self.blocked)
            return
        intervals.sort()
        first = next((item for item in intervals if item[2] in entered), None)
        if first is None:
            self._enter(entered)
            return
        overlapping = set(item[2] for item in intervals
                          if item[0] < first[1] and first[0] < item[1]
                          and item[2] not in self.blocked)
        self._enter(overlapping)

    def _enter(self, identifiers):
        if len(identifiers) > 1:
            self.choices = set(identifiers)
            self.choose([self.portals[key] for key in sorted(identifiers)])
        elif identifiers:
            self.select(next(iter(identifiers)), entered=True)

    def select(self, identifier, entered=False):
        if (not entered and identifier not in self.inside
                and identifier not in self.choices) or identifier in self.blocked:
            return
        if self.choices and identifier not in self.choices:
            return
        self.choices.clear()
        self.choose([])
        portal = self.portals[identifier]
        for action in portal["actions"]:
            if action["type"] == "message":
                self.notify(action["text"])
                continue
            self.active = portal
            self.changed(portal)
            try:
                self.request(action["mode"])
            except Exception as error:
                self.active = None
                self.blocked.update(self.inside)
                self.changed(None)
                self.notify("匹配请求失败：%s" % error)
                break

    def cancel_choice(self):
        self.choices.clear()
        self.blocked.update(self.inside)
        self.choose([])

    def cancel(self):
        if self.active is None:
            return
        try:
            self.cancel_request()
        except Exception as error:
            self.notify("取消匹配失败：%s" % error)
            return
        self.active = None
        self.cancel_pending = True
        self.blocked.update(self.inside)
        self.changed(None)

    def cleared(self, reason=None):
        if self.cancel_pending:
            self.cancel_pending = False
            pending = self.deferred.intersection(self.inside) - self.blocked
            self.deferred.clear()
            self._enter(pending)
        elif self.active is not None:
            self.active = None
            self.blocked.update(self.inside)
            self.changed(None)
            self.notify(reason or "匹配未能开始，请离开光圈后重试")


def _crossing(start, end, center, radius):
    direction = [end[index] - start[index] for index in range(3)]
    offset = [start[index] - center[index] for index in range(3)]
    a = sum(value * value for value in direction)
    if not a:
        return None
    b = sum(offset[index] * direction[index] for index in range(3))
    c = sum(value * value for value in offset) - radius * radius
    discriminant = b * b - a * c
    if discriminant <= 0:
        return None
    root = math.sqrt(discriminant)
    begin = max(0.0, (-b - root) / a)
    finish = min(1.0, (-b + root) / a)
    if begin < finish and begin < 1.0 and finish > 0.0:
        return begin, finish
    return None
