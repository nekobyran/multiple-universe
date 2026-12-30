# -*- coding: utf-8 -*-
"""Bulk ZIP import/export for the private single-Wonder garage.

The native Android picker and bounded app-private handoff are shared with
``local_garage_archive``.  This module owns only the multi-blueprint package,
empty-slot preview and the sequential server-acknowledged import state.  ZIP
members are checked for absolute/traversal paths, links, encryption,
unsupported compression and per-entry/per-package decompression limits.  The
checks follow the zip-slip/zip-bomb guard pattern documented by the MIT
licensed safezip project and CPython's zipfile warning; no third-party code is
bundled because the embedded client runs Python 2.
"""

from __future__ import unicode_literals

import io
import json
import os
import re
import time
import traceback
import zipfile

try:
    from urllib import quote
except ImportError:
    from urllib.parse import quote

try:
    _TEXT_TYPES = (basestring,)  # noqa: F821 - Python 2 builtin
except NameError:
    _TEXT_TYPES = (str,)

try:
    _UNICODE = unicode  # noqa: F821 - Python 2 builtin
except NameError:
    _UNICODE = str

try:
    _INTEGER_TYPES = (int, long)  # noqa: F821 - Python 2 builtin
except NameError:
    _INTEGER_TYPES = (int,)

FORMAT_NAME = "astracraft2.garage-batch.v1"
BLUEPRINT_FORMAT = "astracraft2.garage-blueprint.v1"
MANIFEST_FILE = "manifest.json"
EXPORT_FILE = "batch-export.zip"
IMPORT_FILE = "batch-import.zip"
EXPORT_RESULT = "batch-export.result"
IMPORT_RESULT = "batch-import.result"
MAX_ZIP_BYTES = 16 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_BLUEPRINT_BYTES = 2 * 1024 * 1024
MAX_ENTRIES = 122
MAX_BLUEPRINTS = 120
PREVIEW_SECONDS = 300
SYNC_SECONDS = 8
SAVE_SECONDS = 30
_BLUEPRINT_FILE = re.compile(r"^blueprints/[A-Za-z0-9_-]{1,64}\.json$")
_ZIP_ERRORS = (getattr(zipfile, "BadZipFile", zipfile.BadZipfile),
               RuntimeError, EOFError)

_ARCHIVE = [None]
_JOB = []
_HOOKED_EVENTS = []


def _archive():
    if _ARCHIVE[0] is None:
        import local_garage_archive
        _ARCHIVE[0] = local_garage_archive
    return _ARCHIVE[0]


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return _UNICODE(value)


def _path_text(value):
    if isinstance(value, _TEXT_TYPES):
        return value
    return _UNICODE(value)


def _notify(message):
    _archive()._notify(message)


def _log(message):
    _archive()._debug_log(u"[garage-zip] %s" % message)


def _schedule(callback, delay):
    _archive()._schedule(callback, delay)


def _bridge(name):
    return os.path.join(_archive()._bridge_dir(), name)


def _cleanup(paths):
    for path in paths:
        _archive()._remove(path)


def is_busy():
    return bool(_JOB)


def _as_integer(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, _INTEGER_TYPES):
        raise ValueError("%s 必须是整数" % label)
    value = int(value)
    if not low <= value <= high:
        raise ValueError("%s 超出范围" % label)
    return value


def _json_bytes(value):
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"),
        sort_keys=True).encode("utf-8")


def _json_value(data, label):
    def reject_constant(value):
        raise ValueError("%s 含非法数值" % label)

    try:
        return json.loads(
            data.decode("utf-8"), parse_constant=reject_constant)
    except (UnicodeError, ValueError) as exc:
        raise ValueError("%s 不是有效 UTF-8 JSON：%s" % (label, exc))


def _size_mb(value):
    return value // (1024 * 1024)


def _write_zip(path, members):
    temporary = path + ".tmp"
    _archive()._remove(temporary)
    handle = None
    archive = None
    complete = False
    try:
        handle = io.open(temporary, "wb")
        archive = zipfile.ZipFile(handle, "w", zipfile.ZIP_DEFLATED)
        for name, payload in members:
            archive.writestr(name, payload)
        archive.close()
        archive = None
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        handle = None
        _archive()._remove(path)
        os.rename(temporary, path)
        complete = True
    finally:
        if archive is not None:
            archive.close()
        if handle is not None:
            handle.close()
        if not complete:
            _archive()._remove(temporary)
    size = os.path.getsize(path)
    if size <= 0 or size > MAX_ZIP_BYTES:
        _archive()._remove(path)
        raise ValueError("ZIP 超过 %d MiB 上限" % _size_mb(MAX_ZIP_BYTES))
    return size


