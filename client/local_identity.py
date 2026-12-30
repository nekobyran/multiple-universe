# -*- coding: utf-8 -*-
"""Original-client local identity branch for persisted custom endpoints.

Install before the login panel registers its button callbacks. The official
SDK paths remain untouched for non-custom server IDs.
"""

from __future__ import unicode_literals

import io
import json
import os

import game3d
from local_endpoints import EndpointStore

try:
    _INTEGER_TYPES = (int, long)
    _TEXT_TYPES = (basestring,)
    _UNICODE = unicode
except NameError:
    _INTEGER_TYPES = (int,)
    _TEXT_TYPES = (str,)
    _UNICODE = str

_MAX_PLAYER_ID = (1 << 63) - 1
_HEX_DIGITS = "0123456789abcdefABCDEF"
_RESET_AUTH = [None]
_GUEST_ROUTE = [None]


def set_guest_route(entry, identity):
    """Use only the in-memory pairing supplied for this guest session."""
    _GUEST_ROUTE[0] = {"entry": entry, "identity": identity}


def clear_guest_route():
    _GUEST_ROUTE[0] = None


def _is_guest_entry(entry):
    route = _GUEST_ROUTE[0]
    return route is not None and entry is route["entry"]


def reset_custom_auth():
    """End an active private authentication attempt before changing routes."""
    if _RESET_AUTH[0] is not None:
        _RESET_AUTH[0]()


def has_guest_route():
    route = globals().get("_GUEST_ROUTE")
    return bool(route and route[0] is not None)


def _show(text):
    from common.message import message

    if _UNICODE is not str and isinstance(text, _UNICODE):
        text = text.encode("utf-8")
    message.show_custom_message(text)


_TRACE_ENABLED = []


def _tracing():
    """True only when the diagnostics marker file is present."""
    if not _TRACE_ENABLED:
        try:
            _TRACE_ENABLED.append(os.path.exists(
                os.path.join(game3d.get_doc_dir(), "local-diagnostics.enable")))
        except Exception:
            _TRACE_ENABLED.append(False)
    return _TRACE_ENABLED[0]


def _trace(text):
    """Login-flow trace, enabled only by the diagnostics marker file."""
    try:
        if _tracing():
            print("[local-id] " + text)
    except Exception:
        pass


def _selected_custom_endpoint():
    """Return (is_custom_id, entry); invalid negative entries stay local-only."""
    from common import configuration, server_mgr, session_data

    server_id = session_data.get_server_id()
    if server_id is None:
        server_id = configuration.get_int(
            configuration.SERVER_CONFIG_KEY,
            section=configuration.SERVER_CONFIG_SECTION,
        )
    guest = _GUEST_ROUTE[0]
    if guest is not None:
        entry = guest["entry"]
        if server_id != entry["server_id"]:
            _show(u"访客会话已切换，请返回原入口后重试。")
            return True, None
        servers = server_mgr.get_servers()
        if not isinstance(servers, dict):
            _show(u"访客连接的服务器列表不可用。")
            return True, None
        selected = servers.get(server_id)
        if (not isinstance(selected, dict) or selected.get("ip") != entry["ip"]
                or selected.get("auth_port") != entry["auth_port"]):
            _show(u"访客连接已失效，请重新加入房间。")
            return True, None
        return True, entry
    if isinstance(server_id, bool) or not isinstance(server_id, _INTEGER_TYPES):
        return False, None
    if server_id >= 0:
        return False, None

    path = os.path.join(game3d.get_doc_dir(), "local-servers.json")
    try:
        entry = EndpointStore(path).get_servers().get(server_id)
    except (IOError, ValueError):
        _show(u"自定义服务器列表损坏，请重新保存服务器。")
        return True, None
    # The launcher's own list loads asynchronously; make sure the stored
    # endpoint is merged before asking the live mapping for it, otherwise a
    # fresh app data directory reports "server not loaded" on the first boot.
    try:
        import local_client_ui
        local_client_ui._inject_all()
    except Exception:
        pass
    servers = server_mgr.get_servers()
    if not isinstance(servers, dict):
        # The first login runs from the state machine before the launcher's
        # own loading pass, so g_servers can still be unset at that point.
        try:
            server_mgr.init()
        except Exception as exc:  # noqa: BLE001 - report through the trace only
            _trace("server_mgr init failed: %r" % (exc,))
        servers = server_mgr.get_servers()
    if entry is not None and isinstance(servers, dict) and servers.get(server_id) is None:
        # Merge the stored row ourselves; _inject_all() silently gives up when
        # the official mapping is not ready yet.
        servers[server_id] = {
            "server_id": server_id,
            "name": entry["name"],
            "ip": entry["ip"],
            "auth_port": entry["auth_port"],
            "delay_port": entry["delay_port"],
            "status": 1,
        }
    selected = server_mgr.get_server_info(server_id)
    if entry is None or not isinstance(selected, dict):
        _trace("endpoint unavailable stored=%r live_ready=%r"
               % (entry is not None, isinstance(servers, dict)))
        _show(u"自定义服务器未加载，请重新选择服务器。")
        return True, None
    if selected.get("ip") != entry["ip"] or selected.get("auth_port") != entry["auth_port"]:
        _show(u"自定义服务器信息已变化，请重新选择服务器。")
        return True, None
    return True, entry


