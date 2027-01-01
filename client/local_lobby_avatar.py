# -*- coding: utf-8 -*-
"""Character movement for the private multiplayer lobby.

The native tank entity remains the client's network and camera anchor. Its
vehicle model is hidden while the lobby character owns its movement.
"""

from __future__ import unicode_literals

import json
import math

_BODY_OFFSET = 20.0
_CHARACTER_HEIGHT = 60.0
_RADIUS = 8.0
_STEP_HEIGHT = 18.0
_WALK_SPEED = 58.0
_RUN_SPEED = 120.0
_FLY_SPEED = 110.0
_JUMP_SPEED = 180.0
_GRAVITY = 360.0
_CAMERA_LENGTH = 240.0
_ACTIVE = None
_ANCHOR_RESPONSE = 26.0
_SWEEP_STEP = 8.0


def _angle_delta(target, current):
    return (target - current + math.pi) % (2 * math.pi) - math.pi


def _gait(speed, running):
    return speed > (62.0 if running else 70.0)


def _stride(running):
    return 60.0 if running else 49.0


def enter(scene_party_config):
    """Enable character controls for a scene carrying the lobby marker."""
    global _ACTIVE
    leave()
    try:
        config = json.loads(scene_party_config)
    except (TypeError, ValueError):
        return
    if not isinstance(config, dict) or "local_lobby_statue" not in config:
        return
    try:
        _install_hooks()
        _ACTIVE = _AvatarSession()
    except Exception as error:
        print("[lobby-avatar] setup failed: %s" % error)
        _notify("大厅人物控制未能启动")


def leave():
    """Release controls and restore the original camera and vehicle models."""
    global _ACTIVE
    session, _ACTIVE = _ACTIVE, None
    if session is not None:
        session.close()


def jump():
    if _ACTIVE is None or _ACTIVE.hero is None or not _ACTIVE.grounded:
        return False
    _ACTIVE.vertical_speed = _JUMP_SPEED
    _ACTIVE.grounded = False
    return True


def fly(pressed):
    if _ACTIVE is None or _ACTIVE.hero is None:
        return False
    if not pressed and _ACTIVE.flying and _ACTIVE.vertical_speed > 0:
        _ACTIVE.vertical_speed = 0.0
    _ACTIVE.flying = bool(pressed)
    return True


def dash():
    """Start the ground/air dash or the bullet-shaped flight dash."""
    session = _ACTIVE
    if session is None or session.hero is None:
        return False
    return session.dash()


def attack(pressed):
    """Hold-to-fire for 萌新, one swing per press for 网虫."""
    session = _ACTIVE
    if session is None or session.hero is None:
        return False
    session.action.set_primary(pressed)
    return True


def skill():
    """Trigger the selected character's advanced skill."""
    session = _ACTIVE
    if session is None or session.hero is None:
        return False
    return session.action.activate_skill()


def switch_character():
    """Select the next imported local core model."""
    session = _ACTIVE
    if session is None or session.hero is None:
        return None
    character = session.action.switch_character()
    session._cancel_action()
    return character


def action_state():
    session = _ACTIVE
    return session.action if session is not None else None


def _notify(message):
    import local_private_features
    local_private_features._notify(message)


def _install_hooks():
    from xgame.scene import base_scene
    from xgame.system import input_mobile
    from xgame.component import component_camera_arm_tank

    scene_class = base_scene.Scene
    original_tick = scene_class.tick
    if not getattr(original_tick, "_local_lobby_avatar", False):
        def tick(scene, dt):
            result = original_tick(scene, dt)
            session = _ACTIVE
            if session is not None:
                try:
                    session.tick(scene, dt)
                except Exception as error:
                    print("[lobby-avatar] update failed: %s" % error)
                    leave()
                    _notify("大厅人物控制中断")
            return result
        tick._local_lobby_avatar = True
        scene_class.tick = tick

    original_move = input_mobile.move_uncheck
    if not getattr(original_move, "_local_lobby_avatar", False):
        def move(ent):
            session = _ACTIVE
            if session is not None and session.controls(ent):
                session.read_joystick(input_mobile)
                from share import share_const
                ent.input_cache.append_input(0, 0, share_const.CAMERA_YAW_NONE)
                return
            return original_move(ent)
        move._local_lobby_avatar = True
        input_mobile.move_uncheck = move

    camera_class = component_camera_arm_tank.ComponentCameraArmTank
    original_lookat = camera_class.get_lookat_point
    if not getattr(original_lookat, "_local_lobby_avatar", False):
        def lookat(arm):
            session = _ACTIVE
            if session is not None and arm.owner is session.hero:
                import math3d
                return math3d.vector(0, 35.0 - _BODY_OFFSET, 0)
            return original_lookat(arm)
        lookat._local_lobby_avatar = True
        camera_class.get_lookat_point = lookat