def _validate_member_name(name):
    if not name or len(name) > 160:
        raise ValueError("ZIP 条目名称无效")
    if name != name.strip() or "\x00" in name:
        raise ValueError("ZIP 条目名称无效")
    if "\\" in name:
        raise ValueError("ZIP 不允许反斜杠路径：%s" % name)
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise ValueError("ZIP 不允许绝对路径：%s" % name)
    for char in name:
        if ord(char) < 32:
            raise ValueError("ZIP 条目名称含控制字符")
    parts = name.split("/")
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise ValueError("ZIP 不允许穿越路径：%s" % name)
    return name


def _is_link(info):
    file_type = (int(info.external_attr) >> 16) & 0xF000
    return file_type == 0xA000


def _member_limit(info):
    name = _validate_member_name(_text(info.filename))
    if info.flag_bits & 0x1:
        raise ValueError("ZIP 含加密条目，已拒绝")
    if _is_link(info):
        raise ValueError("ZIP 含符号链接，已拒绝")
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError("ZIP 含不支持的压缩方式")
    if name == MANIFEST_FILE:
        return name, MAX_MANIFEST_BYTES
    if _BLUEPRINT_FILE.match(name):
        return name, MAX_BLUEPRINT_BYTES
    raise ValueError("ZIP 含不支持的文件：%s" % name)


def _read_entry(archive, info, limit):
    stream = archive.open(info)
    chunks = []
    total = 0
    try:
        while True:
            chunk = stream.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError("ZIP 条目超过大小限制")
            chunks.append(chunk)
    finally:
        stream.close()
    return b"".join(chunks)


def _validate_manifest(manifest, files):
    if not isinstance(manifest, dict):
        raise ValueError("ZIP 清单格式无效")
    if manifest.get("format") != FORMAT_NAME:
        raise ValueError("不是astracraft批量车库包")
    _as_integer(manifest.get("garage_mode"), 2, 2, "garage_mode")
    rows = manifest.get("blueprints")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_BLUEPRINTS:
        raise ValueError("ZIP 蓝图数量无效")
    entries = []
    seen_files, seen_slots = set(), set()
    for index, row in enumerate(rows):
        label = "blueprints[%d]" % index
        if not isinstance(row, dict):
            raise ValueError("%s 格式无效" % label)
        name = row.get("name")
        if not isinstance(name, _TEXT_TYPES):
            raise ValueError("%s.name 格式无效" % label)
        name = _text(name).strip()
        if not name or len(name) > 80 or "\x00" in name:
            raise ValueError("%s.name 无效" % label)
        source_slot = _as_integer(
            row.get("source_slot"), 1, MAX_BLUEPRINTS, label + ".source_slot")
        file_name = row.get("file")
        if not isinstance(file_name, _TEXT_TYPES):
            raise ValueError("%s.file 无效" % label)
        file_name = _validate_member_name(_text(file_name))
        if not _BLUEPRINT_FILE.match(file_name):
            raise ValueError("%s.file 名称无效" % label)
        if file_name in seen_files:
            raise ValueError("ZIP 清单重复引用蓝图文件")
        if source_slot in seen_slots:
            raise ValueError("ZIP 清单重复引用原车位")
        favorite = row.get("favorite", False)
        if not isinstance(favorite, bool):
            raise ValueError("%s.favorite 格式无效" % label)
        tag = _as_integer(row.get("tag", 0), 0, 4, label + ".tag")
        seen_files.add(file_name)
        seen_slots.add(source_slot)
        entries.append({
            "file": file_name,
            "name": name,
            "source_slot": source_slot,
            "favorite": favorite,
            "tag": tag,
        })
    if seen_files != files:
        raise ValueError("ZIP 蓝图文件与清单不一致")
    return entries


