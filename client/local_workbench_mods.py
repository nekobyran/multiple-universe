# -*- coding: utf-8 -*-
"""Consume the signed lobby deployment produced by the workbench.

Only declarative data is read. Package entries never execute Python or other
uploaded content. Existing room, portal and lobby code stays authoritative;
this module only adapts the deployed manifest shape and applies graphics
passes that the original runtime already exposes.
"""
from __future__ import unicode_literals

import io
import json
import math
import os

_INSTALLED = [False]
_LIGHTING = {"desired": None, "applied": []}

try:
    _STRING_TYPES = (str, unicode)  # noqa: F821 - Python 2
    _INTEGER_TYPES = (int, long)  # noqa: F821 - Python 2
except NameError:
    _STRING_TYPES = (str,)
    _INTEGER_TYPES = (int,)

# Original runtime controls HDR/Bloom through render passes and grayscale
# through common.platform. Preview-only grading stages have no runtime API.
_STAGE_ALIASES = {
    "hdr": "hdr_old",
    "hdr_old": "hdr_old",
    "bloom": "bloom",
    "gray": "gray",
}


def _text(value):
    return isinstance(value, _STRING_TYPES)


def _number(value):
    if isinstance(value, bool) or not isinstance(value, _INTEGER_TYPES + (float,)):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return not (math.isnan(number) or math.isinf(number))


def _positive_version(value):
    return (not isinstance(value, bool)
            and isinstance(value, _INTEGER_TYPES)
            and 1 <= value <= 0xFFFFFFFF)


def _normalize_controls(value):
    if not isinstance(value, dict):
        raise ValueError("controls must be an object")
    result = {}
    for key, row in value.items():
        if not _text(key) or not key.strip() or not isinstance(row, dict):
            raise ValueError("invalid control declaration")
        clean = dict(row)
        if "label" in clean and not _text(clean["label"]):
            raise ValueError("control label must be a string")
        for field in ("dx", "dy", "width", "height", "font"):
            if field in clean and not _number(clean[field]):
                raise ValueError("control %s must be a finite number" % field)
        result[key] = clean
    return result


def _normalize_capabilities(value):
    if not isinstance(value, dict):
        raise ValueError("required_capabilities must be an object")
    result = {}
    for name, version in value.items():
        if not _text(name) or not name.strip() or not _positive_version(version):
            raise ValueError("invalid required capability declaration")
        result[name] = int(version)
    return result


def _normalize_mods(rows):
    """Expose deployment declarations in the shape used by the room browser.

    New manifests describe capability declarations with ``id`` and
    ``requires_server``. ``local_online_rooms.room_requirements`` already
    consumes the older manifest fields, so paired declarations are projected
    onto that in-memory interface without changing the wire protocol.
    """
    if not isinstance(rows, list):
        raise ValueError("mods must be a list")
    result = []
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError("mod declaration must be an object")
        row = dict(raw)
        if "requires_server" in row or "providers" in row:
            paired = row.get("requires_server", False)
            if not isinstance(paired, bool):
                raise ValueError("requires_server must be a boolean")
            declaration_id = row.get("id")
            package_id = row.get("mod_id") or declaration_id
            if not _text(package_id) or not package_id.strip():
                raise ValueError("mod declaration is missing an id")
            if paired:
                if not _text(declaration_id) or not declaration_id.strip():
                    raise ValueError("paired declaration is missing an id")
                row["mod_id"] = declaration_id
                row["side"] = "both"
                row["requires_peer"] = True
            else:
                row["mod_id"] = package_id
                row["side"] = "client"
                row["requires_peer"] = False
        result.append(row)
    return result


