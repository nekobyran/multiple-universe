# -*- coding: utf-8 -*-
"""Private-client graphics extras on top of the original 画质 panel.

* Adds 144帧 and 无限帧 choices next to the original 30/60 checkboxes.
* Restores the hidden Android 动态光照 switch with working HDR/Bloom slots.
* Adds 高质光影: 2048 cascade shadow maps with PCF through engine APIs.
* Starts at native resolution with FXAA and adjusts render scale from rendered frames.

Python 2.7 compatible; every hook is wrapped so a failure only logs.
"""

from __future__ import unicode_literals

import game3d
import common.configuration as configuration
import time

SECTION = "local-graphics"
KEY = "frame_cap"
ENHANCED_KEY = "enhanced_light"
NATIVE_KEY = "native_resolution"
NO_OVERRIDE = -1
UNLIMITED = 0
FPS_144 = 144
CHECKBOX = "PanelDetail3/CheckBox%d"
SHADOW_ROW = "PanelDetail4"
HDR_ROW = "PanelDetail5"
ENHANCED_ROW = "LocalEnhancedLight"
SHADOW_QUALITY_ENHANCED = 3
SHADOW_WIDTH_ENHANCED = 1.0 / 2048.0
PCF_LEVEL_ENHANCED = 3
RESTORE_DELAY = 1.5
ADAPTIVE_MIN_SCALE = 700
ADAPTIVE_MAX_SCALE = 1000
ADAPTIVE_START_SCALE = 1000
ADAPTIVE_DOWN_STEP = 100
ADAPTIVE_UP_STEP = 50
ADAPTIVE_SAMPLE_SECONDS = 1.0
ADAPTIVE_WARMUP_SECONDS = 1.5
ADAPTIVE_SLOW_RATIO = 0.90
ADAPTIVE_SEVERE_RATIO = 0.85
ADAPTIVE_FAST_RATIO = 0.97

_APPLYING = []
_SHADOW_STATE = {"light": None, "quality": None, "width": None}
_FXAA_FORCED = [False]
_PENDING_RESTORE = [False]
_RESTORE_TIMER = [None]
_RUNTIME = [False]
_ADAPTIVE_ACTIVE = [False]
_RESOLUTION_APPLYING = [False]
_LAST_RESOLUTION_APPLY = [0.0]
_ADAPTIVE = {
    "generation": 0,
    "scale": ADAPTIVE_START_SCALE,
    "started": 0.0,
    "last_time": None,
    "last_frame": None,
    "low": 0,
    "high": 0,
    "timer": None,
}


def _log(text):
    try:
        print("[local-gfx] " + text)
    except Exception:
        pass


def _stored():
    try:
        return int(configuration.get_int(KEY, SECTION, NO_OVERRIDE))
    except Exception:
        return NO_OVERRIDE


def _store(value):
    try:
        configuration.set_key_value(KEY, str(int(value)), SECTION)
        configuration.save()
    except Exception as exc:  # noqa: BLE001
        _log("store failed: %r" % (exc,))


def _stored_flag(key, default=0):
    try:
        return int(configuration.get_int(key, SECTION, default))
    except Exception:
        return default


def _store_flag(key, value):
    try:
        configuration.set_key_value(key, "1" if value else "0", SECTION)
        configuration.save()
    except Exception as exc:  # noqa: BLE001
        _log("store %s failed: %r" % (key, exc))


def _engine_str(value):
    """Engine (Py2) wants a UTF-8 byte ``str`` for text widgets."""
    try:
        if isinstance(value, unicode):
            return value.encode("utf-8")
    except NameError:
        pass
    return value


def _engine():
    return game3d.get_platform()


def _apply(value):
    if value == NO_OVERRIDE:
        return
    if _APPLYING:
        return
    _APPLYING.append(True)
    try:
        engine = _engine()
        rate = -1 if value == UNLIMITED else int(value)
        _log("apply cap=%r rate=%r platform_api=%r game3d_api=%r" % (
            value, rate,
            [name for name in dir(engine)
             if "frame" in name.lower() or "vsync" in name.lower()
             or "fps" in name.lower()],
            [name for name in dir(game3d)
             if "frame" in name.lower() or "vsync" in name.lower()
             or "fps" in name.lower()]))
        interval = 0 if value == UNLIMITED else 1.0 / float(value)
        interval_setter = getattr(engine, "set_frame_interval", None)
        if interval_setter is not None:
            try:
                interval_setter(interval)
                _log("platform.set_frame_interval(%r) ok" % (interval,))
            except Exception as exc:  # noqa: BLE001
                _log("platform.set_frame_interval(%r) failed %r" % (interval, exc))
        for target, source in ((game3d, "game3d"), (engine, "platform")):
            for name in ("set_frame_rate", "set_target_frame_rate", "set_max_frame_rate"):
                setter = getattr(target, name, None)
                if setter is None:
                    continue
                try:
                    setter(rate)
                    _log("%s.%s(%r) ok" % (source, name, rate))
                except Exception as exc:  # noqa: BLE001
                    _log("%s.%s(%r) failed %r" % (source, name, rate, exc))
        if value == UNLIMITED:
            setter = getattr(game3d, "set_render_interval", None)
            if setter is not None:
                try:
                    setter(0.0)
                    _log("game3d.set_render_interval(0.0) ok")
                except Exception as exc:  # noqa: BLE001
                    _log("game3d.set_render_interval(0.0) failed %r" % (exc,))
        for name in ("set_vsync_count", "set_vsync", "set_v_sync"):
            setter = getattr(engine, name, None)
            if setter is None:
                continue
            try:
                setter(0)
                _log("%s(0) ok" % (name,))
            except Exception as exc:  # noqa: BLE001
                _log("%s(0) failed %r" % (name, exc))
    finally:
        _APPLYING[:] = []


def _position(widget):
    position = widget.get_position()
    return position.x, position.y


LABEL_PATHS = ("Text", "BtnNormal/Text", "BtnPress/Text", "BtnDisable/Text")
STATE_NODES = ("BtnNormal", "BtnPress", "BtnDisable")


