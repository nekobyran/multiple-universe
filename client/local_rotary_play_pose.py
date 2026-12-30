# -*- coding: utf-8 -*-
"""Apply room-authoritative block poses to native models and tank collision."""

from __future__ import unicode_literals

import time

_ACTIVE = {}
_MATRICES = {}
_POSE_ERRORS = {}
_VISUAL_ERRORS = {}
_ORIGINAL_TRANSFORM = None
_INSTALLED = False


def _original_matrix(block):
    return _ORIGINAL_TRANSFORM.__get__(block, type(block))


def _local_matrix(block, pose):
    import math3d
    from share import share_const

    base = _original_matrix(block)
    delta = math3d.rotation_to_matrix(math3d.rotation(*pose["delta_rotation"]))
    result = math3d.matrix(base)
    result.rotation = base.rotation * delta
    offset = tuple(pose["position"][i] - pose["initial"][i] for i in range(3))
    result.translation = base.translation + math3d.vector(*offset) * share_const.BLOCK_SIZE
    return result, delta


def _model_id(tank, block):
    ent = block.block_ent
    cosmetic = getattr(ent, "model_cosmetic", None) if ent is not None else None
    if cosmetic is not None:
        return cosmetic.model_id
    from staticdata import info_lobby_items
    skin = tank.block_skin.get_block_skin(block.hash)
    if skin:
        return info_lobby_items.DATA[skin]["model_l"]
    return block.block_cfg["model_id_l"]


def _create_entry(scene, tank, block):
    from const import const
    from xgame import entity
    from xgame.basis import tmp_block_id
    import local_rotary

    merged = bool(block.merge)
    model_id = _model_id(tank, block)
    actor = None if merged else block.block_ent
    # The rotary kit supplies its own meshes. Ordinary merged attachments need
    # an independent actor while their original batch geometry is hidden.
    if merged and block.type_id not in local_rotary.BLOCKS:
        actor = entity.Entity(tmp_block_id.generate_block_guid("rotary"), scene)
        try:
            actor.add_component("model", model_id, block_level=const.BLOCK_LEVEL_NORMAL)
            actor.attach_to(tank)
            actor.destroy_with_parent = True
            actor.transformation = _original_matrix(block)
        except Exception:
            actor.destroy()
            raise
    if not merged and actor is None:
        return None
    return {"tank": tank, "block": block, "actor": actor,
            "merged": merged, "model_id": model_id,
            "original_col_type": block.col_type, "matrix": None,
            "signature": None, "hidden": False, "merged_ent": None,
            "shapes": None, "error": None}


def _shape_data(entry, matrix, delta):
    import math3d
    from share import share_const
    from xgame.basis import model_cache

    block = entry["block"]
    if entry["original_col_type"] == share_const.COLLISION_TYPE_MODEL_COL:
        shapes = model_cache.GetModelGimData(entry["model_id"]) or ()
        if not shapes:
            raise RuntimeError("block model has no collision shapes")
        return [(shape["RBType"], shape["shape_mat"] * matrix,
                 shape["size"], shape.get("Name", "")) for shape in shapes]

    base = _original_matrix(block)
    size = float(share_const.BLOCK_SIZE)
    half = math3d.vector(size * .5, size * .5, size * .5)
    shapes = []
    if entry["original_col_type"] == share_const.COLLISION_TYPE_CUSTOM_COL:
        from xgame.system import tank_col_change
        cells = tank_col_change.get_custom_filled_cells(block)
    else:
        cells = block.filled_cells_tank_local
    for cell in cells:
        cell_position = math3d.vector(cell.x, cell.y, cell.z) * size
        local = math3d.matrix()
        local.rotation = delta
        local.translation = (cell_position - base.translation) * delta + matrix.translation
        shapes.append(("Box", local, half, ""))
    if not shapes:
        raise RuntimeError("block has no collision cells")
    return shapes


def _write_shapes(entry, shapes):
    tank, block = entry["tank"], entry["block"]
    body = tank.col_tank
    body.del_block_model_and_cell(block.hash)
    for index, (kind, matrix, size, name) in enumerate(shapes):
        body.set_block_model_data(index, block.hash, kind, matrix, size, name)
    body.update_cell_mgr()


def _restore_collision(entry):
    from xgame.system import tank_col_change

    tank, block = entry["tank"], entry["block"]
    tank.col_tank.del_block_model_and_cell(block.hash)
    block.col_type = entry["original_col_type"]
    tank_col_change.set_block_collision(tank, block)
    tank.col_tank.update_cell_mgr()