def _read_identity(entry):
    """Only return the two fields accepted by the private Auth200 JSON."""
    name = "embedded-profile.json" if entry.get("source") == "embedded" else "local-profile.json"
    path = os.path.join(game3d.get_doc_dir(), name)
    if not os.path.isfile(path):
        if entry.get("source") == "embedded":
            _show(u"缺少本机离线身份，请检查本机离线服务。")
        else:
            _show(u"缺少本地身份，请先导入 local-profile.json。")
        return None
    try:
        with io.open(path, "r", encoding="utf-8") as source:
            profile = json.load(source)
    except (IOError, ValueError):
        _show(u"本地身份文件无法读取或格式无效，请重新导入。")
        return None

    if not isinstance(profile, dict):
        _show(u"本地身份格式无效，请重新导入。")
        return None
    if profile.get("server_host") != entry["ip"] or profile.get("auth_port") != entry["auth_port"]:
        _show(u"本地身份属于其他服务器，请重新导入对应服务器的配对文件。")
        return None

    player_id = profile.get("local_player_id")
    credential = profile.get("local_credential")
    valid_id = (isinstance(player_id, _INTEGER_TYPES) and not isinstance(player_id, bool)
                and 0 < player_id <= _MAX_PLAYER_ID)
    valid_credential = (isinstance(credential, _TEXT_TYPES) and len(credential) == 64
                        and all(char in _HEX_DIGITS for char in credential))
    if not valid_id or not valid_credential:
        _show(u"本地身份字段无效，请重新导入。")
        return None
    return {
        "local_player_id": player_id,
        "local_credential": credential,
    }


def _read_external_identity(entry):
    """Read a server-issued paired identity for an external custom endpoint."""
    if entry.get("source") != "external":
        return None
    path = os.path.join(game3d.get_doc_dir(), "external-identities.json")
    if not os.path.isfile(path):
        return None
    try:
        with io.open(path, "r", encoding="utf-8") as source:
            data = json.load(source)
    except (IOError, ValueError):
        return None
    if (not isinstance(data, dict) or isinstance(data.get("version"), bool)
            or data.get("version") != 1):
        return None
    entries = data.get("entries")
    if not isinstance(entries, list):
        return None
    for item in entries:
        if not isinstance(item, dict):
            continue
        if item.get("source") != "external":
            continue
        if (item.get("server_id") == entry["server_id"]
                and item.get("server_host") == entry["ip"]
                and item.get("auth_port") == entry["auth_port"]):
            player_id = item.get("local_player_id")
            credential = item.get("local_credential")
            valid_id = (isinstance(player_id, _INTEGER_TYPES) and not isinstance(player_id, bool)
                        and 0 < player_id <= _MAX_PLAYER_ID)
            valid_credential = (isinstance(credential, _TEXT_TYPES) and len(credential) == 64
                                and all(char in _HEX_DIGITS for char in credential))
            if not valid_id or not valid_credential:
                _show(u"外部身份字段无效，请重新导入。")
                return None
            return {
                "local_player_id": player_id,
                "local_credential": credential,
            }
    return None


def _endpoint_key(entry):
    return (entry["server_id"], entry["ip"], entry["auth_port"], entry.get("source", "external"))


def _resolve_credentials(entry):
    """Resolve active credentials: memory account first, then pairing file."""
    if _GUEST_ROUTE[0] is not None:
        if _is_guest_entry(entry):
            return _GUEST_ROUTE[0]["identity"], None
        return None, None
    account = _ACCOUNT.get(_endpoint_key(entry))
    if account is not None:
        return None, account
    identity = _read_external_identity(entry)
    if identity is not None:
        return identity, None
    if _is_loopback(entry["ip"]):
        return _read_identity(entry), None
    return None, None


