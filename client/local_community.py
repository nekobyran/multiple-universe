# -*- coding: utf-8 -*-
"""Community images for custom servers, using the authenticated game channel."""
from __future__ import unicode_literals

import binascii
import hashlib
import json
import os
import re
import shutil

UPLOAD_PREFIX = "__local_moments_media_v1__"
DOWNLOAD_PREFIX = "__local_moments_media_get_v1__"
CHUNK_BYTES = 48000
MAX_IMAGE_BYTES = 5 * 1024 * 1024
URI = re.compile(r"^localmoments://([1-9][0-9]*)/([1-9][0-9]*)x([1-9][0-9]*)\.(png|jpg)$")
_uploads = []
_active_upload = None
_downloads = []
_active_download = None
_tag = 0


def _endpoint():
    import local_identity
    custom, entry = local_identity._selected_custom_endpoint()
    if not custom or not entry:
        return None
    return local_identity._endpoint_key(entry)


def _parse_url(url):
    if isinstance(url, bytes):
        try:
            url = url.decode("ascii")
        except UnicodeDecodeError:
            return None
    match = URI.match(url) if isinstance(url, type("")) else None
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), match.group(4)


def _send_upload(request):
    import client2game
    content = UPLOAD_PREFIX + json.dumps(request, separators=(",", ":"))
    client2game.s_moments_publish_msg(content.encode("utf-8"), [], 0, 0,
                                     b"", b"", [], [], b"", 1, 1, 1)


def _next_upload():
    global _active_upload
    if _active_upload is not None or not _uploads:
        return
    _active_upload = _uploads.pop(0)
    _send_upload({"op": "begin", "tag": _active_upload["tag"]})


def _finish_upload(data):
    global _active_upload
    task = _active_upload
    _active_upload = None
    if task is None:
        return
    task["file"].close()
    try:
        task["callback"](data, task["path"], *task["args"])
    finally:
        _next_upload()


def _upload_result(result, message):
    task = _active_upload
    if task is None or message.get("tag") != task["tag"]:
        return
    if not result or not message.get("ok") or task["endpoint"] != _endpoint():
        _finish_upload(None)
        return
    op = message.get("op")
    if op == "begin":
        task["id"] = message["id"]
    elif op == "finish":
        _finish_upload(json.dumps({"url": message["url"]}))
        return
    elif op != "append":
        _finish_upload(None)
        return
    offset = task["file"].tell()
    chunk = task["file"].read(CHUNK_BYTES)
    if chunk:
        _send_upload({"op": "append", "tag": task["tag"], "id": task["id"],
                      "offset": offset, "data": binascii.hexlify(chunk).decode("ascii")})
    else:
        _send_upload({"op": "finish", "tag": task["tag"], "id": task["id"]})


def _cache_paths(url, endpoint):
    import module
    import xfile
    info = _parse_url(url)
    if info is None:
        raise ValueError("invalid local community image URL")
    scope = repr((endpoint, module.hero_data.get_hero_id())).encode("utf-8")
    prefix = hashlib.sha256(scope).hexdigest()[:16]
    relative = "picked_image/moments_%s_%s.%s" % (prefix, info[0], info[3])
    return relative, xfile.get_res_full_path(relative)


def _send_download(task):
    import client2game
    request = "%s%d:%d" % (DOWNLOAD_PREFIX, task["id"], len(task["bytes"]))
    client2game.s_moments_req_msg(request.encode("ascii"))


def _next_download():
    global _active_download
    if _active_download is not None or not _downloads:
        return
    _active_download = _downloads.pop(0)
    if os.path.isfile(_active_download["full"]):
        task = _active_download
        _active_download = None
        path = task["relative"] if task["relative_result"] else task["full"]
        try:
            task["callback"](path, task["url"], *task["args"], **task["kwargs"])
        finally:
            _next_download()
        return
    _send_download(_active_download)


def _finish_download(ok):
    global _active_download
    task = _active_download
    _active_download = None
    if task is None:
        return
    path = None
    if ok:
        try:
            directory = os.path.dirname(task["full"])
            if not os.path.isdir(directory):
                os.makedirs(directory)
            with open(task["full"], "wb") as output:
                output.write(task["bytes"])
            path = task["relative"] if task["relative_result"] else task["full"]
        except (OSError, IOError) as error:
            print("[local-community] image cache write failed: %s" % error)
    try:
        task["callback"](path, task["url"], *task["args"], **task["kwargs"])
    finally:
        _next_download()


def _download_result(message):
    task = _active_download
    if task is None or message.get("id") != task["id"] or message.get("offset") != len(task["bytes"]):
        return
    if not message.get("ok") or task["endpoint"] != _endpoint():
        _finish_download(False)
        return
    try:
        chunk = binascii.unhexlify(message["data"].encode("ascii"))
        total = int(message["total"])
    except (KeyError, TypeError, ValueError, binascii.Error):
        _finish_download(False)
        return
    if not chunk or len(chunk) > CHUNK_BYTES or total > MAX_IMAGE_BYTES:
        _finish_download(False)
        return
    task["bytes"] += chunk
    if len(task["bytes"]) < total:
        _send_download(task)
    else:
        _finish_download(len(task["bytes"]) == total)


