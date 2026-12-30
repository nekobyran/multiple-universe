# -*- coding: utf-8 -*-
"""Rotary controls embedded in the original game's assembly editor."""
from __future__ import unicode_literals

import math
import local_rotary as rotary
import local_rotary_editor as editor
import local_rotary_editor_graph as graph
import local_rotary_visual as visual

_SESSION = [None]
_ISSUES = {"misaligned": "传动方向不一致", "side_transmission": "侧面不能传动转轴",
           "fixed_connection": "随动附件连接回固定结构", "multiple_drivers": "附件有多个驱动"}


def _notify(message):
    from common.message import message as native_message
    native_message.show_custom_message(editor._engine_text(message))


def _error_text(error):
    if len(error.args) == 1:
        value = error.args[0]
        try:
            if isinstance(value, unicode):
                return value
        except NameError:
            if isinstance(value, str):
                return value
    return repr(error)


def _position(value):
    return graph._tuple(value)


def _tank():
    from xgame import entity
    tank = entity.get("editor_tank")
    if tank is None or tank.block_mgr.is_loading:
        raise RuntimeError("编辑器方块尚未加载完成")
    return tank


def _selected_axis():
    from xgame import entity, module
    block = module.editor.selected_block_ent
    if block is not None and not hasattr(block, "build"):
        block = entity.get(block)
    if block is None or block.build.block_cfg["type_id"] != rotary.AXIS:
        raise RuntimeError("请先选中转轴块")
    return _position(block.build.local_position)


def _button(parent, title, x, y, callback):
    import ccui
    import local_native_ui as native
    button = ccui.Button.create()
    native.style(button, native.OUTLINE, 112, 42)
    button.setTitleText(editor._engine_text(title))
    button.setTitleFontSize(17)
    button.setPosition(x, y)

    def touch(_sender, event):
        if event == ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            try:
                callback()
            except Exception as error:
                print("[local-rotary] editor action failed: %r" % error)
                _notify("转轴操作失败：%s" % _error_text(error))

    button.addTouchEventListener(touch)
    parent.addChild(button, 8)
    return button


def _existing_bindings(blueprint):
    axes = set(_position(block["pos"]) for block in blueprint.get("plan", ())
               if block.get("type") == rotary.AXIS)
    result = {}
    for button in blueprint.get("skill_plan", ()):
        for point in button.get("block_positions", ()):
            point = _position(point)
            if point in axes:
                result.setdefault(point, set()).add(button["index"])
    return result


def _merge_bindings(blueprint, bindings, previous):
    axes = set(_position(block["pos"]) for block in blueprint.get("plan", ())
               if block.get("type") == rotary.AXIS)
    tracked = axes.union(previous)
    cleaned = []
    for source in blueprint.get("skill_plan", ()):
        button = dict(source)
        old = list(button.get("block_positions", ()))
        button["block_positions"] = [point for point in old if _position(point) not in tracked]
        if button["block_positions"] or len(button["block_positions"]) == len(old):
            cleaned.append(button)
    blueprint["skill_plan"] = cleaned
    for position, indexes in bindings.items():
        if position in axes:
            for index in sorted(indexes):
                editor.bind_axis(blueprint, position, index)


def _same_plan(first, second):
    def signature(plan):
        return sorted((block["type"], _position(block["pos"]), block["rot"])
                      for block in plan)
    return signature(first) == signature(second)