# ---------------------------------------------------------------------------
# Private account gate.
#
# External endpoints may use a bound pairing, including local forwarded ports.
# Loopback keeps its standalone pairing-file fallback. Passwords stay in memory.
# ---------------------------------------------------------------------------
_QQ_DIGITS = (5, 11)
_PASSWORD_LENGTH = (6, 64)
_DIALOG_Z = 100
_ACCOUNT = {}
_ACCOUNT_DIALOG = [None]
# The dialog lists the newest mailboxes above the mailbox field. Row spacing
# and the free space above the field allow three rows on the smallest layout.
_ACCOUNT_ROWS = 3


def _account_store():
    """Mailbox history in the app-private document directory, or None."""
    try:
        import local_accounts
        return local_accounts.open_store(game3d.get_doc_dir())
    except Exception:
        return None


def _remember_account(email):
    store = _account_store()
    if store is None:
        return
    try:
        store.remember(email)
    except (IOError, OSError, ValueError):
        pass


def _recent_accounts(limit=None):
    store = _account_store()
    if store is None:
        return []
    try:
        return store.emails(limit)
    except (IOError, OSError, ValueError):
        return []


def _is_loopback(host):
    """True only for the local machine addresses the client may auto-login."""
    host = (host or "").strip().lower()
    if host in ("localhost", "::1"):
        return True
    parts = host.split(".")
    return (len(parts) == 4 and parts[0] == "127"
            and all(part.isdigit() and int(part) < 256 for part in parts[1:]))


def _is_qq_email(value):
    number, separator, domain = value.partition("@")
    return (separator == "@"
            and domain.lower() == "qq.com"
            and _QQ_DIGITS[0] <= len(number) <= _QQ_DIGITS[1]
            and all("0" <= char <= "9" for char in number))


def _is_valid_email(value):
    if not value or len(value) > 254 or any(ord(c) <= 32 or ord(c) >= 127 for c in value):
        return False
    user, separator, domain = value.partition("@")
    if separator != "@" or not user or not domain or "@" in domain:
        return False
    parts = domain.split(".")
    if len(parts) < 2 or any(not part for part in parts):
        return False
    return True


def _account_problem(action, email, password):
    """Local pre-check so an obviously bad request never reaches the server."""
    if action == "register":
        if not _is_qq_email(email):
            return u"注册请填写QQ邮箱：5-11 位纯数字QQ号 + @qq.com"
        if not _PASSWORD_LENGTH[0] <= len(password) <= _PASSWORD_LENGTH[1]:
            return u"密码长度需为 6-64 位"
        if any(ord(c) < 32 or ord(c) == 127 for c in password):
            return u"密码不能包含控制字符"
    else:
        if not _is_valid_email(email):
            return u"请输入正确的账号邮箱"
        if not password or len(password) > 64:
            return u"密码需为 1-64 位"
        if any(ord(c) < 32 or ord(c) == 127 for c in password):
            return u"密码不能包含控制字符"
    return None


def submit_account(entry, action, email, password, invite=""):
    """Account panel callback: validate, keep in memory, continue the login."""
    if _GUEST_ROUTE[0] is not None:
        _show(u"访客会话不接受原有账号，请先返回原入口。")
        return False
    if action not in ("register", "login"):
        _show(u"未知的账号操作。")
        return False
    email = (email or "").strip().lower()
    problem = _account_problem(action, email, password)
    if problem is not None:
        _show(problem)
        return False
    _ACCOUNT[_endpoint_key(entry)] = {
        "action": action,
        "email": email,
        "password": password,
    }
    if action == "register" and invite.strip():
        _ACCOUNT[_endpoint_key(entry)]["registration_invite_code"] = invite.strip()
    # Only the mailbox is remembered; the password stays in memory.
    _remember_account(email)
    _hide_account_dialog()
    from channel import channel_mgr

    channel_mgr.login_sdk(user_initiated=True)
    return True


def _open_account_dialog(entry):
    dialog = _ACCOUNT_DIALOG[0]
    if dialog is None:
        _show(u"这台服务器需要账号，请先在登录界面登录或注册。")
        return
    dialog.show(entry)


def _hide_account_dialog():
    dialog = _ACCOUNT_DIALOG[0]
    if dialog is not None:
        dialog.set_visible(False)


def _require_credentials(entry):
    """Require valid credentials or open the account dialog."""
    identity, account = _resolve_credentials(entry)
    if identity is not None or account is not None:
        return True
    if _GUEST_ROUTE[0] is not None:
        _show(u"访客配对资料已失效，请重新加入房间。")
        return False
    if entry.get("source") == "embedded":
        return False
    _open_account_dialog(entry)
    return False


