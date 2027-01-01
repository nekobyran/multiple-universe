# -*- coding: utf-8 -*-
"""Scene-native lobby avatars, authored action models and visual effects."""
from __future__ import unicode_literals

import json
import math
import random
import time

_placement = None
_actors = {}
_gate = None
_dancer_models = {}
_dancer_current = None
_stage_started = 0.0
_action_targets = {}

_BULLET_POOL = 20
_HOOK_SEGMENTS = 28
_HOOK_SPACING = 28.0


def enter(scene_party_config):
    global _placement, _gate, _dancer_current, _stage_started
    _placement = None
    _gate = None
    _dancer_current = None
    _stage_started = time.time()
    _actors.clear()
    _dancer_models.clear()
    _action_targets.clear()
    try:
        config = json.loads(scene_party_config)
    except (ValueError, TypeError):
        return
    if isinstance(config, dict):
        _placement = config.get("local_lobby_statue")


def _position(ent, x, y, z, yaw):
    import math3d
    ent.world_position = math3d.vector(x, y, z)
    rotation = math3d.rotation(0, math.sin(yaw / 2.0), 0, math.cos(yaw / 2.0))
    ent.world_rotation_matrix = math3d.rotation_to_matrix(rotation)


def _create(name):
    from common import combat_utils
    return combat_utils.create_model_ent(
        b"levelsets/lobby/" + name + b".gim")


def _create_native(path):
    from common import combat_utils
    return combat_utils.create_model_ent(path)


def _destroy(ent):
    if ent is None:
        return
    try:
        ent.destroy()
    except Exception as error:
        print("[lobby-display] model removal failed: %s" % error)


def _load_model(name):
    try:
        actor = _create(name.encode("ascii"))
        actor.set_visible(False)
        return actor
    except Exception as error:
        print("[lobby-display] model unavailable %s: %s" % (name, error))
        return None


def _load_native(path):
    try:
        actor = _create_native(path)
        actor.set_visible(False)
        return actor
    except Exception as error:
        print("[lobby-display] native model unavailable %s: %s"
              % (path, error))
        return None


def _update_stage(now):
    global _gate, _dancer_current
    if _gate is None:
        _gate = _create(b"gateway_v2")
        _position(_gate, *_placement)


def _rotation_matrix(yaw, pitch=0.0, roll=0.0):
    import math3d
    rotation = math3d.rotation_to_matrix(
        math3d.rotation(0, math.sin(yaw / 2.0), 0, math.cos(yaw / 2.0)))
    if pitch:
        tilt = math3d.rotation_to_matrix(
            math3d.rotation(math.sin(pitch / 2.0), 0, 0,
                            math.cos(pitch / 2.0)))
        rotation = rotation * tilt
    if roll:
        bank = math3d.rotation_to_matrix(
            math3d.rotation(0, 0, math.sin(roll / 2.0),
                            math.cos(roll / 2.0)))
        rotation = rotation * bank
    return rotation


def _place(actor, x, y, z, yaw=0.0, pitch=0.0, roll=0.0, visible=True):
    if actor is None:
        return
    if not visible:
        if actor.is_visible:
            actor.set_visible(False)
        return
    import math3d
    matrix = math3d.matrix()
    matrix.rotation = _rotation_matrix(yaw, pitch, roll)
    matrix.translation = math3d.vector(x, y, z)
    actor.transformation = matrix
    if not actor.is_visible:
        actor.set_visible(True)


def _hand_position(x, y, z, yaw, side=7.0):
    fx, fz = math.sin(yaw), math.cos(yaw)
    rx, rz = fz, -fx
    return (x + fx * 18.0 + rx * side,
            y + 36.0,
            z + fz * 18.0 + rz * side)


def _normalize(direction):
    dx, dy, dz = float(direction[0]), float(direction[1]), float(direction[2])
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length <= 0.0001:
        return 0.0, 0.0, 1.0
    return dx / length, dy / length, dz / length


def _clamp(value, low, high):
    return max(low, min(high, value))