def _set_label(node, label):
    text = _engine_str(label)
    done = 0
    for path in LABEL_PATHS:
        raw = None
        try:
            raw = node.get_widget_cocos(path)
        except Exception:
            raw = None
        if raw is None:
            continue
        setter = getattr(raw, "setString", None)
        if setter is None:
            continue
        try:
            setter(text)
            done += 1
        except Exception as exc:  # noqa: BLE001
            _log("cocos %r setString failed %r" % (path, exc))
    if done:
        return True
    try:
        kids = list(node.get_children() or [])
    except Exception:
        kids = []
    for kid in kids:
        if "Text" not in type(kid).__name__:
            continue
        try:
            kid.set_string(text)
            return True
        except Exception:
            continue
    names = []
    for kid in kids:
        try:
            names.append(kid.get_widget_name())
        except Exception:
            continue
    _log("label missing kids=%r" % (names,))
    return False


def _set_visual(node, selected):
    normal = press = disable = None
    try:
        normal = node.get_widget_cocos(STATE_NODES[0])
        press = node.get_widget_cocos(STATE_NODES[1])
        disable = node.get_widget_cocos(STATE_NODES[2])
    except Exception:
        pass
    if normal is not None and press is not None:
        try:
            normal.setVisible(not selected)
            press.setVisible(bool(selected))
            if disable is not None:
                disable.setVisible(False)
            return True
        except Exception:
            pass
    raw = None
    getter = getattr(node, "get_widget", None)
    if getter is not None:
        try:
            raw = getter()
        except Exception:
            raw = None
    setter = getattr(raw, "setSelected", None) if raw is not None else None
    if setter is None:
        return False
    try:
        setter(bool(selected))
        return True
    except Exception:
        return False


def _clone_checkbox(panel, row, base, slot, label, offset):
    node = base.clone(panel)
    x, y = _position(base)
    try:
        node.set_position(x + offset, y)
    except Exception as exc:  # noqa: BLE001
        _log("position failed: %r" % (exc,))
    _set_label(node, label)
    _set_visual(node, False)
    try:
        node.set_visible(True)
    except Exception:
        pass
    node.goc_event.reg_click_cb(
        lambda _widget=None, chosen=slot: _choose(panel, chosen))
    try:
        row.add_child(node, 10, "LocalFrameCap%d" % slot)
        _log("clone slot=%d added base=%r row=%r" % (
            slot, type(base), type(row)))
    except Exception as exc:  # noqa: BLE001
        _log("add_child failed: %r" % (exc,))
    return node


def _choose(panel, slot):
    value = FPS_144 if slot == 2 else UNLIMITED
    _store(value)
    _apply(value)
    _sync(panel)
    _log("selected %r" % (value,))


def _choose_native(panel):
    _store_flag(NATIVE_KEY, 1)
    _ADAPTIVE["scale"] = ADAPTIVE_START_SCALE
    _apply_native_runtime(True)
    _sync_resolution(panel)
    _log("selected native resolution")


def _sync_resolution(panel):
    if panel is None:
        return
    widget = getattr(panel, "_local_native_resolution_widget", None)
    if widget is None:
        return
    native = _native_enabled()
    _set_visual(widget, native)
    if not native:
        return
    for index in range(3):
        wrapper = getattr(panel, "dpi_%d" % index, None)
        if wrapper is None:
            continue
        getter = getattr(wrapper, "get_obj", None)
        _set_visual(getter() if callable(getter) else wrapper, False)
        setter = getattr(wrapper, "set_state", None)
        if callable(setter):
            setter(0)


def _clone_native_checkbox(panel, row, base, offset):
    node = base.clone(panel)
    x, y = _position(base)
    try:
        node.set_position(x + offset, y)
    except Exception as exc:  # noqa: BLE001
        _log("native resolution position failed: %r" % (exc,))
    _set_label(node, "原生分辨率")
    _set_visual(node, _native_enabled())
    node.set_visible(True)
    node.goc_event.reg_click_cb(lambda _widget=None: _choose_native(panel))
    try:
        row.add_child(node, 10, "LocalNativeResolution")
        _log("native resolution choice added base=%r row=%r" % (
            type(base), type(row)))
    except Exception as exc:  # noqa: BLE001
        _log("native resolution add_child failed: %r" % (exc,))
    return node


def _install_resolution_option(panel):
    if getattr(panel, "_local_native_resolution_widget", None) is not None:
        return
    if not _resolution_api_available():
        _log("native resolution choice skipped: engine API unavailable")
        return
    picture = _picture(panel)
    row = _node(picture, "PanelDetail7")
    zero = _node(picture, "PanelDetail7/CheckBox0")
    one = _node(picture, "PanelDetail7/CheckBox1")
    two = _node(picture, "PanelDetail7/CheckBox2")
    if row is None or zero is None or one is None or two is None:
        _log("native resolution choice missing row=%r boxes=%r" % (
            row, (zero, one, two)))
        return
    x0, _y0 = _position(zero)
    x1, _y1 = _position(one)
    x2, _y2 = _position(two)
    spacing = x2 - x1
    if abs(spacing) < 1.0:
        spacing = x1 - x0
    if abs(spacing) < 1.0:
        spacing = 300.0
    panel._local_native_resolution_widget = _clone_native_checkbox(
        panel, row, two, spacing)
    _log("native resolution row width=%r picture=%r positions=%r" % (
        _widget_width(row), _widget_width(picture), ((x0, x1, x2), spacing)))


def _sync(panel):
    stored = _stored()
    ours = stored in (FPS_144, UNLIMITED)
    for slot in (2, 3):
        widget = getattr(panel, "_local_frame_widget_%d" % slot, None)
        if widget is None:
            continue
        _set_visual(widget, stored == (FPS_144 if slot == 2 else UNLIMITED))
    if not ours:
        return
    for index in (0, 1):
        wrapper = getattr(panel, "frame_%d" % index, None)
        if wrapper is None:
            continue
        node = wrapper
        getter = getattr(wrapper, "get_obj", None)
        if getter is not None:
            try:
                node = getter()
            except Exception:
                node = wrapper
        _set_visual(node, False)
        try:
            wrapper.set_state(0)
        except Exception:
            pass


def _picture(panel):
    picture = getattr(panel, "_panel_setting_picture", None)
    if picture is not None:
        return picture
    frame = getattr(panel, "_frame", None)
    if frame is None:
        return None
    try:
        return frame["PanelFrame/ScrollViewSettingPicture/PanelSettingPicture"]
    except Exception:
        return None


def _node(picture, path):
    if picture is None:
        return None
    try:
        return picture[path]
    except Exception:
        return None


