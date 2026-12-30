# -*- coding: utf-8 -*-
"""Keep allowed single-training variants when importing and saving plans."""


def _training(blueprint_id):
    import local_identity
    if not local_identity._on_custom_endpoint():
        return False
    if not blueprint_id:
        from xgame import module
        return module.garage.cur_garage_mode == 2
    from share import share_func
    return share_func.get_garage_type(blueprint_id) == 2


def _retain(source, converted, definitions):
    for old, new in zip(source, converted):
        kind = old["type"]
        if kind == new["type"]:
            continue
        row = definitions[kind]
        if ("single_train" in row.get("is_valid_by_gametype", ())
                and "single_train" not in row.get("invalid_gametype", ())
                and new["type"] in row.get("alternative_block_type", ())):
            new["type"] = kind


def install():
    from common import blueprint_analyse, editor_utils
    from share import share_const
    from staticdata import info_block

    check = editor_utils.check_blueprint_block_visible
    alter = blueprint_analyse.alter_visble_block
    if getattr(check, "_local_variants", False):
        return

    def check_download(blueprint_id, block_plan):
        result = check(blueprint_id, block_plan)
        if result[0] == share_const.RET_SAVE_BLUEPRINT_SUC and _training(blueprint_id):
            _retain(block_plan, result[1], info_block.DATA)
        return result

    def convert_save(blueprint_id, block_plan):
        if not _training(blueprint_id):
            return alter(blueprint_id, block_plan)
        # The native conversion mutates its argument. Keep its ID and position
        # handling and restore only variants legal for this garage.
        source = [{"type": block["type"]} for block in block_plan]
        converted = alter(blueprint_id, block_plan)
        _retain(source, converted, info_block.DATA)
        return converted

    check_download._local_variants = True
    editor_utils.check_blueprint_block_visible = check_download
    blueprint_analyse.alter_visble_block = convert_save