def _auth_info(identity, account):
    """One of the two auth_info bodies the private Auth200 accepts."""
    if identity is not None:
        return identity["local_player_id"], json.dumps(identity)
    body = {
        "account_action": account["action"],
        "account_email": account["email"],
        "account_password": account["password"],
    }
    if account["action"] == "register" and account.get("registration_invite_code"):
        body["registration_invite_code"] = account["registration_invite_code"]
    return 0, json.dumps(body)


def _engine_str(value):
    if _UNICODE is not str and isinstance(value, _UNICODE):
        return value.encode("utf-8")
    return value


def _text(value):
    if _UNICODE is not str and isinstance(value, str):
        return value.decode("utf-8")
    return value


class _AccountDialog(object):
    """Mailbox/password inputs cloned from the original login widgets."""

    def __init__(self, panel):
        from ui import ui_const

        self.ui_const = ui_const
        self.panel = panel
        self.entry = None
        self._visible = False
        account = panel._node_account
        self.email_box = account._widget["FrameBase/FrameUrs"].clone(panel)
        self.password_box = account._widget["FrameBase/FrameUrs"].clone(panel)
        self.invite_box = account._widget["FrameBase/FrameUrs"].clone(panel)
        self.invite = self.invite_box["TextField"]
        self.email = self.email_box["TextField"]
        self.password = self.password_box["TextField"]
        self.register_button = panel._node_server._widget["ButtonServer"].clone(panel)
        self.login_button = panel._node_server._widget["ButtonServer"].clone(panel)
        # One button per remembered mailbox, cloned from the original artwork.
        self.account_buttons = [
            panel._node_server._widget["ButtonServer"].clone(panel)
            for unused in range(_ACCOUNT_ROWS)
        ]
        self.delete_button = panel._node_server._widget["ButtonServer"].clone(panel)
        self.widgets = (self.email_box, self.password_box, self.invite_box,
                        self.register_button, self.login_button)
        self._build()

    def _build(self):
        frame = self.panel._frame
        center_x = frame.get_width() * 0.5
        base_y = frame.get_height() * 0.5 + 40
        self.email_box.set_position(center_x, base_y)
        self.password_box.set_position(center_x, base_y - 62)
        self.invite_box.set_position(center_x, base_y - 124)
        self.register_button.set_position(
            center_x - self.register_button.get_width() * 0.5 - 6, base_y - 186)
        self.login_button.set_position(
            center_x + self.login_button.get_width() * 0.5 + 6, base_y - 186)

        self.email_box["Text0"].set_string(_engine_str(u"账号邮箱："))
        self.password_box["Text0"].set_string(_engine_str(u"密码："))
        self.invite_box["Text0"].set_string(_engine_str(u"邀请码"))
        self.invite.set_place_holder(_engine_str(u"仅邀请注册时填写，登录留空"))
        self.invite.init_widget_border(self.invite_box)
        self.invite.register_event(
            self.invite.get_place_holder(), self.ui_const.KB_INPUT_TYPE_EMAILADDRESS,
            inplace_mode=False,
        )
        self.email.set_place_holder(_engine_str(u"请输入账号邮箱"))
        self.email.init_widget_border(self.email_box)
        self.email.register_event(
            self.email.get_place_holder(), self.ui_const.KB_INPUT_TYPE_EMAILADDRESS,
            inplace_mode=False,
        )
        password_type = getattr(
            self.ui_const, "KB_INPUT_TYPE_PASSWORD",
            self.ui_const.KB_INPUT_TYPE_EMAILADDRESS,
        )
        self.password.set_place_holder(_engine_str(u"请输入密码（必填）"))
        self.password.init_widget_border(self.password_box)
        self.password.register_event(
            self.password.get_place_holder(), password_type, inplace_mode=False,
        )
        self.register_button["TextName"].set_string(_engine_str(u"注册账号"))
        self.login_button["TextName"].set_string(_engine_str(u"登录"))
        self.register_button.goc_event.reg_click_cb(self._on_register)
        self.login_button.goc_event.reg_click_cb(self._on_login)

        # Recent mailboxes sit above the mailbox field; the delete button is
        # placed beside them so the row count stays at three.
        self.delete_button["TextName"].set_string(_engine_str(u"删除账号"))
        self.delete_button.goc_event.reg_click_cb(self._on_delete)
        row_width = self.account_buttons[0].get_width()
        delete_width = self.delete_button.get_width()
        total = row_width + 8 + delete_width
        self._row_x = center_x - total * 0.5 + row_width * 0.5
        delete_x = center_x + total * 0.5 - delete_width * 0.5
        row_base_y = base_y + 62
        for index, button in enumerate(self.account_buttons):
            button.set_position(self._row_x, row_base_y + 62 * index)
            button.goc_event.reg_click_cb(
                lambda _widget=None, index=index: self._on_pick(index))
        self.delete_button.set_position(delete_x, row_base_y)

        frame.add_child(self.email_box, _DIALOG_Z, "LocalAccountEmailBox")
        frame.add_child(self.password_box, _DIALOG_Z, "LocalAccountPasswordBox")
        frame.add_child(self.invite_box, _DIALOG_Z, "LocalRegistrationInvite")
        frame.add_child(self.register_button, _DIALOG_Z, "LocalAccountRegister")
        frame.add_child(self.login_button, _DIALOG_Z, "LocalAccountLogin")
        for index, button in enumerate(self.account_buttons):
            frame.add_child(button, _DIALOG_Z, "LocalAccountRow%d" % index)
        frame.add_child(self.delete_button, _DIALOG_Z, "LocalAccountDelete")
        self.set_visible(False)

    def set_visible(self, visible):
        self._visible = visible
        for widget in self.widgets:
            widget.set_visible(visible)
        self._refresh_rows()

    def show(self, entry):
        self.entry = entry
        self.password.set_string(_engine_str(u""))
        self.invite.set_string(_engine_str(u""))
        # A fresh session has no active mailbox: prefill the last one, but the
        # password field always starts empty.
        if not _text(self.email.get_string()).strip():
            recent = _recent_accounts(1)
            if recent:
                self.email.set_string(_engine_str(recent[0]))
        self.set_visible(True)

    def _refresh_rows(self):
        emails = _recent_accounts(_ACCOUNT_ROWS)
        for index, button in enumerate(self.account_buttons):
            if index < len(emails):
                button["TextName"].set_string(_engine_str(emails[index]))
                button.set_visible(self._visible)
            else:
                button.set_visible(False)
        self.delete_button.set_visible(self._visible and bool(emails))

    def _on_pick(self, index, _widget=None):
        emails = _recent_accounts(_ACCOUNT_ROWS)
        if index >= len(emails):
            return
        self.email.set_string(_engine_str(emails[index]))
        self.password.set_string(_engine_str(u""))

    def _on_delete(self, _widget=None):
        email = _text(self.email.get_string()).strip().lower()
        store = _account_store()
        removed = False
        if store is not None and email:
            try:
                removed = store.remove(email)
            except (IOError, OSError, ValueError):
                removed = False
        if not removed:
            _show(u"账号列表中没有这个邮箱。")
            return
        # Only the convenience list forgets the mailbox: the in-memory login
        # and any pairing/identity files stay untouched.
        self.email.set_string(_engine_str(u""))
        self._refresh_rows()
        _show(u"已从最近账号移除，密码仍需重新输入。")

    def _submit(self, action):
        if self.entry is None:
            return
        submit_account(
            self.entry, action,
            _text(self.email.get_string()), _text(self.password.get_string()),
            _text(self.invite.get_string()),
        )

    def _on_register(self, _widget=None):
        self._submit("register")

    def _on_login(self, _widget=None):
        self._submit("login")


