# -*- coding: utf-8 -*-
"""Smooth the tank camera while the local driver is in collision.

The native camera modules keep their normal path.  The hooks below only keep
private focus and yaw state while the local hero is driving, and return the
incoming camera transform or yaw unchanged when collision smoothing is idle.
"""

import math
import sys

_FOCUS_ATTR = "_local_contact_focus"
_YAW_ATTR = "_local_contact_yaw"
_HOOK_MARK = "_astracraft_contact_camera"

_DRIVE_STATE = "Drive"
_POSITION_RESET_DISTANCE = 24.0
_POSITION_RECOVERY_TIME = 0.05
_POSITION_LIMIT = 1.5
_POSITION_RELEASE_EPSILON = 0.01

_YAW_DEAD_ZONE = 0.03
_YAW_RESET_ANGLE = 12.0
_YAW_LIMIT = 1.0
_YAW_RELEASE_EPSILON = 0.01
_YAW_REVERSAL_SPAN = 3.0
_YAW_REVERSAL_UNIT = 1.0


def _entity():
    from xgame import entity
    return entity


def _avatar_active():
    return getattr(sys.modules.get("local_lobby_avatar"), "_ACTIVE", None) is not None


def _math3d():
    import math3d
    return math3d


def _is_driving(arm):
    fsm = getattr(arm, "fsm", None)
    return getattr(fsm, "cur_state", None) == _DRIVE_STATE


def _valid_dt(dt):
    return 0.0 < dt <= 0.1


def _contact_camera_position(transform, component, arm, target, focus, dt):
    previous = getattr(component, _FOCUS_ATTR, None)
    entity = _entity()
    if (target is not entity.tank_hero
            or getattr(arm, "disable_collision", False)
            or not _is_driving(arm)
            or not _valid_dt(dt)):
        if previous is not None:
            setattr(component, _FOCUS_ATTR, None)
        return transform

    contact = target.col_tank.in_collision
    if not contact and previous is None:
        return transform

    target_id = target.id
    if previous is None or previous[0] != target_id:
        if contact:
            setattr(component, _FOCUS_ATTR,
                    [target_id, focus, _math3d().vector()])
        else:
            setattr(component, _FOCUS_ATTR, None)
        return transform

    _, previous_focus, previous_offset = previous
    travel = focus - previous_focus
    if travel.length > _POSITION_RESET_DISTANCE:
        if contact:
            setattr(component, _FOCUS_ATTR,
                    [target_id, focus, _math3d().vector()])
        else:
            setattr(component, _FOCUS_ATTR, None)
        return transform

    retained = math.exp(-dt / _POSITION_RECOVERY_TIME)
    if contact:
        offset = (previous_offset - travel) * retained
    else:
        offset = previous_offset * retained
    length = offset.length
    if length > _POSITION_LIMIT:
        offset = offset * (_POSITION_LIMIT / length)
    if not contact and length < _POSITION_RELEASE_EPSILON:
        setattr(component, _FOCUS_ATTR, None)
        return transform

    setattr(component, _FOCUS_ATTR, [target_id, focus, offset])
    result = _math3d().matrix(transform)
    result.translation = result.translation + offset
    return result


def _contact_follow_yaw(ent, arm, yaw, dt):
    previous = getattr(arm, _YAW_ATTR, None)
    entity = _entity()
    if (ent is not entity.tank_hero
            or not _is_driving(arm)
            or not _valid_dt(dt)):
        if previous is not None:
            setattr(arm, _YAW_ATTR, None)
        return yaw

    contact = ent.col_tank.in_collision
    if not contact and previous is None:
        return yaw
    if previous is None:
        setattr(arm, _YAW_ATTR, [yaw, 0.0, 0.0])
        return yaw

    previous_yaw, previous_step, offset = previous
    step = ((yaw - previous_yaw + math.pi) % (2.0 * math.pi)) - math.pi
    if abs(step) < math.radians(_YAW_DEAD_ZONE):
        step = 0.0
    if abs(step) > math.radians(_YAW_RESET_ANGLE):
        if contact:
            setattr(arm, _YAW_ATTR, [yaw, step, 0.0])
        else:
            setattr(arm, _YAW_ATTR, None)
        return yaw

    if contact and previous_step * step < 0.0:
        weight = max(0.0, min(1.0, (
            math.radians(_YAW_REVERSAL_SPAN) - abs(step))
            / math.radians(_YAW_REVERSAL_UNIT)))
        offset += step * weight

    limit = math.radians(_YAW_LIMIT)
    offset = max(-limit, min(
        limit, offset * math.exp(-dt / _POSITION_RECOVERY_TIME)))
    if not contact and abs(offset) < math.radians(_YAW_RELEASE_EPSILON):
        setattr(arm, _YAW_ATTR, None)
        return yaw
    if not step:
        step = previous_step
    setattr(arm, _YAW_ATTR, [yaw, step, offset])
    return yaw + offset


