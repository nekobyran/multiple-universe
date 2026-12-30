# -*- coding: utf-8 -*-
"""Compatibility hooks for scene, minimap and ten-pull reward handling."""

_WRAPPER_MARK = "_astracraft_local_scene_compat_wrapped"
_TEN_AWARD_SKIP_SECONDS = 2.2
_DEFAULT_CHUNK_LENGTH = 1000
_DEFAULT_CHUNK_COUNT = 1
_DEFAULT_MAP_BORDER = 0.0
_DEFAULT_CENTER_POS = (0, 0)
_PENDING_PANEL_CONFIG = []


def _trace(message):
    print("[scene-compat] %s" % message)


def _scene_ready(*args):
    from xgame.scene import scene_mgr
    scene_mgr.loading.hide()


def _install_scene_config():
    from xgame.scene import scene_mgr

    current = scene_mgr.enter
    if getattr(current, _WRAPPER_MARK, False):
        return

    def enter(scene_id, match_type, scene_party_config, *args, **kwargs):
        scene_type = int(scene_mgr.share_func.get_scene_type_by_id(scene_id))
        if (scene_type == scene_mgr.share_const.LOBBY_SCENE_TYPE
                and not scene_party_config.get("client_module")):
            scene_party_config["client_module"] = "lobby_scene"
        return current(
            scene_id, match_type, scene_party_config, *args, **kwargs)

    setattr(enter, _WRAPPER_MARK, True)
    from xgame import events
    events.scene_loaded.add(_scene_ready)
    scene_mgr.enter = enter


def _panel_minimap_config(mcfg):
    config = dict(mcfg)
    chunk_length = config.get("chunk_length", _DEFAULT_CHUNK_LENGTH)
    chunk_num = config.get("chunk_num", _DEFAULT_CHUNK_COUNT)
    map_border = config.get("map_border", _DEFAULT_MAP_BORDER)
    center_pos = config.get("center_pos", _DEFAULT_CENTER_POS)
    offsets = config.get("side_offset") or ()
    half = float(chunk_length) * 0.5
    config["chunk_length"] = chunk_length
    config["chunk_num"] = chunk_num
    config["map_border"] = map_border
    config["center_pos"] = center_pos
    # The panel already multiplies each supplied half-extent by two for scale.
    config["side_offset"] = [
        float(offsets[axis]) if len(offsets) > axis and offsets[axis] else half
        for axis in (0, 1)]
    return config


def _adaptor_minimap_config(mcfg):
    config = dict(mcfg)
    if "chunk_length" not in config:
        config["chunk_length"] = _DEFAULT_CHUNK_LENGTH
    if "chunk_num" not in config:
        config["chunk_num"] = _DEFAULT_CHUNK_COUNT
    return config


def _with_minimap_config(scene_type, transform, callback):
    from staticdata import info_scene

    scene_config = info_scene.DATA[scene_type]
    mcfg = scene_config["minimap"]
    if not isinstance(mcfg, dict):
        return callback()
    scene_config["minimap"] = transform(mcfg)
    try:
        return callback()
    finally:
        scene_config["minimap"] = mcfg


def _restore_panel_config(panel=None):
    if not _PENDING_PANEL_CONFIG:
        return
    pending = _PENDING_PANEL_CONFIG[-1]
    if panel is not None and pending[0] is not panel:
        return
    _PENDING_PANEL_CONFIG.pop()
    pending[1]["minimap"] = pending[2]


def _destroy_panel(panel):
    adaptor = getattr(panel, "minimap_adaptor", None)
    if adaptor:
        adaptor.on_destroy()
    gadgets = getattr(panel, "gadgets", {})
    if gadgets:
        iterator = getattr(gadgets, "itervalues", None)
        if iterator is None:
            iterator = gadgets.values
        for gadget in list(iterator()):
            destroy = getattr(gadget, "Destroy", None)
            if destroy is None:
                destroy = getattr(gadget, "Destory", None)
            if callable(destroy):
                destroy()
    panel.gadgets = {}
    for name in ("repair_kit_icon_mgr", "energy_tank_mgr"):
        manager = getattr(panel, name, None)
        if manager:
            manager.on_destroy()
    panel.chat_timer = None
    panel._tick_timer = None


