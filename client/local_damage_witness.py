# -*- coding: utf-8 -*-
"""Report native private-server robot raycast damage through the 1033 queue."""

from __future__ import unicode_literals

from local_identity import _INTEGER_TYPES, _trace, _tracing

_ROBOTS = {}
_SERVER_ACTION_DEPTH = 0
_PENDING_VOLLEY = None
_VOLLEY_CONTEXT = None
_HP_HISTORY = {}


def reset():
    global _PENDING_VOLLEY, _VOLLEY_CONTEXT
    _PENDING_VOLLEY = None
    _VOLLEY_CONTEXT = None
    _ROBOTS.clear()
    _HP_HISTORY.clear()


def _install_base_action_hook():
    from xgame.combat.action import BaseAction
    original = BaseAction.__init__
    if getattr(original, "_astracraft_volley", False):
        return

    def init(self, act_type, act_data, att_id, tgt_id, session, att_block_id,
             att_emit_id, extra_args, data_dependency):
        original(self, act_type, act_data, att_id, tgt_id, session, att_block_id,
                 att_emit_id, extra_args, data_dependency)
        context = _VOLLEY_CONTEXT
        matched = (context is not None and att_id == context["actor"]
                   and att_block_id in context["weapons"]
                   and act_type in ("raycast_emit_4020", "raycast_emit_1004020",
                                    "raycast_emit_4021", "raycast_emit_1004021",
                                    "raycast_emit_4004022"))
        if _tracing() and act_type in ("raycast_emit_4020", "raycast_emit_1004020",
                                      "raycast_emit_4021", "raycast_emit_1004021",
                                      "raycast_emit_4004022"):
            _trace("damage volley constructor matched=" + str(bool(matched)))
        if matched:
            self.set_extra_args({"astracraft_volley": context["serial"]})

    init._astracraft_volley = True
    BaseAction.__init__ = init


def _install_auto_weapon_gate():
    from xgame.component.component_weapon_auto_shoot import Component
    original = Component.process_firing
    if getattr(original, "_astracraft_volley", False):
        return

    def process_firing(self):
        context = _VOLLEY_CONTEXT
        if (context is not None and self.tank is not None
                and self.tank.id == context["actor"]
                and self.owner.id not in context["weapons"]):
            return False
        return original(self)

    process_firing._astracraft_volley = True
    Component.process_firing = process_firing


def _wrap_auto_gun(original):
    def c_auto_gun_performance(actor, target, target_block, shield):
        global _PENDING_VOLLEY, _VOLLEY_CONTEXT
        pending, _PENDING_VOLLEY = _PENDING_VOLLEY, None
        previous = _VOLLEY_CONTEXT
        if (_on_private_server() and pending is not None
                and (actor, target, target_block, shield) ==
                    (pending["actor"], pending["target"], pending["target_block"], pending["shield"])):
            _VOLLEY_CONTEXT = pending
        elif _on_private_server() and actor in _ROBOTS:
            return
        else:
            _VOLLEY_CONTEXT = None
        try:
            return original(actor, target, target_block, shield)
        finally:
            _VOLLEY_CONTEXT = previous
    return c_auto_gun_performance


def _install_action_hook():
    from xgame import module
    action_class = module.action.__class__
    original = action_class.perform_action
    if getattr(original, "_astracraft_damage_witness", False):
        return

    def perform_action(self, act_type, att_id, tgt_id, session, att_block_id,
                       att_emit_id, extra_args, data_dependency):
        result = original(self, act_type, att_id, tgt_id, session, att_block_id,
                          att_emit_id, extra_args, data_dependency)
        try:
            if (_SERVER_ACTION_DEPTH or act_type not in ("damage_4020", "damage_1004020",
                                                         "damage_4021", "damage_1004021")
                    or not _on_private_server() or att_id not in _ROBOTS):
                return result
            from xgame import entity
            if att_id == entity.tank_hero.id or entity.get(att_id) is not _ROBOTS[att_id]:
                return result
            from msgpack import packb
            from share import share_func
            self._send_buffer.append([
                act_type, att_id, att_block_id, att_emit_id, tgt_id or 0, session,
                packb(extra_args, default=share_func.packb_encode),
                packb(data_dependency, default=share_func.packb_encode),
            ])
            serial = extra_args.get("astracraft_volley") if isinstance(extra_args, dict) else None
            valid = isinstance(serial, _INTEGER_TYPES) and not isinstance(serial, bool) and serial > 0
            _trace("damage witness queued " + act_type + " volley_valid=" + str(bool(valid)))
        except Exception as exc:
            _trace("damage witness queue error " + type(exc).__name__)
        return result

    perform_action._astracraft_damage_witness = True
    action_class.perform_action = perform_action
    _trace("damage witness hook installed")