def _install_options(panel):
    if getattr(panel, "_local_frame_widget_2", None) is not None:
        return
    picture = _picture(panel)
    row = _node(picture, "PanelDetail3")
    zero = _node(picture, CHECKBOX % 0)
    one = _node(picture, CHECKBOX % 1)
    if row is None and one is not None:
        getter = getattr(one, "get_parent", None)
        if getter is not None:
            try:
                row = getter()
                _log("row from parent=%r" % (type(row),))
            except Exception as exc:  # noqa: BLE001
                _log("parent lookup failed: %r" % (exc,))
    if row is None or zero is None or one is None:
        _log("frame widgets missing picture=%r row=%r zero=%r one=%r" % (
            picture, row, zero, one))
        _log("frame node api=%r" % ([name for name in dir(one)
                                     if "parent" in name.lower()
                                     or "child" in name.lower()] if one else [],))
        return
    x0, _y0 = _position(zero)
    x1, _y1 = _position(one)
    spacing = x1 - x0
    if abs(spacing) < 1.0:
        spacing = 300.0
    _log("frame pos0=%r pos1=%r spacing=%r row=%r" % (
        (x0, _y0), (x1, _y1), spacing, type(row)))
    panel._local_frame_widget_2 = _clone_checkbox(
        panel, row, one, 2, "144帧", spacing)
    panel._local_frame_widget_3 = _clone_checkbox(
        panel, row, one, 3, "无限帧", spacing * 2)


def _render_module():
    try:
        import render
        return render
    except Exception:
        return None


def _world_module():
    try:
        import world
        return world
    except Exception:
        return None


def _platform_module():
    try:
        from common import platform
        return platform
    except Exception:
        return None


def _events_module():
    try:
        from xgame import events
        return events
    except Exception:
        try:
            from xgame.module import events
            return events
        except Exception:
            return None


def _supports_gles3():
    module = _platform_module()
    checker = getattr(module, "is_below_gles3", None)
    if not callable(checker):
        return True
    try:
        return not bool(checker())
    except Exception as exc:  # noqa: BLE001
        _log("gles3 probe failed: %r" % (exc,))
        return False


def _postprocess_supported(name):
    module = _render_module()
    checker = getattr(module, "is_support_post_process", None)
    if not callable(checker):
        return False
    try:
        return bool(checker(name))
    except Exception as exc:  # noqa: BLE001
        _log("postprocess %r probe failed: %r" % (name, exc))
        return False


def _current_scene():
    try:
        from xgame.scene import scene_mgr
        current = scene_mgr.get_server_scene()
        if current is not None:
            return current
    except Exception:
        pass
    module = _world_module()
    getter = getattr(module, "get_active_scene", None)
    if callable(getter):
        try:
            return getter()
        except Exception as exc:  # noqa: BLE001
            _log("active scene lookup failed: %r" % (exc,))
    return None


def _scene_cascade_enabled(scene):
    checker = getattr(scene, "is_combat_scene", None)
    if not callable(checker):
        return False
    try:
        return bool(checker())
    except Exception:
        return False


def _set_render_pass(name, enabled):
    module = _render_module()
    setter = getattr(module, "set_post_process_active", None)
    if not callable(setter):
        _log("postprocess setter missing name=%s" % (name,))
        return False
    if enabled:
        enable = getattr(module, "enable_postprocess", None)
        if callable(enable):
            try:
                enable(True)
            except Exception as exc:  # noqa: BLE001
                _log("postprocess enable failed: %r" % (exc,))
                return False
    applied = False
    for slot in (0, 1):
        try:
            result = setter(name, bool(enabled), slot)
        except TypeError:
            try:
                result = setter(name, bool(enabled))
            except Exception as exc:  # noqa: BLE001
                _log("pass %s slot %d failed: %r" % (name, slot, exc))
                return applied
            applied = result is not False
            break
        except Exception as exc:  # noqa: BLE001
            _log("pass %s slot %d failed: %r" % (name, slot, exc))
            return applied
        _log("pass %s slot %d enabled=%r result=%r" % (
            name, slot, bool(enabled), result))
        if result is not False:
            applied = True
    if not applied:
        support = None
        checker = getattr(module, "is_support_post_process", None)
        if callable(checker):
            try:
                support = checker(name)
            except Exception as exc:  # noqa: BLE001
                support = "error:%r" % (exc,)
        _log("pass %s unavailable support=%r" % (name, support))
    return applied


def _hdr_supported():
    return _supports_gles3() and _postprocess_supported("hdr_old")


def _apply_hdr_engine(enabled):
    if not _supports_gles3():
        return False
    enabled = bool(enabled)
    applied = _set_render_pass("hdr_old", enabled)
    if _postprocess_supported("bloom"):
        _set_render_pass("bloom", enabled)
    _log("hdr engine state=%r applied=%r" % (enabled, applied))
    return applied


def _original_fxaa_enabled():
    module = _platform_module()
    instance = getattr(module, "_platform_instance", None)
    getter = getattr(instance, "get_optimize_keydata", None)
    if not callable(getter):
        return False
    try:
        data = getter("post_process", {})
        return bool(data.get("fxaa", 0))
    except Exception as exc:  # noqa: BLE001
        _log("fxaa setting read failed: %r" % (exc,))
        return False


def _apply_fxaa_forced(enabled):
    if enabled:
        applied = _set_render_pass("fxaa", True)
        if applied:
            _FXAA_FORCED[0] = True
        _log("fxaa forced applied=%r" % (applied,))
        return applied
    if _FXAA_FORCED[0]:
        restored = _set_render_pass("fxaa", _original_fxaa_enabled())
        if restored:
            _FXAA_FORCED[0] = False
        _log("fxaa forced restore=%r" % (restored,))
        return restored
    return False


def _native_requested():
    return _stored_flag(NATIVE_KEY, 1) == 1


def _resolution_api_available():
    if not callable(getattr(game3d, "set_resolution", None)):
        return False
    module = _platform_module()
    platform_class = getattr(module, "Platform", None) if module else None
    return callable(getattr(platform_class, "refresh_resolution", None))


def _native_enabled():
    return _native_requested() and _resolution_api_available()


def _screen_module():
    try:
        import screen
    except ImportError:
        try:
            from common import screen
        except ImportError:
            return None
    return screen


