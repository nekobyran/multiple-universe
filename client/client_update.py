# -*- coding: utf-8 -*-
"""Check public release revisions without delaying the original startup."""

from __future__ import unicode_literals

import json
import os
import re
import time

try:
    from urllib import quote
except ImportError:
    from urllib.parse import quote

import client_release_info

REPOSITORY = "nekobyran/multiple-universe"
MAX_JSON_BYTES = 1024 * 1024
POLL_SECONDS = 0.5
POLL_DEADLINE_SECONDS = 90.0
DOWNLOAD_START_TIMEOUT_SECONDS = 30.0
CHECK_FILE = "astracraft-update-check.json"
REQUEST_FILE = "astracraft-update-request.json"
STATE_FILE = "astracraft-update-state.json"
ACTIVE_FILE = "astracraft-update-active.json"
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_state = {"started": False, "done": False, "result": None, "timer": None,
          "callbacks": None, "pending": [], "deadline": 0,
          "data_revision": 0, "transfer": None}
_timers = []

try:
    _INTS = (int, long)  # noqa: F821 - Python 2
except NameError:
    _INTS = (int,)


def _safe_name(value):
    if not isinstance(value, (str, type(u""))) or not _SAFE_NAME.match(value):
        raise ValueError("invalid release tag or asset name")
    return value


def _asset_url(release, name):
    name = _safe_name(name)
    tag = _safe_name(release.get("tag_name"))
    url = "https://github.com/%s/releases/download/%s/%s" % (
        REPOSITORY, quote(tag, safe=""), quote(name, safe=""))
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise ValueError("release assets are missing")
    matching = [item for item in assets if isinstance(item, dict)
                and item.get("name") == name]
    if len(matching) != 1 or matching[0].get("browser_download_url") != url:
        raise ValueError("release asset URL does not match the public repository")
    return url


def _revision(value):
    if isinstance(value, bool) or not isinstance(value, _INTS) or value < 0:
        raise ValueError("release revision is invalid")
    return value


def compare(release, metadata, apk_revision, data_revision):
    """Return independently newer APK and data entries from one release."""
    if not isinstance(metadata, dict) or metadata.get("format") != 1:
        raise ValueError("unsupported release metadata")
    installed = {"apk": _revision(apk_revision), "data": _revision(data_revision)}
    pending = []
    for kind in ("apk", "data"):
        entry = metadata.get(kind)
        if entry is None:
            continue
        if not isinstance(entry, dict):
            raise ValueError("release entry is invalid")
        revision = _revision(entry.get("revision"))
        asset = _safe_name(entry.get("asset"))
        if kind == "apk" and not asset.lower().endswith(".apk"):
            raise ValueError("APK release asset must end in .apk")
        if revision > installed[kind]:
            url = _asset_url(release, asset)
            pending.append({"kind": kind, "revision": revision,
                            "asset": asset, "url": url})
    return pending


def _engine_text(text):
    if type(u"") is not str and isinstance(text, type(u"")):
        return text.encode("utf-8")
    return text


def _schedule(callback):
    from utils import timer

    def invoke():
        try:
            callback()
        finally:
            _timers.remove(holder)

    holder = [invoke, None]
    _timers.append(holder)
    try:
        holder[1] = timer.once(POLL_SECONDS, invoke)
    except Exception:
        _timers.remove(holder)
        raise


def _doc_path(name):
    import game3d
    return os.path.join(game3d.get_doc_dir(), name)