# ---------------------------------------------------------------------------
# Private match gate (local package only).
#
# The original client derives the arena card from the trial star value inside
# 1221 c_stage_sync, so a fresh private account with real 0 stars can never open
# 无限擂台. c_sync_match_open_status (532) can only close modes natively.
#
# This hook remembers exactly which match types a 532 push delivered while a
# custom (negative) server id is selected, and lets check_mode_unlocked accept
# those explicitly marked open. Star values themselves stay untouched, closed
# entries stay closed, and a match type that was pre-filled at client init but
# never delivered by 532 keeps the original gate.
# ---------------------------------------------------------------------------
_EXPLICIT_MATCH_OPEN = {}


def _on_custom_endpoint():
    """True while the selected server id is one of the local negative ids."""
    from common import configuration, session_data

    server_id = session_data.get_server_id()
    if server_id is None:
        server_id = configuration.get_int(
            configuration.SERVER_CONFIG_KEY,
            section=configuration.SERVER_CONFIG_SECTION,
        )
    if isinstance(server_id, bool) or not isinstance(server_id, _INTEGER_TYPES):
        return False
    return server_id < 0


def reset_match_gate():
    _EXPLICIT_MATCH_OPEN.clear()


def install_match_gate():
    """Patch xgame.module.match so an explicit server open can pass the gate."""
    from xgame.module import match as match_module

    original_update = match_module.Module.update_match_status
    original_check = match_module.Module.check_mode_unlocked

    def update_match_status(self, open_dict, tip_dict):
        result = original_update(self, open_dict, tip_dict)
        if _on_custom_endpoint():
            for match_type in open_dict or {}:
                _EXPLICIT_MATCH_OPEN[int(match_type)] = 1 if open_dict[match_type] else 0
        return result

    def check_mode_unlocked(self, match_type):
        if _on_custom_endpoint():
            recorded = _EXPLICIT_MATCH_OPEN.get(int(match_type))
            if recorded is not None:
                return recorded == 1
        return original_check(self, match_type)

    match_module.Module.update_match_status = update_match_status
    match_module.Module.check_mode_unlocked = check_mode_unlocked