def _physical_resolution(instance):
    raw = None
    getter = getattr(instance, "get_device_keydata", None)
    if callable(getter):
        try:
            raw = getter("static_resolution", None)
        except Exception as exc:
            _log("static resolution read failed: %r" % (exc,))
    screen = _screen_module()
    if raw is None and screen is not None:
        getter = getattr(screen, "get_physics_window_size", None)
        if callable(getter):
            try:
                raw = getter()
            except Exception as exc:  # noqa: BLE001
                _log("physical size read failed: %r" % (exc,))
    if raw is None:
        getter = getattr(game3d, "get_window_size", None)
        if callable(getter):
            try:
                raw = getter()
            except Exception as exc:  # noqa: BLE001
                _log("window size read failed: %r" % (exc,))
    try:
        width, height = int(raw[0]), int(raw[1])
    except (TypeError, ValueError, IndexError) as exc:
        _log("invalid render dimensions: %r" % (exc,))
        return None
    if width <= 1 or height <= 1:
        return None
    return width, height


def _minimum_render_width(instance, ratio):
    minimum_width = 960
    minimum_height = 540
    getter = getattr(instance, "get_optimize_keydata", None)
    if callable(getter):
        try:
            value = getter("min_width", minimum_width)
            if value is not None:
                minimum_width = int(value)
        except Exception as exc:
            _log("minimum render width unavailable: %r" % (exc,))
        try:
            value = getter("min_height", minimum_height)
            if value is not None:
                minimum_height = int(value)
        except Exception as exc:
            _log("minimum render height unavailable: %r" % (exc,))
    return max(minimum_width, int(minimum_height / max(ratio, 0.01)))


def _scaled_resolution(raw, scale, instance):
    width, height = raw
    if scale >= ADAPTIVE_MAX_SCALE:
        return width, height
    ratio = float(height) / float(width)
    target_width = int(round(width * float(scale) / 1000.0))
    target_width = max(target_width, _minimum_render_width(instance, ratio))
    target_width = min(target_width, width)
    target_height = int(round(target_width * ratio))
    return target_width, max(1, min(target_height, height))


def _apply_native_resolution(instance):
    raw = _physical_resolution(instance)
    if raw is None:
        _log("native resolution skipped: physical size unavailable")
        return False
    scale = int(_ADAPTIVE["scale"])
    width, height = _scaled_resolution(raw, scale, instance)
    screen = _screen_module()
    _RESOLUTION_APPLYING[0] = True
    _LAST_RESOLUTION_APPLY[0] = time.time()
    try:
        if screen is not None:
            setter = getattr(screen, "set_window_size", None)
            if callable(setter):
                setter(width, height)
            setter = getattr(screen, "set_physics_window_size", None)
            if callable(setter):
                setter(raw[0], raw[1])
        result = game3d.set_resolution(width, height)
    except Exception as exc:  # noqa: BLE001
        _log("native resolution %dx%d failed: %r" % (width, height, exc))
        return False
    finally:
        _RESOLUTION_APPLYING[0] = False
    _log("native resolution raw=%dx%d scale=%d render=%dx%d result=%r" % (
        raw[0], raw[1], scale, width, height, result))
    return result is not False


def _refresh_resolution_quality():
    module = _platform_module()
    refresh = getattr(module, "refresh_resolution", None) if module else None
    if not callable(refresh):
        return False
    try:
        refresh()
        return True
    except Exception as exc:  # noqa: BLE001
        _log("refresh resolution failed: %r" % (exc,))
        return False


def _adaptive_step(scale, low, high, fps, target):
    scale = max(ADAPTIVE_MIN_SCALE, min(ADAPTIVE_MAX_SCALE, int(scale)))
    if fps < target * ADAPTIVE_SEVERE_RATIO:
        lowered = max(ADAPTIVE_MIN_SCALE, scale - ADAPTIVE_DOWN_STEP)
        return lowered, 0, 0, lowered != scale
    if fps < target * ADAPTIVE_SLOW_RATIO:
        low += 1
        high = 0
        if low >= 2:
            lowered = max(ADAPTIVE_MIN_SCALE, scale - ADAPTIVE_DOWN_STEP)
            return lowered, 0, 0, lowered != scale
        return scale, low, high, False
    if fps >= target * ADAPTIVE_FAST_RATIO:
        high += 1
        low = 0
        if high >= 2 and scale < ADAPTIVE_MAX_SCALE:
            raised = min(ADAPTIVE_MAX_SCALE, scale + ADAPTIVE_UP_STEP)
            return raised, 0, 0, True
        return scale, low, high, False
    return scale, 0, 0, False


def _adaptive_target_fps(instance=None):
    cap = _stored()
    if cap == 30:
        return 30.0
    if cap in (FPS_144, UNLIMITED):
        return 60.0
    if cap != NO_OVERRIDE:
        return float(min(60, max(30, cap)))
    getter = getattr(instance, "get_value_from_game_setting", None)
    if callable(getter):
        try:
            value = int(getter("frame"))
            if value in (30, 60):
                return float(value)
        except Exception as exc:
            _log("frame setting unavailable: %r" % (exc,))
    return 60.0


def _adaptive_arm(generation):
    if not _ADAPTIVE_ACTIVE[0] or generation != _ADAPTIVE["generation"]:
        return
    try:
        from utils import timer
        _ADAPTIVE["timer"] = timer.once(
            ADAPTIVE_SAMPLE_SECONDS, _safe_adaptive_tick, generation)
    except Exception as exc:  # noqa: BLE001
        _log("adaptive timer unavailable: %r" % (exc,))


def _adaptive_stop():
    _ADAPTIVE_ACTIVE[0] = False
    _ADAPTIVE["generation"] = int(_ADAPTIVE["generation"]) + 1
    _ADAPTIVE["last_time"] = None
    _ADAPTIVE["last_frame"] = None
    _ADAPTIVE["low"] = 0
    _ADAPTIVE["high"] = 0
    _ADAPTIVE["timer"] = None


def _adaptive_start(reset_scale=True):
    if not _native_enabled():
        _adaptive_stop()
        return
    if not callable(getattr(game3d, "get_frame_count", None)):
        _adaptive_stop()
        _ADAPTIVE["scale"] = ADAPTIVE_START_SCALE
        _log("render counter unavailable, using fixed native resolution")
        return
    _ADAPTIVE["generation"] = int(_ADAPTIVE["generation"]) + 1
    generation = _ADAPTIVE["generation"]
    _ADAPTIVE_ACTIVE[0] = True
    if reset_scale:
        _ADAPTIVE["scale"] = ADAPTIVE_START_SCALE
    _ADAPTIVE["started"] = time.time()
    _ADAPTIVE["last_time"] = None
    _ADAPTIVE["last_frame"] = None
    _ADAPTIVE["low"] = 0
    _ADAPTIVE["high"] = 0
    _ADAPTIVE["timer"] = None
    _adaptive_arm(generation)


