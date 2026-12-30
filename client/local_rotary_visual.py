# -*- coding: utf-8 -*-
"""Native rotary block models shared by the editor and in-game rendering."""
from __future__ import unicode_literals

import local_rotary as rotary

_PARTS = {
    rotary.AXIS: ((b"rotary_housing", False), (b"rotary_rotor", True)),
    rotary.CONNECTOR: ((b"rotary_link", False),),
    rotary.CARRIER: ((b"rotary_carrier", False),),
}
_ENTRIES = {}
_UNSET = object()


def block_kind(block):
    cfg = getattr(block, "block_cfg", None)
    if cfg is None:
        build = getattr(block, "build", None)
        cfg = getattr(build, "block_cfg", None)
    return cfg.get("type_id") if cfg is not None else None


def _original_actor(block):
    if hasattr(block, "block_ent"):
        return block.block_ent
    return block if hasattr(block, "set_visible") else None


def _create_model_ent(tank, name):
    from xgame import entity
    from xgame.basis import tmp_block_id

    # The editor has its own scene. The lobby factory always uses tank_hero's.
    actor = entity.Entity(tmp_block_id.generate_block_guid("rotary"), tank.get_scene())
    try:
        actor.add_component("model", b"levelsets/lobby/" + name + b".gim")
        actor.model.pickable = False
        actor.attach_to(tank)
        actor.destroy_with_parent = True
    except Exception:
        actor.destroy()
        raise
    return actor


def _entity_alive(actor):
    from xgame import entity
    return entity.get(actor.id) is actor


def _destroy(actor):
    if _entity_alive(actor):
        actor.destroy()


def _part_matrix(matrix, angle):
    if not angle:
        return matrix
    import math3d
    result = math3d.matrix(matrix)
    result.rotation = math3d.matrix.make_rotation_z(angle) * matrix.rotation
    return result


def _create_entry(tank, block, kind):
    original = _original_actor(block)
    visible = bool(getattr(original, "_is_visible", True)) if original is not None else True
    actors = []
    hidden = False
    try:
        for name, rotates in _PARTS[kind]:
            actor = _create_model_ent(tank, name)
            actors.append({"actor": actor, "rotates": rotates})
        if original is not None:
            original.set_visible(False)
            hidden = True
            # The hidden original remains the editor's selectable block entity.
            if hasattr(block, "build") and hasattr(original, "model"):
                original.model.pickable = True
    except Exception:
        for item in actors:
            try:
                _destroy(item["actor"])
            except Exception as error:
                print("[local-rotary] partial model cleanup failed: %r" % error)
        if hidden:
            try:
                if _entity_alive(original):
                    original.set_visible(visible)
            except Exception as error:
                print("[local-rotary] original block restore failed: %r" % error)
        raise
    return {"tank": tank, "block": block, "actors": actors,
            "original": original, "visible": visible,
            "matrix_signature": _UNSET, "angle": _UNSET}


def _update_entry(entry, matrix, angle, signature):
    if signature != entry["matrix_signature"]:
        for item in entry["actors"]:
            target = _part_matrix(matrix, angle) if item["rotates"] else matrix
            item["actor"].transformation = target
        entry["matrix_signature"] = signature
        entry["angle"] = angle
    elif angle != entry["angle"]:
        for item in entry["actors"]:
            if item["rotates"]:
                item["actor"].transformation = _part_matrix(matrix, angle)
        entry["angle"] = angle


def _dispose(entry):
    errors = []
    for item in entry["actors"]:
        try:
            _destroy(item["actor"])
        except Exception as error:
            errors.append(error)
    original = entry["original"]
    if original is not None:
        try:
            if _entity_alive(original):
                original.set_visible(entry["visible"])
        except Exception as error:
            errors.append(error)
    if errors:
        raise errors[0]


def sync(tank, states, blocks=None):
    """Create, move and dispose native visuals for one tank.

    ``states`` maps ``id(block)`` to ``(matrix, rotor_angle, signature)``. The
    matrix is in tank-local space and the rotor angle is around local +Z.
    """
    wanted = set()
    if blocks is None:
        blocks = tank.block_mgr.all_block_ents
    for block in list(blocks):
        kind = block_kind(block)
        if kind not in _PARTS:
            continue
        key = (tank.id, id(block))
        wanted.add(key)
        entry = _ENTRIES.get(key)
        if entry is not None and (entry["tank"] is not tank or entry["block"] is not block):
            _ENTRIES.pop(key)
            _dispose(entry)
            entry = None
        state = states.get(id(block))
        if state is None:
            continue
        if entry is None:
            entry = _create_entry(tank, block, kind)
            _ENTRIES[key] = entry
        _update_entry(entry, state[0], state[1], state[2])

    stale = [key for key in _ENTRIES
             if key[0] == tank.id and key not in wanted]
    errors = []
    for key in stale:
        entry = _ENTRIES.pop(key)
        try:
            _dispose(entry)
        except Exception as error:
            errors.append(error)
    if errors:
        raise errors[0]


def _clear_keys(keys):
    entries = [_ENTRIES.pop(key) for key in keys]
    errors = []
    for entry in entries:
        try:
            _dispose(entry)
        except Exception as error:
            errors.append(error)
    if errors:
        raise errors[0]


def clear_vehicle(tank_id):
    _clear_keys([key for key in _ENTRIES if key[0] == tank_id])


def clear():
    _clear_keys(list(_ENTRIES))
