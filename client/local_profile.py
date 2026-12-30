# -*- coding: utf-8 -*-
"""Normalize the private server's own administrator profile update."""

from __future__ import unicode_literals


def _normalize_admin_record(info, own_guid):
    if not hasattr(info, "get") or info.get("guid") is not None:
        return info
    if len(info) != 1:
        return info
    record = info.get(own_guid)
    if record is None:
        record = info.get(str(own_guid))
    if not hasattr(record, "get") or record.get("admin_level") is None:
        return info
    normalized = dict(record)
    normalized["guid"] = own_guid
    return normalized


def install():
    relation = __import__("xgame.module.relation", fromlist=["Module"])
    cls = relation.Module
    original = cls.sync_relation_info
    if getattr(original, "_local_profile_wrapped", False):
        return

    def sync_relation_info(self, info):
        import local_identity
        if local_identity._on_custom_endpoint():
            from xgame import module
            guid = module.hero_data.get_hero_id()
            info = _normalize_admin_record(info, guid)
        return original(self, info)

    sync_relation_info._local_profile_wrapped = True
    cls.sync_relation_info = sync_relation_info