def _adaptive_tick(generation):
    if not _ADAPTIVE_ACTIVE[0] or generation != _ADAPTIVE["generation"]:
        return
    if not _native_enabled():
        _adaptive_stop()
        return
    try:
        now = time.time()
        # The scene counter runs at physics frequency, even when rendering at 60 Hz.
        frame = int(game3d.get_frame_count())
        if now - _ADAPTIVE["started"] < ADAPTIVE_WARMUP_SECONDS:
            _ADAPTIVE["last_time"] = now
            _ADAPTIVE["last_frame"] = frame
            return
        last_time = _ADAPTIVE["last_time"]
        last_frame = _ADAPTIVE["last_frame"]
        _ADAPTIVE["last_time"] = now
        _ADAPTIVE["last_frame"] = frame
        if last_time is None or last_frame is None:
            return
        elapsed = now - last_time
        if elapsed <= 0.0 or elapsed > 3.0:
            return
        frames = frame - last_frame
        if frames <= 0:
            return
        fps = float(frames) / elapsed
        module = _platform_module()
        instance = getattr(module, "_platform_instance", None) if module else None
        target = _adaptive_target_fps(instance)
        scale, low, high, changed = _adaptive_step(
            _ADAPTIVE["scale"], _ADAPTIVE["low"], _ADAPTIVE["high"], fps, target)
        _ADAPTIVE["scale"], _ADAPTIVE["low"], _ADAPTIVE["high"] = scale, low, high
        if changed:
            _log("adaptive fps=%.1f target=%.1f scale=%d" % (fps, target, scale))
            _ADAPTIVE["started"] = now
            _ADAPTIVE["last_time"] = None
            _ADAPTIVE["last_frame"] = None
            _refresh_resolution_quality()
    finally:
        if _ADAPTIVE_ACTIVE[0] and generation == _ADAPTIVE["generation"]:
            _adaptive_arm(generation)


def _safe_adaptive_tick(generation):
    try:
        _adaptive_tick(generation)
    except Exception as exc:  # noqa: BLE001
        _log("adaptive tick failed: %r" % (exc,))


def _apply_native_runtime(reset_scale=True):
    if not _native_enabled():
        _adaptive_stop()
        return False
    _adaptive_start(reset_scale)
    applied_resolution = _refresh_resolution_quality()
    _apply_fxaa_forced(True)
    return applied_resolution


def _set_world_flag(name, value):
    module = _world_module()
    setter = getattr(module, name, None)
    if not callable(setter):
        return False
    try:
        setter(value)
        return True
    except Exception as exc:  # noqa: BLE001
        _log("world.%s(%r) failed: %r" % (name, value, exc))
        return False


def _set_light_attr(light, name, value):
    if light is None:
        return False
    try:
        setattr(light, name, value)
        return True
    except Exception as exc:  # noqa: BLE001
        _log("shadow_light.%s failed: %r" % (name, exc))
        return False


def _get_shadow_light(scene=None):
    candidates = [scene, _current_scene()]
    module = _world_module()
    getter = getattr(module, "get_active_scene", None)
    if callable(getter):
        try:
            candidates.append(getter())
        except Exception:
            pass
    for candidate in candidates:
        if candidate is None:
            continue
        getter = getattr(candidate, "get_light", None)
        if callable(getter):
            try:
                light = getter("shadow_light")
                if light is not None:
                    return light
            except Exception as exc:  # noqa: BLE001
                _log("scene shadow_light lookup failed: %r" % (exc,))
    module = _platform_module()
    getter = getattr(module, "get_light", None)
    if callable(getter):
        try:
            return getter("shadow_light")
        except Exception as exc:  # noqa: BLE001
            _log("platform shadow_light lookup failed: %r" % (exc,))
    return None


def _remember_shadow_light(light):
    if light is None or _SHADOW_STATE["light"] is light:
        return
    _SHADOW_STATE["light"] = light
    _SHADOW_STATE["quality"] = getattr(light, "shadow_quality", None)
    _SHADOW_STATE["width"] = getattr(light, "shadow_width", None)


def _restore_shadow_light(light):
    if light is None or _SHADOW_STATE["light"] is not light:
        return
    quality = _SHADOW_STATE["quality"]
    width = _SHADOW_STATE["width"]
    if quality is not None:
        _set_light_attr(light, "shadow_quality", quality)
    if width is not None:
        _set_light_attr(light, "shadow_width", width)
    _SHADOW_STATE["light"] = None
    _SHADOW_STATE["quality"] = None
    _SHADOW_STATE["width"] = None


def _apply_pcf_macros(scene, enabled, level):
    target = scene or _current_scene()
    setter = getattr(target, "init_macros", None)
    if not callable(setter):
        return False
    try:
        setter(bool(enabled), int(level))
        return True
    except Exception as exc:  # noqa: BLE001
        _log("scene pcf macros failed: %r" % (exc,))
        return False


def _apply_shadow_enhanced(enabled, scene=None):
    scene = scene or _current_scene()
    light = _get_shadow_light(scene)
    if enabled:
        _remember_shadow_light(light)
        _set_world_flag("enable_shadowmap", True)
        _set_world_flag("enable_shadowmap_shader", True)
        _set_world_flag("enable_cascade_shadowmap", True)
        _set_world_flag("enable_cascade_shadowmap_macro", True)
        _set_world_flag("enable_shadowmap_pcf", True)
        _set_world_flag("set_shadowmap_pcf_level", PCF_LEVEL_ENHANCED)
        macros = _apply_pcf_macros(scene, True, PCF_LEVEL_ENHANCED)
        _set_light_attr(light, "shadow_quality", SHADOW_QUALITY_ENHANCED)
        _set_light_attr(light, "shadow_width", SHADOW_WIDTH_ENHANCED)
        force = getattr(light, "force_update_csm", None) if light is not None else None
        if callable(force):
            try:
                force()
            except Exception as exc:  # noqa: BLE001
                _log("force_update_csm failed: %r" % (exc,))
        _log("shadow enhanced macros=%r" % (macros,))
        return True
    _set_world_flag("enable_shadowmap_pcf", False)
    _set_world_flag("set_shadowmap_pcf_level", 0)
    cascade = _scene_cascade_enabled(scene)
    _set_world_flag("enable_cascade_shadowmap", cascade)
    _set_world_flag("enable_cascade_shadowmap_macro", cascade)
    _apply_pcf_macros(scene, False, 0)
    _restore_shadow_light(light)
    _log("shadow enhanced disabled")
    return True