def _on_private_server():
    import local_identity
    return local_identity._on_custom_endpoint()


def _wrap_create_robot(original):
    def c_create_robot(robot_attr, painting_data):
        result = original(robot_attr, painting_data)
        try:
            if _on_private_server():
                from xgame import entity
                robot_id = robot_attr["guid"]
                robot = entity.get(robot_id)
                if robot is not None:
                    _install_action_hook()
                    _install_base_action_hook()
                    _install_auto_weapon_gate()
                    _ROBOTS[robot_id] = robot
        except Exception as exc:
            _trace("damage witness setup error " + type(exc).__name__)
        return result
    return c_create_robot


def _wrap_server_action(original):
    def c_combat_action(act_type, att_id, att_block_id, att_emit_id, tgt_id,
                        session, extra_args, data_dependency):
        global _SERVER_ACTION_DEPTH, _PENDING_VOLLEY
        if _on_private_server() and act_type == "_astracraft_volley_v1":
            from msgpack import unpackb
            from share import share_func
            value = unpackb(extra_args, object_hook=share_func.unpackb_decode)
            _PENDING_VOLLEY = {"actor": att_id, "target": tgt_id,
                               "target_block": value["target_block"], "shield": value["shield"],
                               "serial": value["serial"], "weapons": value["weapons"]}
            return
        _PENDING_VOLLEY = None
        _SERVER_ACTION_DEPTH += 1
        try:
            return original(act_type, att_id, att_block_id, att_emit_id, tgt_id,
                            session, extra_args, data_dependency)
        finally:
            _SERVER_ACTION_DEPTH -= 1
    return c_combat_action


def _wrap_scene_change(original):
    def scene_change(*args, **kwargs):
        reset()
        return original(*args, **kwargs)
    return scene_change


def _wrap_hp_sync(original):
    def c_combat_sync_hp(tank_guid, block_hash, hp):
        result = original(tank_guid, block_hash, hp)
        try:
            from xgame import entity
            hero = getattr(entity, "tank_hero", None)
            if hero is not None and tank_guid == hero.id:
                owner = "self"
            elif tank_guid in _ROBOTS and entity.get(tank_guid) is _ROBOTS[tank_guid]:
                owner = "npc"
            else:
                return result
            key = (tank_guid, block_hash)
            previous = _HP_HISTORY.get(key)
            _HP_HISTORY[key] = hp
            loss = "baseline" if previous is None else str(max(0, previous - hp))
            _trace("damage hp owner=%s hp=%s loss=%s" % (owner, hp, loss))
        except Exception as exc:
            _trace("damage hp trace error " + type(exc).__name__)
        return result
    return c_combat_sync_hp


def install(game_call):
    hooks = (("c_create_robot", _wrap_create_robot),
             ("c_combat_action", _wrap_server_action),
             ("c_auto_gun_performance", _wrap_auto_gun),
             ("c_enter_scene", _wrap_scene_change),
             ("c_leave_scene", _wrap_scene_change))
    if _tracing():
        hooks += (("c_combat_sync_hp", _wrap_hp_sync),)
    for name, wrap in hooks:
        current = getattr(game_call, name)
        if not getattr(current, "_astracraft_damage_witness", False):
            wrapped = wrap(current)
            wrapped._astracraft_damage_witness = True
            wrapped._astracraft_local_gameplay_wrapped = True
            setattr(game_call, name, wrapped)
