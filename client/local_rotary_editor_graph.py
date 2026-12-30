# -*- coding: utf-8 -*-
"""Editor-side connection analysis using native block cells and attach points."""
from __future__ import unicode_literals

from collections import deque
import local_rotary as rotary


def _tuple(value):
    if hasattr(value, "x"):
        return (value.x, value.y, value.z)
    if isinstance(value, dict):
        return (value["x"], value["y"], value["z"])
    return tuple(value)


def _transform(position, basis, cell):
    value = list(position)
    for index, axis in enumerate(basis):
        value[abs(axis) - 1] += cell[index] if axis > 0 else -cell[index]
    return tuple(value)


def _axis(basis):
    value = [0, 0, 0]
    value[abs(basis[2]) - 1] = 1 if basis[2] > 0 else -1
    return tuple(value)


def _negative(point):
    return tuple(-n for n in point)


def _direction(first, second):
    return tuple(second[i] - first[i] for i in range(3))


def _dot(first, second):
    return sum(first[i] * second[i] for i in range(3))


def _geometry(plan, configs, rotations, cells_for):
    nodes = []
    for block in plan:
        kind = block["type"]
        position = _tuple(block["pos"])
        config = configs[kind]
        basis = rotations[block["rot"]]
        bounds = config["filled_cells_range"]
        cells = set(_transform(position, basis, _tuple(cell)) for cell in cells_for(kind))
        points = []
        for point in config["attach_pos"]:
            point = _tuple(point)
            inside = list(point)
            for index, letter in enumerate(("x", "y", "z")):
                low, high = bounds[letter]
                if inside[index] < low:
                    inside[index] += 1
                elif inside[index] > high:
                    inside[index] -= 1
            points.append((_transform(position, basis, point),
                           _transform(position, basis, inside)))
        nodes.append({"kind": kind, "position": position, "axis": _axis(basis),
                      "core": bool(config.get("is_core")), "cells": cells,
                      "points": points, "links": [None] * len(points)})
    occupied = {}
    for index, node in enumerate(nodes):
        for cell in node["cells"]:
            occupied.setdefault(cell, index)
        for slot, pair in enumerate(node["points"]):
            target, inside = pair
            other_index = occupied.get(target)
            if other_index is None or other_index == index:
                continue
            other = nodes[other_index]
            for other_slot, other_pair in enumerate(other["points"]):
                if other["links"][other_slot] is None and other_pair[0] == inside:
                    node["links"][slot] = other_index
                    other["links"][other_slot] = index
                    break
    return nodes


def _edges(node):
    for slot, other in enumerate(node["links"]):
        if other is not None:
            target, inside = node["points"][slot]
            yield other, _direction(inside, target)


def _boundary(node, direction):
    return ((node["kind"] == rotary.AXIS and direction == node["axis"]) or
            (node["kind"] == rotary.CARRIER and _dot(direction, node["axis"]) == 0))


def _fixed_paths(nodes, core):
    parents = {core: core}
    queue = deque((core,))
    while queue:
        index = queue.popleft()
        for other, direction in _edges(nodes[index]):
            if (_boundary(nodes[index], direction) or
                    _boundary(nodes[other], _negative(direction))):
                continue
            if other not in parents:
                parents[other] = index
                queue.append(other)
    return parents


def _path(nodes, parents, index):
    path = []
    while parents[index] != index:
        previous = parents[index]
        path.append((nodes[index]["position"], nodes[previous]["position"]))
        index = previous
    return path


def _ordinary_component(nodes, start, carrier):
    paths = {start: [(nodes[carrier]["position"], nodes[start]["position"])]}
    queue = deque((start,))
    while queue:
        index = queue.popleft()
        for other, unused_direction in _edges(nodes[index]):
            if nodes[other]["kind"] not in rotary.BLOCKS and other not in paths:
                paths[other] = paths[index] + [(nodes[index]["position"], nodes[other]["position"])]
                queue.append(other)
    return paths


