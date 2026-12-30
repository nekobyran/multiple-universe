# -*- coding: utf-8 -*-
"""Original-client input and room-state bridge for rotary blocks.

Block positions in a skill plan are the original blueprint grid positions.
The room owns the moving pose; this module never saves it into the blueprint.
"""

from __future__ import unicode_literals

import math
import time

CAPABILITY = "astracraft.rotary"
PROTOCOL = 1
AXIS_TYPE = 61001
ROTARY_TYPES = (61001, 61002, 61003)

_BLUEPRINTS = {}
_ROTARY_BLOCKS = {}
_STATES = {}
_HELD = set()
_PANELS = {}
_INSTALLED = False
_CAPABILITY_CONFIRMED = False
_ENABLED = True


def _point(value):
    if isinstance(value, dict):
        return (value["x"], value["y"], value["z"])
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return (value.x, value.y, value.z)


def _bindings(blueprint):
    axes = set(tuple(row["pos"]) for row in blueprint.get("plan", ())
               if row.get("type") == AXIS_TYPE)
    result = {}
    for row in blueprint.get("skill_plan", ()):
        if any(_point(point) in axes for point in row.get("block_positions", ())):
            result[int(row["index"])] = row
    return result


def _native_tank(blueprint):
    """The native skill component can only handle entities with a skill."""
    axes = set(tuple(row["pos"]) for row in blueprint.get("plan", ())
               if row.get("type") == AXIS_TYPE)
    if not axes:
        return blueprint
    native = []
    for row in blueprint.get("skill_plan", ()):
        previous = row.get("block_positions", ())
        points = [point for point in previous if _point(point) not in axes]
        if len(points) == len(previous):
            native.append(row)
        elif points:
            native.append(dict(row, block_positions=points))
    return dict(blueprint, skill_plan=native)


def _hero_id():
    from xgame import entity
    hero = getattr(entity, "tank_hero", None)
    return getattr(hero, "id", None)


def _hero_bindings():
    return _BLUEPRINTS.get(_hero_id(), {}) if _ENABLED else {}


def _notify(message):
    import local_private_features
    local_private_features._notify(message)


def _send_button(index, pressed):
    import local_private_features
    return local_private_features._send(
        "rotary_input", fields={"button": int(index), "pressed": bool(pressed)})


def _press(panel, index):
    if index not in _hero_bindings():
        return False
    if getattr(panel, "disable", False) or getattr(panel, "updating_skill_btns", False):
        return False
    if not _CAPABILITY_CONFIRMED:
        _notify("房间尚未确认转轴协议")
        return False
    key = (id(panel), index)
    if key in _HELD:
        return True
    if not _send_button(index, True):
        return False
    _HELD.add(key)
    return True


def _release(panel, index):
    key = (id(panel), index)
    if key not in _HELD:
        return
    _HELD.remove(key)
    _send_button(index, False)


def _release_panel(panel):
    for panel_id, index in list(_HELD):
        if panel_id == id(panel):
            _release(panel, index)


def _release_all():
    for panel_id, index in list(_HELD):
        _HELD.remove((panel_id, index))
        _send_button(index, False)


def _finite_vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        raise ValueError("invalid rotary vector")
    result = tuple(float(part) for part in value)
    if any(math.isnan(part) or math.isinf(part) for part in result):
        raise ValueError("non-finite rotary vector")
    return result


def _axis_angle(axis, now):
    if not axis["moving"]:
        return axis["angle_rad"]
    elapsed = max(0.0, now - axis["received_at"])
    advance = min(elapsed, 0.5) * math.pi / 2.0
    correction = axis.get("correction", 0.0) * max(0.0, 1.0 - elapsed / 0.1)
    return axis["angle_rad"] + advance + correction