def _install_filepicker(namespace):
    if namespace.get("_local_community_installed"):
        return
    original_upload = namespace["upload_file"]
    original_get = namespace["get_file"]
    original_info = namespace["get_file_info"]
    original_status = namespace["get_review_status"]
    original_copy = namespace["copy_file"]

    def upload_file(path, callback, mode, fp_type, expire_time, token_type, *args):
        endpoint = _endpoint()
        if endpoint is None or token_type != namespace["share_const"].FILEPICKER_TOKEN_TYPE_MOMENTS:
            return original_upload(path, callback, mode, fp_type, expire_time, token_type, *args)
        try:
            size = os.path.getsize(path)
            if not 0 < size <= MAX_IMAGE_BYTES:
                raise ValueError("image exceeds the 5 MiB limit")
            source = open(path, "rb")
        except (OSError, IOError, ValueError) as error:
            print("[local-community] image upload failed: %s" % error)
            return callback(None, path, *args)
        global _tag
        _tag += 1
        _uploads.append({"tag": _tag, "endpoint": endpoint, "file": source,
                         "path": path, "callback": callback, "args": args})
        _next_upload()

    def get_file(url, callback, exts=(None,), ret_rel_path=True, cache_only=False,
                 thumbnail=False, real_ext=None, save_dir=None, timeout=None,
                 thumb_width=None, thumb_height=None, use_md5=False, *args, **kwargs):
        endpoint = _endpoint()
        info = _parse_url(url)
        if endpoint is None or info is None:
            return original_get(url, callback, exts, ret_rel_path, cache_only, thumbnail,
                                real_ext, save_dir, timeout, thumb_width, thumb_height,
                                use_md5, *args, **kwargs)
        relative, full = _cache_paths(url, endpoint)
        if os.path.isfile(full):
            return callback(relative if ret_rel_path else full, url, *args, **kwargs)
        if cache_only:
            return None
        _downloads.append({"id": info[0], "endpoint": endpoint, "url": url, "bytes": b"",
                           "relative": relative, "full": full, "relative_result": ret_rel_path,
                           "callback": callback, "args": args, "kwargs": kwargs})
        _next_download()

    def get_file_info(url, info_type, callback, *args, **kwargs):
        info = _parse_url(url)
        if _endpoint() is None or info is None:
            return original_info(url, info_type, callback, *args, **kwargs)
        return callback(json.dumps({"size": [info[1], info[2]]}), url, *args, **kwargs)

    def get_review_status(url, callback, *args):
        if _endpoint() is None or _parse_url(url) is None:
            return original_status(url, callback, *args)
        return callback(namespace["share_const"].FILEPICKER_REVIEW_PASSED, url, *args)

    def copy_file(url, source, ext=None, ret_rel_path=False):
        endpoint = _endpoint()
        if endpoint is None or _parse_url(url) is None:
            return original_copy(url, source, ext, ret_rel_path)
        relative, full = _cache_paths(url, endpoint)
        directory = os.path.dirname(full)
        if not os.path.isdir(directory):
            os.makedirs(directory)
        if os.path.abspath(source) != os.path.abspath(full):
            shutil.copyfile(source, full)
        return relative if ret_rel_path else full

    namespace.update({"upload_file": upload_file, "get_file": get_file,
                      "get_file_info": get_file_info, "get_review_status": get_review_status,
                      "copy_file": copy_file, "_local_community_installed": True})


def _install_moments_system(namespace):
    if namespace.get("_local_community_installed"):
        return
    original_publish = namespace["publish_msg_result"]
    original_return = namespace["return_msg"]

    def publish_msg_result(result, msg_id):
        text = msg_id.decode("utf-8") if isinstance(msg_id, bytes) else msg_id
        if _endpoint() is not None and text.startswith(UPLOAD_PREFIX):
            try:
                _upload_result(result, json.loads(text[len(UPLOAD_PREFIX):]))
            except (TypeError, ValueError, KeyError) as error:
                print("[local-community] invalid upload response: %s" % error)
                _finish_upload(None)
            return
        return original_publish(result, msg_id)

    def return_msg(js_str):
        if _endpoint() is not None:
            try:
                data = json.loads(js_str)
            except (TypeError, ValueError):
                data = None
            if isinstance(data, dict) and "__local_moments_media_chunk__" in data:
                _download_result(data["__local_moments_media_chunk__"])
                return
        return original_return(js_str)

    namespace.update({"publish_msg_result": publish_msg_result, "return_msg": return_msg,
                      "_local_community_installed": True})


def install(namespace):
    if "upload_file" in namespace and "get_file_info" in namespace:
        _install_filepicker(namespace)
    elif "publish_msg_result" in namespace and "return_msg" in namespace:
        _install_moments_system(namespace)