def _validate_blueprint(payload, meta, source_slot_id):
    if not isinstance(payload, dict) or payload.get("format") != BLUEPRINT_FORMAT:
        raise ValueError("蓝图文件格式无效：%s" % meta["file"])
    _as_integer(payload.get("garage_mode"), 2, 2, "蓝图 garage_mode")
    source_id = payload.get("source_blueprint_id")
    if source_id is not None:
        source_id = _as_integer(
            source_id, 201, 10220, "蓝图 source_blueprint_id")
        if source_id != source_slot_id:
            raise ValueError("蓝图文件原车位与清单不一致")
    try:
        normalized = _archive().validate_import_payload(payload)
    except (TypeError, ValueError) as exc:
        raise ValueError("蓝图文件 %s 无效：%s" % (meta["file"], exc))
    if normalized["name"] != meta["name"]:
        raise ValueError("蓝图文件名称与清单不一致")
    return normalized


def read_package(path):
    """Parse and fully validate one batch ZIP before any save is sent."""
    path = _path_text(path)
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        raise ValueError("无法读取 ZIP：%s" % exc)
    if size <= 0 or size > MAX_ZIP_BYTES:
        raise ValueError("ZIP 大小无效，上限 %d MiB" % _size_mb(MAX_ZIP_BYTES))
    handle = None
    archive = None
    try:
        handle = io.open(path, "rb")
        try:
            archive = zipfile.ZipFile(handle, "r")
        except _ZIP_ERRORS as exc:
            raise ValueError("不是有效的 ZIP 包：%s" % exc)
        infos = archive.infolist()
        if not infos or len(infos) > MAX_ENTRIES:
            raise ValueError("ZIP 条目数量无效")
        files, total = {}, 0
        folded = set()
        for info in infos:
            raw_name = _text(info.filename)
            if raw_name.endswith("/"):
                if raw_name != "blueprints/" or int(info.file_size) != 0:
                    raise ValueError("ZIP 不允许目录条目：%s" % raw_name)
                if info.flag_bits & 0x1 or _is_link(info):
                    raise ValueError("ZIP 含不安全的目录条目")
                continue
            name, limit = _member_limit(info)
            if name.lower() in folded:
                raise ValueError("ZIP 含重复条目：%s" % name)
            folded.add(name.lower())
            declared = int(info.file_size)
            if declared < 0 or declared > limit:
                raise ValueError("ZIP 条目超过大小限制：%s" % name)
            total += declared
            if total > MAX_UNCOMPRESSED_BYTES:
                raise ValueError(
                    "ZIP 解压总量超过 %d MiB"
                    % _size_mb(MAX_UNCOMPRESSED_BYTES))
            files[name] = info
        if MANIFEST_FILE not in files:
            raise ValueError("ZIP 缺少 manifest.json")
        manifest = _json_value(
            _read_entry(archive, files[MANIFEST_FILE], MAX_MANIFEST_BYTES),
            MANIFEST_FILE)
        blueprint_files = set(name for name in files if name != MANIFEST_FILE)
        metadata = _validate_manifest(manifest, blueprint_files)
        entries = []
        for meta in metadata:
            info = files.get(meta["file"])
            if info is None:
                raise ValueError("ZIP 缺少蓝图文件：%s" % meta["file"])
            payload = _json_value(
                _read_entry(archive, info, MAX_BLUEPRINT_BYTES),
                meta["file"])
            blueprint = _validate_blueprint(
                payload, meta, _archive().wonder_slot_id(meta["source_slot"]))
            entries.append({
                "file": meta["file"],
                "source_slot": meta["source_slot"],
                "favorite": meta["favorite"],
                "tag": meta["tag"],
                "blueprint": blueprint,
            })
        return {"format": manifest["format"], "entries": entries}
    except ValueError:
        raise
    except _ZIP_ERRORS as exc:
        raise ValueError("ZIP 包损坏：%s" % exc)
    finally:
        if archive is not None:
            archive.close()
        if handle is not None:
            handle.close()


def _export_blueprint(source):
    data = {}
    for field in _archive()._EXPORT_FIELDS:
        value = source.get(field)
        if value is not None:
            data[field] = _archive()._plain(value)
    return data, _archive()._canonical(data)


def _collect_entries(garage):
    entries = []
    for slot in range(1, _archive().SINGLE_WONDER_SLOT_COUNT + 1):
        source = _archive()._slot_blueprint(garage, slot)
        if source is None:
            continue
        try:
            raw, normalized = _export_blueprint(source)
        except (TypeError, ValueError) as exc:
            raise ValueError("车位 %03d 无法导出：%s" % (slot, exc))
        entries.append({
            "slot": slot,
            "raw": raw,
            "blueprint": normalized,
            "favorite": _archive()._favorite(slot),
            "tag": _archive()._tag(slot),
        })
    return entries