def render_pose(state, block, now=None):
    """Interpolate one whole driven group from its immutable grid coordinates."""
    driver = block.get("driver_initial")
    if driver is None:
        return block
    axis = next((item for item in state["axes"] if item["initial"] == driver), None)
    if axis is None or axis.get("axis") is None:
        return block
    import local_rotary
    angle = _axis_angle(axis, time.time() if now is None else now)
    position, rotation = local_rotary.pose(block["initial"], axis["initial"],
                                          axis["axis"], angle)
    return {"initial": block["initial"], "position": position,
            "delta_rotation": rotation, "driver_initial": driver}


def accept_state(event):
    """Record an ordered, full authoritative state for one room vehicle."""
    if event.get("protocol") != PROTOCOL:
        _notify("当前房间的转轴协议与客户端不兼容")
        return False
    try:
        tank_id = int(event["tank_guid"])
        tick = int(event["server_tick_ms"])
        axes = []
        for axis in event["axes"]:
            angle = float(axis["angle_rad"])
            if math.isnan(angle) or math.isinf(angle):
                raise ValueError("non-finite rotary angle")
            direction = axis.get("axis")
            axes.append({"initial": _finite_vector(axis["initial"], 3),
                         "axis": _finite_vector(direction, 3) if direction is not None else None,
                         "angle_rad": angle, "moving": bool(axis["moving"])})
        blocks = []
        for block in event["blocks"]:
            driver = block.get("driver_initial")
            blocks.append({"initial": _finite_vector(block["initial"], 3),
                           "position": _finite_vector(block["position"], 3),
                           "delta_rotation": _finite_vector(block["delta_rotation"], 4),
                           "driver_initial": _finite_vector(driver, 3) if driver is not None else None})
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as error:
        print("[rotary-play] invalid room state: %s" % error)
        _notify("服务器返回的转轴状态无效")
        return False
    previous = _STATES.get(tank_id)
    if previous is not None and tick < previous["server_tick_ms"]:
        return False
    now = time.time()
    old_axes = dict((axis["initial"], axis) for axis in previous["axes"]) if previous else {}
    for axis in axes:
        old = old_axes.get(axis["initial"])
        if (axis["moving"] and old is not None and old["moving"] and
                old.get("axis") == axis.get("axis")):
            predicted = _axis_angle(old, now)
            axis["correction"] = (predicted - axis["angle_rad"] + math.pi) % (2 * math.pi) - math.pi
        axis["received_at"] = now
    _STATES[tank_id] = {"tank_guid": tank_id, "server_tick_ms": tick,
                        "axes": axes, "blocks": blocks}
    if event.get("error"):
        _notify("转轴不可用，%s" % event["error"])
    return True


def room_state(tank_id):
    """Return the last full room snapshot, including after a reconnect."""
    return _STATES.get(int(tank_id))


def _event_hook():
    import local_private_features
    original = local_private_features._handle_event
    if getattr(original, "_rotary_play_wrapped", False):
        return

    def handle(event):
        global _CAPABILITY_CONFIRMED, _ENABLED
        if hasattr(event, "get") and event.get("event") == "rotary_state":
            return accept_state(event)
        if hasattr(event, "get") and event.get("event") == "rotary_capabilities":
            _ENABLED = event.get("enabled", True)
            if not _ENABLED:
                _CAPABILITY_CONFIRMED = False
                _release_all()
                _STATES.clear()
                if _selected_blueprint_has_rotary():
                    _notify("服务器已关闭转轴模组，请选择不含转轴的蓝图")
                return True
            _CAPABILITY_CONFIRMED = (event.get("protocol") == PROTOCOL and
                                     event.get("compatible") is True)
            if not _CAPABILITY_CONFIRMED:
                _notify("当前房间的转轴协议与客户端不兼容")
            else:
                local_private_features._send("rotary_snapshot_get", quiet=True)
            return _CAPABILITY_CONFIRMED
        return original(event)

    handle._rotary_play_wrapped = True
    local_private_features._handle_event = handle


def _selected_blueprint_has_rotary():
    from xgame import module
    garage = getattr(module, "garage", None)
    blueprint = garage.get_cur_blueprint() if garage is not None else None
    if blueprint is None:
        return False
    return any(row.get("type") in ROTARY_TYPES
               for row in blueprint.get("plan", ()))


