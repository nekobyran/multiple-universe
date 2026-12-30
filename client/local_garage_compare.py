# -*- coding: utf-8 -*-
"""Choose two saved garage blueprints and display the server comparison.

The client only selects saved slots and formats the server result. Mass,
center and rated thrust are calculated by Rust from the blueprint records;
speed is never substituted for thrust.
"""

from __future__ import unicode_literals

import json
import math

_SCOPE = "astracraft.private.v1"
_STATE = {"a_id": None, "a_name": "", "pending": None, "owner": None}
_TIMER = [None]
try:
    _UNICODE = unicode  # noqa: F821 - Python 2 builtin
except NameError:
    _UNICODE = str

try:
    _INTEGER_TYPES = (int, long)  # noqa: F821 - Python 2 builtin
except NameError:
    _INTEGER_TYPES = (int,)


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return _UNICODE(value)


def _engine_text(value):
    value = _text(value)
    if _UNICODE is not str and not isinstance(value, str):
        return value.encode("utf-8")
    return value


def _notify(message):
    try:
        from common.message import message as message_ui
        message_ui.show_custom_message(_engine_text(message))
    except Exception:
        print("[garage-compare] %s" % message)


def _archive():
    import local_garage_archive
    return local_garage_archive


def _later(delay, callback):
    api = _TIMER[0]
    if api is None:
        return False
    try:
        api.delay(delay, callback)
        return True
    except Exception:
        return False


def _short_name(name):
    name = _text(name)
    return name if len(name) <= 6 else name[:5] + "..."


def _sync_owner():
    try:
        import xgame.module as module
        owner = _text(module.hero_data.get_hero_id())
    except Exception:
        owner = None
    if _STATE["owner"] != owner:
        _STATE["owner"] = owner
        _STATE["a_id"] = None
        _STATE["a_name"] = ""
        _STATE["pending"] = None


def _selected_saved(panel):
    archive = _archive()
    garage, blueprint_id, blueprint = archive._selected_blueprint(panel)
    try:
        blueprint_id = int(blueprint_id)
    except (TypeError, ValueError):
        raise RuntimeError("当前蓝图没有可用的槽位编号")
    if blueprint_id <= 0:
        raise RuntimeError("请先选择一个已保存的车库蓝图")
    saved = garage.get_blueprint_by_id(blueprint_id)
    if saved is None:
        raise RuntimeError("当前蓝图尚未保存到车库槽位")
    name = saved.get("name") or blueprint.get("name")
    if not name:
        name = "蓝图%s" % blueprint_id
    return garage, blueprint_id, _text(name).strip()


def _set_label(panel, name, value):
    widget = getattr(panel, name, None)
    if widget is None:
        return
    try:
        _archive()._set_label(widget, value)
    except (AttributeError, TypeError) as exc:
        _archive()._debug_log("comparison label: %s" % exc)


def _refresh_labels(panel):
    a_id = _STATE["a_id"]
    a_name = _STATE["a_name"]
    _set_label(panel, "_local_compare_a", "A: %s" % _short_name(a_name)
               if a_id is not None else "设对比 A")
    _set_label(panel, "_local_compare_b", "与 A 对比"
               if a_id is not None else "对比 B")


def _choose_a(panel):
    _sync_owner()
    if _STATE["pending"] is not None:
        _notify("正在比较，请稍候")
        return
    try:
        _garage, blueprint_id, name = _selected_saved(panel)
    except Exception as error:
        _notify("无法设为对比 A：%s" % error)
        return
    _STATE["a_id"] = blueprint_id
    _STATE["a_name"] = name
    _refresh_labels(panel)
    _notify("已设为对比 A：%s。请选择第二辆后点击“与 A 对比”" % name)


def _on_private_endpoint():
    try:
        import local_identity
        return local_identity._on_custom_endpoint()
    except Exception:
        return False


def _install_event_handler():
    try:
        import local_private_features as features
    except Exception as error:
        print("[garage-compare] private event module unavailable: %s" % error)
        return False
    original = getattr(features, "_handle_event", None)
    if original is None:
        return False
    if getattr(original, "_garage_compare_wrapped", False):
        return True

    def handle(event):
        kind = event.get("event") if hasattr(event, "get") else None
        if kind in ("garage_compare", "garage_compare_error"):
            _handle_compare_event(event)
            return None
        if kind == "error" and _STATE["pending"] is not None:
            _clear_pending()
        return original(event)

    handle._garage_compare_wrapped = True
    features._handle_event = handle
    return True


def _clear_pending():
    _STATE["pending"] = None


def _compare_b(panel):
    _sync_owner()
    if _STATE["pending"] is not None:
        _notify("正在比较，请稍候")
        return
    a_id = _STATE["a_id"]
    if a_id is None:
        _notify("请先点击“设对比 A”选择第一辆蓝图")
        return
    try:
        garage, b_id, b_name = _selected_saved(panel)
    except Exception as error:
        _notify("无法选择对比 B：%s" % error)
        return
    if b_id == a_id:
        _notify("对比 A 与 B 必须是两辆不同的已保存蓝图")
        return
    if garage.get_blueprint_by_id(a_id) is None:
        _STATE["a_id"] = None
        _STATE["a_name"] = ""
        _refresh_labels(panel)
        _notify("对比 A 已不在车库中，请重新选择")
        return
    if not _on_private_endpoint():
        _notify("请先连接私服或离线服")
        return
    if not _install_event_handler():
        _notify("当前客户端缺少私服对比回执通道")
        return
    payload = {
        "scope": _SCOPE,
        "op": "garage_compare",
        "first_id": int(a_id),
        "second_id": int(b_id),
    }
    _STATE["pending"] = {"a": int(a_id), "b": int(b_id), "panel": panel}

    def expire():
        pending = _STATE["pending"]
        if pending and pending.get("a") == int(a_id) and pending.get("b") == int(b_id):
            _clear_pending()
            _notify("对比请求超时，请确认服务器版本后重试")

    try:
        import client2game
        client2game.s_record_lobby_op(
            json.dumps(payload, separators=(",", ":"))
        )
    except Exception as error:
        _clear_pending()
        _notify("对比请求发送失败：%s" % error)
        return
    _later(10.0, expire)
    _notify("正在比较 %s 与 %s" % (_STATE["a_name"], b_name))