def write_export(path, entries):
    path = _path_text(path)
    if not 1 <= len(entries) <= MAX_BLUEPRINTS:
        raise ValueError("没有可导出的车库蓝图")
    now = int(time.time())
    manifest_rows = []
    members = []
    total = 0
    for index, entry in enumerate(entries):
        file_name = "blueprints/%04d.json" % (index + 1)
        payload = {
            "format": BLUEPRINT_FORMAT,
            "exported_at": now,
            "garage_mode": _archive().SINGLE_WONDER_GARAGE_MODE,
            "source_blueprint_id": _archive().wonder_slot_id(entry["slot"]),
            "blueprint": entry["raw"],
        }
        body = _json_bytes(payload)
        if len(body) > MAX_BLUEPRINT_BYTES:
            raise ValueError("车位 %03d 超过单蓝图大小上限" % entry["slot"])
        total += len(body)
        if total > MAX_UNCOMPRESSED_BYTES:
            raise ValueError(
                "车库 ZIP 解压总量超过 %d MiB"
                % _size_mb(MAX_UNCOMPRESSED_BYTES))
        members.append((file_name, body))
        manifest_rows.append({
            "file": file_name,
            "name": entry["blueprint"]["name"],
            "source_slot": entry["slot"],
            "favorite": bool(entry["favorite"]),
            "tag": int(entry["tag"]),
        })
    manifest = {
        "format": FORMAT_NAME,
        "garage_mode": _archive().SINGLE_WONDER_GARAGE_MODE,
        "created_at": now,
        "blueprints": manifest_rows,
    }
    body = _json_bytes(manifest)
    if len(body) > MAX_MANIFEST_BYTES:
        raise ValueError("ZIP 清单超过大小上限")
    total += len(body)
    if total > MAX_UNCOMPRESSED_BYTES:
        raise ValueError(
            "车库 ZIP 解压总量超过 %d MiB"
            % _size_mb(MAX_UNCOMPRESSED_BYTES))
    members.append((MANIFEST_FILE, body))
    return _write_zip(path, members)


def _group_counts(blueprint):
    return (len(blueprint["painting_plans"]),
            len(blueprint["skin_plans"]),
            len(blueprint["skill_plan"]))


def _empty_slots(garage):
    result = []
    for slot in range(1, _archive().SINGLE_WONDER_SLOT_COUNT + 1):
        if _archive()._slot_blueprint(garage, slot) is None:
            result.append(slot)
    return result


def map_targets(package, garage):
    entries = package["entries"]
    available = _empty_slots(garage)
    if len(available) < len(entries):
        raise ValueError(
            "空位不足：需要 %d 个，当前仅 %d 个"
            % (len(entries), len(available)))
    return available[:len(entries)]


def preview_text(package, targets):
    entries = package["entries"]
    paints = sum(len(entry["blueprint"]["painting_plans"]) for entry in entries)
    skins = sum(len(entry["blueprint"]["skin_plans"]) for entry in entries)
    skills = sum(len(entry["blueprint"]["skill_plan"]) for entry in entries)
    # The native 151 dialog has four lines above its two action buttons.
    lines = ["导入 %d 辆车，只使用空位" % len(entries)]
    for slot, entry in zip(targets[:2], entries[:2]):
        name = entry["blueprint"]["name"]
        if len(name) > 12:
            name = name[:11] + "…"
        lines.append("%03d   %s" % (slot, name))
    if len(entries) > 2:
        lines[-1] = "%03d   %s  等%d辆" % (
            targets[1], entries[1]["blueprint"]["name"][:7], len(entries))
    lines.append("涂装 %d   皮肤 %d   技能 %d" % (paints, skins, skills))
    return "\n".join(lines)


def _hide_dialog(job):
    dialog = job.get("dialog")
    if dialog is None:
        return
    job["dialog"] = None
    try:
        dialog.hide_silent()
    except Exception as exc:
        _log("hide preview: %s" % exc)


def _clear(job, cleanup=True):
    if _JOB and _JOB[0] is job:
        _JOB[:] = []
    _hide_dialog(job)
    if cleanup:
        if job["kind"] == "export":
            _cleanup([_bridge(EXPORT_FILE), _bridge(EXPORT_RESULT)])
        else:
            _cleanup([_bridge(IMPORT_FILE), _bridge(IMPORT_RESULT)])