def _install_room_hook():
    import local_online_rooms
    original = local_online_rooms.Browser.call
    if getattr(original, "_rotary_play_wrapped", False):
        return

    def call(browser, payload, done, endpoint=None):
        operation = payload.get("op")
        if operation in ("create", "join", "reconnect"):
            payload = dict(payload)
            capabilities = dict(payload.get("capabilities") or {})
            capabilities[CAPABILITY] = PROTOCOL
            payload["capabilities"] = capabilities
            if operation == "create" and _selected_blueprint_has_rotary():
                required = dict(payload.get("required_capabilities") or {})
                required.setdefault(CAPABILITY, PROTOCOL)
                payload["required_capabilities"] = required
        return original(browser, payload, done, endpoint)

    call._rotary_play_wrapped = True
    local_online_rooms.Browser.call = call


def _remove_buttons(panel):
    import local_skill_groups
    entry = _PANELS.pop(id(panel), None)
    if entry is None:
        return
    for index, button in entry["buttons"].items():
        _release(panel, index)
        local_skill_groups._remove(button)


def _touch_handler(panel, index):
    import ccui

    def touch(widget, event):
        if event == ccui.WIDGET_TOUCHEVENTTYPE_BEGAN:
            _press(panel, index)
        elif event in (ccui.WIDGET_TOUCHEVENTTYPE_ENDED,
                       ccui.WIDGET_TOUCHEVENTTYPE_CANCELED):
            _release(panel, index)
    return touch


def _refresh_panel(panel):
    import local_skill_groups
    handlers = getattr(panel, "skill_handler_dict", {}) or {}
    parent = getattr(panel, "_btn", None) or panel._frame.get_widget()
    default_x, default_y = local_skill_groups._default_position(panel)
    entry = _PANELS.get(id(panel))
    if entry is None or entry["panel"] is not panel:
        entry = {"panel": panel, "buttons": {}, "layout": {}, "callbacks": {}}
        _PANELS[id(panel)] = entry
    buttons, layout = entry["buttons"], entry["layout"]
    missing = [(index, row) for index, row in sorted(_hero_bindings().items())
               if index not in handlers]
    wanted = set(index for index, _ in missing)
    for index in set(buttons) - wanted:
        _release(panel, index)
        local_skill_groups._remove(buttons.pop(index))
        entry["callbacks"].pop(index)
        layout.pop(index)
    for offset, (index, row) in enumerate(missing):
        props = row.get("btn_props") or ()
        if len(props) >= 2:
            x, y = float(props[0]), float(props[1])
        else:
            x, y = default_x, default_y - 54 * (offset + 1)
        if index in buttons:
            if layout[index] != (x, y):
                buttons[index].setPosition(x, y)
                layout[index] = (x, y)
            continue

        touch = _touch_handler(panel, index)
        entry["callbacks"][index] = touch
        buttons[index] = local_skill_groups._new_button(
            parent, "转轴%d" % (index + 1), touch, x, y, 90, 48, 18)
        layout[index] = (x, y)


def _wrap_panel_method(cls, name, cleanup=False):
    original = getattr(cls, name)
    if getattr(original, "_rotary_play_wrapped", False):
        return

    def wrapper(panel, *args, **kwargs):
        if cleanup:
            _release_panel(panel)
            if name == "on_destroy":
                _remove_buttons(panel)
        result = original(panel, *args, **kwargs)
        if not cleanup:
            try:
                _refresh_panel(panel)
            except Exception as error:
                print("[rotary-play] skill button setup failed: %s" % error)
                _notify("转轴技能按钮无法加载")
        return result

    wrapper._rotary_play_wrapped = True
    setattr(cls, name, wrapper)


def _wrap_handler(cls, name, pressed):
    original = cls.__dict__.get(name)
    if original is None or getattr(original, "_rotary_play_wrapped", False):
        return

    def wrapper(handler, *args, **kwargs):
        if not _hero_bindings():
            return original(handler, *args, **kwargs)
        panel = handler._panel
        index = int(handler._button_idx)
        if not pressed:
            _release(panel, index)
        result = original(handler, *args, **kwargs)
        if pressed and result is not False:
            _press(panel, index)
        return result

    wrapper._rotary_play_wrapped = True
    setattr(cls, name, wrapper)