def _apply_builtin_shadow(enabled, scene=None):
    enabled = bool(enabled)
    scene = scene or _current_scene()
    light = _get_shadow_light(scene)
    _restore_shadow_light(light)
    _set_world_flag("enable_shadowmap", enabled)
    _set_world_flag("enable_shadowmap_shader", enabled)
    _set_world_flag("enable_shadowmap_pcf", False)
    _set_world_flag("set_shadowmap_pcf_level", 0)
    cascade = _scene_cascade_enabled(scene)
    _set_world_flag("enable_cascade_shadowmap", cascade)
    _set_world_flag("enable_cascade_shadowmap_macro", cascade)
    _apply_pcf_macros(scene, False, 0)
    _log("builtin shadow=%r" % (enabled,))


def _saved_setting(name, default=0):
    try:
        from xgame.module import game_setting as settings
        getter = getattr(settings, "get_setting", None)
        if callable(getter):
            value = getter(name, default)
            if value is not None:
                return int(value)
    except Exception:
        pass
    try:
        return int(configuration.get_int(name, "graphic_setting", default))
    except Exception:
        return default


def _hdr_enabled_saved():
    module = _platform_module()
    getter = getattr(module, "get_hdr", None)
    if callable(getter):
        try:
            return bool(getter())
        except Exception as exc:  # noqa: BLE001
            _log("saved hdr probe failed: %r" % (exc,))
    return _saved_setting("hdr", 0) == 1


def _shadow_enabled_saved():
    module = _platform_module()
    getter = getattr(module, "get_shadow", None)
    if callable(getter):
        try:
            return bool(getter())
        except Exception as exc:  # noqa: BLE001
            _log("saved shadow probe failed: %r" % (exc,))
    return _saved_setting("shadow_quality", 0) == 1


def _enhanced_stored():
    return _stored_flag(ENHANCED_KEY, 0) == 1


def _shadow_api_supported():
    if not _supports_gles3():
        return False
    module = _world_module()
    for name in ("enable_shadowmap", "enable_shadowmap_pcf",
                 "set_shadowmap_pcf_level", "enable_cascade_shadowmap"):
        if callable(getattr(module, name, None)):
            return True
    return False


def _enhanced_supported():
    if not _supports_gles3():
        return False
    return (_shadow_api_supported() or _postprocess_supported("hdr_old")
            or _postprocess_supported("bloom") or _postprocess_supported("fxaa"))


def _apply_enhanced(enabled, scene=None, persist=False):
    enabled = bool(enabled)
    if persist:
        _store_flag(ENHANCED_KEY, enabled)
    if enabled and _enhanced_supported():
        _apply_hdr_engine(True)
        _apply_fxaa_forced(True)
        _apply_shadow_enhanced(True, scene)
        _log("enhanced lighting on")
        return
    _apply_hdr_engine(_hdr_enabled_saved())
    _apply_fxaa_forced(_native_enabled())
    _apply_builtin_shadow(_shadow_enabled_saved(), scene)
    _log("enhanced lighting off")


def _restore_saved_lighting(scene=None, reset_native=True):
    try:
        if _native_enabled():
            if reset_native or not _ADAPTIVE_ACTIVE[0]:
                _apply_native_runtime(True)
            else:
                _apply_native_runtime(False)
        else:
            _adaptive_stop()
        if _enhanced_stored():
            _apply_enhanced(True, scene, False)
        else:
            _apply_hdr_engine(_hdr_enabled_saved())
            _apply_fxaa_forced(_native_enabled())
            _apply_builtin_shadow(_shadow_enabled_saved(), scene)
    except Exception as exc:  # noqa: BLE001
        _log("scene restore failed: %r" % (exc,))


def _scene_ready(*args):
    _PENDING_RESTORE[0] = False
    _restore_saved_lighting(args[0] if args else None, True)


def _device_ready(*args):
    if _RESOLUTION_APPLYING[0]:
        return
    if time.time() - _LAST_RESOLUTION_APPLY[0] < 1.0:
        return
    _restore_saved_lighting(None, False)


def _deferred_restore():
    _RESTORE_TIMER[0] = None
    if not _PENDING_RESTORE[0]:
        return
    _PENDING_RESTORE[0] = False
    _log("deferred restore")
    _restore_saved_lighting(None, False)


def _schedule_restore():
    try:
        from utils import timer
        _RESTORE_TIMER[0] = timer.once(RESTORE_DELAY, _deferred_restore)
        return True
    except Exception as exc:  # noqa: BLE001
        _log("restore timer failed: %r" % (exc,))
        return False


def _relabel_row(row, label):
    if _set_label(row, label):
        return True
    for path in ("Text/TextTitle", "Panel/Text/TextTitle",
                 "Text", "Panel/Text", "TextTitle"):
        node = _node(row, path)
        if node is None:
            continue
        try:
            setter = getattr(node, "set_string", None)
            if callable(setter):
                setter(_engine_str(label))
                return True
        except Exception:
            pass
        try:
            raw = node.get_widget() if callable(getattr(node, "get_widget", None)) else None
            setter = getattr(raw, "setString", None) if raw is not None else None
            if callable(setter):
                setter(_engine_str(label))
                return True
        except Exception:
            pass
        if _set_label(node, label):
            return True
    return False


def _find_child_by_name(node, name, depth=0):
    if node is None or depth > 4:
        return None
    kids = []
    for method in ("get_children", "getChildren"):
        getter = getattr(node, method, None)
        if not callable(getter):
            continue
        try:
            kids = list(getter() or [])
            break
        except Exception:
            continue
    for child in kids:
        try:
            child_name = child.get_widget_name()
        except Exception:
            child_name = getattr(child, "name", None)
        if child_name == name:
            return child
        found = _find_child_by_name(child, name, depth + 1)
        if found is not None:
            return found
    return None


def _widget_width(node):
    if node is None:
        return None
    for method in ("get_content_size", "getContentSize"):
        getter = getattr(node, method, None)
        if not callable(getter):
            continue
        try:
            size = getter()
            for attr in ("width", "x"):
                value = getattr(size, attr, None)
                if value is not None:
                    return float(value)
        except Exception:
            continue
    getter = getattr(node, "get_width", None)
    if callable(getter):
        try:
            return float(getter())
        except Exception:
            pass
    return None