def _normalize_room_directory(value):
    if not isinstance(value, dict):
        raise ValueError("room_directory must be an object")
    if not value:
        return {}
    host = value.get("host")
    port = value.get("port")
    if (not _text(host) or not host.strip() or any(ch.isspace() for ch in host)
            or any(ord(ch) < 32 for ch in host)):
        raise ValueError("room_directory.host is invalid")
    if (isinstance(port, bool) or not isinstance(port, _INTEGER_TYPES)
            or not 1 <= port <= 65535):
        raise ValueError("room_directory.port is invalid")
    return dict(value)


def normalize_lobby(document):
    """Validate a v1 lobby document and adapt workbench fields for the client."""
    if not isinstance(document, dict) or document.get("format") != 1:
        raise ValueError("unsupported lobby format")
    result = dict(document)
    if "controls" in result:
        result["controls"] = _normalize_controls(result["controls"])
    if "mods" in result:
        result["mods"] = _normalize_mods(result["mods"])
    if "required_capabilities" in result:
        result["required_capabilities"] = _normalize_capabilities(
            result["required_capabilities"])
    if "room_directory" in result:
        result["room_directory"] = _normalize_room_directory(
            result["room_directory"])
    return result


def load_lobby(path):
    """Read the signed resource already installed under the client documents."""
    if not path or not os.path.isfile(path):
        return {}
    with io.open(path, "r", encoding="utf-8") as source:
        return normalize_lobby(json.load(source))


def _post_process(value):
    if not isinstance(value, dict):
        return None
    for key in ("post_process", "postprocess", "postProcess"):
        if key in value:
            return value[key]
    return None


def _lighting_documents(document):
    if not isinstance(document, dict):
        return []
    found = []
    if isinstance(document.get("lighting"), dict):
        found.append(document["lighting"])
    runtime = document.get("runtime")
    if not isinstance(runtime, dict):
        return found
    for container in (runtime, runtime.get("client")):
        if not isinstance(container, dict):
            continue
        if isinstance(container.get("lighting"), dict):
            found.append(container["lighting"])
        if isinstance(container.get("settings"), dict) and isinstance(
                container["settings"].get("lighting"), dict):
            found.append(container["settings"]["lighting"])
    client = runtime.get("client")
    if isinstance(client, dict):
        for entry in client.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            kind = entry.get("kind") or entry.get("type")
            if not _text(kind) or kind.strip().lower() != "lighting":
                continue
            nested = entry.get("lighting")
            if isinstance(nested, dict):
                found.append(nested)
            elif _post_process(entry) is not None:
                found.append(entry)
    return found


def _desired_stages(document):
    ordered = []
    positions = {}
    for lighting in _lighting_documents(document):
        stages = _post_process(lighting)
        if not isinstance(stages, list):
            continue
        for stage in stages:
            if _text(stage):
                name, enabled = stage.strip().lower(), True
            elif isinstance(stage, dict):
                raw_name = stage.get("stage") or stage.get("name")
                if not _text(raw_name):
                    continue
                name = raw_name.strip().lower()
                enabled = stage.get("enabled", True)
                if not isinstance(enabled, bool):
                    continue
            else:
                continue
            target = _STAGE_ALIASES.get(name)
            if target is None:
                continue
            if target in positions:
                ordered[positions[target]][1] = enabled
            else:
                positions[target] = len(ordered)
                ordered.append([target, enabled])
    return ordered


def _platform_module():
    try:
        from common import platform
        return platform
    except Exception:
        return None


def _render_module():
    try:
        import render
        return render
    except Exception:
        return None


def _set_render_pass(render, name, enabled):
    supported = getattr(render, "is_support_post_process", None)
    setter = getattr(render, "set_post_process_active", None)
    if not callable(supported) or not callable(setter):
        return False
    try:
        if not supported(name):
            return False
    except Exception as error:
        print("[workbench-mods] pass %s unavailable: %s" % (name, error))
        return False
    if enabled:
        enable = getattr(render, "enable_postprocess", None)
        if callable(enable):
            try:
                enable(True)
            except Exception as error:
                print("[workbench-mods] post process enable failed: %s" % error)
                return False
    applied = False
    for slot in (0, 1):
        try:
            result = setter(name, enabled, slot)
        except TypeError:
            try:
                result = setter(name, enabled)
            except Exception as error:
                print("[workbench-mods] pass %s failed: %s" % (name, error))
                return applied
            applied = result is not False
            break
        except Exception as error:
            print("[workbench-mods] pass %s failed: %s" % (name, error))
            return applied
        if result is False:
            return applied
        applied = True
    return applied


