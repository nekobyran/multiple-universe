# -*- coding: utf-8 -*-
"""Persistent cross-type skill groups for the original in-match control panel.

The group is an input-layer preset.  It never edits the blueprint or the native
``skill_plan``.  Each child is resolved through the native button handler and
started through the original weapon component, so the original cooldown,
ammunition, fuel and conflict checks remain authoritative.  Releasing the group
calls the same component's native stop path.
"""

from __future__ import unicode_literals

import io
import json
import os

try:
    _UNICODE = unicode  # noqa: F821 - Python 2
except NameError:
    _UNICODE = str

FORMAT_NAME = "astracraft2.skill-groups.v1"
FILE_NAME = "skill-groups.json"
INTERVALS_MS = (0, 80, 120, 180, 250)
MIN_GROUP_SKILLS = 2
MAX_GROUP_SKILLS = 10
MAX_SKILL_INDEX = 249
_FONT = "ui/font/regular.ttf"
_BUTTON_X = -410.0
_BUTTON_Y = 330.0

_HUDS = {}
_INSTALLED = [False]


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
    except Exception as error:
        print("[skill-groups] notification failed: %s" % error)


def _debug_log(message):
    print("[skill-groups] %s" % message)


def _integer(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _empty_data():
    return {"format": FORMAT_NAME, "vehicles": {}}


def _atomic_write(path, value):
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    temporary = "%s.%d.tmp" % (path, os.getpid())
    with io.open(temporary, "w", encoding="utf-8") as handle:
        handle.write(_text(value))
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except (AttributeError, OSError):
            pass
    try:
        replace = getattr(os, "replace", None)
        if replace is not None:
            replace(temporary, path)
        else:
            if os.path.exists(path):
                os.remove(path)
            os.rename(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


class GroupSpec(object):
    __slots__ = ("skills", "interval_ms")

    def __init__(self, skills, interval_ms):
        self.skills = tuple(skills)
        self.interval_ms = int(interval_ms)

    def as_record(self):
        return {
            "skills": list(self.skills),
            "interval_ms": self.interval_ms,
            "trigger": "hold",
        }


def normalize_group(value):
    if not isinstance(value, dict):
        return None
    raw_skills = value.get("skills")
    if not isinstance(raw_skills, (list, tuple)):
        return None
    skills = []
    for item in raw_skills:
        skill = _integer(item)
        if skill is None or skill < 0 or skill > MAX_SKILL_INDEX:
            return None
        if skill not in skills:
            skills.append(skill)
    if not MIN_GROUP_SKILLS <= len(skills) <= MAX_GROUP_SKILLS:
        return None
    interval = _integer(value.get("interval_ms", value.get("interval", 0)))
    if interval not in INTERVALS_MS:
        return None
    trigger = value.get("trigger", "hold")
    if trigger not in (None, "hold"):
        return None
    return GroupSpec(skills, interval)


class GroupStore(object):
    def __init__(self, path=None):
        self.path = path

    def _default_path(self):
        import game3d
        return os.path.join(game3d.get_doc_dir(), FILE_NAME)

    def _path(self):
        return self.path or self._default_path()

    def load(self):
        data = _empty_data()
        path = self._path()
        if not os.path.isfile(path):
            return data
        try:
            with io.open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except Exception as error:
            _debug_log("cannot read %s: %s" % (path, error))
            return data
        if not isinstance(raw, dict) or raw.get("format") != FORMAT_NAME:
            _debug_log("ignored incompatible group file %s" % path)
            return data
        vehicles = raw.get("vehicles")
        if not isinstance(vehicles, dict):
            _debug_log("ignored invalid vehicle table in %s" % path)
            return data
        for vehicle, value in vehicles.items():
            group = normalize_group(value)
            if group is not None:
                data["vehicles"][_text(vehicle)] = group.as_record()
        return data

    def group(self, vehicle):
        value = self.load()["vehicles"].get(_text(vehicle))
        return normalize_group(value)

    def save(self, vehicle, skills, interval_ms):
        group = normalize_group({
            "skills": list(skills),
            "interval_ms": interval_ms,
            "trigger": "hold",
        })
        if group is None:
            raise ValueError("技能组需要 2 至 10 个有效技能，且间隔必须为 0、80、120、180 或 250 毫秒")
        data = self.load()
        data["vehicles"][_text(vehicle)] = group.as_record()
        _atomic_write(
            self._path(),
            json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        return group

    def split(self, vehicle):
        data = self.load()
        existed = _text(vehicle) in data["vehicles"]
        if existed:
            del data["vehicles"][_text(vehicle)]
            _atomic_write(
                self._path(),
                json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        return existed


def _garage_key():
    try:
        import xgame.module as module
        garage = getattr(module, "garage", None)
        if garage is None:
            return None
        mode = _integer(getattr(garage, "cur_garage_mode", None))
        getter = getattr(garage, "get_cur_blueprint", None)
        blueprint = getter() if getter is not None else None
        blueprint_id = None
        if hasattr(blueprint, "get"):
            blueprint_id = _integer(blueprint.get("id"))
        if blueprint_id is None:
            blueprint_id = _integer(getattr(garage, "cur_selected_index", None))
        if mode is None or blueprint_id is None:
            return None
        return "garage:%d:%d" % (mode, blueprint_id)
    except Exception as error:
        _debug_log("garage key unavailable: %s" % error)
        return None


def skill_handlers(panel):
    handlers = getattr(panel, "skill_handler_dict", None)
    if not isinstance(handlers, dict):
        return {}
    result = {}
    for key, handler in handlers.items():
        index = _integer(key)
        if index is not None and handler is not None:
            result[index] = handler
    return result


def vehicle_key(panel):
    key = _garage_key()
    if key is not None:
        return key
    parts = []
    for index, handler in sorted(skill_handlers(panel).items()):
        parts.append("%d=%s" % (index, getattr(handler, "_skill_id", "?")))
    return "loadout:" + ",".join(parts)


def _skill_name(handler, index):
    skill_id = getattr(handler, "_skill_id", None)
    try:
        from staticdata import info_block
        row = info_block.DATA.get(skill_id)
        name = row.get("name") if hasattr(row, "get") else None
        if name:
            return _text(name)
    except Exception as error:
        _debug_log("skill name %s unavailable: %s" % (skill_id, error))
    return "技能键 %d" % (index + 1)


def _safe_stop(component):
    try:
        component.touch_stop()
        return True
    except Exception as error:
        _debug_log("native skill stop failed: %s" % error)
        return False


def _default_scheduler(delay, callback):
    from utils import timer
    return timer.once(delay, callback)


class SkillGroupController(object):
    def __init__(self, panel, store=None, vehicle_key_provider=None,
                 scheduler=None):
        self.panel = panel
        self.store = store or GroupStore()
        self._vehicle_key_provider = vehicle_key_provider or vehicle_key
        self._scheduler = scheduler or _default_scheduler
        self._pressed = False
        self._token = 0
        self._active = []
        self._scheduled_handle = None
        self._scheduled_callback = None
        self.last_error = None
        self.last_result = {}

    def key(self):
        return self._vehicle_key_provider(self.panel)

    def current_group(self):
        return self.store.group(self.key())

    def available_skills(self):
        return sorted(skill_handlers(self.panel))

    def _target(self, index):
        handler = skill_handlers(self.panel).get(index)
        if handler is None:
            return None
        return (index, handler)

    def _panel_ready(self):
        if getattr(self.panel, "disable", False):
            return False
        if getattr(self.panel, "updating_skill_btns", False):
            return False
        try:
            import xgame.module as module
            state = getattr(module, "gameplay_state", None)
            settle = getattr(state, "in_settle", None)
            if settle is not None and settle():
                return False
        except Exception as error:
            _debug_log("gameplay state unavailable: %s" % error)
        return True

    def _start(self, target):
        index, handler = target
        try:
            check = getattr(handler, "skill_pre_check", None)
            if check is None or not check():
                return False, index
        except Exception as error:
            self.last_error = "技能%d 预检失败: %s" % (index, error)
            _debug_log(self.last_error)
            return False, index
        try:
            import xgame.entity as entity
            weapon_blocks = []
            for block_id in getattr(handler, "weapon_block_ids", ()):
                block = entity.get(block_id)
                if block is not None and getattr(block, "skill", None) is not None:
                    weapon_blocks.append(block)
            if not weapon_blocks:
                return False, index
            active_blocks = weapon_blocks
            uniform_check = getattr(handler, "if_check_uniformity", None)
            filter_uniform = getattr(handler, "filter_skill_by_uniformity", None)
            if (uniform_check is not None and filter_uniform is not None and
                    uniform_check()):
                active_blocks = filter_uniform(weapon_blocks)
            started = []
            try:
                for block in active_blocks:
                    component = block.skill
                    component.touch_start()
                    started.append(component)
            except Exception:
                for component in reversed(started):
                    _safe_stop(component)
                raise
            if not started:
                return False, index
            self._active.extend(block.skill for block in weapon_blocks)
            return True, index
        except Exception as error:
            self.last_error = "技能%d 启动失败: %s" % (index, error)
            _debug_log(self.last_error)
            return False, index

    def _cancel_timer(self):
        handle, self._scheduled_handle = self._scheduled_handle, None
        self._scheduled_callback = None
        if handle is None:
            return
        for name in ("cancel", "stop", "kill"):
            cancel = getattr(handle, name, None)
            if cancel is not None:
                try:
                    cancel()
                except Exception as error:
                    _debug_log("scheduled skill cancel failed: %s" % error)
                return

    def _schedule(self, token, targets, position, interval):
        if position >= len(targets):
            return
        self._cancel_timer()

        def due():
            self._scheduled_handle = None
            self._scheduled_callback = None
            if token != self._token or not self._pressed:
                return
            started, index = self._start(targets[position])
            if started:
                self.last_result["started"].append(index)
            else:
                self.last_result["skipped"].append(index)
            if token == self._token and self._pressed:
                self._schedule(token, targets, position + 1, interval)

        self._scheduled_callback = due
        try:
            self._scheduled_handle = self._scheduler(
                interval / 1000.0, due)
            if self._scheduled_handle is None:
                raise RuntimeError("timer returned no handle")
        except Exception as error:
            self._scheduled_callback = None
            self.last_error = "轮射计时失败: %s" % error
            _debug_log(self.last_error)

    def press(self):
        if self._pressed:
            return "busy"
        if not self._panel_ready():
            return "disabled"
        if self._active or self._scheduled_handle is not None:
            self.release()
        self._pressed = True
        self._token += 1
        token = self._token
        self.last_error = None
        self.last_result = {"started": [], "skipped": [], "scheduled": 0}
        group = self.current_group()
        if group is None:
            self._pressed = False
            return "no_group"
        targets = []
        for index in group.skills:
            target = self._target(index)
            if target is not None:
                targets.append(target)
        if not targets:
            self._pressed = False
            return "no_skills"
        if group.interval_ms == 0:
            for target in targets:
                started, index = self._start(target)
                if started:
                    self.last_result["started"].append(index)
                else:
                    self.last_result["skipped"].append(index)
            return "started" if self.last_result["started"] else "unavailable"
        started, index = self._start(targets[0])
        if started:
            self.last_result["started"].append(index)
        else:
            self.last_result["skipped"].append(index)
        if len(targets) > 1:
            self.last_result["scheduled"] = len(targets) - 1
            self._schedule(token, targets, 1, group.interval_ms)
        return "started" if started or self._scheduled_handle else "unavailable"

    def release(self):
        self._pressed = False
        self._token += 1
        self._cancel_timer()
        active, self._active = self._active, []
        stopped = 0
        for component in reversed(active):
            if _safe_stop(component):
                stopped += 1
        self.last_result["stopped"] = stopped
        return stopped

    def save_group(self, skills, interval_ms):
        self.release()
        try:
            self.store.save(self.key(), skills, interval_ms)
            self.last_error = None
            return True
        except Exception as error:
            self.last_error = _text(error)
            _debug_log(self.last_error)
            _notify(self.last_error)
            return False

    def split(self):
        self.release()
        try:
            existed = self.store.split(self.key())
            self.last_error = None
            return existed
        except Exception as error:
            self.last_error = "拆分保存失败: %s" % error
            _debug_log(self.last_error)
            _notify(self.last_error)
            return False


def _add_child(parent, child):
    # The HUD stores a widget wrapper, while the editor supplies a raw layout.
    if hasattr(parent, "get_widget"):
        parent = parent.get_widget()
    add = getattr(parent, "addChild", None)
    if add is None:
        raise RuntimeError("UI parent cannot add a child")
    add(child)


def _new_button(parent, title, callback, x, y, width=92, height=44, size=18):
    import cc
    import ccui
    button = ccui.Button.create()
    import local_native_ui as native
    skin = native.PRIMARY if title == "保存" else native.OUTLINE
    native.style(button, skin, width, height)
    button.setTitleText(_engine_text(title))
    button.setTitleFontSize(size)
    button.setPosition(x, y)
    button.setTouchEnabled(True)
    button.addTouchEventListener(callback)
    _add_child(parent, button)
    return button


def _new_label(parent, text, size, x, y, color=None):
    import cc
    import ccui
    label = ccui.Text.create()
    label.setFontName(_engine_text(_FONT))
    label.setFontSize(size)
    label.setString(_engine_text(text))
    import local_native_ui as native
    label.setTextColor(cc.Color4B(*native.INK) if color is None else color)
    label.setPosition(x, y)
    _add_child(parent, label)
    return label


def _remove(node):
    if node is None:
        return
    cleanup = getattr(node, "removeFromParentAndCleanup", None)
    if cleanup is not None:
        cleanup(True)
        return
    remove = getattr(node, "removeFromParent", None)
    if remove is not None:
        remove()
        return
    parent = getattr(node, "getParent", lambda: None)()
    if parent is not None:
        remove_child = getattr(parent, "removeChild", None)
        if remove_child is not None:
            remove_child(node, True)


def _event_value(ccui, name):
    return getattr(ccui, name, None)


def _is_event(event, expected):
    return expected is not None and event == expected


def _default_position(panel):
    props = getattr(panel, "skill_btn_property_dict", None)
    if isinstance(props, dict) and props:
        try:
            first = props[sorted(props.keys())[0]]
            return float(first[0]) + 96.0, float(first[1])
        except (KeyError, IndexError, TypeError, ValueError):
            pass
    return _BUTTON_X, _BUTTON_Y


def _on_release(action, *args):
    import ccui
    def callback(widget, event):
        if _is_event(event, _event_value(ccui, "WIDGET_TOUCHEVENTTYPE_ENDED")):
            action(*args)
    return callback


class _GroupEditor(object):
    def __init__(self, hud):
        self.hud = hud
        self.panel = hud.panel
        self.controller = hud.controller
        self.root = None
        self.rows = {}
        group = self.controller.current_group()
        self.selected = list(group.skills) if group is not None else []
        self.interval_ms = group.interval_ms if group is not None else 0
        try:
            self._open()
        except Exception:
            if self.root is not None:
                import local_native_ui as native
                native.dismiss(self.root)
            self.root = None
            raise

    def _open(self):
        import cc
        import ccui
        frame = cc.Director.getInstance().getRunningScene()
        frame_size = frame.getContentSize()
        import local_native_ui as native
        width = min(860.0, float(frame_size.width) - 44)
        height = min(624.0, float(frame_size.height) - 32)
        root = native.surface(frame, width, height, frame_size.width / 2.,
                              frame_size.height / 2., "LocalSkillGroups", z=9000)
        self.root = root
        _new_label(root, "技能组合键", 28, 146, height - 34, cc.Color4B(*native.TEAL))
        native.close_button(root, self.close, width, height)
        _new_label(root, "按选择顺序轮射。按住组合键施放，松开停止。", 20,
                   width / 2.0, height - 98)

        handlers = skill_handlers(self.panel)
        indices = sorted(handlers)[:MAX_GROUP_SKILLS]
        if len(indices) < MIN_GROUP_SKILLS:
            raise RuntimeError("当前车辆少于两个可用技能")
        available = set(indices)
        self.selected = [index for index in self.selected
                         if index in available]
        columns = 2
        left = width * 0.25
        right = width * 0.75
        step = (height - 274.0) / 5.0
        top = height - 124.0 - step * .5
        for position, index in enumerate(indices):
            x = left if position % columns == 0 else right
            y = top - (position // columns) * step
            callback = _on_release(self._toggle, index)
            self.rows[index] = _new_button(
                root, "", callback, x, y, width * 0.43, step - 8, 21)
        self.interval_button = _new_button(
            root, "", lambda widget, event: self._cycle_interval()
            if _is_event(event, _event_value(
                ccui, "WIDGET_TOUCHEVENTTYPE_ENDED")) else None,
            width * 0.32, 118, width * 0.34, 50, 20)
        self.status = _new_label(root, "", 21, width * 0.70, 118)
        for x, label, action in ((.375, "拆分", self._split), (.625, "保存", self._save)):
            _new_button(
                root, label, _on_release(action),
                width * x, 48, width * .23, 70, 22)
        self._render()

    def _render(self):
        import local_native_ui as native
        handlers = skill_handlers(self.panel)
        for index, button in self.rows.items():
            chosen = index in self.selected
            mark = str(self.selected.index(index) + 1) if chosen else "○"
            button.loadTextureNormal(native.texture(native.NORMAL if chosen else native.OUTLINE))
            button.setTitleText(_engine_text(
                "%s %s" % (mark, _skill_name(handlers[index], index))))
        interval = ("齐射" if self.interval_ms == 0
                    else "%d毫秒轮射" % self.interval_ms)
        self.interval_button.setTitleText(_engine_text("节奏：" + interval))
        self.status.setString(_engine_text(
            "已选 %d/%d" % (len(self.selected), MAX_GROUP_SKILLS)))

    def _toggle(self, index):
        if index in self.selected:
            self.selected.remove(index)
        elif len(self.selected) < MAX_GROUP_SKILLS:
            self.selected.append(index)
        else:
            _notify("最多组合 10 个技能")
        self._render()

    def _cycle_interval(self):
        position = INTERVALS_MS.index(self.interval_ms)
        self.interval_ms = INTERVALS_MS[(position + 1) % len(INTERVALS_MS)]
        self._render()

    def _save(self):
        if not self.controller.save_group(self.selected, self.interval_ms):
            return
        self.hud.refresh()
        self.close()

    def _split(self):
        self.controller.split()
        self.hud.refresh()
        self.close()

    def close(self):
        import local_native_ui as native
        native.dismiss(self.root)
        self.root = None
        self.hud.editor = None
        self.hud.refresh()


class SkillGroupHud(object):
    def __init__(self, panel, controller):
        self.panel = panel
        self.controller = controller
        self.group_button = None
        self.setup_button = None
        self.editor = None
        self._hidden_buttons = {}
        self._create_buttons()
        self.refresh()

    def _create_buttons(self):
        import ccui
        parent = getattr(self.panel, "_btn", None)
        if parent is None:
            parent = self.panel._frame.get_widget()
        x, y = _default_position(self.panel)
        try:
            self.group_button = _new_button(
                parent, "组合键", self._on_group_touch, x, y, 96, 50, 18)
            self.setup_button = _new_button(
                parent, "组合设置", self._on_setup_touch, x, y - 54, 114, 42, 18)
        except Exception:
            _remove(self.group_button)
            _remove(self.setup_button)
            self.group_button = None
            self.setup_button = None
            raise

    def _on_group_touch(self, widget, event):
        import ccui
        if self.editor is not None:
            return
        if _is_event(event, _event_value(
                ccui, "WIDGET_TOUCHEVENTTYPE_BEGAN")):
            self.controller.press()
        elif (_is_event(event, _event_value(
                ccui, "WIDGET_TOUCHEVENTTYPE_ENDED")) or
              _is_event(event, _event_value(
                  ccui, "WIDGET_TOUCHEVENTTYPE_CANCELED"))):
            self.controller.release()

    def _on_setup_touch(self, widget, event):
        import ccui
        if not _is_event(event, _event_value(
                ccui, "WIDGET_TOUCHEVENTTYPE_ENDED")):
            return
        self.controller.release()
        if self.editor is not None:
            self.editor.close()
            return
        try:
            self.editor = _GroupEditor(self)
            self.group_button.setTouchEnabled(False)
        except Exception as error:
            self.editor = None
            _debug_log("group editor unavailable: %s" % error)
            _notify("无法打开技能组设置：%s" % error)

    def _restore_hidden(self, keep=None):
        keep = keep or {}
        for index, item in list(self._hidden_buttons.items()):
            widget, touch_enabled, opacity = item
            current = (getattr(self.panel, "skill_btn", None) or {}).get(index)
            if index in keep and current is widget:
                continue
            try:
                if touch_enabled is not None:
                    widget.setTouchEnabled(touch_enabled)
                if opacity is not None:
                    widget.setOpacity(opacity)
            except Exception as error:
                _debug_log("native button restore %d failed: %s" % (index, error))
            del self._hidden_buttons[index]

    def _hide_group_buttons(self, group):
        widgets = getattr(self.panel, "skill_btn", None)
        if not isinstance(widgets, dict):
            return
        wanted = {}
        if group is not None:
            for index in group.skills:
                widget = widgets.get(index)
                if widget is not None:
                    wanted[index] = widget
        self._restore_hidden(wanted)
        for index, widget in wanted.items():
            if index in self._hidden_buttons:
                continue
            touch_enabled = None
            opacity = None
            try:
                getter = getattr(widget, "isTouchEnabled", None)
                touch_enabled = getter() if getter is not None else None
                getter = getattr(widget, "getOpacity", None)
                opacity = getter() if getter is not None else None
                widget.setTouchEnabled(False)
                widget.setOpacity(0)
                self._hidden_buttons[index] = (widget, touch_enabled, opacity)
            except Exception as error:
                _debug_log("native button hide %d failed: %s" % (index, error))

    def refresh(self):
        if self.group_button is None:
            return
        handlers = skill_handlers(self.panel)
        visible = len(handlers) >= MIN_GROUP_SKILLS
        self.group_button.setVisible(visible)
        self.setup_button.setVisible(visible)
        try:
            self.group_button.setTouchEnabled(self.editor is None)
        except AttributeError:
            pass
        group = self.controller.current_group() if visible else None
        self._hide_group_buttons(group)
        self.group_button.setTitleText(_engine_text(
            "组合%d" % len(group.skills) if group is not None else "组合键"))
        x, y = _default_position(self.panel)
        self.group_button.setPosition(x, y)
        self.setup_button.setPosition(x, y - 54)

    def release(self):
        self.controller.release()

    def close_editor(self):
        if self.editor is not None:
            self.editor.close()

    def close(self):
        self.controller.release()
        self.close_editor()
        self._restore_hidden()
        _remove(self.group_button)
        _remove(self.setup_button)
        self.group_button = None
        self.setup_button = None


def _attach(panel):
    key = id(panel)
    existing = _HUDS.get(key)
    if existing is not None and existing[0] is panel:
        existing[1].refresh()
        return existing[1]
    try:
        controller = SkillGroupController(panel)
        hud = SkillGroupHud(panel, controller)
        _HUDS[key] = (panel, hud)
        return hud
    except Exception as error:
        _debug_log("panel hook failed: %s" % error)
        _notify("技能组界面未加载：%s" % error)
        return None


def _hud(panel):
    item = _HUDS.get(id(panel))
    return item[1] if item is not None and item[0] is panel else None


def _detach(panel):
    item = _HUDS.pop(id(panel), None)
    if item is not None and item[0] is panel:
        item[1].close()


def _wrap(panel_class, name, after):
    current = getattr(panel_class, name)
    if getattr(current, "_astracraft_local_skill_groups_wrapped", False):
        return

    def wrapper(self, *args, **kwargs):
        result = current(self, *args, **kwargs)
        try:
            after(self)
        except Exception as error:
            _debug_log("%s hook failed: %s" % (name, error))
        return result

    wrapper._astracraft_local_skill_groups_wrapped = True
    setattr(panel_class, name, wrapper)


def install():
    if _INSTALLED[0]:
        return True
    try:
        from xgame.panel.main import input_mobile_right_panel
        panel_class = input_mobile_right_panel.Panel
    except Exception as error:
        _debug_log("native right panel unavailable: %s" % error)
        return False
    _wrap(panel_class, "loaded", lambda panel: _attach(panel))
    _wrap(panel_class, "on_enter_scene", lambda panel: (
        _hud(panel).refresh() if _hud(panel) is not None else _attach(panel)))
    _wrap(panel_class, "update_skill_btn", lambda panel: (
        _hud(panel).refresh() if _hud(panel) is not None else _attach(panel)))
    _wrap(panel_class, "on_tank_update", lambda panel: (
        _hud(panel).refresh() if _hud(panel) is not None else _attach(panel)))
    _wrap(panel_class, "refresh_panel", lambda panel: (
        _hud(panel).refresh() if _hud(panel) is not None else _attach(panel)))
    _wrap(panel_class, "on_hide", lambda panel: (
        (_hud(panel).release(), _hud(panel).close_editor())
        if _hud(panel) is not None else None))
    _wrap(panel_class, "on_destroy", _detach)
    _INSTALLED[0] = True
    return True