def install():
    """Patch verified original Python-2 hooks without changing official login."""
    from auth import state_mgr
    from auth.states import (
        const, request_server, verify_invite_code, verify_sdk,
    )
    from channel import channel_mgr
    from common import configuration, login_panel, server_mgr, session_data
    from login import state_mgr as login_state_mgr

    client2auth = verify_sdk.client2auth
    original_sdk_login = channel_mgr.login_sdk
    original_verify_sdk = verify_sdk.State.verify_sdk
    original_ticket_succ = verify_sdk.State.on_verify_sdk_by_ticket_succ
    original_passive_disconnect = verify_sdk.State.on_passive_disconnect
    original_auth_done = verify_invite_code.State.on_auth_done
    original_pressed = login_panel.NodeServer.on_login_pressed
    original_record_char = login_state_mgr.record_char
    original_request_enter = request_server.State.enter
    request_sender = request_server.client2auth
    original_request_login_server = request_sender.s_request_login_server
    auth_origin = [None]
    auth_player_id = [None]
    auth_account = [None]
    auth_sent = [False]
    ticket_received = [False]
    ticket_origin = [None]
    request_route = [None]
    local_connect = [False]

    def reset_route():
        if auth_origin[0] is None and ticket_origin[0] is None and not local_connect[0]:
            return
        auth_origin[0] = None
        auth_player_id[0] = None
        auth_account[0] = None
        auth_sent[0] = False
        ticket_received[0] = False
        ticket_origin[0] = None
        request_route[0] = None
        local_connect[0] = False
        state_mgr.set_ticket(None)
        from net import net_mgr
        net_mgr.disconnect_auth()

    _RESET_AUTH[0] = reset_route

    def route_changed():
        _show(u"服务器已切换，本地身份票据不可跨服使用，请重新登录并重新导入对应服务器的配对文件。")

    def checked_ticket_selection():
        custom, entry = _selected_custom_endpoint()
        if custom:
            if entry is None:
                return None
            if ticket_origin[0] is None or _endpoint_key(entry) != ticket_origin[0]:
                route_changed()
                return None
            identity, account = _resolve_credentials(entry)
            if identity is None and account is None:
                return None
        elif auth_origin[0] is not None:
            route_changed()
            return None
        return custom, entry

    def start_local_connect():
        _trace("login_sdk entering STATE_CONNECT")
        try:
            from net import net_mgr
            # A previous attempt may have left the auth socket open; the net
            # layer then skips the re-connect and no seed frame ever arrives.
            net_mgr.disconnect_auth()
        except Exception as exc:  # noqa: BLE001 - connect still tries
            _trace("login_sdk auth reset failed: %r" % (exc,))
        try:
            state_mgr.enter(const.STATE_CONNECT)
        except Exception as exc:  # noqa: BLE001 - keep the login screen alive
            local_connect[0] = False
            _trace("login_sdk connect failed: %r" % (exc,))
            _show(u"连接本地服务器失败，请确认服务器已启动。")
            return
        if not state_mgr.in_state(const.STATE_CONNECT):
            _trace("login_sdk connect state overwritten by %r" % (
                getattr(getattr(state_mgr, "g_state", None), "name", None),))

    def login_sdk(user_initiated=False):
        # A login or server switch starts a fresh match-status session.
        reset_match_gate()
        custom, entry = _selected_custom_endpoint()
        _trace("login_sdk custom=%r stored=%r user=%r" % (custom, entry is not None, user_initiated))
        if not custom:
            if auth_origin[0] is not None:
                route_changed()
                return None
            return original_sdk_login()
        if not user_initiated:
            return None
        if entry is None:
            return None
        if entry.get("source") == "embedded":
            import local_embedded_start
            requested_endpoint = _endpoint_key(entry)

            def resume_embedded_login():
                custom_now, current = _selected_custom_endpoint()
                if (custom_now and current is not None
                        and current.get("source") == "embedded"
                        and _endpoint_key(current) == requested_endpoint):
                    login_sdk(user_initiated=True)

            if not local_embedded_start.ensure(entry, resume_embedded_login):
                return None
        if not _require_credentials(entry):
            return None
        if local_connect[0] and (
                state_mgr.in_state(const.STATE_CONNECT)
                or state_mgr.in_state(const.STATE_VERIFY_SDK)
                or state_mgr.in_state(const.STATE_VERIFIED)):
            # A second login press while the local handshake is still running
            # must not restart the auth connection.
            return None
        auth_origin[0] = _endpoint_key(entry)
        auth_player_id[0] = None
        auth_account[0] = None
        auth_sent[0] = False
        ticket_received[0] = False
        ticket_origin[0] = None
        request_route[0] = None

        # Connect.State.enter selects its auth endpoint using config.last_server.
        # Preserve the chosen custom ID there before entering STATE_CONNECT.
        server_id = entry["server_id"]
        session_data.set_server_id(server_id)
        configuration.set_key_value(
            configuration.SERVER_CONFIG_KEY, server_id,
            configuration.SERVER_CONFIG_SECTION,
        )
        configuration.save()
        # Connect.State.enter resolves ip/auth_port from the live mapping.
        # _selected_custom_endpoint() already merged the stored row, so this
        # only confirms it survived a late official list load.
        live = server_mgr.get_servers()
        present = isinstance(server_mgr.get_server_info(server_id), dict)
        _trace("login_sdk live_count=%r present=%r"
               % (len(live) if isinstance(live, dict) else -1, present))
        if not present:
            # The launcher has not merged the stored endpoint into its live
            # list yet; without the row Connect cannot resolve ip/auth_port.
            _trace("login_sdk deferred: endpoint not in live server list")
            _show(u"本地服务器尚未加载完成，请稍后重试。")
            return None
        # The official build opens the NetEase SDK account view here, which
        # needs the public SDK servers. The private build owns the auth
        # endpoint instead, so skip the SDK view and run the same transition a
        # successful SDK login performs: enter Connect, which dials our auth
        # port and then calls the patched verify_sdk.
        local_connect[0] = True
        # Explicit UI callback path: the state machine is idle, transition now.
        start_local_connect()
        return None

    def verify_local_sdk(self):
        custom, entry = _selected_custom_endpoint()
        _trace("verify_local_sdk custom=%r stored=%r" % (custom, entry is not None))
        if not custom:
            if auth_origin[0] is not None:
                route_changed()
                return None
            return original_verify_sdk(self)
        if entry is None:
            return None
        if auth_origin[0] != _endpoint_key(entry):
            route_changed()
            return None
        identity, account = _resolve_credentials(entry)
        if identity is None and account is None:
            return None
        auth_account[0] = account
        auth_player_id[0], auth_info = _auth_info(identity, account)
        auth_sent[0] = True
        ticket_received[0] = False
        ticket_origin[0] = None
        return client2auth.s_verify_sdk(auth_info, "{}", 0, b"")

    def on_local_ticket_succ(self, ticket):
        _trace("ticket_succ sent=%r" % (auth_sent[0],))
        result = original_ticket_succ(self, ticket)
        if auth_sent[0] and auth_origin[0] is not None:
            custom, entry = _selected_custom_endpoint()
            if custom and entry is not None and _endpoint_key(entry) == auth_origin[0]:
                ticket_received[0] = True
        return result

    def on_local_passive_disconnect(self):
        had_failed_paired = (auth_sent[0] and not ticket_received[0]
                             and auth_account[0] is None)
        failed_origin = auth_origin[0]
        if auth_sent[0] and not ticket_received[0] and auth_account[0] is not None:
            custom, entry = _selected_custom_endpoint()
            if (custom and entry is not None and _endpoint_key(entry) == auth_origin[0]
                    and _ACCOUNT.get(auth_origin[0]) is auth_account[0]):
                del _ACCOUNT[auth_origin[0]]
        result = original_passive_disconnect(self)
        if had_failed_paired:
            custom, entry = _selected_custom_endpoint()
            if (custom and entry is not None and entry.get("source") != "embedded"
                    and _endpoint_key(entry) == failed_origin):
                if _is_guest_entry(entry):
                    from utils import timer
                    import local_online_guest
                    timer.once(0, local_online_guest.authentication_failed)
                else:
                    _open_account_dialog(entry)
        return result

    def on_local_auth_done(self):
        _trace("auth_done received=%r routed=%r"
               % (ticket_received[0], ticket_origin[0] is not None))
        continue_account = False
        if ticket_received[0] and auth_origin[0] is not None:
            custom, entry = _selected_custom_endpoint()
            if custom and entry is not None and _endpoint_key(entry) == auth_origin[0]:
                ticket_origin[0] = auth_origin[0]
                # The private flow has no native auto-continue: after auth the
                # client stays in STATE_VERIFIED until the start button runs
                # MSG_LOGIN_SERVER. Chain it here so one login press is enough.
                continue_account = True
        result = original_auth_done(self)
        if continue_account and auth_account[0] is not None:
            custom, entry = _selected_custom_endpoint()
            if (custom and entry is not None and _endpoint_key(entry) == auth_origin[0]
                    and _ACCOUNT.get(auth_origin[0]) is auth_account[0]
                    and auth_account[0]["action"] == "register"):
                auth_account[0]["action"] = "login"
                auth_account[0].pop("registration_invite_code", None)
        if continue_account:
            try:
                return state_mgr.on_message(const.MSG_LOGIN_SERVER)
            except Exception as exc:  # noqa: BLE001 - keep the login screen alive
                _trace("account continue failed: %r" % (exc,))
        return result

    def on_login_pressed(self, event):
        custom, entry = _selected_custom_endpoint()
        _trace("login_pressed custom=%r wait_sdk=%r verified=%r" % (
            custom,
            state_mgr.in_state(const.STATE_WAIT_SDK_LOGIN),
            state_mgr.in_state(const.STATE_VERIFIED)))
        if not custom:
            if auth_origin[0] is not None:
                route_changed()
                return None
            return original_pressed(self, event)
        if state_mgr.in_state(const.STATE_WAIT_SDK_LOGIN):
            return channel_mgr.login_sdk(user_initiated=True)
        if checked_ticket_selection() is None:
            return None
        if state_mgr.in_state(const.STATE_VERIFIED):
            # Original NodeServer sends one MSG_LOGIN_SERVER, not a tuple.
            # Do not enter official anti-addiction/FMC14 branches here.
            return state_mgr.on_message(const.MSG_LOGIN_SERVER)
        _show(u"本地认证尚未完成，请先登录自定义服务器。")
        return None

    def enter_request(self):
        request_route[0] = None
        selection = checked_ticket_selection()
        _trace("enter_request selection=%r" % (selection is not None,))
        if selection is None:
            return None
        custom, entry = selection
        if custom:
            request_route[0] = _endpoint_key(entry)
        return original_request_enter(self)

    def request_login_server(version, tickets):
        selection = checked_ticket_selection()
        _trace("request_login_server selection=%r" % (selection is not None,))
        if selection is None:
            return None
        custom, entry = selection
        if custom and request_route[0] != _endpoint_key(entry):
            route_changed()
            return None
        return original_request_login_server(version, tickets)

    def record_local_char():
        custom, entry = _selected_custom_endpoint()
        if not custom:
            if auth_origin[0] is not None:
                route_changed()
                return None
            return original_record_char()
        if checked_ticket_selection() is None:
            return None
        if _is_guest_entry(entry):
            return None
        player_id = auth_player_id[0]
        if not player_id:
            identity, _ = _resolve_credentials(entry)
            if identity is not None:
                player_id = identity.get("local_player_id", 0)
        configuration.set_key_value(
            "%s_%s" % (entry["server_id"], player_id), 1,
            configuration.SERVER_CONFIG_SECTION,
        )
        return configuration.save()

    channel_mgr.login_sdk = login_sdk
    verify_sdk.State.verify_sdk = verify_local_sdk
    verify_sdk.State.on_verify_sdk_by_ticket_succ = on_local_ticket_succ
    verify_sdk.State.on_passive_disconnect = on_local_passive_disconnect
    verify_invite_code.State.on_auth_done = on_local_auth_done
    login_panel.NodeServer.on_login_pressed = on_login_pressed
    login_state_mgr.record_char = record_local_char
    request_server.State.enter = enter_request
    request_sender.s_request_login_server = request_login_server
    original_state_enter = state_mgr.enter

    def traced_state_enter(state_name):
        # State names only; the trace never carries endpoint or auth data.
        if _tracing():
            _trace("state %r -> %r" % (
                getattr(getattr(state_mgr, "g_state", None), "name", None),
                state_name,
            ))
        return original_state_enter(state_name)

    state_mgr.enter = traced_state_enter
    if hasattr(login_panel, "Panel"):
        original_panel_loaded = login_panel.Panel.loaded

        def panel_loaded(self):
            original_panel_loaded(self)
            _ACCOUNT_DIALOG[0] = _AccountDialog(self)

        login_panel.Panel.loaded = panel_loaded
    install_match_gate()