def _install_input_hooks():
    from xgame.basis import skill_button_handle
    from xgame.panel.main import input_mobile_right_panel
    for cls in (skill_button_handle.ButtonTouchHandler,
                skill_button_handle.RockerViewTouchHandler,
                skill_button_handle.RockerTouchHandler,
                skill_button_handle.AmmunitionTouchHandler):
        for name, pressed in (("on_panel_touch_start", True),
                              ("on_panel_touch_end", False),
                              ("on_use_touch_start", True),
                              ("on_use_touch_end", False)):
            _wrap_handler(cls, name, pressed)
    panel = input_mobile_right_panel.Panel
    for name in ("loaded", "on_enter_scene", "update_skill_btn",
                 "on_tank_update", "refresh_panel"):
        _wrap_panel_method(panel, name)
    for name in ("on_hide", "on_destroy"):
        _wrap_panel_method(panel, name, cleanup=True)


def _install_receive_hooks():
    from net import game_server_call_func as game_call
    import local_gameplay
    original = game_call.c_update_tank
    if not getattr(original, "_rotary_play_wrapped", False):
        def update(player_id, source, blueprint, mass, mass_center, inertia_tensor):
            import local_rotary_play_pose
            if player_id == _hero_id():
                _release_all()
            try:
                local_rotary_play_pose.clear_vehicle(player_id)
            except Exception as error:
                print("[rotary-play] vehicle cleanup failed: %s" % error)
                _notify("转轴方块清理失败")
            _STATES.pop(player_id, None)
            _BLUEPRINTS[player_id] = _bindings(blueprint)
            _ROTARY_BLOCKS[player_id] = dict(
                (tuple(row["pos"]), row["type"]) for row in blueprint.get("plan", ())
                if row.get("type") in ROTARY_TYPES)
            result = original(player_id, source, _native_tank(blueprint), mass, mass_center,
                              inertia_tensor)
            if _CAPABILITY_CONFIRMED:
                import local_private_features
                local_private_features._send("rotary_snapshot_get", quiet=True)
            return result
        update._rotary_play_wrapped = True
        update._astracraft_local_gameplay_wrapped = True
        game_call.c_update_tank = update
        local_gameplay._RECEIVE_WRAPPERS["c_update_tank"] = update
    original_enter = game_call.c_enter_scene
    if not getattr(original_enter, "_rotary_play_wrapped", False):
        def enter(*args, **kwargs):
            global _CAPABILITY_CONFIRMED
            import local_rotary_play_pose
            _release_all()
            try:
                local_rotary_play_pose.clear()
            except Exception as error:
                print("[rotary-play] scene cleanup failed: %s" % error)
                _notify("转轴方块清理失败")
            _BLUEPRINTS.clear()
            _ROTARY_BLOCKS.clear()
            _STATES.clear()
            _CAPABILITY_CONFIRMED = False
            result = original_enter(*args, **kwargs)
            import local_private_features
            if local_private_features._is_private_endpoint():
                local_private_features._send(
                    "rotary_capabilities", quiet=True, fields={"protocol": PROTOCOL})
            return result
        enter._rotary_play_wrapped = True
        enter._astracraft_local_gameplay_wrapped = True
        game_call.c_enter_scene = enter
        local_gameplay._RECEIVE_WRAPPERS["c_enter_scene"] = enter


def install(namespace):
    """Install after the original client has loaded its private hooks."""
    global _INSTALLED
    if _INSTALLED:
        return
    import local_gameplay
    import local_rotary_play_pose
    _event_hook()
    _install_room_hook()
    _install_input_hooks()
    local_rotary_play_pose.install()
    original = local_gameplay._install_receive_hooks

    def install_receive_hooks():
        original()
        _install_receive_hooks()

    local_gameplay._install_receive_hooks = install_receive_hooks
    _INSTALLED = True