class _AvatarVisual(object):
    def __init__(self, local):
        self.local = local
        self.actors = {}
        self.point = None
        self.pose = None
        self.pose_start = 0.0
        self.character = None
        self.bullet_count = 0
        self.hook_active = False
        self.preloaded = False
        self.visible_frame = None

    def preload(self):
        if self.preloaded:
            return
        self.preloaded = True
        if self.local:
            specs = [
                ("shell", "action_bullet_shell"),
                ("sonic", "action_sonic_boom"),
                ("slash", "action_slash"),
                ("hook_head", "action_hook_head"),
            ]
            self.actors["gun"] = _load_native(NATIVE_WEAPONS["midnight_party"])
            for index in range(10):
                self.actors["orbital_%d" % index] = _load_native(
                    NATIVE_WEAPONS["midnight_party"])
            self.actors["sword_hilt"] = _load_native(
                NATIVE_WEAPONS["trickster"])
            self.actors["sword_wing"] = _load_native(
                NATIVE_WEAPONS["glider"])
            self.actors["sword_blade"] = _load_native(
                NATIVE_WEAPONS["hellblade"])
            specs.extend(("bullet_%d" % index, "action_bullet")
                         for index in range(_BULLET_POOL))
            specs.extend(("hook_segment_%d" % index, "action_hook_segment")
                         for index in range(_HOOK_SEGMENTS))
            for key, name in specs:
                self.actors[key] = _load_model(name)

    def _request(self, key):
        if key not in self.actors:
            actor = _load_model(key)
            if actor is not None:
                self.actors[key] = actor
            return actor
        return self.actors[key]

    def frame(self, character, clip, index, count, x, y, z, yaw):
        import local_lobby_action as actions
        prefix = "char_" + character + "_"
        key = prefix + clip + str(index)
        old = self.visible_frame
        if self.character != character:
            for asset in list(self.actors):
                if asset != old and asset.startswith("char_") and not asset.startswith(prefix):
                    _destroy(self.actors.pop(asset))
            self.character = character
            self.warm = [prefix + name + str(i)
                         for name, frames, _ in actions.CHARACTER_CLIPS
                         if name in ("idle", "walk", "run")
                         for i in range(frames)]
            self.warm.reverse()
        requested = key not in self.actors
        actor = self._request(key)
        if actor is not None and actor.has_tag("space_obj") and not actor.has_tag("loading_model"):
            _place(actor, x, y, z, yaw)
            if old != key:
                self.visible_frame = key
                if old is not None:
                    self.hide(old)
                    if not old.startswith(prefix):
                        _destroy(self.actors.pop(old))
        elif old is not None:
            _place(self.actors[old], x, y, z, yaw)

        # Request at most one new pose per tick, prioritizing the active clip.
        if requested:
            return
        for ahead in (1, 2, 3):
            upcoming = prefix + clip + str((index + ahead) % count)
            if upcoming not in self.actors:
                self._request(upcoming)
                return
        while self.warm:
            upcoming = self.warm.pop()
            if upcoming not in self.actors:
                self._request(upcoming)
                break

    def place(self, key, x, y, z, yaw=0.0, pitch=0.0, roll=0.0,
              visible=True):
        _place(self.actors.get(key), x, y, z, yaw, pitch, roll, visible)

    def hide(self, key):
        actor = self.actors.get(key)
        if actor is not None and actor.is_visible:
            actor.set_visible(False)

    def destroy(self):
        for actor in self.actors.values():
            _destroy(actor)
        self.actors.clear()
        self.visible_frame = None


NATIVE_WEAPONS = {
    "midnight_party": b"block/common/gatlin_422.gim",
    "trickster": b"block/common/hologram_223.gim",
    "glider": b"block/common/hangglider_3102.gim",
    "hellblade": b"block/heavy/heavy_laser_222.gim",
}
GUN_REAR_OFFSET = 11.0


