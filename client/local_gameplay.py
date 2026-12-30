# -*- coding: utf-8 -*-
"""Private-server default skill-plan bridge for the original client.

The hooks are active only for a negative local server id. A 45
``private_server_starter_skill_plan`` marker authorizes the matching starter
blueprint id; the client still requires a local ``entity.tank_hero`` and an
empty skill plan. Generation reuses the native component initializer.
"""

from __future__ import unicode_literals

import json

try:
    _INTEGER_TYPES = (int, long)
except NameError:
    _INTEGER_TYPES = (int,)

_ALLOWED_BLUEPRINTS = (401,)
_CURRENT_SCENE_ID = None
_SCENE_MARKERS = {}
_PENDING_MARKERS = {}
_CONSUMED_NONCES = set()
_DEFAULT_PLANS = {}
_UPDATE_CONTEXT = None

_INIT_GAME_ORIGINAL = None
_INIT_GAME_WRAPPER = None
_RECEIVE_WRAPPERS = {}
_COMPONENT_WRAPPER = None


def reset_state():
    """Clear scene authorization and consumed nonces between game sessions."""
    global _CURRENT_SCENE_ID, _UPDATE_CONTEXT
    _CURRENT_SCENE_ID = None
    _UPDATE_CONTEXT = None
    _SCENE_MARKERS.clear()
    _PENDING_MARKERS.clear()
    _CONSUMED_NONCES.clear()
    _DEFAULT_PLANS.clear()
    import local_damage_witness
    local_damage_witness.reset()


def _is_custom_endpoint():
    import local_identity
    return local_identity._on_custom_endpoint()


def _blueprint_id(value):
    if not isinstance(value, dict):
        return None
    blueprint_id = value.get("id")
    if (isinstance(blueprint_id, bool)
            or not isinstance(blueprint_id, _INTEGER_TYPES)):
        return None
    return int(blueprint_id)


def _empty_plan(value):
    return isinstance(value, (list, tuple)) and len(value) == 0


def _scene_marker(scene_party_config):
    try:
        party = json.loads(scene_party_config)
    except (TypeError, ValueError):
        return None
    if not isinstance(party, dict):
        return None
    marker = party.get("private_server_starter_skill_plan")
    if not isinstance(marker, dict):
        return None
    blueprint_id = marker.get("blueprint_id")
    if (isinstance(blueprint_id, bool)
            or not isinstance(blueprint_id, _INTEGER_TYPES)):
        return None
    blueprint_id = int(blueprint_id)
    if blueprint_id not in _ALLOWED_BLUEPRINTS:
        return None
    return blueprint_id


def _remember_scene(scene_id, scene_party_config):
    global _CURRENT_SCENE_ID
    if not _is_custom_endpoint():
        return
    scene_id = int(scene_id)
    if scene_id != _CURRENT_SCENE_ID:
        _CURRENT_SCENE_ID = scene_id
        _PENDING_MARKERS.clear()
    marker = _scene_marker(scene_party_config)
    if marker is None or scene_id in _SCENE_MARKERS:
        return
    _SCENE_MARKERS[scene_id] = marker
    _PENDING_MARKERS[scene_id] = marker


def _generation_context(player_id, blueprint_data):
    if not _is_custom_endpoint() or _CURRENT_SCENE_ID is None:
        return None
    marker = _PENDING_MARKERS.get(_CURRENT_SCENE_ID)
    blueprint_id = _blueprint_id(blueprint_data)
    if marker is None or blueprint_id != marker:
        return None
    if not _empty_plan(blueprint_data.get("skill_plan")):
        return None

    from xgame import entity
    hero = getattr(entity, "tank_hero", None)
    if hero is None:
        return None
    hero_guid = getattr(hero, "id", None)
    if hero_guid != player_id:
        return None
    nonce = (_CURRENT_SCENE_ID, hero_guid)
    if nonce in _CONSUMED_NONCES:
        cached = _DEFAULT_PLANS.get(nonce)
        if cached is None:
            return None
        return {"replay_plan": cached}
    return {
        "initialize": True,
        "scene_id": _CURRENT_SCENE_ID,
        "hero": hero,
        "hero_guid": hero_guid,
        "nonce": nonce,
        "done": False,
    }