class EditorControls(object):
    def __init__(self, panel):
        from xgame import events, module
        self.panel = panel
        self.originals = []
        self.angle = 0.0
        self.preview_root = None
        self.tank_id = None
        source = module.garage.get_cur_blueprint() or {}
        self.blueprint_id = source.get("id")
        self.bindings = _existing_bindings(source)
        self.previous_axes = set(self.bindings)
        frame = panel._frame.get_widget()
        size = frame.getContentSize()
        self.buttons = [
            _button(frame, "绑定转轴", size.width - 76, size.height - 164, self.bind),
            _button(frame, "试转90°", size.width - 196, size.height - 164, self.preview),
            _button(frame, "转轴复位", size.width - 316, size.height - 164, self.reset),
        ]
        self.change_events = (events.add_block, events.del_block,
                              events.editor_tank_after_update_with_blueprint)
        for event in self.change_events:
            event.add(self.changed)
        events.all_models_loaded.add(self.models_loaded)
        self.refresh_visuals()

    def current(self):
        tank = _tank()
        return tank, {"plan": tank.block_mgr.serialize(),
                      "skill_plan": tank.button_plan.serialize_skill_plan()}

    def changed(self, *args):
        self.reset()

    def models_loaded(self, owner, *args):
        from xgame import entity
        if owner is entity.get("editor_tank") and self.preview_root is None:
            self.refresh_visuals()

    def refresh_visuals(self):
        try:
            tank = _tank()
        except RuntimeError:
            return
        self.tank_id = tank.id
        states = {}
        for block in tank.block_mgr.all_block_ents:
            if visual.block_kind(block) not in rotary.BLOCKS:
                continue
            initial = _position(block.build.local_position)
            states[id(block)] = (block.build.local_transform_mtx, 0.0, (initial, 0.0))
        try:
            visual.sync(tank, states)
        except Exception as error:
            print("[local-rotary] editor model refresh failed: %r" % error)
            _notify("转轴模型刷新失败")

    def bind(self):
        position = _selected_axis()
        if position in self.bindings:
            _notify("该转轴已绑定技能 %s" % ", ".join(str(i + 1) for i in sorted(self.bindings[position])))
            return
        unused_tank, blueprint = self.current()
        used = set(row["index"] for row in blueprint["skill_plan"])
        for indexes in self.bindings.values():
            used.update(indexes)
        index = next((value for value in range(256) if value not in used), None)
        if index is None:
            raise RuntimeError("没有可用的技能编号")
        self.bindings[position] = set((index,))
        _notify("转轴已绑定技能 %d，保存蓝图后生效" % (index + 1))

    def preview(self):
        import math3d
        from share import share_const
        tank, blueprint = self.current()
        result = graph.analyze(blueprint)
        if not result["drivers"]:
            raise RuntimeError("转轴没有连接到核心")
        try:
            selected = _selected_axis()
        except RuntimeError:
            selected = None
        matching = [root for root, driver in result["drivers"].items()
                    if selected in driver["chain"]]
        if not matching and len(result["drivers"]) == 1:
            matching = list(result["drivers"])
        if len(matching) != 1:
            raise RuntimeError("请选择要预览的转轴")
        root = matching[0]
        driver = result["drivers"][root]
        if driver["blocked"]:
            issue = next(row for row in result["diagnostics"]
                         if row.get("axis") == root or row.get("other_axis") == root)
            links = issue.get("path") or issue.get("block")
            if issue.get("other_path"):
                links = (links, issue["other_path"])
            raise RuntimeError("%s，连接 %s" % (_ISSUES.get(issue["kind"], "装配冲突"), links))
        if self.preview_root != root:
            self.reset()
            self.preview_root = root
        else:
            self._restore()
        angle = (self.angle + math.pi / 2.0) % (2.0 * math.pi)
        axis = driver["axis"]
        turn = next(i for i in range(3) if axis[i])
        rotate = (math3d.matrix.make_rotation_x, math3d.matrix.make_rotation_y,
                  math3d.matrix.make_rotation_z)[turn](axis[turn] * angle)
        members = set(driver["members"])
        pending = []
        states = {}
        for block in tank.block_mgr.all_block_ents:
            initial = _position(block.build.local_position)
            kind = visual.block_kind(block)
            if initial not in members and kind not in rotary.BLOCKS:
                continue
            matrix = None
            if initial in members:
                position, unused_rotation = rotary.pose(initial, root, axis, angle)
                matrix = block.build.local_rotation.to_matrix() * rotate
                matrix.translation = math3d.vector(*position) * float(share_const.BLOCK_SIZE)
                pending.append((block, matrix))
            if kind in rotary.BLOCKS:
                if matrix is None:
                    matrix = block.build.local_transform_mtx
                rotor_angle = angle if initial == root else 0.0
                moving = initial in members or initial == root
                signature = (initial, angle if moving else 0.0,
                             root if moving else None)
                states[id(block)] = (matrix, rotor_angle, signature)
        try:
            visual.sync(tank, states)
        except Exception as error:
            print("[local-rotary] editor preview models failed: %r" % error)
            raise
        self.angle = angle
        for block, matrix in pending:
            self.originals.append((block, block.build.local_transform_mtx))
            block.transformation = matrix
        _notify("转轴预览 %d°，仅改变编辑器显示" % round(math.degrees(angle)))

    def _restore(self):
        original, self.originals = self.originals, []
        for block, transform in original:
            try:
                block.transformation = transform
            except (AttributeError, RuntimeError) as error:
                print("[local-rotary] could not restore preview block: %r" % error)

    def reset(self):
        self._restore()
        self.angle = 0.0
        self.preview_root = None
        self.refresh_visuals()

    def close(self):
        from xgame import events
        events.all_models_loaded.remove(self.models_loaded)
        self._restore()
        self.angle = 0.0
        self.preview_root = None
        tank_ids = set()
        if self.tank_id is not None:
            tank_ids.add(self.tank_id)
        try:
            tank_ids.add(_tank().id)
        except RuntimeError:
            pass
        cleanup_error = None
        for tank_id in tank_ids:
            try:
                visual.clear_vehicle(tank_id)
            except Exception as error:
                cleanup_error = error
        if cleanup_error is not None:
            print("[local-rotary] editor model cleanup failed: %r" % cleanup_error)
            _notify("转轴模型清理失败")
        for event in self.change_events:
            event.remove(self.changed)
        for button in self.buttons:
            button.removeFromParent()
        self.buttons = []