def _fail(job, message):
    if not _JOB or _JOB[0] is not job:
        return
    imported = job.get("imported", 0)
    _clear(job)
    if (job["kind"] == "import" and imported
            and not message.startswith("已导入")):
        message = "已导入 %d 个，后续已停止：%s" % (imported, message)
    _log("failed: %s" % message)
    _notify(message)


def _start_job(kind, panel):
    archive = _archive()
    if _JOB:
        raise RuntimeError("请先完成当前批量 ZIP 操作")
    if archive._FILE_JOB:
        raise RuntimeError("请先完成当前文件选择")
    if archive._SAVE_JOB:
        raise RuntimeError("上一次保存仍在等待服务器确认")
    job = {
        "kind": kind,
        "phase": "sync_export" if kind == "export" else "file_import",
        "panel": panel,
        "deadline": time.time() + 300,
        "token": None,
        "entries": [],
        "package": None,
        "targets": [],
        "index": 0,
        "imported": 0,
        "meta_warnings": 0,
        "current": None,
        "dialog": None,
        "callbacks": None,
    }
    _JOB[:] = [job]
    return job


def _require_wonder(garage):
    if int(garage.cur_garage_mode) != _archive().SINGLE_WONDER_GARAGE_MODE:
        raise RuntimeError("批量 ZIP 仅用于单人奇观车库")


def export_all(panel):
    try:
        import local_identity
        import client2game
        if not local_identity._on_custom_endpoint():
            raise RuntimeError("请先连接私服或离线服")
        garage = _archive()._garage_module()
        _require_wonder(garage)
        job = _start_job("export", panel)
        _install_hooks()
        _notify("正在读取单人奇观车库…")
        client2game.s_request_blueprints_by_type(
            _archive().SINGLE_WONDER_GARAGE_MODE)
        _schedule(lambda: _sync_timeout(job), SYNC_SECONDS)
    except Exception as exc:
        if _JOB:
            _fail(_JOB[0], "批量导出失败：%s" % exc)
        else:
            _log("export start: %s\n%s" % (exc, traceback.format_exc()))
            _notify("批量导出失败：%s" % exc)


def import_all(panel):
    try:
        import local_identity
        if not local_identity._on_custom_endpoint():
            raise RuntimeError("请先连接私服或离线服")
        garage = _archive()._garage_module()
        _require_wonder(garage)
        job = _start_job("import", panel)
        _install_hooks()
        _launch_file(job, "zip-import")
    except Exception as exc:
        if _JOB:
            _fail(_JOB[0], "批量导入失败：%s" % exc)
        else:
            _log("import start: %s\n%s" % (exc, traceback.format_exc()))
            _notify("批量导入失败：%s" % exc)


def _launch_file(job, operation, name=None):
    import game3d
    archive = _archive()
    job["token"] = archive._new_token()
    job["deadline"] = time.time() + 300
    document = game3d.get_doc_dir()
    uri = "astracraft-garage://%s?token=%s&doc=%s" % (
        operation, job["token"], quote(archive._engine_text(document), safe=""))
    if name:
        uri += "&name=" + quote(archive._engine_text(name), safe="")
    if not game3d.open_url(archive._engine_text(uri)):
        raise RuntimeError("无法打开系统文件选择器")
    _schedule(lambda: _poll_file(job), 0.5)


def _file_result(job):
    archive = _archive()
    name = EXPORT_RESULT if job["kind"] == "export" else IMPORT_RESULT
    path = _bridge(name)
    if not os.path.isfile(path):
        return None
    fields = archive._read_text(path).split("\n")
    if not fields or fields[0] != job["token"]:
        return None
    return fields[1] if len(fields) > 1 else "error", fields[2:]


def _poll_file(job):
    if not _JOB or _JOB[0] is not job:
        return
    try:
        result = _file_result(job)
    except Exception as exc:
        _fail(job, "批量文件结果读取失败：%s" % exc)
        return
    if result is None:
        if time.time() < job["deadline"]:
            _schedule(lambda: _poll_file(job), 0.5)
        else:
            _fail(job, "文件选择超时，请重试")
        return
    _cleanup([_bridge(
        EXPORT_RESULT if job["kind"] == "export" else IMPORT_RESULT)])
    status, details = result
    if status != "ok":
        _fail(job, details[0] if details and details[0] else "文件操作未完成")
        return
    if job["kind"] == "export":
        count = len(job["entries"])
        _clear(job)
        _notify("批量导出完成：%d 个蓝图" % count)
        return
    try:
        package = read_package(_bridge(IMPORT_FILE))
        job["package"] = package
        job["phase"] = "sync_import"
        job["deadline"] = time.time() + SYNC_SECONDS
        import client2game
        client2game.s_request_blueprints_by_type(
            _archive().SINGLE_WONDER_GARAGE_MODE)
        _schedule(lambda: _sync_timeout(job), SYNC_SECONDS)
    except Exception as exc:
        _fail(job, "批量导入包无效：%s" % exc)


