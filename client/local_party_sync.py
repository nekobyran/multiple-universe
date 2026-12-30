# -*- coding: utf-8 -*-
"""Deliver editor messages even when they arrive before the editor UI."""
import json


def _editor(game_call):
    registry = game_call.module
    editor = getattr(registry, "editor_party_setting", None)
    if editor is None:
        from xgame.module.editor_party_setting import Module
        editor = Module()
        registry.editor_party_setting = editor
    return editor


def _config(game_call, raw):
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        print("[party] invalid editor JSON, using empty settings")
        data = {}
    return game_call.coding_utils.encode_json(data)


def install(game_call):
    if getattr(game_call, "_local_party_sync", False):
        return

    def settings(party_desc, party_intro, party_id, party_game_mode,
                 _common_config, _game_type_config):
        common = _config(game_call, _common_config)
        gameplay = _config(game_call, _game_type_config)
        _editor(game_call).sync_config(
            party_desc, party_intro, party_id, party_game_mode, common, gameplay)

    def selections(select_blueprint):
        teams = _config(game_call, select_blueprint)
        _editor(game_call).sync_party_setting_blueprint_select(teams)

    game_call.c_sync_party_setting = settings
    game_call.c_sync_party_setting_blueprint = selections
    game_call._local_party_sync = True