def analyze(blueprint, configs=None, rotations=None, cells_for=None):
    """Return drivers and actual conflicting connections for the current plan.

    Driver and block identities are their initial grid positions. This analysis
    uses the native attachment table rather than proximity alone.
    """
    if configs is None:
        from staticdata import info_block
        configs = info_block.DATA
    if rotations is None:
        from share import ortho_rotation
        rotations = ortho_rotation._mul_dict
    if cells_for is None:
        from xgame.basis import block_cells
        cells_for = block_cells.cal_filled_cells
    nodes = _geometry(blueprint.get("plan", ()), configs, rotations, cells_for)
    cores = [index for index, node in enumerate(nodes) if node["core"]]
    if len(cores) != 1:
        return {"drivers": {}, "diagnostics": [{"kind": "missing_core" if not cores else "multiple_cores"}]}
    fixed = _fixed_paths(nodes, cores[0])
    drivers, diagnostics, claimed = {}, [], set()
    for root, node in enumerate(nodes):
        if node["kind"] != rotary.AXIS or root not in fixed:
            continue
        axis = node["axis"]
        chain = [root]
        current = root
        blocked = False
        while True:
            following = next((other for other, direction in _edges(nodes[current])
                              if direction == axis), None)
            if following is None or nodes[following]["kind"] not in rotary.BLOCKS:
                break
            if nodes[following]["axis"] != axis:
                blocked = True
                diagnostics.append({"kind": "misaligned", "axis": node["position"],
                                    "path": [(nodes[current]["position"], nodes[following]["position"])]})
                break
            chain.append(following)
            current = following
        claimed.update(index for index in chain if nodes[index]["kind"] == rotary.AXIS)
        members = set(chain[1:])
        member_paths = {}
        for offset, index in enumerate(chain[1:], 1):
            member_paths[index] = [(nodes[chain[i-1]]["position"], nodes[chain[i]]["position"])
                                   for i in range(1, offset + 1)]
        for carrier in (index for index in chain if nodes[index]["kind"] == rotary.CARRIER):
            for other, direction in _edges(nodes[carrier]):
                if _dot(axis, direction):
                    continue
                if nodes[other]["kind"] in rotary.BLOCKS:
                    blocked = True
                    diagnostics.append({"kind": "side_transmission", "axis": node["position"],
                                        "path": [(nodes[carrier]["position"], nodes[other]["position"])]})
                else:
                    paths = _ordinary_component(nodes, other, carrier)
                    members.update(paths)
                    for index, path in paths.items():
                        member_paths.setdefault(index, member_paths.get(carrier, []) + path)
        for index in sorted(members):
            if index in fixed:
                blocked = True
                diagnostics.append({"kind": "fixed_connection", "axis": node["position"],
                                    "block": nodes[index]["position"],
                                    "path": member_paths.get(index, []) + _path(nodes, fixed, index)})
                break
        for carrier in (index for index in chain if nodes[index]["kind"] == rotary.CARRIER):
            for other, direction in _edges(nodes[carrier]):
                if (_dot(axis, direction) and nodes[other]["kind"] not in rotary.BLOCKS
                        and other in members):
                    blocked = True
                    diagnostics.append({"kind": "fixed_connection", "axis": node["position"],
                                        "block": nodes[other]["position"],
                                        "path": [(nodes[carrier]["position"], nodes[other]["position"])]})
        axis_positions = set(nodes[index]["position"] for index in chain
                             if nodes[index]["kind"] == rotary.AXIS)
        buttons = [button["index"] for button in blueprint.get("skill_plan", ())
                   if any(_tuple(point) in axis_positions for point in button.get("block_positions", ()))]
        drivers[node["position"]] = {"axis": axis, "chain": [nodes[i]["position"] for i in chain],
                                     "members": [nodes[i]["position"] for i in sorted(members)],
                                     "buttons": buttons, "blocked": blocked,
                                     "paths": dict((nodes[i]["position"], path)
                                                   for i, path in member_paths.items())}
    owners = {}
    for root, driver in sorted(drivers.items()):
        for member in driver["members"]:
            if member in owners and owners[member] != root:
                other = owners[member]
                driver["blocked"] = drivers[other]["blocked"] = True
                diagnostics.append({"kind": "multiple_drivers", "axis": root,
                                    "other_axis": other, "block": member,
                                    "path": driver["paths"].get(member, []),
                                    "other_path": drivers[other]["paths"].get(member, [])})
            else:
                owners[member] = root
    for index, node in enumerate(nodes):
        if node["kind"] == rotary.AXIS and index not in claimed:
            diagnostics.append({"kind": "unpowered", "axis": node["position"]})
    return {"drivers": drivers, "diagnostics": diagnostics}
