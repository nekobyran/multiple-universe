# -*- coding: utf-8 -*-
"""Native group chat for the private server (requirement 22).

Wire format (all of it original, none of it invented)
-----------------------------------------------------
* ``c_player_data`` (1502, IDL ``json_data:string``, ``save:false``) carries
  the group directory under the reserved key ``__groups__``.  The original
  client already routes 1502 into ``xgame.module.relation.sync_relation_info``;
  this patch pops the reserved key before the original code sees it.
* Messages, invites and every other group action are the proven private-chat
  frames: request ``s_relation_chat`` (1610), own echo ``c_relation_chat``
  (614), receive ``c_relation_chat_recv`` (615).  The group id travels in the
  existing ``tgt_guid``/``src_guid`` u64 field as ``0x4000_0000_0000_0000 |
  group_seq``; the server owns that range (``server/src/group_chat.rs``).
  Nothing new is added to any IDL structure.
* Group management is typed into the normal chat input as ``/invite``,
  ``/members``, ``/kick``, ``/admin``, ``/leave``; the server validates the
  actor's role and the target's presence before it changes SQLite.

Install points (appended by ``tools/build_group_chat_patch.py``)
---------------------------------------------------------------
``xgame/module/relation.nxs``      -> directory decode + redraw
``xgame/panel/lobby/chat_panel.nxs`` -> group rows in the friend column
``xgame/panel/social/friends_panel.nxs`` -> "群聊" entry under the friend list

Only private/negative server ids are touched; an official endpoint keeps the
original behaviour.
"""

from __future__ import unicode_literals

import json

GROUP_GUID_BASE = 0x4000000000000000
GROUP_GUID_SPAN = 0x10000000

_INSTALLED = []
_GROUPS = []
_BY_GUID = {}
_VERSION = 0
_BUTTON = None


def _is_private_endpoint():
    try:
        import local_identity
        return local_identity._on_custom_endpoint()
    except Exception:
        return False


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def is_group_guid(guid):
    """True for the reserved group range owned by the server."""
    value = _as_int(guid)
    if value is None:
        return False
    return GROUP_GUID_BASE < value < GROUP_GUID_BASE + GROUP_GUID_SPAN


def group_list():
    return list(_GROUPS)


def group_info(guid):
    return _BY_GUID.get(_as_int(guid))


def group_name(guid):
    info = group_info(guid)
    return info.get("name") if info else None


def unread_total():
    total = 0
    for info in _GROUPS:
        total += _as_int(info.get("unread")) or 0
    return total


def _replace_groups(groups, version):
    global _GROUPS, _BY_GUID, _VERSION
    clean = []
    index = {}
    if isinstance(groups, (list, tuple)):
        for raw in groups:
            guid = _as_int(raw.get("guid")) if hasattr(raw, "get") else None
            if guid is None or not is_group_guid(guid):
                continue
            clean.append(raw)
            index[guid] = raw
    _GROUPS = clean
    _BY_GUID = index
    _VERSION = _as_int(version) or 0
    _refresh_button_label()
    _refresh_chat_panel()


def _refresh_button_label():
    if _BUTTON is None:
        return
    unread = unread_total()
    if unread > 0:
        _set_label(_BUTTON, "群聊(%d)" % unread)
    else:
        _set_label(_BUTTON, "群聊")


def _refresh_chat_panel():
    try:
        from ui import ui_mgr
        from staticdata import cocos_const
        panel = ui_mgr.get_panel(cocos_const.PANEL_ID_LOBBY_CHAT)
        if panel is None or not hasattr(panel, "_list_friends"):
            return
        selected = _selected_guid(panel)
        panel._refresh_friends_list()
        if selected is not None:
            try:
                panel._select_target_friend(selected)
            except Exception:
                pass
    except Exception:
        return


# ------------------------------------------------------------ directory ----

def _patch_relation(namespace):
    module_cls = namespace.get("Module")
    if module_cls is None:
        return
    original = module_cls.sync_relation_info
    if getattr(original, "_local_group_chat_wrapped", False):
        return

    def sync_relation_info(self, info):
        if hasattr(info, "get") and "__groups__" in info:
            payload = dict(info)
            groups = payload.pop("__groups__")
            version = payload.pop("__group_version__", 0)
            _replace_groups(groups, version)
            return original(self, payload) if payload else None
        return original(self, info)

    sync_relation_info._local_group_chat_wrapped = True
    module_cls.sync_relation_info = sync_relation_info
    _INSTALLED.append("relation")


# ---------------------------------------------------------- chat panel ----

def _row_guid(data):
    if hasattr(data, "get"):
        return _as_int(data.get("guid"))
    return None