def _hide_merged(entry):
    if not entry["merged"]:
        return
    tank, block = entry["tank"], entry["block"]
    merged = tank.merge_mgr.get_merged_ent_of_block(block.hash)
    if merged is not None and (not entry["hidden"] or merged is not entry["merged_ent"]):
        tank.merge_mgr.remove_one_merged_block(block.hash)
        entry["hidden"] = True
        entry["merged_ent"] = merged


def _apply(entry, pose):
    from share import share_const

    actor, block = entry["actor"], entry["block"]
    if actor is not None and not actor.has_tag("space_obj"):
        return False
    signature = (pose["position"], pose["delta_rotation"])
    if signature == entry["signature"]:
        _hide_merged(entry)
        return True
    matrix, delta = _local_matrix(block, pose)
    shapes = _shape_data(entry, matrix, delta)
    previous_shapes = entry.get("shapes")
    try:
        _write_shapes(entry, shapes)
    except Exception:
        if previous_shapes is None:
            _restore_collision(entry)
        else:
            _write_shapes(entry, previous_shapes)
        raise
    try:
        if actor is not None:
            actor.transformation = matrix
        _hide_merged(entry)
    except Exception:
        try:
            if actor is not None:
                actor.transformation = (entry["matrix"] if entry["matrix"] is not None
                                        else _original_matrix(block))
        finally:
            if previous_shapes is None:
                _restore_collision(entry)
            else:
                _write_shapes(entry, previous_shapes)
        raise
    block.col_type = share_const.COLLISION_TYPE_MODEL_COL
    _MATRICES[id(block)] = (block, matrix)
    entry["matrix"] = matrix
    entry["shapes"] = shapes
    entry["signature"] = signature
    entry["error"] = None
    return True


def _still_attached(entry):
    from xgame import entity
    tank, block = entry["tank"], entry["block"]
    return (entity.get(tank.id) is tank and block.tank is tank and
            tank.block_mgr.get_block_instance(block.hash) is block)


def _dispose(entry):
    block = entry["block"]
    _MATRICES.pop(id(block), None)
    if _still_attached(entry):
        if entry["matrix"] is not None:
            _restore_collision(entry)
        if not entry["merged"] and block.block_ent is not None:
            block.block_ent.transformation = _original_matrix(block)
        if entry["merged"] and entry["hidden"]:
            entry["tank"].merge_mgr.restore_one_merged_block(block.hash)
    if entry["merged"] and entry["actor"] is not None:
        entry["actor"].destroy()


def clear_vehicle(tank_id):
    errors = []
    for key in [key for key in _POSE_ERRORS if key[0] == tank_id]:
        del _POSE_ERRORS[key]
    for key in [key for key in _ACTIVE if key[0] == tank_id]:
        entry = _ACTIVE[key]
        try:
            _dispose(entry)
        except Exception as error:
            print("[rotary-play] restoring block failed: %s" % error)
            errors.append(error)
        del _ACTIVE[key]
    _VISUAL_ERRORS.pop(tank_id, None)
    try:
        import local_rotary_visual
        local_rotary_visual.clear_vehicle(tank_id)
    except Exception as error:
        print("[rotary-play] clearing block models failed: %s" % error)
        errors.append(error)
    if errors:
        raise errors[0]


def clear():
    errors = []
    for tank_id in set(key[0] for key in _ACTIVE):
        try:
            clear_vehicle(tank_id)
        except Exception as error:
            errors.append(error)
    _POSE_ERRORS.clear()
    _VISUAL_ERRORS.clear()
    try:
        import local_rotary_visual
        local_rotary_visual.clear()
    except Exception as error:
        print("[rotary-play] clearing block models failed: %s" % error)
        errors.append(error)
    if errors:
        raise errors[0]


def _vehicle_blocks(tank, positions):
    result = []
    for position, kind in positions.items():
        block = tank.block_mgr.block_table.get(position)
        if block is not None:
            result.append((block, tuple(position), kind))
    return result


def _visual_states(tank, rotary_blocks, state, now):
    import local_rotary_play

    axes = {}
    if state is not None:
        axes = dict((tuple(axis["initial"]), axis) for axis in state["axes"])
    active = {}
    for key, entry in _ACTIVE.items():
        if (key[0] == tank.id and entry["tank"] is tank
                and entry["matrix"] is not None):
            active[id(entry["block"])] = entry
    result = {}
    for block, initial, kind in rotary_blocks:
        entry = active.get(id(block))
        if entry is not None:
            matrix, signature = entry["matrix"], entry["signature"]
        else:
            matrix, signature = _original_matrix(block), None
        angle = 0.0
        if kind == local_rotary_play.AXIS_TYPE:
            axis = axes.get(initial)
            if axis is not None and axis.get("axis") is not None:
                angle = local_rotary_play._axis_angle(axis, now)
        result[id(block)] = (matrix, angle, signature)
    return result