def _number(value, digits=2):
    if isinstance(value, bool) or not isinstance(value, _INTEGER_TYPES + (float,)):
        return "无法计算"
    if math.isnan(value) or math.isinf(value):
        return "无法计算"
    return ("%%.%df" % digits) % value


def _center(value):
    if not isinstance(value, list) or len(value) != 3:
        return "无法计算"
    parts = [_number(item) for item in value]
    if "无法计算" in parts:
        return "无法计算"
    return "(%s, %s, %s)" % tuple(parts)


def _id(value):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number > 0 else None


def _show_result(panel, first, second):
    import local_native_ui as native
    ui = _archive()
    frame = panel._frame.get_widget()
    size = frame.getContentSize()
    width = min(950, size.width - 48)
    height = min(540, size.height - 40)
    root = native.surface(frame, width, height, size.width / 2.0,
                          size.height / 2.0, "LocalGarageCompare")

    def close():
        native.dismiss(root)

    try:
        ui._raw_text(root, "战车对比", 28, 114, height - 34, native.TEAL)
        native.close_button(root, close, width, height)
        for x, letter, row in ((width * .25, "A", first), (width * .75, "B", second)):
            name = _text(row.get("name") or "未命名")
            if len(name) > 12:
                name = name[:11] + "…"
            ui._raw_text(root, "%s  %s" % (letter, name), 24, x,
                         height - 106, native.TEAL)
            values = (("质量", _number(row.get("mass"))),
                      ("重心", _center(row.get("center"))),
                      ("额定推力", _number(row.get("rated_thrust"))),
                      ("推重比", _number(row.get("thrust_to_weight"))),
                      ("出战检查", "通过" if row.get("sortie_ready") else "未通过"))
            for i, (label, value) in enumerate(values):
                ui._raw_text(root, "%s   %s" % (label, value), 21, x,
                             height - 150 - i * 43)
            notes = (row.get("errors") or []) + (row.get("warnings") or [])
            if notes:
                message = "  ".join(_text(v) for v in notes)
                lines = [message[n:n+20] for n in range(0, len(message), 20)]
                ui._raw_text(root, "\n".join(lines[:3]), 18, x, 130,
                             native.ALERT)
        ui._raw_text(root, "推重比按额定推力计算，实际车速受地形和负载影响。",
                     18, width / 2.0, 44, native.SUBTLE)
    except Exception:
        close()
        raise


def _handle_compare_event(event):
    pending = _STATE["pending"]
    if pending is None:
        return
    kind = event.get("event")
    if kind == "garage_compare_error":
        _clear_pending()
        message = _text(event.get("message") or "服务器未完成对比")
        _notify("对比失败：%s" % message)
        return
    result = event.get("comparison")
    if not isinstance(result, dict):
        _clear_pending()
        _notify("对比失败：服务器回执格式无效")
        return
    first = result.get("first")
    second = result.get("second")
    if not isinstance(first, dict) or not isinstance(second, dict):
        _clear_pending()
        _notify("对比失败：服务器回执缺少车辆数据")
        return
    first_id = _id(first.get("id"))
    second_id = _id(second.get("id"))
    if first_id != pending.get("a") or second_id != pending.get("b"):
        return
    _clear_pending()
    def show():
        try:
            _show_result(pending["panel"], first, second)
        except Exception as error:
            _notify("对比结果无法显示，%s" % error)
    if not _later(0.0, show):
        show()


def _ensure_buttons(panel):
    _sync_owner()
    archive = _archive()
    archive._ensure_buttons(panel)
    for button in getattr(panel, "_local_compare_buttons", ()):
        try:
            if button.get_widget().getParent() is not None:
                _refresh_labels(panel)
                return
        except Exception:
            break
    x = panel._frame.get_width() * 0.5 - 155.0
    button_a = archive._tool_button(
        panel, "LocalGarageCompareA", "设对比 A", x, 134.0,
        lambda: _choose_a(panel))
    button_b = archive._tool_button(
        panel, "LocalGarageCompareB", "对比 B", x, 194.0,
        lambda: _compare_b(panel))
    panel._local_compare_a = button_a
    panel._local_compare_b = button_b
    panel._local_compare_buttons = (button_a, button_b)
    _refresh_labels(panel)


def _install_compare(namespace, panel_cls):
    if getattr(panel_cls, "_local_garage_compare_installed", False):
        return
    _TIMER[0] = namespace["timer"]
    _install_event_handler()
    original = panel_cls.loaded

    def loaded(self):
        result = original(self)
        try:
            _ensure_buttons(self)
        except Exception as error:
            print("[garage-compare] button injection failed: %s" % error)
        return result

    loaded._local_garage_compare = True
    panel_cls.loaded = loaded
    panel_cls._local_garage_compare_installed = True


def install(namespace):
    """Bootstrap both the existing garage bridge and this comparison panel."""
    import local_garage_archive
    local_garage_archive.install(namespace)
    _install_compare(namespace, namespace["Panel"])
