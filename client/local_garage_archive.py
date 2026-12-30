# -*- coding: utf-8 -*-
"""Export and import one selected original-garage blueprint.

The Android file chooser is owned by ``LocalGarageFileActivity``.  This module
only exchanges bounded JSON files through ``Documents/garage-bridge`` and sends
the imported blueprint through the original Game4650 save message.  It never
constructs a Storage Access Framework URI and never writes game resources
outside the app's own Documents directory.
"""

from __future__ import unicode_literals

import io
import json
import math
import os
import time
import traceback

try:
    from urllib import quote
except ImportError:
    from urllib.parse import quote

try:
    _TEXT_TYPES = (basestring,)  # noqa: F821 - Python 2 builtin
except NameError:
    _TEXT_TYPES = (str,)

try:
    _UNICODE = unicode  # noqa: F821 - Python 2 builtin
except NameError:
    _UNICODE = str

try:
    _INTEGER_TYPES = (int, long)  # noqa: F821 - Python 2 builtin
except NameError:
    _INTEGER_TYPES = (int,)

FORMAT_NAME = "astracraft2.garage-blueprint.v1"
BRIDGE_DIR = "garage-bridge"
EXPORT_FILE = "export.json"
IMPORT_FILE = "import.json"
IMPORT_RESULT = "import.result"
EXPORT_RESULT = "export.result"
MAX_BRIDGE_BYTES = 8 * 1024 * 1024
SINGLE_WONDER_GARAGE_MODE = 2
SINGLE_WONDER_SLOT_COUNT = 120
SINGLE_WONDER_TAGS = ("高速", "战斗", "飞行", "辅助")
WONDER_MANAGER_PAGE_SIZE = 8
WONDER_FAVORITE_KEY = "garage120_favorite_%d"
WONDER_TAG_KEY = "garage120_tag_%d"
_TIMERS = []
_TOKEN = [0]
_FILE_JOB = []
_SAVE_JOB = []
_HOOKED_EVENTS = []
_TIMER_API = []
_MANAGER_STATE = [None]

_ARRAY_FIELDS = (
    "painting_plans",
    "plan",
    "skill_plan",
    "skin_plans",
    "decal_plans",
    "trumpet_plans",
)
_EXPORT_FIELDS = _ARRAY_FIELDS + ("id", "name", "capacity", "skill_icons")


def _engine_text(value):
    if _UNICODE is not str and isinstance(value, _UNICODE):
        return value.encode("utf-8")
    return value


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return _UNICODE(value)


def _notify(message):
    try:
        from common.message import message as message_ui
        message_ui.show_custom_message(_engine_text(message))
    except Exception:
        print("[garage-archive] %s" % message)


def _bridge_dir():
    import game3d
    path = os.path.join(game3d.get_doc_dir(), BRIDGE_DIR)
    if not os.path.isdir(path):
        os.makedirs(path)
    return path


def _debug_log(message):
    """Keep a bounded diagnostic next to the exported JSON."""
    try:
        with io.open(_bridge_path("archive.log"), "a", encoding="utf-8") as handle:
            handle.write(u"%s\n" % message)
    except Exception:
        pass


def _bridge_path(name):
    return os.path.join(_bridge_dir(), name)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _read_text(path):
    with io.open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def _write_text(path, value):
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    temporary = path + ".tmp"
    with io.open(temporary, "w", encoding="utf-8") as handle:
        handle.write(value)
    try:
        os.remove(path)
    except OSError:
        pass
    os.rename(temporary, path)