def _make_camera_tick(camera_module):
    import local_identity
    original = camera_module.tick_each

    def tick_each(camera_ent, dt):
        if _avatar_active() or not local_identity._on_custom_endpoint():
            return original(camera_ent, dt)
        related = camera_module.get_camera_related_objects(camera_ent, dt)
        if not related:
            camera = getattr(camera_ent, "camera", None)
            if (camera is not None
                    and getattr(camera, _FOCUS_ATTR, None) is not None):
                setattr(camera, _FOCUS_ATTR, None)
            return None

        camera_component, camera_arm, camera_transform, target = related
        target_pos = camera_module.cal_target_pos(target)
        camera_transform = _contact_camera_position(
            camera_transform, camera_component, camera_arm,
            target, target_pos, dt)
        camera_module.process_camera_collision(
            camera_ent, camera_component, camera_arm,
            camera_transform, target_pos)
        scene = camera_ent.get_scene()
        if hasattr(scene, "enable_shadowmap"):
            light = scene.get_light("shadow_light")
            light.set_shadow_caster_info(target_pos, 200)
        return None

    setattr(tick_each, _HOOK_MARK, True)
    return tick_each


def _reset_follow_state(tank):
    camera_arm = tank.camera_arm
    setattr(camera_arm, _YAW_ATTR, None)
    camera = _entity().get("camera")
    if camera is not None and camera.camera.target_id == tank.id:
        setattr(camera.camera, _FOCUS_ATTR, None)


def _wrap_adjust_camera(camera_module):
    original = getattr(camera_module, "_adjust_camera", None)
    if original is None or getattr(original, _HOOK_MARK, False) is True:
        return

    def adjust_camera(tank, *args, **kwargs):
        _reset_follow_state(tank)
        return original(tank, *args, **kwargs)

    setattr(adjust_camera, _HOOK_MARK, True)
    camera_module._adjust_camera = adjust_camera


def _make_follow_tick(follow_module):
    import local_identity
    original = follow_module.tick_each

    def tick_each(ent, dt):
        if (_avatar_active() or ent is not _entity().tank_hero
                or not local_identity._on_custom_endpoint()):
            return original(ent, dt)
        camera_arm = ent.camera_arm
        if (follow_module.time.time()
                - ent.input_cache.last_input_time > 1
                or follow_module.aerodynamics_utils.is_tank_flying(ent)):
            if getattr(camera_arm, _YAW_ATTR, None) is not None:
                setattr(camera_arm, _YAW_ATTR, None)
            return None

        camera_utils = follow_module.camera_utils
        speed = camera_utils.cal_tank_speed_depend_on_camera_dir(ent)
        reset_time_tmp = camera_arm.reset_time
        camera_arm.reset_time += dt
        if camera_arm.reset_time <= 0:
            if reset_time_tmp > 0:
                camera_arm.is_restoring = True
            dst_dir = ent.forward
            if not dst_dir.is_zero:
                dst_yaw = follow_module.share_func.dir2radian(dst_dir)
                dst_yaw = _contact_follow_yaw(
                    ent, camera_arm, dst_yaw, dt)
                camera_arm.stable_yaw = camera_utils.intrp_camera_yaw(
                    ent, dt, speed
                    * follow_module.info_config.CAMERA_FOLLOWING_SPEED,
                    dst_yaw)
            camera_arm.stable_pitch = camera_utils.intrp_camera_pitch(
                ent, dt, speed)

            math3d = follow_module.math3d
            rotate_dst_dir = math3d.vector2(0, 0)
            rotate_offset = math3d.vector2(
                camera_arm.yaw_offset, camera_arm.pitch_offset)
            rotate_dir = rotate_offset - rotate_dst_dir
            if not rotate_dir.is_zero:
                follow_module._intrp_camera_rotate_offset(
                    ent, dt, speed,
                    rotate_dst_dir.x, rotate_dst_dir.y)
                return None
        else:
            setattr(camera_arm, _YAW_ATTR, None)
            math3d = follow_module.math3d
            euler = math3d.vector(
                0, math.atan2(
                    ent.right.x, ent.right.z), 0)
            mtx = math3d.euler_to_matrix(euler)
            dst_yaw = math3d.matrix_to_euler(
                camera_arm.relative_yaw_point_trans * mtx).y
            camera_arm.stable_yaw = camera_utils.intrp_camera_yaw(
                ent, dt, speed
                * follow_module.info_config.CAMERA_MODIFIED_SPEED, dst_yaw)
        return None

    setattr(tick_each, _HOOK_MARK, True)
    return tick_each


def install():
    """Mount collision smoothing hooks in the already-loadable camera modules."""
    from xgame.system import camera as camera_module
    from xgame.system import tank_camera_follow as follow_module

    current_tick = getattr(camera_module, "tick_each", None)
    if getattr(current_tick, _HOOK_MARK, False) is not True:
        camera_module.tick_each = _make_camera_tick(camera_module)

    # The original after_tank_update and its registered callback both call this.
    _wrap_adjust_camera(camera_module)

    current_follow = getattr(follow_module, "tick_each", None)
    if getattr(current_follow, _HOOK_MARK, False) is not True:
        follow_module.tick_each = _make_follow_tick(follow_module)