def _discard_stale_plan(player_id, blueprint_data):
    if not _is_custom_endpoint() or _CURRENT_SCENE_ID is None:
        return
    nonce = (_CURRENT_SCENE_ID, player_id)
    if nonce not in _CONSUMED_NONCES:
        return
    marker = _PENDING_MARKERS.get(_CURRENT_SCENE_ID)
    if (marker is not None and _blueprint_id(blueprint_data) == marker
            and _empty_plan(blueprint_data.get("skill_plan"))):
        return
    _DEFAULT_PLANS.pop(nonce, None)


def _native_replay_plan(skill_plan):
    import math3d
    result = []
    for button in skill_plan:
        replay = dict(button)
        replay["block_positions"] = [
            math3d.vector(position[0], position[1], position[2])
            for position in button.get("block_positions", ())
        ]
        result.append(replay)
    return result


def _wrap_c_enter_scene(original):
    def c_enter_scene(scene_id, match_type, init_time, x, z, direction, is_login,
                      start_real_timestamp, start_game_hour, random_weather,
                      scene_party_config, season_id):
        _remember_scene(scene_id, scene_party_config)
        if _is_custom_endpoint():
            import local_lobby
            import local_lobby_display
            import local_lobby_avatar
            import local_lobby_hud
            local_lobby_hud.leave()
            local_lobby_avatar.leave()
            local_lobby_display.enter(scene_party_config)
            local_lobby_avatar.enter(scene_party_config)
            local_lobby_hud.enter(scene_party_config)
            local_lobby.startup_scene_entered(scene_party_config)
        return original(
            scene_id, match_type, init_time, x, z, direction, is_login,
            start_real_timestamp, start_game_hour, random_weather,
            scene_party_config, season_id)

    c_enter_scene._astracraft_local_gameplay_wrapped = True
    return c_enter_scene


def _wrap_match_clear(original):
    def c_matching_clear(*args, **kwargs):
        result = original(*args, **kwargs)
        if _is_custom_endpoint():
            import local_lobby
            import local_lobby_hud
            local_lobby.startup_failed()
            local_lobby_hud.match_cleared()
        return result

    c_matching_clear._astracraft_local_gameplay_wrapped = True
    return c_matching_clear


def _wrap_match_interrupt(original):
    def c_matching_interrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        if _is_custom_endpoint():
            import local_lobby
            import local_lobby_hud
            local_lobby.startup_failed()
            local_lobby_hud.match_cleared("匹配已中断，请离开光圈后重试")
        return result

    c_matching_interrupt._astracraft_local_gameplay_wrapped = True
    return c_matching_interrupt


def _wrap_c_update_tank(original):
    def c_update_tank(player_id, source, blueprint_data, mass, mass_center,
                      inertia_tensor):
        global _UPDATE_CONTEXT
        context = _generation_context(player_id, blueprint_data)
        if context is None:
            _discard_stale_plan(player_id, blueprint_data)
            return original(
                player_id, source, blueprint_data, mass, mass_center,
                inertia_tensor)
        if "replay_plan" in context:
            replay = dict(blueprint_data)
            replay["skill_plan"] = _native_replay_plan(context["replay_plan"])
            return original(
                player_id, source, replay, mass, mass_center, inertia_tensor)
        _install_component_hook()
        _UPDATE_CONTEXT = context
        try:
            return original(
                player_id, source, blueprint_data, mass, mass_center,
                inertia_tensor)
        finally:
            _UPDATE_CONTEXT = None

    c_update_tank._astracraft_local_gameplay_wrapped = True
    return c_update_tank


def _install_receive_hooks():
    from net import game_server_call_func as game_call
    for name, wrap in (
            ("c_enter_scene", _wrap_c_enter_scene),
            ("c_update_tank", _wrap_c_update_tank),
            ("c_matching_clear", _wrap_match_clear),
            ("c_matching_interrupt", _wrap_match_interrupt)):
        current = getattr(game_call, name)
        wrapper = _RECEIVE_WRAPPERS.get(name)
        if wrapper is None:
            wrapper = wrap(current)
            _RECEIVE_WRAPPERS[name] = wrapper
        elif current is not wrapper:
            if not getattr(current, "_astracraft_local_gameplay_wrapped", False):
                wrapper = wrap(current)
                _RECEIVE_WRAPPERS[name] = wrapper
        setattr(game_call, name, wrapper)
    import local_damage_witness
    local_damage_witness.install(game_call)
    import local_party_sync
    local_party_sync.install(game_call)


