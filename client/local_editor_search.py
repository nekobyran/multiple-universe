# -*- coding: utf-8 -*-
"""Search the editor's existing module list without replacing its item controls."""

from __future__ import unicode_literals

try:
    _UNICODE = unicode  # noqa: F821 - the game uses Python 2
except NameError:
    _UNICODE = str


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return _UNICODE(value)


def _engine_text(value):
    value = _text(value)
    if _UNICODE is not str and not isinstance(value, str):
        return value.encode("utf-8")
    return value


_INITIALS = {
    "b": "冰兵步奔碧布叭板表爆悖不碑变",
    "c": "虫车驰穿巢斥船苍舱存长础察触出传场",
    "d": "大动等对道盾灯底定度地电第渡叮当导点多弹达的",
    "e": "恩",
    "f": "风赋方飞罚蜂焚浮伐发反防",
    "g": "官光关高怪工钩弓轨",
    "h": "伙火幻皇海捍滑辉环护黑航核活化后回",
    "j": "家军具角寂静巨剑狡架界镜机精基击激锯进集节驾甲狙诫辑建",
    "k": "铠矿开块控空",
    "l": "力灵棱狼礼轮蓝拉喇流梁量论猎裂榴雷逻零列老领",
    "m": "萌魔面漫猛犸魅幕明目锚瞄木门迷秒马",
    "n": "弩鸟能",
    "p": "皮炮派泡拍迫喷",
    "q": "墙缺球穹前启群千枪器气",
    "r": "人扰刃入燃",
    "s": "圣诞事声鼠上霜使神术师石索速闪守世手时生射死锁束输驶式四斯",
    "t": "铁台体透天腾头特铜推图腿探骰",
    "w": "网玩午王无卫尾畏握舞亡微",
    "x": "新小序斜型侠形象翔箱谢星械殉行旋心悬蓄巡线修",
    "y": "夜莺萤驭圆悦鹰跃眼隐疑翼云严域引耀陨鸦野英业遥狱与音影",
    "z": "锥柱泽终者之指诈支座舟装状奏追造载转侦重子斩钻自中左炸"
}
_LETTERS = {ch: key for key, chars in _INITIALS.items() for ch in chars}


def _initials(name):
    name = name.replace("多重", "dc").replace("重装", "cz")
    return "".join(_LETTERS.get(ch, ch) for ch in name if ch.isalnum()).lower()


def matching_items(items, query, definitions):
    """Return matching entries with their original values."""
    needle = _text(query).strip().lower()
    if not needle:
        return items.copy()
    return {key: value for key, value in items.items()
            if _matches(key, needle, definitions)}


def _matches(block_id, query, definitions):
    needle = _text(query).strip().lower()
    name = _text(definitions.get(block_id, {}).get("name", ""))
    return (needle in _text(block_id).lower() or needle in name.lower() or
            (needle.isalpha() and needle in _initials(name)))


def _notify(text):
    from common.message import message
    message.show_custom_message(_engine_text(text))


class EditorSearch(object):
    def __init__(self, panel):
        import cc
        import local_garage_archive as controls
        import local_native_ui as native

        self.panel = panel
        self.bag = panel.get_bag_action()
        self.query = ""
        self.dialog = None
        frame = panel._frame.get_widget()
        size = frame.getContentSize()
        node = self.bag.get_list_bag().get_widget()
        node_size = node.getContentSize()
        corner = frame.convertToNodeSpace(node.convertToWorldSpace(
            cc.Vec2(0, node_size.height)))
        x = max(76., min(float(size.width) - 180., corner.x + 162.))
        y = min(float(size.height) - 27., corner.y + 33.)
        self.search_button = controls._raw_button(
            frame, "搜索模块", self.open, x, y, 112, 44, 18, native.OUTLINE)
        self.clear_button = controls._raw_button(
            frame, "清空", self.clear, x + 106, y, 88, 44, 18, native.NORMAL)
        self.empty_label = controls._raw_text(
            frame, "没有找到模块", 18, corner.x + node_size.width / 2.,
            corner.y - 42., native.TEAL)
        for widget in (self.search_button, self.clear_button, self.empty_label):
            widget.setLocalZOrder(200)
        self.clear_button.setVisible(False)
        self.empty_label.setVisible(False)
        self.bag._local_editor_search = self

    def open(self):
        try:
            self._open_dialog()
        except Exception as error:
            print("[editor-search] cannot open input: %s" % error)
            _notify("无法打开模块搜索输入框")

    def _open_dialog(self):
        if self.dialog is not None:
            return
        import cc
        import ccui
        import local_garage_archive as controls
        import local_native_ui as native
        from ui import ui_const

        frame = self.panel._frame.get_widget()
        size = frame.getContentSize()
        width = min(560., float(size.width) - 32.)
        height = 250.
        box = native.surface(frame, width, height, size.width / 2.,
                             size.height / 2., "LocalEditorModuleSearch", z=300)
        self.dialog = {"box": box}
        try:
            controls._raw_text(box, "搜索名称、拼音首字母或编号", 23, width / 2.,
                               height - 42., native.INK)
            background = ccui.Layout.create()
            background.setAnchorPoint(cc.Vec2(0.5, 0.5))
            background.setContentSize(cc.Size(width - 48., 48.))
            background.setPosition(width / 2., 145.)
            background.setBackGroundColorType(ccui.LAYOUT_BACKGROUNDCOLORTYPE_SOLID)
            background.setBackGroundColor(cc.Color3B(255, 255, 255))
            box.addChild(background)
            border_node = ccui.Button.create()
            border_node.ignoreContentAdaptWithSize(False)
            border_node.setContentSize(cc.Size(width - 48., 48.))
            border_node.setPosition(width / 2., 145.)
            box.addChild(border_node)
            field_node = ccui.TextField.create()
            field_node.setFontName(_engine_text(native.FONT))
            field_node.setFontSize(20)
            field_node.ignoreContentAdaptWithSize(False)
            field_node.setContentSize(cc.Size(width - 68., 36.))
            field_node.setPosition((width - 48.) / 2., 24.)
            field_node.setTextColor(cc.Color4B(*native.INK))
            border_node.addChild(field_node)
            border = self.panel.create_widget_obj(border_node, None)
            self.dialog["border"] = border
            field = self.panel.create_widget_obj(field_node, ui_const.WIDGET_TEXTFIELD)
            self.dialog["field"] = field
            field.set_place_holder(_engine_text("例如 天马人、tmr 或 3080"))
            field.init_widget_border(border)
            field.register_event(field.get_place_holder(), ui_const.KB_INPUT_TYPE_NORMAL,
                                 inplace_mode=False)
            field.set_string(_engine_text(self.query))
            controls._raw_button(box, "取消", self.close_dialog, width / 2. - 94.,
                                 53., 164, 54, 20, native.NORMAL)
            controls._raw_button(box, "搜索", self.submit, width / 2. + 94.,
                                 53., 164, 54, 20, native.PRIMARY)
        except Exception:
            self.close_dialog()
            raise

    def close_dialog(self):
        state = self.dialog
        self.dialog = None
        if state is None:
            return
        for key in ("field", "border"):
            if key in state:
                try:
                    state[key].destroy()
                except Exception as error:
                    print("[editor-search] input cleanup failed: %s" % error)
        import local_native_ui as native
        native.dismiss(state["box"])

    def submit(self):
        query = _text(self.dialog["field"].get_string()).strip()
        self.close_dialog()
        self.set_query(query)

    def set_query(self, query):
        self.query = _text(query).strip()
        self.search_button.setTitleText(_engine_text(
            "搜索中" if self.query else "搜索模块"))
        self.clear_button.setVisible(bool(self.query))
        self.empty_label.setVisible(False)
        self.bag._last_item_display_set = None
        self.bag.set_all_items(self.bag._bag.item_display, False)

    def clear(self):
        self.set_query("")

    def close(self):
        self.close_dialog()
        if getattr(self.bag, "_local_editor_search", None) is self:
            del self.bag._local_editor_search
        for widget in (self.search_button, self.clear_button, self.empty_label):
            widget.removeFromParent()