def _character_clip(pose, phase, now, action, action_mod):
    if pose == "talk":
        clip = "talk"
    elif pose in ("fly", "flight_dash"):
        clip = "fly"
    elif pose in ("jump", "hook"):
        clip = "jump"
    elif pose in ("dash", "air_dash"):
        clip = "sprint"
    elif pose == "run":
        clip = "run"
    elif pose in ("walk", "turn_left", "turn_right"):
        clip = "walk"
    else:
        clip = "idle"
    count, duration = None, None
    for name, frames, seconds in action_mod.CHARACTER_CLIPS:
        if name == clip:
            count, duration = frames, seconds
            break
    if clip == "jump":
        index = min(count - 1, int(phase * count))
    elif clip == "talk":
        index = int(phase / duration * count) % count
    elif clip in ("walk", "run"):
        sample = float(phase) % 1.0
        index = int(sample * count) % count
    elif clip == "sprint":
        elapsed = getattr(action, "dash_elapsed", None)
        if elapsed is None or elapsed <= 0.0:
            elapsed = now
        index = int(elapsed / duration * count) % count
    else:
        index = int(now / duration * count) % count
    return clip, index


def _show_character_frame(visual, character, clip, index, x, y, z, yaw):
    import local_lobby_action as actions
    top = actions.CHARACTER_HEIGHTS[character][actions.CLIP_INDEX[clip]]
    visual.point = (x, y + top, z)
    count = actions.CHARACTER_CLIPS[actions.CLIP_INDEX[clip]][1]
    visual.frame(character, clip, index, count, x, y, z, yaw)


def _right_hand(x, y, z, yaw, character, action_mod):
    lx, ly, lz = action_mod.CHARACTER_HAND_RIGHT.get(
        character, (-8.5, 33.0, 0.2))
    cosine, sine = math.cos(yaw), math.sin(yaw)
    return (x + lx * cosine + lz * sine,
            y + ly,
            z - lx * sine + lz * cosine)


def _character_motion(phase, pose, action, hook, now, seed):
    bounce = 0.0
    pitch = 0.0
    roll = 0.0
    if action is not None:
        dash_kind = getattr(action, "dash_kind", None)
        if dash_kind == "flight_dash" or pose == "flight_dash":
            pitch = 1.12
        elif dash_kind in ("ground_dash", "air_dash") or pose in (
                "dash", "air_dash"):
            pitch = 0.32
            bounce = -2.0
        elif hook is not None or pose == "hook":
            pitch = 0.56
        elif pose in ("fly", "flight"):
            pitch = 0.30 + 0.05 * math.sin(now * 5.0)
        elif pose == "jump":
            pitch = -0.12
        elif pose in ("walk", "run"):
            stride = 1.0 if pose == "run" else 0.65
            wave = math.sin(phase * 2.0 * math.pi)
            bounce = abs(wave) * 5.0 * stride
            roll = wave * 0.08 * stride
            pitch = 0.10 if pose == "run" else 0.04
        else:
            bounce = 1.6 * math.sin(now * 2.3)
    else:
        if pose == "fly":
            pitch = 0.30
        elif pose == "jump":
            pitch = -0.10
        elif pose in ("walk", "run"):
            stride = 1.0 if pose == "run" else 0.6
            wave = math.sin(phase * 2.0 * math.pi)
            bounce = abs(wave) * 4.0 * stride
            roll = wave * 0.06 * stride
        elif pose in ("turn_left", "turn_right"):
            sign = -1.0 if pose == "turn_left" else 1.0
            roll = sign * 0.12 * math.sin(phase * math.pi)
        else:
            bounce = 1.5 * math.sin(now * 2.0 + seed * 0.37)
    return bounce, pitch, roll


def _render_targets(action, now):
    targets = getattr(action, "targets", ()) if action is not None else ()
    for target in targets:
        identifier = target["id"]
        actor = _action_targets.get(identifier)
        if actor is None:
            actor = _load_model("action_target")
            _action_targets[identifier] = actor
        visible = target.get("state") != "cooldown"
        px, py, pz = target["position"]
        _place(actor, px, py, pz, now * 1.4 + identifier * 0.7, 0.0,
               0.20 * math.sin(now * 2.0 + identifier), visible)