def _sync_timeout(job):
    if not _JOB or _JOB[0] is not job:
        return
    if job["phase"] == "sync_export":
        _fail(job, "读取车库超时，未导出")
    elif job["phase"] == "sync_import":
        _fail(job, "无法确认空位，未写入任何蓝图")


def _build_export(job, garage):
    entries = _collect_entries(garage)
    if not entries:
        raise ValueError("没有可导出的车库蓝图")
    job["entries"] = entries
    path = _bridge(EXPORT_FILE)
    write_export(path, entries)
    job["phase"] = "file_export"
    _launch_file(
        job, "zip-export",
        "garage-120-%s.zip" % time.strftime("%Y%m%d-%H%M%S"))


def _prepare_import_preview(job, garage):
    package = job["package"]
    targets = map_targets(package, garage)
    job["targets"] = targets
    job["phase"] = "preview"
    _show_preview(job)


def _show_preview(job):
    from common.message import confirm
    if confirm.g_showing_id is not None:
        raise RuntimeError("请先关闭当前确认窗口，再批量导入")
    try:
        content = preview_text(job["package"], job["targets"])
    except Exception as exc:
        raise RuntimeError("无法生成导入预览：%s" % exc)

    def accept():
        try:
            _begin_import(job)
        except Exception as exc:
            _fail(job, "批量导入失败：%s" % exc)

    def cancel():
        if _JOB and _JOB[0] is job and job["phase"] == "preview":
            _clear(job)
            _notify("已取消批量导入")

    job["callbacks"] = (accept, cancel)
    kwargs = {
        "right_label": _archive()._engine_text("开始导入"),
        "right_cb": accept,
        "left_label": _archive()._engine_text("取消"),
        "left_cb": cancel,
    }
    close_action = getattr(confirm, "CLOSE_ACTION_LEFT", None)
    if close_action is not None:
        kwargs["close_action"] = close_action
    reference = confirm.show_confirm(151, **kwargs)
    dialog = reference() if reference is not None else None
    if dialog is None:
        raise RuntimeError("无法打开批量导入预览")
    job["dialog"] = dialog
    try:
        dialog.set_content(_archive()._engine_text(content))
    except Exception:
        dialog.hide_silent()
        job["dialog"] = None
        raise
    _schedule(lambda: _preview_timeout(job), PREVIEW_SECONDS)


def _preview_timeout(job):
    if _JOB and _JOB[0] is job and job["phase"] == "preview":
        _fail(job, "批量导入预览已超时，未写入任何蓝图")


def _begin_import(job):
    if not _JOB or _JOB[0] is not job or job["phase"] != "preview":
        return
    _hide_dialog(job)
    job["phase"] = "saving"
    job["index"] = 0
    job["imported"] = 0
    _notify("开始批量导入：%d 个蓝图，逐个等待服务端确认"
            % len(job["package"]["entries"]))
    _import_next(job)


def _import_next(job):
    if not _JOB or _JOB[0] is not job or job["phase"] != "saving":
        return
    index = job["index"]
    entries = job["package"]["entries"]
    if index >= len(entries):
        _finish_import(job)
        return
    try:
        import client2game
        garage = _archive()._garage_module()
        _require_wonder(garage)
        target_slot = job["targets"][index]
        target_id = _archive().wonder_slot_id(target_slot)
        if garage.get_blueprint_by_id(target_id) is not None:
            raise ValueError(
                "目标空位 %03d 已被占用；已停止，未覆盖原蓝图" % target_slot)
        entry = entries[index]
        blueprint = entry["blueprint"]
        data = _archive().build_save_data(target_id, blueprint)
        job["current"] = {
            "entry": entry,
            "target_slot": target_slot,
            "target_id": target_id,
            "blueprint": blueprint,
        }
        job["phase"] = "wait_ack"
        job["deadline"] = time.time() + SAVE_SECONDS
        _log("save %d/%d slot %03d -> %s" % (
            index + 1, len(entries), target_slot, blueprint["name"]))
        client2game.s_save_blueprint(data, False, 0, 0)
        _schedule(lambda: _phase_timeout(job, "wait_ack", index),
                  SAVE_SECONDS)
    except Exception as exc:
        _fail(job, "批量导入失败：%s" % exc)