def _plain(value):
    if value is None or isinstance(value, _INTEGER_TYPES + (bool, float)):
        return value
    if isinstance(value, _TEXT_TYPES):
        return _text(value)
    if isinstance(value, dict):
        return dict((_text(key), _plain(item)) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if all(hasattr(value, key) for key in ("x", "y", "z")):
        return dict((key, _plain(getattr(value, key))) for key in ("x", "y", "z"))
    items = getattr(value, "items", None)
    if items is not None:
        return dict((_text(key), _plain(item)) for key, item in items())
    raise TypeError("unsupported blueprint value %s" % type(value).__name__)


def _garage_module():
    import xgame.module as module
    garage = getattr(module, "garage", None)
    if garage is None:
        raise RuntimeError("original garage module is unavailable")
    return garage


def wonder_slot_id(slot, mode=SINGLE_WONDER_GARAGE_MODE):
    if not 1 <= slot <= SINGLE_WONDER_SLOT_COUNT:
        raise ValueError("车库车位超出范围")
    if slot < 100:
        return mode * 100 + slot
    return 10000 + mode * 100 + slot - 100


def wonder_slot_from_id(blueprint_id):
    blueprint_id = int(blueprint_id)
    if 201 <= blueprint_id <= 299:
        return blueprint_id - 200
    if 10200 <= blueprint_id <= 10220:
        return blueprint_id - 10100
    return None


def _garage_slot_from_id(blueprint_id):
    slot = wonder_slot_from_id(blueprint_id)
    if slot is not None:
        return slot
    blueprint_id = int(blueprint_id)
    slot = blueprint_id % 100
    return slot if blueprint_id > 0 and 1 <= slot <= 100 else None


def _blueprint_mode(blueprint_id):
    slot = wonder_slot_from_id(blueprint_id)
    if slot is not None:
        return SINGLE_WONDER_GARAGE_MODE
    return int(blueprint_id) // 100


def _setting_get(key, default=0):
    try:
        import xgame.module as module
        settings = getattr(module, "game_setting", None)
        if settings is None:
            return default
        return int(settings.get_setting(key, default))
    except (ImportError, AttributeError, TypeError, ValueError) as exc:
        _debug_log("garage setting %s: %s" % (key, exc))
        return default


def _setting_set(key, value):
    import xgame.module as module
    settings = getattr(module, "game_setting", None)
    if settings is None:
        raise RuntimeError("游戏设置模块不可用")
    setter = getattr(settings, "set_settings", None)
    if setter is not None:
        setter([key], [int(value)])
        return
    import client2game
    client2game.s_game_setting([key], [int(value)])


def _favorite(slot):
    return _setting_get(WONDER_FAVORITE_KEY % slot, 0) == 1


def _tag(slot):
    value = _setting_get(WONDER_TAG_KEY % slot, 0)
    return value if 1 <= value <= len(SINGLE_WONDER_TAGS) else 0


def _slot_blueprint(garage, slot):
    return garage.get_blueprint_by_id(wonder_slot_id(slot))


def wonder_filter_slots(garage, query="", favorites_only=False, tag_filter=-1):
    query = _text(query or "").strip().lower()
    matches = []
    for slot in range(1, SINGLE_WONDER_SLOT_COUNT + 1):
        blueprint = _slot_blueprint(garage, slot)
        if query:
            name = "" if blueprint is None else _text(blueprint.get("name", ""))
            if query not in name.lower():
                continue
        if favorites_only and (blueprint is None or not _favorite(slot)):
            continue
        if tag_filter >= 0 and (blueprint is None or _tag(slot) != tag_filter + 1):
            continue
        matches.append(slot)
    return matches


def set_current_wonder_slot(panel, garage, slot):
    if int(garage.cur_garage_mode) != SINGLE_WONDER_GARAGE_MODE:
        raise RuntimeError("120车位仅用于单人奇观车库")
    if _slot_blueprint(garage, slot) is None:
        raise RuntimeError("空位不能设为当前蓝图")
    blueprint_id = wonder_slot_id(slot)
    garage.cur_selected_index = blueprint_id
    panel._last_select_blueprint_id = blueprint_id
    import entity
    if getattr(entity, "tank_hero", None) is not None:
        from xgame import events
        events.on_update_lobby_tank.emit(entity.tank_hero)
    panel._refresh_modify_badge()
    panel._refresh_personal_talent(blueprint_id)
    return blueprint_id


def _selected_id(panel, garage):
    selected = getattr(panel, "_last_select_blueprint_id", None)
    if selected in (None, -1):
        selected = getattr(garage, "cur_selected_index", None)
    try:
        return int(selected)
    except (TypeError, ValueError):
        return None


def _selected_blueprint(panel):
    garage = _garage_module()
    # The visible tank is authoritative.  `cur_selected_index` is an index in
    # some garage tabs and a blueprint id in others, so use the garage's own
    # current-blueprint accessor first and only fall back to the id maps.
    blueprint = garage.get_cur_blueprint()
    if blueprint is not None:
        blueprint_id = _selected_id(panel, garage)
        if blueprint_id is None:
            blueprint_id = getattr(blueprint, "id", 0)
        return garage, blueprint_id, blueprint
    blueprint_id = _selected_id(panel, garage)
    if blueprint_id is None:
        raise RuntimeError("请先选择一个车库蓝图")
    blueprint = garage.get_blueprint_by_id(blueprint_id)
    if blueprint is None:
        raise RuntimeError("当前车库蓝图不可用")
    return garage, blueprint_id, blueprint


def build_export_payload(panel):
    garage, blueprint_id, blueprint = _selected_blueprint(panel)
    data = {}
    for field in _EXPORT_FIELDS:
        value = blueprint.get(field)
        if value is not None:
            data[field] = _plain(value)
    return {
        "format": FORMAT_NAME,
        "exported_at": int(time.time()),
        "garage_mode": int(garage.cur_garage_mode),
        "source_blueprint_id": blueprint_id,
        "blueprint": data,
    }


def _require_array(blueprint, field):
    value = blueprint.get(field)
    if not isinstance(value, list):
        raise ValueError("%s must be a JSON array" % field)
    return value


def _integer(value, low, high, field):
    if isinstance(value, bool) or not isinstance(value, _INTEGER_TYPES) or not low <= value <= high:
        raise ValueError("%s 数值无效" % field)
    return value


def _number(value, field):
    if (isinstance(value, bool) or not isinstance(value, _INTEGER_TYPES + (float,))
            or math.isnan(value) or math.isinf(value) or abs(value) > 3.402823466e38):
        raise ValueError("%s 数值无效" % field)
    return value


def _record(value, field, integers=(), arrays=(), numbers=()):
    if not isinstance(value, dict):
        raise ValueError("%s 元素格式无效" % field)
    result = {}
    for key, low, high in integers:
        result[key] = _integer(value.get(key), low, high, field + "." + key)
    for key, low, high in arrays:
        result[key] = [_integer(item, low, high, field + "." + key)
                       for item in _require_array(value, key)]
    for key in numbers:
        result[key] = _number(value.get(key), field + "." + key)
    return result


def validate_import_payload(payload):
    if not isinstance(payload, dict) or payload.get("format") != FORMAT_NAME:
        raise ValueError("不是astracraft车库导出文件")
    blueprint = payload.get("blueprint")
    if not isinstance(blueprint, dict):
        raise ValueError("导出文件缺少 blueprint")
    name = blueprint.get("name")
    if not isinstance(name, _TEXT_TYPES):
        raise ValueError("蓝图名称格式无效")
    name = _text(name).strip()
    if not name:
        raise ValueError("蓝图名称不能为空")
    if len(name) > 80 or "\0" in name:
        raise ValueError("蓝图名称过长")
    u8, u32, i16, i32 = 255, 4294967295, 32767, 2147483647
    normalized = {"name": name}
    normalized["painting_plans"] = [
        _record(item, "painting_plans", (("type_id", 0, u32),), (("colors", 0, u32),))
        for item in _require_array(blueprint, "painting_plans")]
    normalized["plan"] = [
        _record(item, "plan", (("type", 0, u32), ("rot", 0, u8)), (("pos", -32768, i16),))
        for item in _require_array(blueprint, "plan")]
    if not normalized["plan"]:
        raise ValueError("蓝图没有方块")
    normalized["skill_plan"] = []
    for item in _require_array(blueprint, "skill_plan"):
        skill = _record(item, "skill_plan", (("index", 0, u8), ("key_index", 0, u8)))
        skill["block_positions"] = [
            _record(point, "block_positions", numbers=("x", "y", "z"))
            for point in _require_array(item, "block_positions")]
        skill["btn_props"] = [_number(prop, "btn_props")
                              for prop in _require_array(item, "btn_props")]
        normalized["skill_plan"].append(skill)
    normalized["skin_plans"] = [
        _record(item, "skin_plans", (("skin_type", 0, u32), ("skin_color", 0, u32)),
                (("block_hash_list", 0, u32),))
        for item in _require_array(blueprint, "skin_plans")]
    normalized["decal_plans"] = [
        _record(item, "decal_plans", (("index", 0, u32), ("type_id", 0, u32),
                 ("block_x", -2147483648, i32), ("block_y", -2147483648, i32),
                 ("block_z", -2147483648, i32)),
                numbers=("scale", "pos_x", "pos_y", "pos_z", "rot_x", "rot_y", "rot_z", "rot_w"))
        for item in _require_array(blueprint, "decal_plans")]
    normalized["trumpet_plans"] = [
        _record(item, "trumpet_plans", (("block_hash", 0, u32), ("trumpet_sound_id", 0, u32)))
        for item in _require_array(blueprint, "trumpet_plans")]
    return normalized


def _new_token():
    _TOKEN[0] += 1
    return "%d-%d" % (int(time.time()), _TOKEN[0])


def _schedule(callback, delay):
    def run():
        try:
            callback()
        finally:
            try:
                _TIMERS.remove(run)
            except ValueError:
                pass

    _TIMERS.append(run)
    _TIMER_API[0].delay(delay, run)


def _result(operation, token):
    path = _bridge_path(IMPORT_RESULT if operation == "import" else EXPORT_RESULT)
    if not os.path.isfile(path):
        return None
    fields = _read_text(path).split("\n")
    if not fields or fields[0] != token:
        return None
    return fields[1] if len(fields) > 1 else "error", fields[2:]


def _poll_file(job):
    if not _FILE_JOB or _FILE_JOB[0] is not job:
        return
    token, operation = job["token"], job["operation"]
    result = _result(operation, token)
    if result is None:
        if time.time() < job["deadline"]:
            _schedule(lambda: _poll_file(job), 0.5)
        else:
            _FILE_JOB[:] = []
            _notify("文件选择超时，请重试")
        return
    _FILE_JOB[:] = []
    status, details = result
    if status != "ok":
        _notify(details[0] if details and details[0] else "文件操作未完成")
        return
    if operation == "export":
        _notify(details[0] if details and details[0] else "车库蓝图已导出")
        return
    path = _bridge_path(IMPORT_FILE)
    try:
        size = os.path.getsize(path)
        if size <= 0 or size > MAX_BRIDGE_BYTES:
            raise ValueError("导入文件大小无效")
        payload = json.loads(_read_text(path))
        blueprint = validate_import_payload(payload)
        _confirm_import(job["panel"], job["target"], blueprint)
    except Exception as exc:
        _debug_log(u"import failed: %s\n%s" % (exc, traceback.format_exc()))
        _notify("导入失败：%s" % exc)


def _target(panel):
    garage = _garage_module()
    blueprint_id = _selected_id(panel, garage)
    if (blueprint_id is None or blueprint_id <= 0
            or _blueprint_mode(blueprint_id) != int(garage.cur_garage_mode)):
        raise RuntimeError("请先选择一个目标车库槽位")
    return blueprint_id


def _canonical(value):
    return validate_import_payload({"format": FORMAT_NAME, "blueprint": _plain(value)})


def _receive_save(result, blueprint):
    if not _SAVE_JOB or _SAVE_JOB[0]["phase"] != "save":
        return
    job = _SAVE_JOB[0]
    if not result:
        _SAVE_JOB[:] = []
        _notify("%s未保存，请检查提示后重试" % _job_label(job))
        return
    try:
        if int(blueprint.get("id", -1)) != job["target"]:
            return
        if _canonical(blueprint) != job["blueprint"]:
            raise ValueError("服务器保存回执内容不一致")
        job["phase"] = "readback"
        import client2game
        client2game.s_request_blueprints_by_type(job["mode"])
    except Exception as exc:
        _SAVE_JOB[:] = []
        _notify("%s未确认：%s" % (_job_label(job), exc))


def _receive_sync(garage, mode, blueprints):
    if not _SAVE_JOB or _SAVE_JOB[0]["phase"] != "readback":
        return
    job = _SAVE_JOB[0]
    if mode != job["mode"]:
        return
    try:
        matches = [item for item in blueprints if int(item.get("id", -1)) == job["target"]]
        if len(matches) != 1 or _canonical(matches[0]) != job["blueprint"]:
            raise ValueError("服务器回读内容不一致")
    except Exception as exc:
        _SAVE_JOB[:] = []
        _notify("%s未确认：%s" % (_job_label(job), exc))
        return
    action = job["action"]
    _SAVE_JOB[:] = []
    if action == "copy":
        _notify("蓝图已复制到空位并从服务器确认")
    else:
        _notify("车库蓝图已保存并从服务器确认")
    _refresh_manager(garage)


def _job_label(job):
    return "复制" if job.get("action") == "copy" else "导入"


def _install_runtime_hooks(garage):
    from xgame import events
    event = events.after_save_blueprint_response
    if event not in _HOOKED_EVENTS:
        event.add(_receive_save)
        _HOOKED_EVENTS.append(event)
    cls = garage.__class__
    original = cls.sync_blueprints_by_mode
    if getattr(original, "_local_archive_wrapped", False):
        return

    def sync(self, mode, blueprints):
        result = original(self, mode, blueprints)
        _receive_sync(self, mode, blueprints)
        return result
    sync._local_archive_wrapped = True
    cls.sync_blueprints_by_mode = sync


def _save_timeout(job):
    if _SAVE_JOB and _SAVE_JOB[0] is job:
        _SAVE_JOB[:] = []
        _notify("服务器保存确认超时，请重新打开车库检查")


def build_save_data(target, blueprint):
    """Build the native Game4650 value while preserving every garage plan."""
    data = dict(blueprint)
    data["id"] = target
    data["name"] = _engine_text(data["name"])
    data["plan"] = [dict(block, id=0) for block in blueprint["plan"]]
    if blueprint["skill_plan"]:
        import math3d
        data["skill_plan"] = [dict(skill, block_positions=[
            math3d.vector(point["x"], point["y"], point["z"])
            for point in skill["block_positions"]]) for skill in blueprint["skill_plan"]]
    return data


def _submit_save(target, mode, blueprint, action, target_slot=None):
    import client2game
    import local_identity
    if not local_identity._on_custom_endpoint():
        raise RuntimeError("请先连接私服或离线服")
    if _SAVE_JOB:
        raise RuntimeError("上一次保存仍在等待服务器确认")
    if _batch_busy():
        raise RuntimeError("请先完成批量 ZIP 操作")
    garage = _garage_module()
    _install_runtime_hooks(garage)
    data = build_save_data(target, blueprint)
    job = {
        "slot": target_slot,
        "target": target,
        "mode": mode,
        "blueprint": blueprint,
        "action": action,
        "phase": "save",
    }
    _SAVE_JOB[:] = [job]
    try:
        client2game.s_save_blueprint(data, False, 0, 0)
        _schedule(lambda: _save_timeout(job), 30)
    except Exception:
        _SAVE_JOB[:] = []
        raise
    _notify("正在复制蓝图" if action == "copy" else "正在保存车库蓝图")


def _submit_import(panel, target, blueprint):
    if _target(panel) != target:
        raise RuntimeError("目标槽位已变化，请重新选择文件")
    slot = _garage_slot_from_id(target)
    mode = _blueprint_mode(target)
    garage = _garage_module()
    if slot is None or mode != int(garage.cur_garage_mode):
        raise RuntimeError("导入目标与当前车库不匹配")
    _submit_save(target, mode, blueprint, "import", slot)


def _confirm_import(panel, target, blueprint):
    if _target(panel) != target:
        raise RuntimeError("目标槽位已变化，请重新选择文件")
    garage = _garage_module()
    if garage.get_blueprint_by_id(target) is None:
        _submit_import(panel, target, blueprint)
        return
    from common.message import confirm

    def accept():
        try:
            _submit_import(panel, target, blueprint)
        except Exception as exc:
            _notify("导入失败：%s" % exc)

    # show_confirm supplies its configured content to set_content itself; a
    # content keyword is forwarded too and causes a duplicate argument error.
    # Only modify an immediately created panel, never queue a prompt with the
    # preset's unrelated default text.
    if confirm.g_showing_id is not None:
        raise RuntimeError("请先关闭当前确认窗口，再重新导入")
    reference = confirm.show_confirm(151, right_cb=accept)
    dialog = reference() if reference is not None else None
    if dialog is None:
        raise RuntimeError("无法打开覆盖确认窗口")
    try:
        dialog.set_content(_engine_text("导入将替换当前槽位的蓝图，是否继续？"))
    except Exception:
        dialog.hide_silent()
        raise


def _launch_file(operation, name=None, panel=None, target=None):
    import game3d
    if _FILE_JOB:
        raise RuntimeError("请先完成当前文件选择")
    if _batch_busy():
        raise RuntimeError("请先完成批量 ZIP 操作")
    token = _new_token()
    document = game3d.get_doc_dir()
    uri = "astracraft-garage://%s?token=%s&doc=%s" % (
        operation, token, quote(_engine_text(document), safe=""))
    if name:
        uri += "&name=" + quote(_engine_text(name), safe="")
    job = {"token": token, "operation": operation, "panel": panel,
           "target": target, "deadline": time.time() + 300}
    _FILE_JOB[:] = [job]
    # game3d.open_url is the engine's documented same-process Android URL
    # launcher; the app-private activity resolves this scheme in our own UID.
    if not game3d.open_url(_engine_text(uri)):
        _FILE_JOB[:] = []
        raise RuntimeError("无法打开系统文件选择器")
    _schedule(lambda: _poll_file(job), 0.5)


def export_selected(panel):
    try:
        payload = build_export_payload(panel)
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        name = "garage-%s-%s.json" % (
            payload["source_blueprint_id"], time.strftime("%Y%m%d-%H%M%S"))
        _write_text(_bridge_path(EXPORT_FILE), body)
        _launch_file("export", name=name)
    except Exception as exc:
        _debug_log(u"export failed: %s\n%s" % (exc, traceback.format_exc()))
        _notify("导出失败：%s" % exc)


def import_selected(panel):
    try:
        import local_identity
        if not local_identity._on_custom_endpoint():
            raise RuntimeError("请先连接私服或离线服")
        _launch_file("import", panel=panel, target=_target(panel))
    except Exception as exc:
        _debug_log(u"import failed: %s\n%s" % (exc, traceback.format_exc()))
        _notify("导入失败：%s" % exc)


def _batch_busy():
    try:
        import local_garage_zip
        return bool(local_garage_zip.is_busy())
    except ImportError:
        return False
    except Exception as exc:
        _debug_log("batch module busy check: %s" % exc)
        return False


def _batch_action(name, panel):
    try:
        import local_garage_zip
        action = getattr(local_garage_zip, name, None)
        if action is None:
            raise RuntimeError("批量 ZIP 模块缺少入口 %s" % name)
        action(panel)
    except Exception as exc:
        _debug_log(u"batch %s failed: %s\n%s" % (
            name, exc, traceback.format_exc()))
        _notify("批量 ZIP 不可用：%s" % exc)


def _first_empty_wonder_slot(garage):
    for slot in range(1, SINGLE_WONDER_SLOT_COUNT + 1):
        if _slot_blueprint(garage, slot) is None:
            return slot
    return None


def copy_to_empty(panel, source_slot):
    try:
        import local_identity
        if not local_identity._on_custom_endpoint():
            raise RuntimeError("请先连接私服或离线服")
        garage = _garage_module()
        if int(garage.cur_garage_mode) != SINGLE_WONDER_GARAGE_MODE:
            raise RuntimeError("请在单人奇观车库使用120车位功能")
        source = _slot_blueprint(garage, source_slot)
        if source is None:
            raise RuntimeError("请选择有蓝图的源车位")
        target_slot = _first_empty_wonder_slot(garage)
        if target_slot is None:
            raise RuntimeError("120个车位已满")
        blueprint = _canonical(source)
        _submit_save(
            wonder_slot_id(target_slot), SINGLE_WONDER_GARAGE_MODE,
            blueprint, "copy", target_slot)
        _render_manager(_MANAGER_STATE[0])
    except Exception as exc:
        _debug_log(u"copy failed: %s\n%s" % (exc, traceback.format_exc()))
        _notify("复制失败：%s" % exc)


def _raw_text(parent, value, size, x, y, color=(28, 50, 62, 255)):
    import cc
    import ccui
    label = ccui.Text.create()
    label.setFontName(_engine_text("ui/font/regular.ttf"))
    label.setFontSize(size)
    label.setString(_engine_text(value))
    label.setTextColor(cc.Color4B(*color))
    label.setPosition(x, y)
    parent.addChild(label)
    return label


def _bind_raw_button(button, callback):
    import ccui

    def on_touch(_sender, touch_or_event, event=None):
        if event is None:
            event = touch_or_event
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            callback()

    button.addTouchEventListener(on_touch)


def _raw_button(parent, title, callback, x, y, width=100, height=38, size=17, skin=None):
    import ccui
    import local_native_ui as native
    button = ccui.Button.create()
    native.style(button, skin or native.NORMAL, width, height)
    button.setTitleText(_engine_text(title))
    button.setTitleFontSize(size)
    button.setPosition(x, y)
    _bind_raw_button(button, callback)
    parent.addChild(button)
    return button


def _raw_search_field(panel, parent, x, y, width):
    import cc
    import ccui
    import local_native_ui as native
    background = ccui.Layout.create()
    background.setAnchorPoint(cc.Vec2(0.5, 0.5))
    background.setContentSize(cc.Size(width, 46))
    background.setPosition(x, y)
    background.setBackGroundColorType(ccui.LAYOUT_BACKGROUNDCOLORTYPE_SOLID)
    background.setBackGroundColor(cc.Color3B(255, 255, 255))
    parent.addChild(background)
    border_node = ccui.Button.create()
    if hasattr(border_node, "ignoreContentAdaptWithSize"):
        border_node.ignoreContentAdaptWithSize(False)
    border_node.setContentSize(cc.Size(width, 42))
    border_node.setPosition(x, y)
    parent.addChild(border_node)
    field_node = ccui.TextField.create()
    field_node.setFontName(_engine_text(native.FONT))
    field_node.setFontSize(20)
    if hasattr(field_node, "ignoreContentAdaptWithSize"):
        field_node.ignoreContentAdaptWithSize(False)
    field_node.setContentSize(cc.Size(width - 28, 28))
    field_node.setPosition(width * 0.5, 21)
    if hasattr(field_node, "setPlaceHolder"):
        field_node.setPlaceHolder(_engine_text("按名字搜索"))
    border_node.addChild(field_node)
    try:
        from ui import ui_const
        border = panel.create_widget_obj(border_node, None)
        field = panel.create_widget_obj(field_node, ui_const.WIDGET_TEXTFIELD)
        field_node.setTextColor(cc.Color4B(*native.INK))
        field.init_widget_border(border)
        field.register_event(
            field.get_place_holder(), ui_const.KB_INPUT_TYPE_NORMAL,
            inplace_mode=False)
        return field
    except (ImportError, AttributeError, TypeError) as exc:
        _debug_log("using native search field: %s" % exc)
        return field_node


def _field_text(field):
    getter = getattr(field, "get_string", None)
    if getter is None:
        getter = getattr(field, "getString", None)
    return _text(getter() if getter is not None else "")


def _close_manager():
    state = _MANAGER_STATE[0]
    _MANAGER_STATE[0] = None
    if not state:
        return
    import local_native_ui as native
    native.dismiss(state["root"])


def _render_manager(state):
    if state is None or _MANAGER_STATE[0] is not state:
        return
    garage = state["garage"]
    slots = wonder_filter_slots(
        garage, state["query"], state["favorites_only"], state["tag_filter"])
    pages = max(1, (len(slots) + WONDER_MANAGER_PAGE_SIZE - 1)
                // WONDER_MANAGER_PAGE_SIZE)
    state["page"] = max(0, min(state["page"], pages - 1))
    start = state["page"] * WONDER_MANAGER_PAGE_SIZE
    visible = slots[start:start + WONDER_MANAGER_PAGE_SIZE]
    state["visible_slots"] = visible
    state["empty"].setVisible(not visible)
    if state["selected"] not in visible:
        state["selected"] = visible[0] if visible else None

    import local_native_ui as native
    for index, row in enumerate(state["rows"]):
        if index >= len(visible):
            row.setVisible(False)
            continue
        slot = visible[index]
        blueprint = _slot_blueprint(garage, slot)
        name = (u"空位" if blueprint is None
                else _text(blueprint.get("name", u"蓝图%d" % slot)))
        star = u"★" if _favorite(slot) else u"☆"
        tag_index = _tag(slot)
        tag = (u"[%s]" % SINGLE_WONDER_TAGS[tag_index - 1]) if tag_index else u""
        if len(name) > 10:
            name = name[:9] + u"…"
        row.loadTextureNormal(native.texture(
            native.NORMAL if slot == state["selected"] else native.OUTLINE))
        row.setTitleText(_engine_text(u"%03d   %s %s  %s" % (slot, star, name, tag)))
        row.setVisible(True)

    selected = state["selected"]
    selected_blueprint = None if selected is None else _slot_blueprint(garage, selected)
    enabled = selected_blueprint is not None and not _SAVE_JOB
    for name in ("favorite", "tag", "copy", "current"):
        state[name].setTouchEnabled(enabled)
        skin = native.PRIMARY if name == "current" else native.NORMAL
        state[name].loadTextureNormal(native.texture(skin if enabled else native.DISABLED))
    if selected is None:
        state["selected_label"].setString(_engine_text(u"未选择车位"))
        state["favorite"].setTitleText(_engine_text(u"收藏"))
        state["tag"].setTitleText(_engine_text(u"标签：未设"))
    else:
        tag_index = _tag(selected)
        tag_name = SINGLE_WONDER_TAGS[tag_index - 1] if tag_index else u"未设"
        state["selected_label"].setString(
            _engine_text(u"当前：%03d  %s" % (
                selected,
                u"空位" if selected_blueprint is None
                else _text(selected_blueprint.get("name", u"蓝图")))))
        state["favorite"].setTitleText(
            _engine_text(u"取消收藏" if _favorite(selected) else u"收藏"))
        state["tag"].setTitleText(_engine_text(u"标签：%s" % tag_name))
    state["favorite_filter"].setTitleText(
        _engine_text(u"收藏：%s" % (u"开" if state["favorites_only"] else u"关")))
    state["tag_filter_button"].setTitleText(
        _engine_text(u"标签：%s" % (
            u"全部" if state["tag_filter"] < 0
            else SINGLE_WONDER_TAGS[state["tag_filter"]])))
    state["page_label"].setString(
        _engine_text(u"%d/%d页  共%d个" % (state["page"] + 1, pages, len(slots))))


def _open_manager(panel):
    try:
        import local_identity
        if not local_identity._on_custom_endpoint():
            raise RuntimeError("请先连接私服或离线服")
        garage = _garage_module()
        if int(garage.cur_garage_mode) != SINGLE_WONDER_GARAGE_MODE:
            raise RuntimeError("120车位仅用于单人奇观车库")
        if _MANAGER_STATE[0] is not None:
            _close_manager()
        import local_native_ui as native
        frame = panel._frame.get_widget()
        frame_size = frame.getContentSize()
        width = min(980.0, float(frame_size.width) - 40)
        height = min(630.0, float(frame_size.height) - 28)
        root = native.surface(frame, width, height, frame_size.width * .5,
                              frame_size.height * .5, "LocalGarageManager")
        state = {
            "garage": garage,
            "panel": panel,
            "root": root,
            "query": "",
            "favorites_only": False,
            "tag_filter": -1,
            "page": 0,
            "selected": None,
            "rows": [],
            "visible_slots": [],
        }
        _MANAGER_STATE[0] = state
        state["empty"] = _raw_text(root, u"没有符合条件的蓝图", 24,
                                   width * .5, height * .5, native.SUBTLE)
        _raw_text(root, u"单人奇观 · 120车位", 28, 180, height - 34, native.TEAL)
        _raw_button(root, u"导出 ZIP", lambda: _batch_action("export_all", panel),
                    width - 330, height - 33, 146, 52, 20, native.OUTLINE)
        _raw_button(root, u"导入 ZIP", lambda: _batch_action("import_all", panel),
                    width - 172, height - 33, 146, 52, 20, native.OUTLINE)
        native.close_button(root, _close_manager, width, height)
        state["search"] = _raw_search_field(
            panel, root, width * .20, height - 115, width * .32)
        _raw_button(root, u"搜索", lambda: _apply_search(state),
                    width * .445, height - 115, width * .16, 58, 21)
        state["favorite_filter"] = _raw_button(
            root, u"收藏：关", lambda: _toggle_favorite_filter(state),
            width * .65, height - 115, width * .202, 58, 20)
        state["tag_filter_button"] = _raw_button(
            root, u"标签：全部", lambda: _cycle_tag_filter(state),
            width * .865, height - 115, width * .202, 58, 20)
        spacing = (height - 296) / 4.
        top = height - 153 - spacing / 2.
        for index in range(WONDER_MANAGER_PAGE_SIZE):
            def select(index=index):
                visible = state["visible_slots"]
                if index < len(visible):
                    state["selected"] = visible[index]
                    _render_manager(state)

            row = _raw_button(
                root, u"", select, width * (.265 + (index % 2) * .47),
                top - (index // 2) * spacing, width * .45, spacing - 5, 20,
                native.OUTLINE)
            state["rows"].append(row)

        state["selected_label"] = _raw_text(root, u"", 19, width * .25, 115)
        state["page_label"] = _raw_text(root, u"", 19, width * .71, 115)
        _raw_button(root, u"上一页", lambda: _turn_page(state, -1),
                    width * .535, 115, width * .13, 47, 18, native.OUTLINE)
        _raw_button(root, u"下一页", lambda: _turn_page(state, 1),
                    width * .89, 115, width * .13, 47, 18, native.OUTLINE)
        for index, (key, title, action) in enumerate((
                ("favorite", u"收藏", _toggle_favorite),
                ("tag", u"标签", _cycle_tag),
                ("copy", u"复制到空位", _copy_selected),
                ("current", u"设为当前", _set_current))):
            state[key] = _raw_button(
                root, title, lambda action=action: action(state),
                width * (.15 + index * .235), 49, width * .23, 74, 22,
                native.PRIMARY if key == "current" else native.NORMAL)
        _render_manager(state)
        import client2game
        client2game.s_request_blueprints_by_type(SINGLE_WONDER_GARAGE_MODE)
    except Exception as exc:
        _close_manager()
        _debug_log(u"manager open failed: %s\n%s" % (exc, traceback.format_exc()))
        _notify("无法打开120车位：%s" % exc)


def _apply_search(state):
    state["query"] = _field_text(state["search"])
    state["page"] = 0
    _render_manager(state)


def _toggle_favorite_filter(state):
    state["favorites_only"] = not state["favorites_only"]
    state["page"] = 0
    _render_manager(state)


def _cycle_tag_filter(state):
    state["tag_filter"] += 1
    if state["tag_filter"] >= len(SINGLE_WONDER_TAGS):
        state["tag_filter"] = -1
    state["page"] = 0
    _render_manager(state)


def _toggle_favorite(state):
    selected = state["selected"]
    if selected is None:
        return
    try:
        _setting_set(WONDER_FAVORITE_KEY % selected, 0 if _favorite(selected) else 1)
        _render_manager(state)
    except Exception as exc:
        _notify("收藏保存失败：%s" % exc)


def _cycle_tag(state):
    selected = state["selected"]
    if selected is None:
        return
    try:
        value = _tag(selected) + 1
        if value > len(SINGLE_WONDER_TAGS):
            value = 0
        _setting_set(WONDER_TAG_KEY % selected, value)
        _render_manager(state)
    except Exception as exc:
        _notify("标签保存失败：%s" % exc)


def _copy_selected(state):
    selected = state["selected"]
    if selected is None:
        return
    panel = state.get("panel")
    copy_to_empty(panel, selected)


def _set_current(state):
    selected = state["selected"]
    if selected is None:
        return
    try:
        set_current_wonder_slot(state["panel"], state["garage"], selected)
        _notify("已设为当前蓝图")
        _close_manager()
    except Exception as exc:
        _notify("设置当前蓝图失败：%s" % exc)


def _turn_page(state, direction):
    state["page"] += direction
    _render_manager(state)


def _refresh_manager(garage):
    state = _MANAGER_STATE[0]
    if state is not None and state.get("garage") is garage:
        _render_manager(state)


def _set_label(widget, text):
    try:
        node = widget.get_widget()
    except Exception:
        node = widget
    _set_node_label(node, text)


def _set_node_label(node, text, depth=0):
    if node is None or depth > 4:
        return False
    try:
        import ccui
        if isinstance(node, ccui.Button):
            node.setTitleText(_engine_text(text))
            return True
        if isinstance(node, ccui.Text):
            node.setString(_engine_text(text))
            return True
    except Exception:
        pass
    try:
        children = node.getChildren()
    except Exception:
        return False
    for child in children:
        if _set_node_label(child, text, depth + 1):
            return True
    return False


def _bind_button(button, callback):
    try:
        button.goc_event.reg_click_cb(lambda _widget: callback())
        return
    except Exception:
        pass
    try:
        import ccui

        def on_touch(_sender, event):
            if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
                callback()

        button.get_widget().addTouchEventListener(on_touch)
    except Exception:
        raise RuntimeError("车库按钮事件绑定失败")


class _NativeButton(object):
    def __init__(self, node):
        self.node = node

    def get_widget(self):
        return self.node


def _tool_button(panel, name, title, x, y, callback):
    import cc
    import ccui
    box = ccui.Layout.create()
    box.setContentSize(cc.Size(148, 46))
    box.setAnchorPoint(cc.Vec2(0.5, 0.5))
    box.setPosition(x, y)
    import local_native_ui as native
    _raw_button(box, title, callback, 74, 23, 154, 49, 20, native.OUTLINE)
    panel._frame.get_widget().addChild(box, 120, name)
    return _NativeButton(box)


def _new_button(panel, anchor, title, name, x, y):
    button = None
    try:
        button = anchor.clone(panel)
    except Exception:
        button = None
    if button is None:
        import cc
        import ccui
        import const_res
        button = ccui.Button.create()
        button.setTitleText(_engine_text(title))
        try:
            button.setTitleFontName(_engine_text(const_res.FONT_PATH))
        except (AttributeError, TypeError) as exc:
            _debug_log("garage button font: %s" % exc)
        button.setTitleFontSize(22)
        button.setContentSize(cc.Size(160, 52))
    if not hasattr(button, "get_widget"):
        button = _NativeButton(button)
    _set_label(button, title)
    frame = panel._frame
    node = button.get_widget()
    parent = frame.get_widget()
    parent.addChild(node, 120, name)
    node.setPosition(x, y)
    return button


def _ensure_buttons(panel):
    for button in getattr(panel, "_local_archive_buttons", ()):
        try:
            if button.get_widget().getParent() is not None:
                return
        except Exception:
            break
    export_anchor = getattr(panel, "_btn_modify", None)
    import_anchor = getattr(panel, "_btn_share", None)
    if import_anchor is None:
        import_anchor = getattr(panel, "_btn_close", None) or export_anchor
    width = panel._frame.get_width()
    export = _new_button(
        panel, export_anchor, "导出车库", "LocalGarageExport",
        width * 0.5 - 120.0, 54.0)
    import_ = _new_button(
        panel, import_anchor, "导入车库", "LocalGarageImport",
        width * 0.5, 54.0)
    manager = _tool_button(
        panel, "LocalGarage120", "120车位", width * 0.5 - 155.0, 254.0,
        lambda: _open_manager(panel))
    for button in (export, import_):
        try:
            import cc
            button.get_widget().setContentSize(cc.Size(104, 44))
            button.get_widget().setScale(0.82)
            button.get_widget().setVisible(True)
        except (AttributeError, TypeError) as exc:
            _debug_log("garage button size: %s" % exc)
    _bind_button(export, lambda: export_selected(panel))
    _bind_button(import_, lambda: import_selected(panel))
    panel._local_archive_buttons = (export, import_, manager)
    panel._local_garage120_button = manager
    _refresh_manager_button(panel)


def _refresh_manager_button(panel):
    button = getattr(panel, "_local_garage120_button", None)
    if button is None:
        return
    try:
        mode = getattr(panel, "_cur_garage_mode", None)
        if mode is None:
            mode = _garage_module().cur_garage_mode
        button.get_widget().setVisible(int(mode) == SINGLE_WONDER_GARAGE_MODE)
    except (AttributeError, RuntimeError) as exc:
        _debug_log("garage button visibility: %s" % exc)


def _install(namespace):
    panel_cls = namespace.get("Panel")
    if panel_cls is None:
        raise RuntimeError("garage panel class is missing")
    if namespace.get("_local_garage_archive_installed"):
        return
    _TIMER_API[:] = [namespace["timer"]]
    original = panel_cls.loaded
    original_mode_change = getattr(panel_cls, "_on_mode_change", None)

    def loaded(self):
        result = original(self)
        try:
            _ensure_buttons(self)
            _refresh_manager_button(self)
        except Exception as exc:
            print("[garage-archive] button injection failed: %s" % exc)
        return result

    panel_cls.loaded = loaded

    def on_mode_change(self, *args):
        result = original_mode_change(self, *args)
        try:
            _refresh_manager_button(self)
        except Exception as exc:
            print("[garage-archive] mode button refresh failed: %s" % exc)
        return result

    if original_mode_change is not None:
        panel_cls._on_mode_change = on_mode_change
    namespace["_local_garage_archive_installed"] = True


def _install_id_mapping():
    from share import share_func
    original = share_func.get_garage_type
    if getattr(original, "_local_wonder120", False):
        return

    def get_garage_type(blueprint_id):
        if wonder_slot_from_id(blueprint_id) is not None:
            return SINGLE_WONDER_GARAGE_MODE
        return original(blueprint_id)

    get_garage_type._local_wonder120 = True
    share_func.get_garage_type = get_garage_type


def install(namespace):
    """Install the native garage tools without changing original rows."""
    try:
        _install_id_mapping()
        _install(namespace)
    except Exception as exc:
        print("[garage-archive] install failed: %s" % exc)