def _group_rows():
    try:
        from share import share_const
        head_type = share_const.DEFAULT_HEAD_IMAGE
        head_frame = share_const.DEFAULT_HEAD_FRAME
        online = share_const.PLAYER_STATE_ONLINE
    except Exception:
        head_type = 0
        head_frame = 0
        online = 1
    rows = []
    for info in _GROUPS:
        rows.append({
            "guid": info.get("guid"),
            "name": info.get("name") or "",
            "type_id": 0,
            "head_type_id": head_type,
            "head_frame": head_frame,
            "state": online,
            "degree": 0,
        })
    return rows


def _selected_guid(panel):
    try:
        return _as_int(panel.selected_friend_guid)
    except Exception:
        return None


def _render_group_header(panel):
    info = group_info(_selected_guid(panel))
    if info is None:
        return False
    name = info.get("name") or ""
    members = _as_int(info.get("member_count")) or 0
    online = _as_int(info.get("online_count")) or 0
    try:
        panel._chat_panel(_friend_channel()).text(
            "PanelChat/PanelTopStatus/TextName",
            "%s (%d人/在线%d)" % (name, members, online))
    except Exception:
        pass
    return True


def _friend_channel():
    try:
        from share import share_const
        return share_const.CHANNEL_FRIEND
    except Exception:
        return 1


def _patch_chat_panel(namespace):
    panel_cls = namespace.get("Panel")
    if panel_cls is None:
        return
    if getattr(panel_cls, "_local_group_chat_chat_panel", False):
        return

    original_refresh = panel_cls._refresh_friends_list
    original_click = panel_cls._on_friend_item_click
    original_header = panel_cls._render_selected_friend_info
    original_online = getattr(panel_cls, "_update_online_stat", None)
    original_layout = panel_cls._refresh_chat_panel_layout

    def _refresh_friends_list(self):
        result = original_refresh(self)
        try:
            rows = _group_rows()
            if rows and hasattr(self, "_list_friends"):
                items = self._list_friends.get_all_items() or []
                items = [item for item in items if not is_group_guid(_row_guid(item))]
                items.extend(rows)
                self._list_friends.set_all_items(items)
        except Exception:
            pass
        return result

    def _on_friend_item_click(self, widget, index):
        try:
            return original_click(self, widget, index)
        except Exception:
            # Group rows have no relation.player_info record; fall back to the
            # native selection state instead of losing the click.
            try:
                data = self._list_friends.get_item_data(index)
                guid = _row_guid(data)
                if guid is None:
                    raise
                self.selected_friend_index = index
                self.selected_friend_guid = guid
                self.load_friend_chat_info(guid)
            except Exception:
                raise
        finally:
            _render_group_header(self)

    def _render_selected_friend_info(self):
        if _render_group_header(self):
            return
        return original_header(self)

    def _update_online_stat(self):
        result = original_online(self)
        try:
            items = self._list_friends.get_all_items() or []
            players = [item for item in items if not is_group_guid(_row_guid(item))]
            online = 0
            try:
                from share import share_const
                online_state = share_const.PLAYER_STATE_ONLINE
            except Exception:
                online_state = 1
            for item in players:
                if hasattr(item, "get") and item.get("state") == online_state:
                    online += 1
            self._text_status.set_string("在线 %d/%d" % (online, len(players)))
        except Exception:
            pass
        return result

    def _refresh_chat_panel_layout(self):
        result = original_layout(self)
        try:
            if self.current_channel == _friend_channel() and _GROUPS:
                self._panel_frame.visible("PanelEmpty", False)
        except Exception:
            pass
        return result

    _refresh_friends_list._local_group_chat_wrapped = True
    panel_cls._refresh_friends_list = _refresh_friends_list
    panel_cls._on_friend_item_click = _on_friend_item_click
    panel_cls._render_selected_friend_info = _render_selected_friend_info
    if original_online is not None:
        panel_cls._update_online_stat = _update_online_stat
    panel_cls._refresh_chat_panel_layout = _refresh_chat_panel_layout
    panel_cls._local_group_chat_chat_panel = True
    _INSTALLED.append("chat_panel")


# ------------------------------------------------------- friends panel ----

def _set_label(widget, text):
    node = None
    try:
        node = widget.get_widget()
    except Exception:
        node = widget
    if node is None:
        return
    _set_node_label(node, text)


def _set_node_label(node, text, depth=0):
    if node is None or depth > 4:
        return False
    try:
        import ccui
    except Exception:
        return False
    try:
        if isinstance(node, ccui.Button):
            node.setTitleText(text)
            return True
        if isinstance(node, ccui.Text):
            node.setString(text)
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