class _AvatarSession(object):
    def __init__(self):
        import local_lobby_action

        self.scene = None
        self.hero = None
        self.x = self.y = self.z = 0.0
        self.yaw = 0.0
        self.phase = 0.0
        self.speed = 0.0
        self.running = False
        self.heading = 0.0
        self.turn = None
        self.axes = (0.0, 0.0)
        self.render_y = None
        self.vertical_speed = 0.0
        self.grounded = False
        self.flying = False
        self.last_frame = None
        self.camera = None
        self.camera_lengths = None
        self.hidden = {}
        self.remote = {}
        self.joysticks = {}
        self.action = local_lobby_action.ActionState()
        self.anchor_x = None
        self.anchor_z = None
        self.dash_yaw = 0.0
        self.dash_direction = (0.0, 1.0)
        self.hook = None

    def controls(self, ent):
        from xgame import entity
        from xgame.scene import scene_mgr
        config = scene_mgr.get_scene_party_config()
        return (ent is getattr(entity, "tank_hero", None)
                and isinstance(config, dict)
                and "local_lobby_statue" in config)

    def read_joystick(self, input_mobile):
        from ui import ui_mgr
        from staticdata import cocos_const
        panel = ui_mgr.get_panel(input_mobile._drive_panel_id)
        leg = ui_mgr.get_panel(cocos_const.PANEL_ID_INPUT_MOBILE_MOVE_LEG)
        if leg is not None and input_mobile.is_active(leg):
            panel = leg
        if panel is None or not panel.has_loaded():
            self.axes = (0.0, 0.0)
            return
        if panel is not leg:
            key = id(panel)
            if key not in self.joysticks:
                self.joysticks[key] = (panel, panel._frame.get_widget().isVisible())
            panel.set_frame_visible(True)
        right, forward = panel.get_left_axis()
        self.axes = (float(right), float(forward))

    def tick(self, scene, dt):
        from xgame import entity
        from xgame.scene import scene_mgr
        if scene is not scene_mgr.get_server_scene():
            return
        config = scene_mgr.get_scene_party_config()
        if not isinstance(config, dict) or "local_lobby_statue" not in config:
            if self.scene is not None:
                leave()
            return
        self.scene = scene
        hero = getattr(entity, "tank_hero", None)
        if hero is None:
            return
        if hero is not self.hero:
            self._bind_hero(hero)
        self._hide_tank(hero)
        dt = min(max(float(dt), 0.0), 0.1)
        self._move(scene, dt)
        self._update_remote(scene, entity, dt)
        import local_lobby_hud
        local_lobby_hud.project_players(scene)

    def _bind_hero(self, hero):
        import math3d
        self._restore_camera()
        self.hero = hero
        pos = hero.world_position
        ground = self.scene.get_ground_height(
            math3d.vector(pos.x, pos.y, pos.z), _STEP_HEIGHT, None)
        self.x, self.z = float(pos.x), float(pos.z)
        self.y = float(ground) if ground is not None else float(pos.y) - _BODY_OFFSET
        direction = hero.forward
        self.yaw = math.atan2(direction.x, direction.z)
        self.heading = self.yaw
        self.turn = None
        self.speed = self.phase = 0.0
        self.running = False
        self.render_y = self.y
        self.grounded = ground is not None
        self.anchor_x, self.anchor_z = self.x, self.z
        self.hook = None
        self._spawn_targets(self.scene)
        self.vertical_speed = 0.0
        self.last_frame = None
        self.camera = hero.camera_arm
        self.camera_lengths = (self.camera.default_length, self.camera.length)
        self.camera.default_length = _CAMERA_LENGTH
        self.camera.length = _CAMERA_LENGTH

    def _hide_tank(self, hero):
        key = id(hero)
        if key not in self.hidden:
            manager = getattr(hero, "merge_mgr", None)
            self.hidden[key] = (hero, hero.is_visible, manager,
                                manager.visible if manager is not None else None)
        if hero.is_visible:
            hero.set_visible(False)
        manager = getattr(hero, "merge_mgr", None)
        if manager is not None and manager.visible:
            manager.set_visible(False)

    def _camera_direction(self):
        from xgame import entity
        camera = entity.get("camera")
        forward = camera.forward
        length = math.hypot(forward.x, forward.z)
        if length > 0.0001:
            return forward.x / length, forward.z / length
        yaw = self.hero.camera_arm.stable_yaw
        return math.sin(yaw), math.cos(yaw)

    def _ground(self, scene, x, y, z):
        import math3d
        return scene.get_ground_height(math3d.vector(x, y, z), _STEP_HEIGHT, None)

    def _horizontal(self, scene, dx, dz, origin_x=None, origin_z=None):
        import math3d
        origin_x = self.x if origin_x is None else origin_x
        origin_z = self.z if origin_z is None else origin_z
        distance = math.hypot(dx, dz)
        if distance == 0:
            return origin_x, origin_z
        fx, fz = dx / distance, dz / distance
        start = math3d.vector(origin_x, self.y + 24.0, origin_z)
        end = math3d.vector(origin_x + dx + fx * _RADIUS,
                            self.y + 24.0, origin_z + dz + fz * _RADIUS)
        hit = scene.ray_cast(start, end, "query_scene_and_build_block")
        if hit and hit[0]:
            point = hit[1]
            allowed = max(0.0, math.hypot(point.x - origin_x,
                                          point.z - origin_z) - _RADIUS)
            distance = min(distance, allowed)
        return origin_x + fx * distance, origin_z + fz * distance

    def _sweep_horizontal(self, scene, dx, dz):
        """Move in short collided steps so a dash cannot tunnel or snap."""
        total = math.hypot(dx, dz)
        if total <= 0.0001:
            return self.x, self.z
        steps = max(1, int(math.ceil(total / _SWEEP_STEP)))
        origin_x, origin_z = self.x, self.z
        for _index in range(steps):
            moved_x, moved_z = self._horizontal(
                scene, dx / steps, dz / steps, origin_x, origin_z)
            if math.hypot(moved_x - origin_x, moved_z - origin_z) < 0.0001:
                break
            origin_x, origin_z = moved_x, moved_z
        return origin_x, origin_z

    def _spawn_targets(self, scene):
        from local_lobby_action import TARGET_OFFSETS

        fx, fz = math.sin(self.yaw), math.cos(self.yaw)
        rx, rz = fz, -fx
        positions = []
        for right, forward in TARGET_OFFSETS:
            tx = self.x + fx * forward + rx * right
            tz = self.z + fz * forward + rz * right
            ground = self._ground(scene, tx, self.y + 12.0, tz)
            base = float(ground) if ground is not None else self.y
            positions.append((tx, base + 26.0, tz))
        self.action.setup_targets(positions)

    def _steer(self, dt):
        right, forward = self.axes
        amount = min(math.hypot(right, forward), 1.0)
        fx, fz = self._camera_direction()
        self.look_yaw = math.atan2(fx, fz)
        if amount <= 0.09:
            target = 0.0
        else:
            self.heading = self.look_yaw + math.atan2(right, forward)
            if amount <= 0.64:
                target = _WALK_SPEED * (amount - 0.09) / 0.55
            else:
                target = _WALK_SPEED + (_RUN_SPEED - _WALK_SPEED) * (amount - 0.64) / 0.36
        self.speed += max(-820.0 * dt, min(520.0 * dt, target - self.speed))
        return math.sin(self.heading) * self.speed, math.cos(self.heading) * self.speed

    def _animate(self, moved, dt):
        moving = moved > 0.0001
        if moving or not self.grounded or self.flying:
            self.turn = None
            delta = _angle_delta(self.heading if moving else self.look_yaw, self.yaw)
            self.yaw += max(-8.0 * dt, min(8.0 * dt, delta))
            if self.flying:
                return "fly"
            if not self.grounded:
                return "jump"
            self.running = _gait(moved / dt, self.running)
            self.phase = (self.phase + moved / _stride(self.running)) % 1.0
            return "run" if self.running else "walk"

        delta = _angle_delta(self.look_yaw, self.yaw)
        if self.turn is None and abs(delta) > math.radians(8):
            step = max(-math.pi / 2, min(math.pi / 2, delta))
            self.turn = (self.yaw, step, 0.0)
        if self.turn is None:
            self.phase = 0.0
            return "idle"
        start, step, elapsed = self.turn
        elapsed += dt
        t = min(1.0, elapsed / (0.20 + abs(step) * 0.11))
        self.yaw = start + step * t * t * (3.0 - 2.0 * t)
        self.phase = min(t, 0.999)
        self.turn = (start, step, elapsed) if t < 1.0 else None
        return "turn_right" if step > 0 else "turn_left"

    def _move(self, scene, dt):
        if dt <= 0:
            return
        import math3d
        import local_lobby_display
        import local_lobby_action as action_mod

        self._update_action(scene, dt)
        old_x, old_y, old_z = self.x, self.y, self.z
        nx, nz, ny = self.x, self.z, self.y
        pose = None
        mode = None
        if self.hook is not None and self.hook.get("phase") == "pull_self":
            mode = "hook"
            hook = self.hook
            hook["elapsed"] += dt
            ax, ay, az = hook["anchor"]
            dx, dz = ax - self.x, az - self.z
            distance = math.hypot(dx, dz)
            travel = action_mod.HOOK_PULL_SPEED * dt
            if (distance <= max(travel, 10.0)
                    or hook["elapsed"] >= hook["duration"] + 0.06):
                nx, nz = ax, az
            else:
                nx = self.x + dx / distance * travel
                nz = self.z + dz / distance * travel
            nx, nz = self._sweep_horizontal(scene, nx - self.x, nz - self.z)
            fraction = min(1.0, hook["elapsed"] / max(hook["duration"], 0.01))
            ny = hook["start_y"] + (ay - hook["start_y"]) * fraction
            if distance > 0.0001:
                self.heading = math.atan2(dx, dz)
            self.look_yaw = self.heading
            self.speed = _RUN_SPEED
            self.flying = False
            self.vertical_speed = 0.0
            if (math.hypot(nx - ax, nz - az) <= 11.0
                    or hook["elapsed"] >= hook["duration"] + 0.06):
                self.hook = None
                self.action.add_effect({
                    "kind": "hook_arrive",
                    "position": (nx, ny, nz),
                    "life": 0.28,
                })
            ground = self._ground(scene, nx, ny, nz)
            self.grounded = bool(ground is not None
                                 and abs(float(ground) - ny) <= 4.0)
            if self.grounded:
                ny = float(ground)
            pose = "hook"
        else:
            dash_kind, dash_speed = None, 0.0
            if self.action.dash_kind is not None:
                dash_kind, dash_speed = self.action.step_dash(dt)
            if dash_kind is not None:
                mode = dash_kind
                nx, nz = self._sweep_horizontal(
                    scene,
                    self.dash_direction[0] * dash_speed * dt,
                    self.dash_direction[1] * dash_speed * dt)
                self.heading = self.dash_yaw
                self.look_yaw = self.dash_yaw
                self.speed = dash_speed
                if self.action.dash_kind is None:
                    # Do not carry dash speed into normal steering for 1+ s.
                    self.speed = _RUN_SPEED
                pose = ("flight_dash" if dash_kind == "flight_dash"
                        else "dash")
                if dash_kind == "flight_dash":
                    # Keep altitude during the bullet-shaped flight dash.
                    self.vertical_speed = 0.0
                    ny = old_y
                    self.grounded = False
            if mode is None:
                vx, vz = self._steer(dt)
                nx, nz = self._sweep_horizontal(scene, vx * dt, vz * dt)
            if mode != "flight_dash":
                ground = self._ground(scene, nx, self.y, nz)
                if (self.grounded and ground is not None
                        and ground > self.y + _STEP_HEIGHT):
                    nx, nz = self.x, self.z
                    ground = self._ground(scene, nx, self.y, nz)
                if self.flying:
                    self.vertical_speed = _FLY_SPEED
                else:
                    self.vertical_speed -= _GRAVITY * dt
                ny = self.y + self.vertical_speed * dt
                if ny > self.y:
                    start = math3d.vector(nx, self.y + _CHARACTER_HEIGHT, nz)
                    end = math3d.vector(nx, ny + _CHARACTER_HEIGHT, nz)
                    hit = scene.ray_cast(
                        start, end, "query_scene_and_build_block")
                    if hit and hit[0]:
                        ny = max(self.y, hit[1].y - _CHARACTER_HEIGHT)
                        self.vertical_speed = 0.0
                # Follow small downward slopes without alternating poses.
                snap = 2.0 if self.grounded and not self.flying else 0.0
                self.grounded = bool(
                    ground is not None and ny <= ground + snap
                    and self.vertical_speed <= 0)
                if self.grounded:
                    ny = float(ground)
                    self.vertical_speed = 0.0

        self.x, self.y, self.z = nx, ny, nz
        moved = math.hypot(nx - old_x, nz - old_z)
        if mode not in ("hook", "dash", "air_dash", "flight_dash"):
            pose = self._animate(moved, dt)
        rotation = math3d.rotation(0, math.sin(self.yaw / 2.0),
                                   0, math.cos(self.yaw / 2.0))
        rotation_matrix = math3d.rotation_to_matrix(rotation)
        # The visible feet and camera use one filtered height.
        if self.grounded and abs(ny - self.render_y) <= _STEP_HEIGHT:
            self.render_y += (ny - self.render_y) * (
                1.0 - math.exp(-24.0 * dt))
        else:
            self.render_y = ny
        # Ease the camera anchor horizontally as well.  Network and collision
        # still use the exact sampled position, while the follow camera no
        # longer inherits frame-to-frame collision noise.
        if (self.anchor_x is None
                or math.hypot(nx - self.anchor_x, nz - self.anchor_z) > 180.0):
            self.anchor_x, self.anchor_z = nx, nz
        else:
            blend = 1.0 - math.exp(-_ANCHOR_RESPONSE * dt)
            self.anchor_x += (nx - self.anchor_x) * blend
            self.anchor_z += (nz - self.anchor_z) * blend
        position = math3d.vector(nx, ny + _BODY_OFFSET, nz)
        self.hero.world_position = math3d.vector(
            self.anchor_x, self.render_y + _BODY_OFFSET, self.anchor_z)
        self.hero.world_rotation_matrix = rotation_matrix
        self.hero.col_tank.set_global_pose(position, rotation_matrix)
        local_lobby_display.avatar_update(
            self.hero, nx, self.render_y, nz, self.yaw, self.phase, pose,
            extra=self._display_extra())
        self._sync(scene, position, rotation,
                   math3d.vector((nx - old_x) / dt, (ny - old_y) / dt,
                                 (nz - old_z) / dt))

    def _aim_direction(self):
        try:
            from xgame import entity
            camera = entity.get("camera")
            forward = camera.forward
            fx, fy, fz = float(forward.x), float(forward.y), float(forward.z)
            length = math.sqrt(fx * fx + fy * fy + fz * fz)
            if length > 0.0001:
                return fx / length, fy / length, fz / length
        except Exception:
            pass
        return (math.sin(self.look_yaw), 0.0, math.cos(self.look_yaw))

    def _hand_position(self, side=7.0):
        forward_x, forward_z = math.sin(self.yaw), math.cos(self.yaw)
        right_x, right_z = forward_z, -forward_x
        return (self.x + forward_x * 18.0 + right_x * side,
                self.y + 36.0,
                self.z + forward_z * 18.0 + right_z * side)

    def _display_extra(self):
        return {
            "character": self.action.character,
            "action": self.action,
            "aim": self._aim_direction(),
            "hook": self.hook,
            "dash_yaw": (self.dash_yaw
                         if self.action.dash_kind is not None else None),
        }

    def _update_action(self, scene, dt):
        self.action.tick(dt)
        self._consume_action_events(scene, self.action.drain_events())
        self.action.tick_targets(dt, self._hand_position())
        if self.hook is not None and self.hook.get("phase") == "reel_object":
            target = self.hook.get("target")
            if target is None or target.get("state") != "hooked":
                self.hook = None
        self._consume_action_events(scene, self.action.drain_events())

    def _consume_action_events(self, scene, events):
        import local_lobby_action as action_mod

        for event in events:
            kind = event.get("type")
            if kind == "sonic_boom":
                yaw = self.dash_yaw if self.action.dash_kind else self.yaw
                self.action.add_effect({
                    "kind": "sonic_boom",
                    "flight": bool(event.get("flight")),
                    "position": (self.x, self.y + 30.0, self.z),
                    "yaw": yaw,
                    "life": action_mod.SONIC_BOOM_LIFE,
                })
            elif kind == "primary_shot":
                self.action.add_effect({
                    "kind": "bullet",
                    "weapon": "midnight_party",
                    "origin": self._hand_position(),
                    "dir": self._aim_direction(),
                    "speed": 980.0,
                    "life": 0.55,
                })
            elif kind == "orbital_volley":
                aim = self._aim_direction()
                phase = float(event.get("phase", 0.0))
                for angle, ox, oz in self.action.orbital_positions():
                    direction = (
                        aim[0] + 0.10 * math.cos(angle),
                        aim[1],
                        aim[2] + 0.10 * math.sin(angle),
                    )
                    self.action.add_effect({
                        "kind": "bullet",
                        "weapon": "midnight_party",
                        "origin": (
                            self.x + ox,
                            self.y + action_mod.ORBITAL_HEIGHT,
                            self.z + oz,
                        ),
                        "dir": direction,
                        "speed": 1080.0,
                        "life": 0.55,
                        "orbital": True,
                        "phase": phase + angle,
                    })
            elif kind == "sword_swing":
                self.action.add_effect({
                    "kind": "sword_swing",
                    "serial": event.get("serial"),
                    "duration": event.get("duration", action_mod.SWORD_SWING_TIME),
                    "life": event.get("duration", action_mod.SWORD_SWING_TIME),
                })
            elif kind == "hook_request":
                self._request_hook(scene)

    def _request_hook(self, scene):
        import math3d
        import local_lobby_action as action_mod

        eye = (self.x, self.y + 38.0, self.z)
        aim = self._aim_direction()
        target = action_mod.hook_target(
            eye, aim, self.action.live_targets())
        if target is not None:
            target["state"] = "hooked"
            self.hook = {"phase": "reel_object", "target": target}
            self.action.add_effect({
                "kind": "hook_fire",
                "origin": eye,
                "to": target["position"],
                "life": 0.16,
            })
            return True
        anchor = None
        try:
            start = math3d.vector(*eye)
            end = math3d.vector(
                eye[0] + aim[0] * action_mod.HOOK_RANGE,
                eye[1] + aim[1] * action_mod.HOOK_RANGE,
                eye[2] + aim[2] * action_mod.HOOK_RANGE)
            hit = scene.ray_cast(start, end, "query_scene_and_build_block")
            if hit and hit[0]:
                point = hit[1]
                px, py, pz = float(point.x), float(point.y), float(point.z)
                if not any(math.isnan(v) or math.isinf(v)
                           for v in (px, py, pz)):
                    anchor = (px, py, pz)
        except Exception as error:
            print("[lobby-avatar] hook ray failed: %s" % error)
        if anchor is None:
            ground_anchor = action_mod.hook_ground_anchor(
                (self.x, self.y, self.z), aim, 300.0)
            if ground_anchor is not None:
                ground = self._ground(
                    scene, ground_anchor[0], self.y + 100.0,
                    ground_anchor[2])
                if ground is not None:
                    anchor = (ground_anchor[0], float(ground),
                              ground_anchor[2])
        if anchor is None:
            self.action.hook_failed()
            return False
        horizontal = math.hypot(anchor[0] - self.x, anchor[2] - self.z)
        distance = math.sqrt(
            (anchor[0] - eye[0]) ** 2 + (anchor[1] - eye[1]) ** 2
            + (anchor[2] - eye[2]) ** 2)
        if (horizontal < 12.0 or distance > action_mod.HOOK_RANGE):
            self.action.hook_failed()
            return False
        ground = self._ground(scene, anchor[0], anchor[1] + 6.0, anchor[2])
        anchor_y = float(ground) if ground is not None else self.y
        self.flying = False
        self.vertical_speed = 0.0
        self.hook = {
            "phase": "pull_self",
            "anchor": (anchor[0], anchor_y, anchor[2]),
            "elapsed": 0.0,
            "duration": max(0.12, min(
                0.55, horizontal / action_mod.HOOK_PULL_SPEED)),
            "start_y": self.y,
        }
        self.action.add_effect({
            "kind": "hook_fire",
            "origin": eye,
            "to": anchor,
            "life": 0.16,
        })
        return True

    def _cancel_action(self):
        if self.hook is not None:
            target = self.hook.get("target")
            if target is not None and target.get("state") == "hooked":
                target["state"] = "idle"
            self.hook = None
        self.dash_direction = (math.sin(self.look_yaw), math.cos(self.look_yaw))

    def dash(self):
        info = self.action.start_dash(self.flying, self.grounded, self.speed)
        if info is None:
            return False
        right, forward = self.axes
        amount = math.hypot(right, forward)
        if amount > 0.15 and info["kind"] != "flight_dash":
            yaw = self.look_yaw + math.atan2(right, forward)
        else:
            yaw = self.look_yaw
        self.dash_yaw = yaw
        self.dash_direction = (math.sin(yaw), math.cos(yaw))
        self.yaw = yaw
        if info["flight"]:
            self.vertical_speed = 0.0
        return True

    def _sync(self, scene, position, rotation, velocity):
        import client2game
        import math3d
        frame = scene.scene_col.get_frame_cnt()
        if frame <= 0 or frame == self.last_frame:
            return
        client2game.s_sync_client_physics(
            frame, position, rotation, velocity, math3d.vector(0, 0, 0),
            int(self.grounded), 0)
        self.last_frame = frame

    def _update_remote(self, scene, entity, dt):
        import local_lobby_display
        present = set()
        for other in list(entity._entities.values()):
            if other is self.hero or not other.has_tag("player"):
                continue
            if other.get_scene() is not scene:
                continue
            key = id(other)
            present.add(key)
            self._hide_tank(other)
            pos = other.world_position
            x, y, z = float(pos.x), float(pos.y) - _BODY_OFFSET, float(pos.z)
            state = self.remote.get(key)
            if state is None:
                direction = other.forward
                state = [x, y, z, math.atan2(direction.x, direction.z), 0.0, 0.12, False]
                self.remote[key] = state
            dx, dy, dz = x - state[0], y - state[1], z - state[2]
            # Smooth irregular network samples, but never ease across a respawn.
            if dx * dx + dy * dy + dz * dz < 120.0 ** 2:
                blend = 1.0 - math.exp(-19.0 * dt)
                x, y, z = state[0] + dx * blend, state[1] + dy * blend, state[2] + dz * blend
            distance = math.hypot(x - state[0], z - state[2])
            direction = other.forward
            delta = _angle_delta(math.atan2(direction.x, direction.z), state[3])
            state[3] += max(-8.0 * dt, min(8.0 * dt, delta))
            state[5] += dt
            if distance > 2.0 * dt and state[5] > 0:
                state[6] = _gait(distance / state[5], state[6])
                state[4] = (state[4] + distance / _stride(state[6])) % 1.0
                state[5] = 0.0
            gait = "run" if state[6] else "walk"
            ground = self._ground(scene, x, y, z)
            height = 0.0 if ground is None else y - ground
            pose = ("fly" if height > 46.0 else "jump" if height > 2.0
                    else gait if state[5] < 0.12 else "idle")
            state[0], state[1], state[2] = x, y, z
            local_lobby_display.avatar_update(other, x, y, z,
                                              state[3], state[4], pose)
        for key in list(self.remote):
            if key not in present:
                hero = self.hidden.pop(key, (None, None, None, None))[0]
                remove = getattr(local_lobby_display, "avatar_remove", None)
                if hero is not None and remove is not None:
                    remove(hero)
                del self.remote[key]

    def _restore_camera(self):
        if self.camera is not None and self.camera_lengths is not None:
            default, length = self.camera_lengths
            self.camera.default_length = default
            self.camera.length = length
        self.camera = None
        self.camera_lengths = None

    def close(self):
        import local_lobby_display
        from xgame import entity
        live = set(id(item) for item in entity._entities.values())
        self.flying = False
        try:
            self._restore_camera()
        except Exception as error:
            print("[lobby-avatar] camera restore failed: %s" % error)
        remove = getattr(local_lobby_display, "avatar_remove", None)
        for hero, visible, manager, merged_visible in self.hidden.values():
            try:
                if remove is not None:
                    remove(hero)
                if id(hero) not in live or hero.get_scene() is not self.scene:
                    continue
                hero.set_visible(visible)
                if manager is not None:
                    manager.set_visible(merged_visible)
            except Exception as error:
                print("[lobby-avatar] vehicle restore failed: %s" % error)
        self.hidden.clear()
        self.remote.clear()
        for panel, visible in self.joysticks.values():
            try:
                panel.set_frame_visible(visible)
            except Exception as error:
                print("[lobby-avatar] joystick restore failed: %s" % error)
        self.joysticks.clear()
