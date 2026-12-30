# -*- coding: utf-8 -*-
"""Use packaged version lists in the original startup state machine.

The private client checks its own releases separately. The original patch
service can distribute executable game scripts, so its lists are not used to
update this independently signed client.
"""

import json
import os

import offline_patch_data

SEPARATOR = u"##########"


def _trace(patch_log, message):
    if patch_log is not None:
        try:
            patch_log.trace("[offline-source] %s" % message)
        except Exception as error:
            print("[offline-source] log unavailable: %s" % error)


def _read_version_file(root):
    handle = open("%s/version" % root)
    try:
        return handle.read().strip()
    finally:
        handle.close()


def local_version():
    """Mirror ``patch_utils.get_local_version`` for the manifest field."""
    try:
        import game3d
        roots = (os.path.realpath(game3d.get_doc_dir()),
                 os.path.realpath(game3d.get_root_dir()))
    except Exception as error:
        print("[offline-source] version paths unavailable: %s" % error)
        return offline_patch_data.APK_VERSION
    for root in roots:
        try:
            version = _read_version_file(root)
        except (IOError, OSError):
            continue
        if version:
            return version
    return offline_patch_data.APK_VERSION


def _source_name(url):
    path = (url or "").split("?", 1)[0].split("#", 1)[0]
    if path.endswith("patch_map"):
        return "map"
    if "npk_version" in path.rsplit("/", 1)[-1]:
        return "version"
    return None


def version_list_text(client_version):
    payload = json.loads(offline_patch_data.VERSION_JSON)
    payload["client_version"] = client_version
    return (offline_patch_data.VERSION_HEAD
            + u"\n" + SEPARATOR + u"\n"
            + json.dumps(payload)
            + u"###" + offline_patch_data.VERSION_TAIL)


def local_lines(url, patch_log=None, probe=None):
    """Return packaged map/version lines, or None for unrelated URLs."""
    name = _source_name(url)
    if name is None:
        return None
    text = (offline_patch_data.PATCH_MAP_TEXT if name == "map"
            else version_list_text(local_version()))
    _trace(patch_log, "packaged %s" % name)
    return [line for line in text.splitlines() if line.strip()]


def install(namespace, probe=None):
    """Wrap ``patch.dns_helper.fetch_list`` in the module being imported."""
    original = namespace["fetch_list"]
    patch_log = namespace.get("patch_log")

    def fetch_list(url, validate=True, headers=None):
        lines = local_lines(url, patch_log, probe)
        if lines is not None:
            return lines
        return original(url, validate, headers)

    namespace["fetch_list"] = fetch_list
    return fetch_list
