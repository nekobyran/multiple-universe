# -*- coding: utf-8 -*-
"""Sample locally simulated vehicles once per entity and simulation frame."""


def install():
    from xgame.system import client_state_sync as sync
    import local_identity
    import sys

    original = sync.tick_each
    if getattr(original, "_local_vehicle_sync", False):
        return
    samples = [None, set()]

    def tick_each(ent, dt):
        if not local_identity._on_custom_endpoint():
            return original(ent, dt)
        avatar = getattr(sys.modules.get("local_lobby_avatar"), "_ACTIVE", None)
        if avatar is not None and avatar.hero is ent:
            # The walking avatar already publishes its own pose.
            return
        body = getattr(ent, "col_tank", None)
        if body is None or body.kinematic or not body.local_run:
            return
        if not body.enable_client_sync and ent is not sync.entity.tank_hero:
            return
        scene = ent.get_scene()
        physics = getattr(scene, "scene_col", None)
        if physics is None:
            return
        frame = physics.get_frame_cnt()
        if not frame:
            return
        sample = (id(scene), frame)
        if samples[0] != sample:
            samples[0] = sample
            samples[1].clear()
        if ent.id in samples[1]:
            return
        pos = body.position
        rot = sync.math3d.matrix_to_rotation(body.rotation_matrix)
        linear = body.linear_velocity
        angular = body.angular_velocity
        valid = sync.combat_utils.check_vector
        if not (valid(pos) and sync.combat_utils.check_rot(rot)
                and valid(linear) and valid(angular)):
            return
        sync.client2game.s_sync_client_physics(
            frame, pos, rot, linear, angular, int(body.grounded), 0)
        samples[1].add(ent.id)

    tick_each._local_vehicle_sync = True
    sync.tick_each = tick_each