def install():
    from xgame.panel.editor import editor_panel
    panel = editor_panel.Panel
    loaded, hidden = panel.loaded, panel.on_hide

    def on_loaded(self, *args, **kwargs):
        result = loaded(self, *args, **kwargs)
        if editor._private_endpoint():
            if _SESSION[0] is not None:
                _SESSION[0].close()
            try:
                _SESSION[0] = EditorControls(self)
            except Exception as error:
                _SESSION[0] = None
                print("[local-rotary] editor controls unavailable: %r" % error)
                _notify("转轴编辑器不可用，请查看客户端日志")
        return result

    def on_hide(self, *args, **kwargs):
        session = _SESSION[0]
        if session is not None and session.panel is self:
            session.close()
            _SESSION[0] = None
        return hidden(self, *args, **kwargs)

    panel.loaded = on_loaded
    panel.on_hide = on_hide


def install_save_hooks(client2game):
    save_tank_native = client2game.s_save_tank
    save_blueprint_native = client2game.s_save_blueprint
    if getattr(save_blueprint_native, "_local_rotary", False):
        return

    def save_blueprint(blueprint, is_save_other, from_guid, use_mould_id):
        session = _SESSION[0]
        if (session is not None and not is_save_other and editor._private_endpoint()
                and _same_plan(blueprint.get("plan", ()), _tank().block_mgr.serialize())):
            blueprint = dict(blueprint)
            _merge_bindings(blueprint, session.bindings, session.previous_axes)
        return save_blueprint_native(blueprint, is_save_other, from_guid, use_mould_id)

    def save_tank(blueprint, close_panel):
        session = _SESSION[0]
        if session is not None and editor._private_endpoint():
            blueprint = dict(blueprint)
            _merge_bindings(blueprint, session.bindings, session.previous_axes)
        return save_tank_native(blueprint, close_panel)

    save_tank._local_rotary = True
    client2game.s_save_tank = save_tank
    save_blueprint._local_rotary = True
    save_blueprint._astracraft_local_gameplay_wrapped = True
    client2game.s_save_blueprint = save_blueprint