def _restore_lighting():
    applied = _LIGHTING["applied"]
    _LIGHTING["applied"] = []
    if not applied:
        return
    platform_module = _platform_module()
    names = [name for name, _enabled in applied]
    if "hdr_old" in names or "bloom" in names:
        restore_hdr = getattr(platform_module, "set_hdr", None)
        if callable(restore_hdr):
            try:
                restore_hdr(None)
            except Exception as error:
                print("[workbench-mods] HDR restore failed: %s" % error)
        else:
            render = _render_module()
            if render is not None:
                for name in names:
                    if name in ("hdr_old", "bloom"):
                        _set_render_pass(render, name, False)
    if "gray" in names:
        restore_gray = getattr(platform_module, "set_gray", None)
        if callable(restore_gray):
            try:
                restore_gray(False)
            except Exception as error:
                print("[workbench-mods] gray restore failed: %s" % error)


def _apply_stages(desired):
    if desired == _LIGHTING["desired"]:
        return
    _restore_lighting()
    if not desired:
        _LIGHTING["desired"] = []
        return
    platform_module = _platform_module()
    render = _render_module()
    applied = []
    for name, enabled in desired:
        if name == "gray":
            setter = getattr(platform_module, "set_gray", None)
            if not callable(setter):
                continue
            try:
                setter(bool(enabled))
                applied.append((name, enabled))
            except Exception as error:
                print("[workbench-mods] gray apply failed: %s" % error)
            continue
        if render is not None and _set_render_pass(render, name, enabled):
            applied.append((name, enabled))
    _LIGHTING["applied"] = applied
    _LIGHTING["desired"] = desired


def apply_lobby(document):
    """Apply the runtime-supported lighting carried by the active lobby data."""
    try:
        desired = _desired_stages(document)
    except Exception as error:
        print("[workbench-mods] invalid lighting configuration: %s" % error)
        desired = []
    try:
        _apply_stages(desired)
    except Exception as error:
        print("[workbench-mods] lighting hook failed: %s" % error)
        _restore_lighting()
        _LIGHTING["desired"] = []


def reset_lighting():
    """Restore original rendering when no workbench deployment is active."""
    try:
        _apply_stages([])
    except Exception as error:
        print("[workbench-mods] lighting reset failed: %s" % error)


def _wrap_leave():
    import local_lobby_hud
    original = local_lobby_hud.leave
    if getattr(original, "_local_workbench_mods", False):
        return

    def leave():
        try:
            reset_lighting()
        except Exception as error:
            print("[workbench-mods] lighting restore failed: %s" % error)
        return original()

    leave._local_workbench_mods = True
    local_lobby_hud.leave = leave


def _wrap_session_reset():
    import local_lobby
    original = local_lobby.reset_startup
    if getattr(original, "_local_workbench_mods", False):
        return

    def reset_startup():
        try:
            reset_lighting()
        except Exception as error:
            print("[workbench-mods] lighting restore failed: %s" % error)
        return original()

    reset_startup._local_workbench_mods = True
    local_lobby.reset_startup = reset_startup


def install():
    """Install lifecycle hooks from the existing local client bootstrap."""
    if _INSTALLED[0]:
        return
    for hook in (_wrap_leave, _wrap_session_reset):
        try:
            hook()
        except Exception as error:
            print("[workbench-mods] install incomplete: %s" % error)
    _INSTALLED[0] = True
