# -*- coding: utf-8 -*-
"""Season and loading-screen overrides driven by the private data pack.

The single-APK private build ships ``assets/private_server/loading/current.json``.
``LocalServerBootstrap`` copies the whole ``assets/private_server`` tree into the
app's private ``files/private-server`` directory before the game creates its
script environment, so that JSON is a real file the script can read.  Nothing
here downloads anything, and no absolute path is compiled into the build: every
candidate directory is derived from the runtime directories the engine reports.

Injected by ``tools/patch_loading_season.py`` (module-level bootstrap appended to
the original NXS, same mechanism as ``patch/dns_helper.nxs``):

* ``common.loading_panel`` -> ``Panel.load_bg``
* ``common.season_common`` -> ``get_last_season_id``

Both wrappers fall back to the original function when the file is missing,
``enabled`` is false, or a field is unusable.
"""

from __future__ import unicode_literals

import io
import json
import os

DATA_FILE = ("private-server", "loading", "current.json")
LOG_TAG = "[loading-art]"
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")
IMAGE_NAME_CHARS = set("abcdefghijklmnopqrstuvwxyz"
                       "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")

try:  # Python 2 source: ``unicode_literals`` makes every literal unicode.
    _TEXT = (str, unicode)  # noqa: F821
except NameError:
    _TEXT = (str,)

_cache = {"stamp": None, "value": None}
_reported = [None]
_copied = {}


def _stat_stamp(path):
    try:
        info = os.stat(path)
        return (path, info.st_mtime, info.st_size)
    except Exception:
        return (path, None, None)


def _doc_dir():
    try:
        import game3d
        return game3d.get_doc_dir()
    except Exception:
        return None


def _package_name(doc_dir):
    """Package id from ``.../Android/data/<package>/files/...``, else None."""
    if not doc_dir:
        return None
    parts = [part for part in doc_dir.replace("\\", "/").split("/") if part]
    for index in range(len(parts) - 1):
        if parts[index] == "Android" and parts[index + 1] == "data":
            if index + 2 < len(parts):
                return parts[index + 2]
    if len(parts) >= 2 and parts[-2] == "wxzc":
        return parts[-4] if len(parts) >= 4 else None
    return None


def _candidate_dirs():
    """Directories that may hold the extracted ``private_server`` data pack."""
    dirs = []
    doc_dir = _doc_dir()
    package = _package_name(doc_dir)
    if package:
        dirs.append("/data/data/%s/files/private-server" % package)
        dirs.append("/data/user/0/%s/files/private-server" % package)
    if doc_dir:
        dirs.append(os.path.join(doc_dir, "private-server"))
    try:
        import game3d
        dirs.append(os.path.join(game3d.get_root_dir(), "private-server"))
    except Exception:
        pass
    return dirs


def data_path():
    """First existing ``private-server/loading/current.json``, else None."""
    for directory in _candidate_dirs():
        path = os.path.join(directory, DATA_FILE[1], DATA_FILE[2])
        if os.path.isfile(path):
            return path
    return None


def _server_dir():
    """``private-server`` directory that owns the current ``current.json``."""
    path = data_path()
    if not path:
        return None
    return os.path.dirname(os.path.dirname(path))