def _sync(scene, states):
    from xgame import entity
    import local_private_features
    import local_rotary_play
    import local_rotary_visual

    wanted = set()
    now = time.time()
    state_by_tank = {}
    for state in states:
        tank = entity.get(state["tank_guid"])
        if tank is None or not hasattr(tank, "block_mgr") or tank.get_scene() is not scene:
            continue
        state_by_tank[tank.id] = state
        for pose in state["blocks"]:
            initial = tuple(pose["initial"])
            key = (tank.id, initial)
            block = tank.block_mgr.block_table.get(initial)
            if block is None:
                continue
            wanted.add(key)
            entry = _ACTIVE.get(key)
            if entry is not None and entry["block"] is not block:
                try:
                    _dispose(entry)
                    del _ACTIVE[key]
                    entry = None
                except Exception as error:
                    message = local_private_features._text(error)
                    if entry["error"] != message:
                        print("[rotary-play] block cleanup failed: %s" % error)
                        local_private_features._notify("旧转轴方块清理失败")
                        entry["error"] = message
                    continue
            try:
                if entry is None:
                    entry = _create_entry(scene, tank, block)
                    if entry is None:
                        continue
                    _ACTIVE[key] = entry
                if _apply(entry, local_rotary_play.render_pose(state, pose, now)):
                    _POSE_ERRORS.pop(key, None)
            except Exception as error:
                message = local_private_features._text(error)
                if _POSE_ERRORS.get(key) != message:
                    print("[rotary-play] block pose failed: %s" % error)
                    local_private_features._notify("转轴方块的显示或碰撞更新失败")
                    _POSE_ERRORS[key] = message
    for key in set(_ACTIVE) - wanted:
        entry = _ACTIVE[key]
        try:
            _dispose(entry)
            del _ACTIVE[key]
        except Exception as error:
            message = local_private_features._text(error)
            if entry["error"] != message:
                print("[rotary-play] block cleanup failed: %s" % error)
                local_private_features._notify("旧转轴方块清理失败")
                entry["error"] = message

    tank_ids = set(local_rotary_play._ROTARY_BLOCKS)
    tank_ids.update(state_by_tank)
    for tank_id in tank_ids:
        tank = entity.get(tank_id)
        try:
            if (tank is None or not hasattr(tank, "block_mgr")
                    or tank.get_scene() is not scene):
                local_rotary_visual.clear_vehicle(tank_id)
                _VISUAL_ERRORS.pop(tank_id, None)
                continue
            rotary_blocks = _vehicle_blocks(
                tank, local_rotary_play._ROTARY_BLOCKS.get(tank_id, {}))
            local_rotary_visual.sync(
                tank,
                _visual_states(tank, rotary_blocks,
                               state_by_tank.get(tank.id), now),
                [item[0] for item in rotary_blocks])
            _VISUAL_ERRORS.pop(tank_id, None)
        except Exception as error:
            message = local_private_features._text(error)
            if _VISUAL_ERRORS.get(tank_id) != message:
                print("[rotary-play] block model failed: %s" % error)
                local_private_features._notify("转轴方块的模型显示失败")
                _VISUAL_ERRORS[tank_id] = message


def install():
    global _ORIGINAL_TRANSFORM, _INSTALLED
    if _INSTALLED:
        return
    from xgame.basis import block_instance
    from xgame.scene import base_scene

    cls = block_instance.BlockInstance
    _ORIGINAL_TRANSFORM = cls.__dict__["local_transform_mtx"]

    def local_transform(block):
        value = _MATRICES.get(id(block))
        if value is not None and value[0] is block:
            return value[1]
        return _original_matrix(block)

    cls.local_transform_mtx = property(local_transform)
    original_tick = base_scene.Scene.tick

    def tick(scene, dt):
        result = original_tick(scene, dt)
        from xgame.scene import scene_mgr
        if scene is scene_mgr.get_server_scene():
            import local_rotary_play
            _sync(scene, list(local_rotary_play._STATES.values()))
        return result

    base_scene.Scene.tick = tick
    _INSTALLED = True