def _ensure_editor_module():
    """The packed client never binds ``module.editor`` but the native default
    skill generator reads ``module.editor.cur_skill_plan_edit_mode``. Provide
    the attribute so the default skill plan can be generated."""
    from xgame.component import component_button_plan

    owner = getattr(component_button_plan, "module", None)
    if owner is None or getattr(owner, "editor", None) is not None:
        return

    class _EditorShim(object):
        cur_skill_plan_edit_mode = 0

    owner.editor = _EditorShim()


def _install_component_hook():
    global _COMPONENT_WRAPPER
    if _COMPONENT_WRAPPER is not None:
        return
    from xgame.component import component_button_plan

    component = component_button_plan.Component
    original_update = component.update_skill_plan
    original_initialize = component.initialize_default_skill_plan
    original_serialize = component.serialize_skill_plan

    def update_skill_plan(self, skill_plan, on_block_remove=False):
        result = original_update(self, skill_plan, on_block_remove)
        context = _UPDATE_CONTEXT
        if (context is not None and not context["done"]
                and self.owner is context["hero"]
                and _empty_plan(skill_plan)):
            context["done"] = True
            _ensure_editor_module()
            original_initialize(self)
            _DEFAULT_PLANS[context["nonce"]] = original_serialize(self)
            _CONSUMED_NONCES.add(context["nonce"])
        return result

    update_skill_plan._astracraft_local_gameplay_wrapped = True
    component.update_skill_plan = update_skill_plan
    _COMPONENT_WRAPPER = update_skill_plan


def _install_save_hook():
    import client2game
    current = client2game.s_save_blueprint
    if getattr(current, "_astracraft_local_gameplay_wrapped", False):
        return

    def s_save_blueprint(blueprints, is_save_other, from_guid, use_mould_id):
        _consume_pending_save(blueprints)
        return current(blueprints, is_save_other, from_guid, use_mould_id)

    s_save_blueprint._astracraft_local_gameplay_wrapped = True
    client2game.s_save_blueprint = s_save_blueprint


def _consume_pending_save(blueprints):
    if not _is_custom_endpoint() or _CURRENT_SCENE_ID is None:
        return
    marker = _PENDING_MARKERS.get(_CURRENT_SCENE_ID)
    if marker is None or _blueprint_id(blueprints) != marker:
        return
    if not _empty_plan(blueprints.get("skill_plan")):
        return
    scene_id = _CURRENT_SCENE_ID
    del _PENDING_MARKERS[scene_id]
    for nonce in list(_DEFAULT_PLANS):
        if nonce[0] == scene_id:
            del _DEFAULT_PLANS[nonce]


def install(namespace):
    """Wrap the published net_mgr init_game without importing net_mgr."""
    global _INIT_GAME_ORIGINAL, _INIT_GAME_WRAPPER
    current = namespace["init_game"]
    if current is _INIT_GAME_WRAPPER:
        return
    _INIT_GAME_ORIGINAL = current

    def init_game(*args, **kwargs):
        import local_lobby
        import local_lobby_members
        local_lobby.reset_startup()
        try:
            local_lobby_members.install_room_panels()
        except Exception as error:
            print("[local-gameplay] room member panel unavailable: %s" % error)
        _install_receive_hooks()
        result = _INIT_GAME_ORIGINAL(*args, **kwargs)
        _install_save_hook()
        try:
            import client2game
            import local_rotary_editor_ui
            local_rotary_editor_ui.install_save_hooks(client2game)
        except Exception as error:
            print("[local-rotary] save hooks unavailable: %s" % error)
        return result

    init_game._astracraft_local_gameplay_wrapped = True
    _INIT_GAME_WRAPPER = init_game
    namespace["init_game"] = init_game
