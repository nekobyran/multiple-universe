# -*- coding: utf-8 -*-
"""Update native cosmetic lists and the private-server decal limit.

The original editor owns selection, placement, preview and blueprint saving.
"""

from __future__ import unicode_literals

import weakref


_PANELS = {"paint": weakref.WeakSet(), "decal": weakref.WeakSet()}
PRIVATE_DECAL_LIMIT = 999


def _private_endpoint():
    import local_identity
    return local_identity._on_custom_endpoint()


def _watch_panel(panel_class, kind):
    current = panel_class.on_enter
    if getattr(current, "_local_cosmetic_inventory", False):
        return

    def on_enter(self, *args, **kwargs):
        result = current(self, *args, **kwargs)
        _PANELS[kind].add(self)
        return result

    on_enter._local_cosmetic_inventory = True
    panel_class.on_enter = on_enter


def _refresh_panel(panel, kind):
    if not panel.has_loaded() or not panel.is_visible():
        return
    if kind == "decal":
        panel._init_decal_items()
        return
    panel._init_skin_items()
    if not panel._is_select_skin:
        panel._init_color_items(panel._cur_skin)


def _report_refresh_error(kind, error):
    print("[local-cosmetic] %s list refresh failed: %s" % (kind, error))
    try:
        from common.message import message
        from local_lobby_ui import _engine_text
        message.show_custom_message(_engine_text("外观列表刷新失败，请重新打开外观编辑器"))
    except Exception as notification_error:
        print("[local-cosmetic] notification failed: %s" % notification_error)


def _refresh_open_panels():
    if not any(_PANELS.values()):
        return
    if not _private_endpoint():
        return
    for kind, panels in _PANELS.items():
        for panel in list(panels):
            try:
                _refresh_panel(panel, kind)
            except Exception as error:
                _report_refresh_error(kind, error)


def _watch_inventory(painting_class):
    current = painting_class.sync_painting_items
    if getattr(current, "_local_cosmetic_inventory", False):
        return

    def sync_painting_items(self, *args, **kwargs):
        result = current(self, *args, **kwargs)
        try:
            _refresh_open_panels()
        except Exception as error:
            _report_refresh_error("inventory", error)
        return result

    sync_painting_items._local_cosmetic_inventory = True
    painting_class.sync_painting_items = sync_painting_items


def _watch_decal_limit(panel_class, editor_utils):
    current_limit = panel_class._get_max_decal_plans
    if not getattr(current_limit, "_local_cosmetic_inventory", False):
        def get_max_decal_plans(self):
            if _private_endpoint():
                return PRIVATE_DECAL_LIMIT
            return current_limit(self)

        get_max_decal_plans._local_cosmetic_inventory = True
        panel_class._get_max_decal_plans = get_max_decal_plans

    current_check = editor_utils.check_decal_valid
    if getattr(current_check, "_local_cosmetic_inventory", False):
        return

    def check_decal_valid(decal_plans, garage_mode):
        if not _private_endpoint():
            return current_check(decal_plans, garage_mode)

        from share import share_const
        native_limit = share_const.GAME_MODE_DECAL_LIMITS.get(
            garage_mode, share_const.DEFAULT_DECAL_LIMIT)
        if len(decal_plans) > PRIVATE_DECAL_LIMIT:
            code, _ = current_check(decal_plans[:native_limit + 1], garage_mode)
            return code, [str(PRIVATE_DECAL_LIMIT)]

        # Preserve the native per-decal scale checks while allowing more than
        # the native count. The original checker validates count before scale.
        if not decal_plans:
            return current_check(decal_plans, garage_mode)
        for offset in range(0, len(decal_plans), native_limit):
            result = current_check(decal_plans[offset:offset + native_limit],
                                   garage_mode)
            if result[0] is not None:
                return result
        return result

    check_decal_valid._local_cosmetic_inventory = True
    editor_utils.check_decal_valid = check_decal_valid


def _watch_garage_pages(cls):
    original = cls.sync_blueprints_by_mode
    if getattr(original, "_local_garage_pages", False):
        return

    def sync(self, mode, blueprints):
        flag = mode & 0x70000000
        if not flag or not _private_endpoint():
            self._local_blueprint_pages = None
            return original(self, mode, blueprints)
        real_mode = mode & 0x0fffffff
        if flag == 0x40000000:
            self._local_blueprint_pages = (real_mode, list(blueprints))
            return
        pending = getattr(self, "_local_blueprint_pages", None)
        if pending is None or pending[0] != real_mode:
            raise ValueError("garage sync missing first page")
        pending[1].extend(blueprints)
        if flag == 0x20000000:
            return
        self._local_blueprint_pages = None
        records = pending[1]
        result = original(self, real_mode, records)
        # Archive observers installed later see only the marked wire mode.
        # Deliver one complete readback to each active observer.
        import sys
        for name in ("local_garage_archive", "local_garage_zip"):
            observer = sys.modules.get(name)
            if observer is not None:
                observer._receive_sync(self, real_mode, records)
        return result

    sync._local_garage_pages = True
    cls.sync_blueprints_by_mode = sync


def install():
    """Attach to native panels and the existing page-7 inventory handler."""
    from common import editor_utils
    from xgame.module import painting
    from xgame.panel.lobby import cosmetic_image_panel, cosmetic_paint_panel

    _watch_panel(cosmetic_image_panel.Panel, "decal")
    _watch_panel(cosmetic_paint_panel.Panel, "paint")
    _watch_inventory(painting.Module)
    _watch_decal_limit(cosmetic_image_panel.Panel, editor_utils)
    garage = __import__("xgame.module.garage", fromlist=["Module"])
    _watch_garage_pages(garage.Module)