def _toggle_enhanced(panel, wrapper, switch_node):
    state = 0 if _enhanced_stored() else 1
    _store_flag(ENHANCED_KEY, state)
    if wrapper is not None:
        try:
            wrapper.set_state(state)
        except Exception as exc:  # noqa: BLE001
            _log("enhanced switch state failed: %r" % (exc,))
    _apply_enhanced(bool(state), None, False)
    _log("enhanced toggle state=%r" % (state,))


def _install_enhanced_row(panel, switch_class):
    if getattr(panel, "_local_enhanced_row", None) is not None:
        return
    if not _enhanced_supported():
        _log("enhanced row skipped: engine APIs unavailable")
        return
    picture = _picture(panel)
    hdr_row = _node(picture, HDR_ROW)
    shadow_row = _node(picture, SHADOW_ROW)
    if hdr_row is None:
        _log("enhanced row skipped: PanelDetail5 missing")
        return
    try:
        base_x, base_y = _position(hdr_row)
    except Exception as exc:  # noqa: BLE001
        _log("enhanced row position failed: %r" % (exc,))
        return
    offset = 340.0
    if shadow_row is not None:
        try:
            shadow_x, _shadow_y = _position(shadow_row)
            delta = base_x - shadow_x
            if 150.0 <= delta <= 520.0:
                offset = delta
        except Exception:
            pass
    row_width = _widget_width(hdr_row)
    picture_width = _widget_width(picture)
    if picture_width is None:
        frame = getattr(panel, "_frame", None)
        width_getter = getattr(frame, "get_width", None) if frame is not None else None
        if callable(width_getter):
            try:
                picture_width = float(width_getter())
            except Exception:
                picture_width = None
    if picture_width is not None and row_width is not None:
        max_offset = picture_width - base_x - row_width - 12.0
        if max_offset < 180.0:
            _log("enhanced row skipped: no horizontal space max=%r" % (max_offset,))
            return
        if offset > max_offset:
            offset = max_offset
    try:
        row = hdr_row.clone(panel)
        row.set_position(base_x + offset, base_y)
        row.set_visible(True)
        _relabel_row(row, "高质光影")
        picture.add_child(row, 10, ENHANCED_ROW)
    except Exception as exc:  # noqa: BLE001
        _log("enhanced row clone failed: %r" % (exc,))
        return
    switch_node = None
    try:
        switch_node = row["NodeSwitch"]
    except Exception:
        switch_node = _find_child_by_name(row, "NodeSwitch")
    wrapper = None
    if switch_class is not None and switch_node is not None:
        try:
            wrapper = switch_class("local_enhanced_light", switch_node, 0)
            wrapper.set_state(1 if _enhanced_stored() else 0)
        except Exception as exc:  # noqa: BLE001
            _log("enhanced switch wrapper failed: %r" % (exc,))
            wrapper = None
    click_target = None
    if wrapper is not None:
        try:
            click_target = wrapper.get_obj()["Frame/Panel"]
        except Exception:
            click_target = None
    if click_target is None and switch_node is not None:
        try:
            click_target = switch_node["Frame/Panel"]
        except Exception:
            click_target = switch_node
    if click_target is not None:
        try:
            click_target.goc_event.reg_click_cb(
                lambda _widget=None: _toggle_enhanced(panel, wrapper, switch_node))
        except Exception as exc:  # noqa: BLE001
            _log("enhanced click bind failed: %r" % (exc,))
    panel._local_enhanced_row = row
    panel._local_enhanced_switch = wrapper or switch_node
    _log("enhanced row installed offset=%r" % (offset,))


def _restore_hdr_row(panel):
    picture = _picture(panel)
    row = _node(picture, HDR_ROW)
    switch = _node(picture, HDR_ROW + "/NodeSwitch")
    visible = _hdr_supported()
    for obj, label in ((row, "row"), (switch, "switch")):
        if obj is None:
            _log("hdr %s missing" % label)
            continue
        try:
            obj.set_visible(visible)
        except Exception as exc:  # noqa: BLE001
            _log("hdr %s visible failed %r" % (label, exc))
    _log("hdr row supported=%r" % (visible,))


def _wrap_switch_state(namespace):
    switch_class = namespace.get("SwitchButton") if namespace else None
    if switch_class is None:
        try:
            from xgame.panel.setting import setting_graphic_panel as graphic
            switch_class = graphic.SwitchButton
        except Exception:
            return None
    current = getattr(switch_class, "set_state", None)
    if callable(current) and not getattr(current, "_local_gfx", False):
        def set_state(button, state):
            try:
                name = getattr(button, "_name", "")
                if name == "hdr" and _hdr_supported():
                    state = int(state == 1)
                elif name == "shadow_quality" and _shadow_api_supported():
                    state = int(state == 1)
            except Exception:
                pass
            return current(button, state)

        set_state._local_gfx = True
        switch_class.set_state = set_state
    return switch_class


def _wrap_platform_render():
    module = _platform_module()
    target = getattr(module, "PlatformAndroid", None) if module else None
    if target is None:
        target = getattr(module, "Platform", None) if module else None
    if target is None:
        return
    original_hdr = getattr(target, "set_hdr", None)
    if not getattr(original_hdr, "_local_gfx", False):
        def set_hdr(device, enabled):
            if _enhanced_stored():
                return _apply_hdr_engine(True)
            if _hdr_supported():
                return _apply_hdr_engine(bool(enabled))
            if callable(original_hdr):
                return original_hdr(device, enabled)
            return None

        set_hdr._local_gfx = True
        target.set_hdr = set_hdr
    original_shadow = getattr(target, "set_shadow", None)
    if not getattr(original_shadow, "_local_gfx", False):
        def set_shadow(device, shadow_quality):
            if _enhanced_stored():
                return _apply_shadow_enhanced(True)
            if _shadow_api_supported():
                result = original_shadow(device, shadow_quality) if callable(original_shadow) else None
                _apply_builtin_shadow(bool(shadow_quality))
                return result
            if callable(original_shadow):
                return original_shadow(device, shadow_quality)
            return None

        set_shadow._local_gfx = True
        target.set_shadow = set_shadow
    original_refresh = getattr(target, "refresh_post_process", None)
    if callable(original_refresh) and not getattr(original_refresh, "_local_gfx", False):
        def refresh_post_process(device):
            result = original_refresh(device)
            if _enhanced_stored():
                _apply_hdr_engine(True)
                _apply_fxaa_forced(True)
                _apply_shadow_enhanced(True)
            elif _native_enabled():
                _apply_fxaa_forced(True)
            return result

        refresh_post_process._local_gfx = True
        target.refresh_post_process = refresh_post_process