def _render_bullets(visual, action, aim_yaw, aim_pitch):
    bullets = [effect for effect in getattr(action, "effects", ())
               if effect.get("kind") == "bullet"]
    active = min(len(bullets), _BULLET_POOL)
    previous, visual.bullet_count = visual.bullet_count, active
    for index in range(max(active, previous)):
        if index >= active:
            visual.hide("bullet_%d" % index)
            continue
        effect = bullets[index]
        dx, dy, dz = _normalize(effect["dir"])
        origin = effect["origin"]
        distance = float(effect.get("speed", 950.0)) * float(
            effect.get("age", 0.0))
        visual.place(
            "bullet_%d" % index,
            origin[0] + dx * distance,
            origin[1] + dy * distance,
            origin[2] + dz * distance,
            math.atan2(dx, dz), -math.asin(_clamp(dy, -1.0, 1.0)), 0.0, True)


def _render_hook(visual, hook, hand):
    if not hook and not visual.hook_active:
        return
    phase = hook.get("phase") if hook else None
    if phase == "pull_self":
        end = hook.get("anchor")
    elif phase == "reel_object":
        target = hook.get("target")
        end = target.get("position") if target is not None else None
    else:
        end = None
    if end is None:
        visual.hook_active = False
        visual.hide("hook_head")
        for index in range(_HOOK_SEGMENTS):
            visual.hide("hook_segment_%d" % index)
        return
    visual.hook_active = True
    dx, dy, dz = end[0] - hand[0], end[1] - hand[1], end[2] - hand[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length <= 0.0001:
        ux, uy, uz = 0.0, 0.0, 1.0
    else:
        ux, uy, uz = dx / length, dy / length, dz / length
    yaw = math.atan2(ux, uz)
    pitch = -math.asin(_clamp(uy, -1.0, 1.0))
    visual.place("hook_head", end[0], end[1], end[2], yaw, pitch, 0.0, True)
    for index in range(_HOOK_SEGMENTS):
        distance = index * _HOOK_SPACING
        if distance >= length:
            visual.hide("hook_segment_%d" % index)
            continue
        visual.place(
            "hook_segment_%d" % index,
            hand[0] + ux * distance,
            hand[1] + uy * distance,
            hand[2] + uz * distance,
            yaw, pitch, 0.0, True)


def _render_local(visual, x, y, z, yaw, phase, pose, extra, now):
    import local_lobby_action as action_mod
    action = extra["action"]
    character = extra.get("character") or action_mod.CHARACTER_NEWBIE
    aim = _normalize(extra.get("aim") or
                     (math.sin(yaw), 0.0, math.cos(yaw)))
    hook = extra.get("hook")
    aim_yaw = math.atan2(aim[0], aim[2])
    aim_pitch = -math.asin(_clamp(aim[1], -1.0, 1.0))
    clip, frame_index = _character_clip(
        pose, phase, now, action, action_mod)
    _show_character_frame(
        visual, character, clip, frame_index, x, y, z, yaw)

    hand = _right_hand(x, y, z, yaw, character, action_mod)
    flight_dash = (getattr(action, "dash_kind", None) == "flight_dash"
                   or pose == "flight_dash")
    if flight_dash:
        dash_yaw = extra.get("dash_yaw")
        if dash_yaw is None:
            dash_yaw = aim_yaw
        visual.place(
            "shell",
            x + math.sin(dash_yaw) * 18.0,
            y + 30.0,
            z + math.cos(dash_yaw) * 18.0,
            dash_yaw, 0.0, 0.0, True)
    else:
        visual.hide("shell")
    if character == action_mod.CHARACTER_NEWBIE:
        visual.place("gun",
                     hand[0] + aim[0] * GUN_REAR_OFFSET,
                     hand[1] + aim[1] * GUN_REAR_OFFSET,
                     hand[2] + aim[2] * GUN_REAR_OFFSET,
                     aim_yaw, aim_pitch, 0.0, True)
        for key in ("sword_hilt", "sword_wing", "sword_blade",
                    "slash"):
            visual.hide(key)
        if action.orbital_left > 0.0:
            for index, (_angle, ox, oz) in enumerate(
                    action.orbital_positions()):
                visual.place(
                    "orbital_%d" % index,
                    x + ox, y + action_mod.ORBITAL_HEIGHT, z + oz,
                    aim_yaw, aim_pitch, 0.0, True)
        else:
            for index in range(10):
                visual.hide("orbital_%d" % index)
    else:
        visual.hide("gun")
        for index in range(10):
            visual.hide("orbital_%d" % index)
        if character == action_mod.CHARACTER_NETWORM:
            swing = action.swing_time
            if swing > 0.0:
                progress = 1.0 - swing / action_mod.SWORD_SWING_TIME
                offset = -1.05 + 2.10 * _clamp(progress, 0.0, 1.0)
            else:
                offset = 0.0
            sword_yaw = aim_yaw + offset
            sword_pitch = aim_pitch * 0.5 + (0.05 if swing <= 0.0 else 0.0)
            sfx, sfz = math.sin(sword_yaw), math.cos(sword_yaw)
            visual.place("sword_hilt", hand[0], hand[1], hand[2],
                         sword_yaw, sword_pitch, 0.0, True)
            visual.place("sword_wing",
                         hand[0] + sfx * 10.0, hand[1] + 4.0,
                         hand[2] + sfz * 10.0, sword_yaw, sword_pitch, 0.0, True)
            visual.place("sword_blade",
                         hand[0] + sfx * 24.0, hand[1] + 4.0,
                         hand[2] + sfz * 24.0, sword_yaw, sword_pitch, 0.0, True)
            if swing > 0.0:
                visual.place("slash", x, y + 34.0, z, aim_yaw + offset * 0.6,
                             aim_pitch, 0.0, True)
            else:
                visual.hide("slash")
        else:
            for key in ("sword_hilt", "sword_wing", "sword_blade",
                        "slash"):
                visual.hide(key)

    boom = None
    for effect in action.effects:
        if effect.get("kind") == "sonic_boom":
            boom = effect
    if boom is not None:
        boom_yaw = float(boom.get("yaw", yaw))
        age = float(boom.get("age", 0.0))
        origin = boom["position"]
        visual.place(
            "sonic",
            origin[0] - math.sin(boom_yaw) * age * 190.0,
            origin[1],
            origin[2] - math.cos(boom_yaw) * age * 190.0,
            boom_yaw, 0.0, 0.0, True)
    else:
        visual.hide("sonic")
    _render_bullets(visual, action, aim_yaw, aim_pitch)
    _render_hook(visual, hook, hand)
    _render_targets(action, now)


def _render_remote(visual, x, y, z, yaw, phase, pose, now):
    import local_lobby_action as action_mod
    clip, frame_index = _character_clip(
        pose, phase, now, None, action_mod)
    _show_character_frame(
        visual, action_mod.CHARACTER_NEWBIE, clip, frame_index,
        x, y, z, yaw)


def avatar_update(hero, x, y, z, yaw, phase, pose, extra=None):
    if _placement is None:
        return
    now = time.time()
    _update_stage(now)
    local = isinstance(extra, dict) and extra.get("action") is not None
    visual = _actors.get(hero.id)
    if visual is None or visual.local != local:
        if visual is not None:
            visual.destroy()
        visual = _AvatarVisual(local)
        _actors[hero.id] = visual
        visual.preload()
    import local_lobby_hud
    hud = local_lobby_hud._HUD
    sender = hero.id
    if local and hud is not None:
        from xgame import module
        sender = module.hero_data.get_hero_id()
    speech = hud.overhead.messages.get(str(sender)) if hud is not None else None
    if pose == "idle" and speech and now - speech[1] < 5.0:
        pose, phase = "talk", now - speech[1]
    if pose != visual.pose:
        visual.pose, visual.pose_start = pose, now
    if pose in ("jump", "hook"):
        phase = min(1.0, now - visual.pose_start)
    if local:
        _render_local(visual, x, y, z, yaw, phase, pose, extra, now)
    else:
        _render_remote(visual, x, y, z, yaw, phase, pose, now)


def avatar_remove(hero):
    global _gate, _dancer_current
    visual = _actors.pop(hero.id, None)
    if visual is not None:
        visual.destroy()
    if not any(item.local for item in _actors.values()):
        for actor in _action_targets.values():
            _destroy(actor)
        _action_targets.clear()
    if not _actors:
        for ent in _dancer_models.values():
            _destroy(ent)
        _dancer_models.clear()
        _dancer_current = None
        if _gate is not None:
            _destroy(_gate)
            _gate = None
