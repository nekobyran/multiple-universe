# -*- coding: utf-8 -*-
"""Native editor registration for the private rotary extension."""
from __future__ import unicode_literals

import local_rotary as rotary

_INSTALLED = False


def _engine_text(value):
    try:
        return value.encode("utf-8") if isinstance(value, unicode) else value
    except NameError:
        return value


def _private_endpoint():
    import local_identity
    return local_identity._on_custom_endpoint()


def _register_blocks():
    from staticdata import info_block, info_base_blk_ft_data, info_lobby_items

    source_block = info_block.DATA[2010]
    source_fight = info_base_blk_ft_data.DATA[2010]
    source_item = info_lobby_items.DATA[info_lobby_items.BLOCK_ID_TO_TYPE_ID_DICT[2010]]
    for kind in rotary.BLOCKS:
        if kind in info_block.DATA or kind in info_lobby_items.DATA:
            raise RuntimeError("rotary type already registered: %d" % kind)
    for kind, spec in rotary.BLOCKS.items():
        block = dict(source_block)
        block.update(type_id=kind, name=_engine_text(spec["name"]),
                     static_desc=_engine_text("局部前后连接，承载块侧面可随转轴转动。"),
                     attach_pos=tuple(spec["ports"]), is_merge=0,
                     skin_item_id=(), alternative_block_type=(),
                     alter_blk_based_on_quality=())
        info_block.DATA[kind] = block
        fight = dict(source_fight)
        fight["type_id"] = kind
        info_base_blk_ft_data.DATA[kind] = fight
        item = dict(source_item)
        item.update(type_id=kind, block_id=kind, name=_engine_text(spec["name"]))
        info_lobby_items.DATA[kind] = item
        info_lobby_items.BLOCK_ID_TO_TYPE_ID_DICT[kind] = kind
    # The native bag caches item classes at import. Add the extension entries
    # without resetting the already-populated original template table.
    from xgame.basis import item as item_basis
    for kind in rotary.BLOCKS:
        if kind not in item_basis._item_tpls:
            item_basis._item_tpls[kind] = type(str("Item%d" % kind), (object,),
                                               dict(info_block.DATA[kind]))


def _install_fight_data():
    from common import combat_utils

    original_fight = combat_utils.get_block_fight_data

    def fight(block_type, *args, **kwargs):
        if block_type in rotary.BLOCKS:
            value = dict(original_fight(2010, *args, **kwargs))
            value["type_id"] = block_type
            return value
        return original_fight(block_type, *args, **kwargs)

    combat_utils.get_block_fight_data = fight


def bind_axis(blueprint, position, button_index, vector_factory=None):
    """Bind an axis origin to an ordinary native skill-plan button in place."""
    position = tuple(int(value) for value in position)
    if not any(block.get("type") == rotary.AXIS and tuple(block.get("pos", ())) == position
               for block in blueprint.get("plan", ())):
        raise ValueError("选择的位置没有转轴块")
    if vector_factory is None:
        import math3d
        vector_factory = math3d.vector
    entries = blueprint.setdefault("skill_plan", [])
    button = next((entry for entry in entries if entry.get("index") == button_index), None)
    if button is None:
        button = {"index": button_index, "key_index": button_index,
                  "block_positions": [], "btn_props": []}
        entries.append(button)
    points = button.setdefault("block_positions", [])
    for point in points:
        if hasattr(point, "x"):
            value = (point.x, point.y, point.z)
        elif isinstance(point, dict):
            value = (point["x"], point["y"], point["z"])
        else:
            value = tuple(point)
        if value == position:
            return button
    points.append(vector_factory(*position))
    return button


def install(namespace):
    global _INSTALLED
    if _INSTALLED:
        return True
    _register_blocks()
    _install_fight_data()
    import local_rotary_editor_ui
    local_rotary_editor_ui.install()
    _INSTALLED = True
    print("[local-rotary] editor block definitions installed")
    return True