_HOOKS = [False]


def _wrap_platform_resolution():
    module = _platform_module()
    target = getattr(module, "Platform", None) if module else None
    original = getattr(target, "refresh_resolution", None)
    if not callable(original) or getattr(original, "_local_gfx_resolution", False):
        return

    def refresh_resolution(self):
        if _native_enabled():
            return _apply_native_resolution(self)
        return original(self)

    refresh_resolution._local_gfx_resolution = True
    target.refresh_resolution = refresh_resolution


def _install_scene_hooks():
    if _HOOKS[0]:
        return
    events = _events_module()
    if events is None:
        _log("event module unavailable")
        return
    registered = 0
    for name, callback in (("scene_loaded", _scene_ready),
                           ("device_restored", _device_ready)):
        signal = getattr(events, name, None)
        adder = getattr(signal, "add", None)
        if not callable(adder):
            continue
        try:
            adder(callback)
            registered += 1
        except Exception as exc:  # noqa: BLE001
            _log("%s hook failed: %r" % (name, exc))
    if registered:
        _HOOKS[0] = True
        _log("scene hooks registered=%d" % (registered,))


def _wrap_platform_fps():
    try:
        from common import platform as platform_module
    except ImportError:
        try:
            import platform as platform_module
        except ImportError:
            _log("platform module unavailable")
            return

    current = getattr(platform_module, "set_fps", None)
    if current is not None and not getattr(current, "_local_gfx", False):
        def set_fps(fps, *args, **kwargs):
            result = current(fps, *args, **kwargs)
            cap = _stored()
            if cap != NO_OVERRIDE:
                _apply(cap)
            return result

        set_fps._local_gfx = True
        platform_module.set_fps = set_fps

    platform_class = getattr(platform_module, "Platform", None)
    method = getattr(platform_class, "set_fps", None) if platform_class else None
    if method is not None and not getattr(method, "_local_gfx", False):
        def platform_set_fps(self, fps, *args, **kwargs):
            result = method(self, fps, *args, **kwargs)
            cap = _stored()
            if cap != NO_OVERRIDE:
                _apply(cap)
            return result

        platform_set_fps._local_gfx = True
        platform_class.set_fps = platform_set_fps


def _activate_runtime():
    if _RUNTIME[0]:
        return
    _RUNTIME[0] = True
    _wrap_platform_fps()
    _wrap_engine_rate()
    _wrap_platform_render()
    _wrap_platform_resolution()
    _install_scene_hooks()


def activate():
    _activate_runtime()
    if _native_enabled():
        _apply_native_runtime(True)


def _wrap_engine_rate():
    current = getattr(game3d, "set_frame_rate", None)
    if current is None or getattr(current, "_local_gfx", False):
        return

    def set_frame_rate(rate, *args, **kwargs):
        result = current(rate, *args, **kwargs)
        cap = _stored()
        if cap == NO_OVERRIDE or _APPLYING:
            return result
        target = -1 if cap == UNLIMITED else int(cap)
        try:
            same = int(rate) == target
        except Exception:
            same = False
        if not same:
            _log("engine rate %r overridden to %r" % (rate, target))
            _apply(cap)
        return result

    set_frame_rate._local_gfx = True
    try:
        game3d.set_frame_rate = set_frame_rate
    except Exception as exc:  # noqa: BLE001
        _log("engine wrap failed: %r" % (exc,))


def install(namespace):
    panel_class = namespace.get("Panel") if namespace else None
    if panel_class is None:
        try:
            from xgame.panel.setting import setting_graphic_panel
            panel_class = setting_graphic_panel.Panel
        except ImportError:
            return
    if getattr(panel_class, "_local_graphics_installed", False):
        return

    original_loaded = panel_class.loaded
    original_on_loaded = panel_class.on_loaded
    original_click = panel_class.on_frame_setting_click
    original_dpi_click = getattr(panel_class, "on_dpi_setting_click", None)
    switch_class = _wrap_switch_state(namespace)
    section = None
    if namespace:
        section = namespace.get("SECTION_TAG")
    if section is None:
        section = "graphic_setting"

    def loaded(self):
        original_loaded(self)

    def on_loaded(self):
        try:
            _restore_hdr_row(self)
        except Exception as exc:  # noqa: BLE001
            _log("hdr row hook failed: %r" % (exc,))
        original_on_loaded(self)
        try:
            _install_options(self)
            _install_resolution_option(self)
            _install_enhanced_row(self, switch_class)
            _sync(self)
            _sync_resolution(self)
            _apply(_stored())
        except Exception as exc:  # noqa: BLE001
            _log("on_loaded hook failed: %r" % (exc,))

    def on_frame_setting_click(self, widget, index, attribute):
        if index in (0, 1):
            _store(NO_OVERRIDE)
        result = original_click(self, widget, index, attribute)
        if index in (0, 1):
            _sync(self)
        return result

    if callable(original_dpi_click):
        def on_dpi_setting_click(self, widget, index, attribute):
            if index in (0, 1, 2) and _native_requested():
                _store_flag(NATIVE_KEY, 0)
                _adaptive_stop()
                if _resolution_api_available():
                    _apply_fxaa_forced(_enhanced_stored())
            result = original_dpi_click(self, widget, index, attribute)
            if index in (0, 1, 2):
                _sync_resolution(self)
            return result

        panel_class.on_dpi_setting_click = on_dpi_setting_click

    panel_class.loaded = loaded
    panel_class.on_loaded = on_loaded
    panel_class.on_frame_setting_click = on_frame_setting_click
    panel_class._local_graphics_installed = True
    _activate_runtime()
    if _native_enabled():
        _apply_native_runtime(True)
    if _enhanced_stored():
        # scene.init_macros can block while a scene is still loading; the
        # scene_loaded hook applies immediately once the scene is complete,
        # and the timer covers panels opened after that signal already fired.
        _PENDING_RESTORE[0] = True
        _schedule_restore()
    _log("installed")