class _RawButton(object):
    """Minimal wrapper so a plain ``ccui.Button`` fits the widget helpers."""

    def __init__(self, node):
        self._node = node

    def get_widget(self):
        return self._node

    def set_position(self, x, y=None):
        if y is None:
            self._node.setPosition(x)
        else:
            self._node.setPosition(x, y)

    def set_visible(self, visible):
        try:
            self._node.setVisible(visible)
        except Exception:
            pass


def _new_button():
    """Fallback when the panel has no tips button to clone."""
    try:
        import ccui
    except Exception:
        return None
    try:
        import local_native_ui as native
        button = ccui.Button.create()
        native.style(button, native.OUTLINE, 140, 48)
        button.setTitleText("群聊")
        button.setTitleFontSize(20)
        button.setTouchEnabled(True)
        button.addTouchEventListener(_on_raw_button_touch)
    except Exception:
        return None
    return _RawButton(button)


def _on_raw_button_touch(sender, event):
    try:
        import ccui
        if event != ccui.WIDGET_TOUCHEVENTTYPE_ENDED:
            return
    except Exception:
        return
    _on_group_button()


def _place_under_friends(frame, widget, anchor=None):
    try:
        from ui import ui_const
        listing = frame.get_widget_child(
            "PanelFrame/PanelFriends", ui_const.WIDGET_LISTVIEW_VER_AUTO_RELEASE)
        node = listing.get_widget()
        parent = node.getParent()
        if parent is None:
            return False
        parent.addChild(widget.get_widget())
        size = node.getContentSize()
        x = node.getPositionX()
        y = None
        if anchor is not None:
            try:
                anchor_node = anchor.get_widget()
                if anchor_node.getParent() is parent:
                    # Same bottom bar as the tips button, aligned with the list.
                    y = anchor_node.getPositionY()
            except Exception:
                y = None
        if y is None:
            y = node.getPositionY() - size.height * 0.5 - 26
        widget.set_position(x, y)
        return True
    except Exception:
        return False


def _on_group_button(*args):
    groups = group_list()
    if not groups:
        _show_message("暂无群聊，请后台创建或让群成员拉你入群")
        return
    try:
        from ui import ui_mgr
        from staticdata import cocos_const
        ui_mgr.show_panel(cocos_const.PANEL_ID_LOBBY_CHAT)
        panel = ui_mgr.get_panel(cocos_const.PANEL_ID_LOBBY_CHAT)
        if panel is None:
            return
        panel.select_channel(_friend_channel())
        try:
            panel._refresh_friends_list()
        except Exception:
            pass
        panel.select_target_friend(_as_int(groups[0].get("guid")))
    except Exception:
        return


def _show_message(text):
    try:
        import common.message as message
        message.show_message(text)
    except Exception:
        pass


def _ensure_group_button(panel):
    global _BUTTON
    if _BUTTON is not None:
        try:
            node = _BUTTON.get_widget()
            if node is not None and node.getParent() is not None:
                _refresh_button_label()
                return
        except Exception:
            pass
        _BUTTON = None
    frame = getattr(panel, "_frame", None)
    if frame is None:
        return
    button = None
    anchor = None
    try:
        anchor = frame.get_widget_child("PanelFrame/BtnTips", "widget_specific")
        if anchor is not None:
            button = anchor.clone(panel)
    except Exception:
        button = None
    if button is None:
        button = _new_button()
    if button is None:
        return
    _BUTTON = button
    _set_label(button, "群聊")
    if not _place_under_friends(frame, button, anchor):
        _BUTTON = None
        return
    try:
        button.goc_event.reg_click_cb(_on_group_button)
    except Exception:
        pass
    _refresh_button_label()


def _patch_friends_panel(namespace):
    panel_cls = namespace.get("Panel")
    if panel_cls is None:
        return
    original = panel_cls.loaded
    if getattr(original, "_local_group_chat_wrapped", False):
        return

    def loaded(self):
        result = original(self)
        try:
            _ensure_group_button(self)
        except Exception:
            pass
        return result

    loaded._local_group_chat_wrapped = True
    panel_cls.loaded = loaded
    _INSTALLED.append("friends_panel")


# --------------------------------------------------------------- install ----

def install(namespace):
    """Called from the patched NXS modules with their own globals."""
    if not _is_private_endpoint():
        return
    panel_cls = namespace.get("Panel")
    if panel_cls is not None:
        if hasattr(panel_cls, "_refresh_friends_list"):
            _patch_chat_panel(namespace)
        elif hasattr(panel_cls, "_after_init"):
            _patch_friends_panel(namespace)
    module_cls = namespace.get("Module")
    if module_cls is not None and hasattr(module_cls, "sync_relation_info"):
        _patch_relation(namespace)
    try:
        import local_private_features
        local_private_features.install(namespace)
    except Exception as error:
        print("[local-group] private features hook failed: %s" % error)