def _read_json(path, limit=65536):
    with open(path, "rb") as stream:
        payload = stream.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("update state is too large")
    value = json.loads(payload.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("update state is not an object")
    return value


def local_data_revision():
    """Use the newest installed resource revision, including the APK's copy."""
    bundled = _revision(client_release_info.DATA_REVISION)
    try:
        active = _read_json(_doc_path(ACTIVE_FILE))
    except (IOError, OSError) as error:
        if getattr(error, "errno", None) != 2:
            print("[client-update] active revision unavailable: %s" % error)
        return bundled
    except (ValueError, TypeError) as error:
        print("[client-update] active revision invalid: %s" % error)
        return bundled
    except Exception as error:
        print("[client-update] active revision unavailable: %s" % error)
        return bundled
    try:
        return max(bundled, _revision(active.get("revision")))
    except ValueError as error:
        print("[client-update] active revision invalid: %s" % error)
        return bundled


def _state_snapshot():
    path = _doc_path(STATE_FILE)
    try:
        with open(path, "rb") as stream:
            payload = stream.read(65537)
        modified = os.stat(path).st_mtime
        return payload, (modified, payload)
    except (IOError, OSError) as error:
        if getattr(error, "errno", None) == 2:
            return None, None
        raise


def _write_request(item):
    """Atomically publish the exact request consumed by the Java updater."""
    path = _doc_path(REQUEST_FILE)
    temporary = path + ".tmp"
    payload = json.dumps({"revision": item["revision"], "url": item["url"]},
                         separators=(",", ":"))
    with open(temporary, "wb") as stream:
        stream.write(payload.encode("utf-8"))
    getattr(os, "replace", os.rename)(temporary, path)


def _notify(text):
    from common.message import message
    message.show_custom_message(_engine_text(text))


def _hide_progress(transfer):
    dialog = transfer.get("dialog")
    transfer["dialog"] = None
    if dialog is not None:
        try:
            dialog.hide_silent()
        except Exception as error:
            print("[client-update] progress close failed: %s" % error)


def _progress(transfer, progress):
    if transfer["background"]:
        if progress // 10 != transfer["notice"]:
            transfer["notice"] = progress // 10
            _notify(u"资源包下载中 %d%%" % progress)
        return
    from common.message import confirm
    dialog = transfer["dialog"]
    if dialog is None:
        if confirm.g_showing_id is not None:
            if progress // 10 != transfer["notice"]:
                transfer["notice"] = progress // 10
                _notify(u"资源包下载中 %d%%" % progress)
            return

        def background():
            transfer["background"] = True
            transfer["dialog"] = None

        transfer["background_callback"] = background
        reference = confirm.show_confirm(
            151, right_label=_engine_text(u"后台下载"), right_cb=background,
            close_action=confirm.CLOSE_ACTION_RIGHT)
        dialog = reference() if reference is not None else None
        if dialog is None:
            raise RuntimeError("无法显示下载进度")
        transfer["dialog"] = dialog
        dialog.set_only_right(True)
    dialog.set_content(_engine_text(u"正在下载资源包 %d%%" % progress))


def _show_transfer_result(item, message, retry):
    import game3d

    def accept():
        _state["callbacks"] = None
        if retry:
            _begin_data_update(item)

    def dismiss():
        _state["callbacks"] = None

    _state["callbacks"] = (accept, dismiss)
    game3d.show_msg_box(_engine_text(message), _engine_text(u"客户端更新"),
                        accept, dismiss, _engine_text(u"重试" if retry else u"确定"),
                        _engine_text(u"稍后" if retry else u"关闭"))


def _finish_transfer(transfer, status, message):
    if _state["transfer"] is not transfer:
        return
    _state["transfer"] = None
    _hide_progress(transfer)
    item = transfer["item"]
    if status == "ready":
        _show_transfer_result(item, u"资源包已下载并验证，请重启游戏使更新生效。", False)
    elif status == "applied":
        _show_transfer_result(item, u"资源包更新已生效。", False)
    else:
        _show_transfer_result(item, u"资源包更新失败：%s" % message, True)


def _poll_transfer():
    transfer = _state["transfer"]
    if transfer is None:
        return
    try:
        payload, snapshot = _state_snapshot()
        if payload is None or snapshot == transfer["baseline"]:
            if time.time() >= transfer["start_deadline"]:
                _finish_transfer(transfer, "error", u"更新服务未响应")
                return
            _schedule(_poll_transfer)
            return
        if len(payload) > 65536:
            raise ValueError("update state is too large")
        status = json.loads(payload.decode("utf-8"))
        if not isinstance(status, dict):
            raise ValueError("update state is not an object")
        if _revision(status.get("revision")) != transfer["item"]["revision"]:
            if time.time() >= transfer["start_deadline"]:
                _finish_transfer(transfer, "error", u"更新服务未响应")
                return
            _schedule(_poll_transfer)
            return
        kind = status.get("status")
        if kind == "downloading":
            progress = status.get("progress")
            if (isinstance(progress, bool) or not isinstance(progress, _INTS + (float,))
                    or not 0 <= progress <= 100):
                raise ValueError("下载进度无效")
            progress = int(progress)
            transfer["start_deadline"] = float("inf")
            try:
                _progress(transfer, progress)
            except Exception as error:
                print("[client-update] progress display unavailable: %s" % error)
                _hide_progress(transfer)
                transfer["background"] = True
        elif kind in ("ready", "applied", "error"):
            message = status.get("message") or u"请稍后重试"
            _finish_transfer(transfer, kind, message)
            return
        else:
            raise ValueError("更新状态无效")
    except Exception as error:
        print("[client-update] download status failed: %s" % error)
        _finish_transfer(transfer, "error", u"无法读取更新状态")
        return
    _schedule(_poll_transfer)


def _begin_data_update(item):
    if _state["transfer"] is not None:
        _notify(u"资源包正在下载")
        return
    try:
        _, baseline = _state_snapshot()
        _write_request(item)
        transfer = {"item": item, "baseline": baseline,
                    "start_deadline": time.time() + DOWNLOAD_START_TIMEOUT_SECONDS,
                    "dialog": None, "background": False, "notice": -1}
        _state["transfer"] = transfer
        _schedule(_poll_transfer)
    except Exception as error:
        print("[client-update] cannot request data update: %s" % error)
        _state["transfer"] = None
        _show_transfer_result(item, u"无法启动资源包下载，请稍后重试。", True)


def _open_update(item):
    import game3d
    # Browsers download APKs. Android's installer requires a separate user
    # confirmation and enforces the installed package's signing identity.
    if not game3d.open_url(_engine_text(item["url"])):
        print("[client-update] unable to open release page")


def _show_next():
    if not _state["pending"]:
        _state["callbacks"] = None
        return
    import game3d
    item = _state["pending"].pop(0)

    def finished(accept_update):
        _state["callbacks"] = None
        try:
            if accept_update:
                if item["kind"] == "data":
                    _begin_data_update(item)
                else:
                    _open_update(item)
        except Exception as error:
            print("[client-update] cannot open release: %s" % error)
        finally:
            if _state["pending"]:
                _schedule(_show_next)

    def accept():
        finished(True)

    def later():
        finished(False)

    _state["callbacks"] = (accept, later)
    if item["kind"] == "apk":
        content = u"发现客户端新版本 %s，是否前往下载？" % item["revision"]
        label = u"前往"
    else:
        content = u"发现资源包新版本 %s，是否下载更新？" % item["revision"]
        label = u"下载"
    game3d.show_msg_box(_engine_text(content), _engine_text(u"客户端更新"),
                        accept, later, _engine_text(label),
                        _engine_text(u"稍后"))


def _poll():
    _state["timer"] = None
    try:
        check = _read_json(_doc_path(CHECK_FILE), MAX_JSON_BYTES)
    except (IOError, OSError):
        check = None
    except Exception as error:
        print("[client-update] check cache invalid: %s" % error)
        return
    if check is None or check.get("pid") != os.getpid() or check.get("status") == "checking":
        if time.time() < _state["deadline"]:
            _schedule(_poll)
        return
    if check.get("status") == "error":
        print("[client-update] check unavailable: %s" % check.get("message", "network unavailable"))
        return
    if check.get("status") != "ok":
        print("[client-update] check returned an invalid status")
        return
    try:
        _state["pending"] = compare(check.get("release"), check.get("metadata"),
                                    client_release_info.APK_REVISION,
                                    _state["data_revision"])
    except Exception as error:
        print("[client-update] check metadata invalid: %s" % error)
        return
    if has_update():
        import local_client_ui
        import local_lobby
        for panel in [local_lobby._MAIN_PANEL] + local_client_ui._LOGIN_PANEL:
            if panel and not getattr(panel, "_is_deleted", False):
                home = getattr(panel, "_offline_home", None)
                if home:
                    home.update.setVisible(True)


def has_update():
    return bool(_state["pending"])


def open_updates():
    if has_update() and not _state["callbacks"]:
        _show_next()


def install():
    """Watch the native release check from the engine's main thread."""
    if _state["started"]:
        return
    _state["started"] = True
    _state["data_revision"] = local_data_revision()
    _state["deadline"] = time.time() + POLL_DEADLINE_SECONDS
    _schedule(_poll)
