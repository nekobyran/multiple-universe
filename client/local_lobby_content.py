# -*- coding: utf-8 -*-
"""Read the active signed lobby presentation data on scene entry."""
from __future__ import unicode_literals

import os

_SETTINGS = {}


def reload_lobby():
    global _SETTINGS
    import game3d
    import local_workbench_mods
    path = os.path.join(game3d.get_doc_dir(), "res", "astracraft", "lobby.json")
    _SETTINGS = {}
    try:
        _SETTINGS = local_workbench_mods.load_lobby(path)
        local_workbench_mods.apply_lobby(_SETTINGS)
    except (ValueError, IOError, OSError) as error:
        _SETTINGS = {}
        local_workbench_mods.reset_lighting()
        print("[lobby-content] %s" % error)


def control(key, title, x, y, width, height, size):
    row = _SETTINGS.get("controls", {}).get(key, {})
    return (row.get("label", title), x + row.get("dx", 0), y + row.get("dy", 0),
            row.get("width", width), row.get("height", height), row.get("font", size))


def setting(name, fallback):
    return _SETTINGS.get(name, fallback)