def _phase_timeout(job, phase, index):
    if (not _JOB or _JOB[0] is not job
            or job["phase"] != phase or job["index"] != index):
        return
    _fail(job, "服务端%s超时，已导入 %d 个，后续停止"
          % ("保存回执" if phase == "wait_ack" else "回读确认",
             job["imported"]))


def _receive_save(result, blueprint):
    if not _JOB or _JOB[0]["phase"] != "wait_ack":
        return
    job = _JOB[0]
    try:
        if not result:
            _fail(job, "服务器未保存批量导入蓝图")
            return
        current = job["current"]
        if int(blueprint.get("id", -1)) != current["target_id"]:
            return
        if _archive()._canonical(blueprint) != current["blueprint"]:
            raise ValueError("服务器保存回执内容不一致")
        job["phase"] = "wait_sync"
        job["deadline"] = time.time() + SAVE_SECONDS
        import client2game
        client2game.s_request_blueprints_by_type(
            _archive().SINGLE_WONDER_GARAGE_MODE)
        _schedule(lambda: _phase_timeout(job, "wait_sync", job["index"]),
                  SAVE_SECONDS)
    except Exception as exc:
        _fail(job, "批量导入未确认：%s" % exc)


def _apply_metadata(target_slot, entry):
    archive = _archive()
    warnings = 0
    try:
        archive._setting_set(
            archive.WONDER_FAVORITE_KEY % target_slot,
            1 if entry["favorite"] else 0)
    except Exception as exc:
        warnings += 1
        _log("favorite %03d: %s" % (target_slot, exc))
    try:
        archive._setting_set(
            archive.WONDER_TAG_KEY % target_slot, int(entry["tag"]))
    except Exception as exc:
        warnings += 1
        _log("tag %03d: %s" % (target_slot, exc))
    return warnings


def _receive_import_sync(job, blueprints):
    current = job["current"]
    target_id = current["target_id"]
    matches = [item for item in blueprints
               if int(item.get("id", -1)) == target_id]
    if not matches:
        _log("readback for %d not present yet" % target_id)
        return
    if len(matches) != 1:
        raise ValueError("服务器回读内容不一致")
    if _archive()._canonical(matches[0]) != current["blueprint"]:
        raise ValueError("服务器回读内容不一致")
    job["imported"] += 1
    job["meta_warnings"] += _apply_metadata(
        current["target_slot"], current["entry"])
    job["index"] += 1
    job["current"] = None
    job["phase"] = "saving"
    _schedule(lambda: _import_next(job), 0.05)


def _receive_sync(garage, mode, blueprints):
    if not _JOB or mode != _archive().SINGLE_WONDER_GARAGE_MODE:
        return
    job = _JOB[0]
    try:
        if job["phase"] == "sync_export":
            _build_export(job, garage)
            return
        if job["phase"] == "sync_import":
            _prepare_import_preview(job, garage)
            return
        if job["phase"] == "wait_sync":
            _receive_import_sync(job, blueprints)
    except Exception as exc:
        _fail(job, "批量 ZIP 失败：%s" % exc)


def _finish_import(job):
    count = job["imported"]
    warnings = job["meta_warnings"]
    _clear(job)
    if warnings:
        _notify("批量导入完成：%d 个，全部由服务端逐个确认；%d 项标签/收藏未保存"
                % (count, warnings))
    else:
        _notify("批量导入完成：%d 个，全部由服务端逐个确认" % count)


def _install_hooks():
    from xgame import events
    event = events.after_save_blueprint_response
    if event not in _HOOKED_EVENTS:
        event.add(_receive_save)
        _HOOKED_EVENTS.append(event)
    garage = _archive()._garage_module()
    cls = garage.__class__
    original = cls.sync_blueprints_by_mode
    if getattr(original, "_local_garage_zip_wrapped", False):
        return

    def sync(self, mode, blueprints):
        result = original(self, mode, blueprints)
        _receive_sync(self, mode, blueprints)
        return result

    sync._local_garage_zip_wrapped = True
    cls.sync_blueprints_by_mode = sync