def _install_minimap_panel():
    from xgame.panel.map import minimap_panel

    panel_class = minimap_panel.Panel
    current_loaded = panel_class.loaded
    if not getattr(current_loaded, _WRAPPER_MARK, False):
        def loaded(panel, *args, **kwargs):
            from xgame.scene import scene_mgr
            from staticdata import info_scene

            scene_type = scene_mgr.get_server_scene().type
            scene_config = info_scene.DATA[scene_type]
            original_config = scene_config["minimap"]
            if not isinstance(original_config, dict):
                return current_loaded(panel, *args, **kwargs)
            scene_config["minimap"] = _panel_minimap_config(original_config)
            _PENDING_PANEL_CONFIG.append(
                (panel, scene_config, original_config))
            try:
                return current_loaded(panel, *args, **kwargs)
            finally:
                _restore_panel_config(panel)

        setattr(loaded, _WRAPPER_MARK, True)
        panel_class.loaded = loaded

    current_create = panel_class._create_minimap_layer
    if not getattr(current_create, _WRAPPER_MARK, False):
        def create_minimap_layer(panel, *args, **kwargs):
            _restore_panel_config(panel)
            return current_create(panel, *args, **kwargs)

        setattr(create_minimap_layer, _WRAPPER_MARK, True)
        panel_class._create_minimap_layer = create_minimap_layer

    current_destroy = panel_class.on_destroy
    if not getattr(current_destroy, _WRAPPER_MARK, False):
        def on_destroy(panel):
            _destroy_panel(panel)

        setattr(on_destroy, _WRAPPER_MARK, True)
        panel_class.on_destroy = on_destroy


def _install_minimap_adaptor():
    from xgame.panel.map import minimap_adaptor

    adaptor_class = minimap_adaptor.MiniMapAdaptor
    current = adaptor_class.__init__
    if getattr(current, _WRAPPER_MARK, False):
        return

    def initialize(adaptor, panel, *args, **kwargs):
        scene_type = panel.scene_type

        def call_original():
            return current(adaptor, panel, *args, **kwargs)

        return _with_minimap_config(
            scene_type, _adaptor_minimap_config, call_original)

    setattr(initialize, _WRAPPER_MARK, True)
    adaptor_class.__init__ = initialize


def _install_ten_award_skip():
    from xgame.panel.shop import gacha_ten_award_display_panel

    panel_class = gacha_ten_award_display_panel.Panel
    current = panel_class._open_reward_item
    if getattr(current, _WRAPPER_MARK, False):
        return

    def open_reward_item(panel, idx):
        from xgame import module as game_module

        rewards = getattr(game_module, "item_reward", None)
        original_setter = getattr(
            rewards, "set_item_reward", None) if rewards is not None else None
        if original_setter is None:
            return current(panel, idx)

        def set_item_reward(*args, **kwargs):
            if len(args) < 5 and "skip_sec" not in kwargs:
                kwargs["skip_sec"] = _TEN_AWARD_SKIP_SECONDS
            return original_setter(*args, **kwargs)

        rewards.set_item_reward = set_item_reward
        try:
            return current(panel, idx)
        finally:
            rewards.set_item_reward = original_setter

    setattr(open_reward_item, _WRAPPER_MARK, True)
    panel_class._open_reward_item = open_reward_item


def install():
    """Install the compatibility wrappers once in the game client."""
    installed = True
    for name, installer in (
            ("scene config", _install_scene_config),
            ("minimap panel", _install_minimap_panel),
            ("minimap adaptor", _install_minimap_adaptor),
            ("ten award skip", _install_ten_award_skip)):
        try:
            installer()
        except Exception as error:
            _trace("%s unavailable: %s" % (name, error))
            installed = False
    return installed