def _upload_name(raw):
    """Accept only a plain, image-typed file name from ``current.json``."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    if not isinstance(raw, _TEXT):
        return None
    name = raw.strip()
    if not name or name.startswith(".") or not name.lower().endswith(IMAGE_EXTS):
        return None
    if any(char not in IMAGE_NAME_CHARS for char in name):
        return None
    return name


def uploaded_image_path(file_name):
    """Copy ``loading/uploads/<file>`` into the engine res root.

    ``ui_thread.load_texture_multithreading`` reads textures through
    ``xfile.get_res_root_path()`` and the original party/moments panels copy
    picked files into ``picked_image/`` before handing that relative path to
    ``load_texture``. Doing the same keeps the engine on its own proven path:
    the loading frame only ever receives a res-root relative name.

    Returns the path passed to ``load_texture`` or None to fall back to the
    packaged logical name.
    """
    name = _upload_name(file_name)
    server = _server_dir()
    if not name or not server:
        return None
    source = os.path.join(server, "loading", "uploads", name)
    if not os.path.isfile(source):
        print("%s upload missing %s" % (LOG_TAG, source))
        return None
    try:
        import xfile
        root = xfile.get_res_root_path()
    except Exception as error:
        print("%s res root unavailable %r" % (LOG_TAG, error))
        return None
    target_name = "loading_" + name
    target = os.path.join(root, "picked_image", target_name)
    try:
        size = os.path.getsize(source)
        if _copied.get(target) != size or not os.path.isfile(target):
            directory = os.path.dirname(target)
            if not os.path.isdir(directory):
                try:
                    os.makedirs(directory)
                except OSError:
                    pass
            import shutil
            shutil.copyfile(source, target)
            _copied[target] = size
            print("%s copied %s -> %s" % (LOG_TAG, source, target))
    except Exception as error:
        print("%s upload copy failed %r" % (LOG_TAG, error))
        return None
    return "picked_image/" + target_name


def _flag(value):
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    if isinstance(value, _TEXT):
        return value.strip().lower() not in ("false", "0", "no", "off")
    return bool(value)


def _normalise(data):
    """Return ``{"image": str, "season_id": int}`` or None."""
    if not isinstance(data, dict):
        return None
    if not _flag(data.get("enabled", True)):
        return None
    result = {"image": None, "image_file": None, "season_id": 0}
    image = data.get("image")
    if isinstance(image, bytes):
        image = image.decode("utf-8", "replace")
    if isinstance(image, _TEXT) and image.strip():
        result["image"] = image.strip().lstrip("/")
    result["image_file"] = _upload_name(data.get("image_file"))
    try:
        season = int(data.get("season_id") or 0)
    except Exception:
        season = 0
    if season > 0:
        result["season_id"] = season
    if not result["image"] and not result["image_file"] and not result["season_id"]:
        return None
    return result


def override():
    """Parsed override for the current file state, or None."""
    path = data_path()
    if not path:
        return None
    stamp = _stat_stamp(path)
    if stamp == _cache["stamp"]:
        return _cache["value"]
    value = None
    try:
        with io.open(path, "r", encoding="utf-8") as handle:
            value = _normalise(json.loads(handle.read()))
    except Exception as error:
        print("%s ignored %r" % (LOG_TAG, error))
    _cache["stamp"] = stamp
    _cache["value"] = value
    return value


def _report(path, source):
    if _reported[0] == (path, source):
        return
    _reported[0] = (path, source)
    print("%s %s from %s" % (LOG_TAG, path, source))


class _LoadingMaps(object):
    """``info_loading_images.SCENE_MAPS`` stand-in that yields one image."""

    def __init__(self, base, image):
        self._base = base
        self._image = image

    def __getattr__(self, name):
        return getattr(self._base, name)

    def get_with_region_key(self, *args, **kwargs):
        return [self._image]

    def __getitem__(self, key):
        return [self._image]

    def get(self, key, default=None):
        return [self._image]

    @property
    def UNIVERSAL(self):
        return [self._image]


def _wrap_load_bg(namespace, panel):
    original = panel.load_bg
    if getattr(original, "_astracraft_loading_art", False):
        return
    module = namespace.get("info_loading_images")

    def load_bg(self, after_patch, scene_type):
        value = override()
        table = getattr(module, "SCENE_MAPS", None) if module is not None else None
        if not value or table is None:
            return original(self, after_patch, scene_type)
        image = None
        if value["image_file"]:
            image = uploaded_image_path(value["image_file"])
            if image:
                _report(image + " <- uploads/" + value["image_file"],
                        "current.json image_file")
        if not image:
            image = value["image"]
        if not image:
            return original(self, after_patch, scene_type)
        if not value["image_file"]:
            _report(image, "current.json")
        module.SCENE_MAPS = _LoadingMaps(table, image)
        try:
            return original(self, after_patch, scene_type)
        finally:
            module.SCENE_MAPS = table

    load_bg._astracraft_loading_art = True
    panel.load_bg = load_bg


def _wrap_season(namespace):
    original = namespace.get("get_last_season_id")
    if not callable(original) or getattr(original, "_astracraft_loading_art", False):
        return

    def get_last_season_id(*args, **kwargs):
        value = override()
        if value and value["season_id"]:
            _report(str(value["season_id"]), "current.json season_id")
            return value["season_id"]
        return original(*args, **kwargs)

    get_last_season_id._astracraft_loading_art = True
    namespace["get_last_season_id"] = get_last_season_id


def install(namespace):
    """Wrap whichever original module supplied ``namespace``."""
    panel = namespace.get("Panel")
    if panel is not None and hasattr(panel, "load_bg"):
        _wrap_load_bg(namespace, panel)
        return True
    if "get_last_season_id" in namespace:
        _wrap_season(namespace)
        return True
    return False