def _set_all_items(original, bag, all_items, keep_pos):
    search = getattr(bag, "_local_editor_search", None)
    if search is None or not search.query:
        return original(bag, all_items, keep_pos)
    from staticdata import info_block
    source = matching_items(bag._all_block, search.query, info_block.DATA)
    search.empty_label.setVisible(not source)
    tab = bag._tab_select_index
    bag._tab_select_index = 0
    try:
        return original(bag, source, keep_pos)
    finally:
        bag._tab_select_index = tab


def _update_list(original, bag, items, keep_pos):
    search = getattr(bag, "_local_editor_search", None)
    if search is None or not search.query:
        return original(bag, items, keep_pos)
    from staticdata import info_block
    definitions = info_block.DATA
    items = [item for item in items if _matches(item[0], search.query, definitions)]
    records = [(block_id, count) for block_id, count in zip(
        bag._record_display_items_id_list, bag._record_display_items_cnt_list)
        if _matches(block_id, search.query, definitions)]
    bag._record_display_items_id_list = [record[0] for record in records]
    bag._record_display_items_cnt_list = [record[1] for record in records]
    search.empty_label.setVisible(not items)
    return original(bag, items, keep_pos)


def _click_tab(original, bag, *args, **kwargs):
    search = getattr(bag, "_local_editor_search", None)
    if search is not None and search.query:
        search.query = ""
        search.search_button.setTitleText(_engine_text("搜索模块"))
        search.clear_button.setVisible(False)
        search.empty_label.setVisible(False)
        bag._last_item_display_set = None
    return original(bag, *args, **kwargs)


def _loaded(original, panel, *args, **kwargs):
    result = original(panel, *args, **kwargs)
    try:
        previous = getattr(panel, "_local_editor_search", None)
        if previous is not None:
            previous.close()
            panel._local_editor_search = None
        panel._local_editor_search = EditorSearch(panel)
    except Exception as error:
        print("[editor-search] cannot attach: %s" % error)
        _notify("模块搜索无法打开")
    return result


def _hide(original, panel, *args, **kwargs):
    search = getattr(panel, "_local_editor_search", None)
    if search is not None:
        try:
            search.close()
        except Exception as error:
            print("[editor-search] cleanup failed: %s" % error)
        finally:
            panel._local_editor_search = None
    return original(panel, *args, **kwargs)


def _wrap(cls, name, handler):
    current = getattr(cls, name)
    if getattr(current, "_local_editor_search_wrapped", False):
        return

    def wrapped(self, *args, **kwargs):
        return handler(current, self, *args, **kwargs)

    wrapped._local_editor_search_wrapped = True
    setattr(cls, name, wrapped)


def install():
    from xgame.panel.editor import editor_panel, editor_panel_bag_action
    _wrap(editor_panel_bag_action.Action, "_set_all_items", _set_all_items)
    _wrap(editor_panel_bag_action.Action, "_update_list_item_date", _update_list)
    _wrap(editor_panel_bag_action.Action, "click_tab_item", _click_tab)
    _wrap(editor_panel.Panel, "loaded", _loaded)
    _wrap(editor_panel.Panel, "on_hide", _hide)
    return True
