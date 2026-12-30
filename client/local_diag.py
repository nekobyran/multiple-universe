# -*- coding: utf-8 -*-
"""Read-only scene collision diagnostics for the private client build.

Loaded through ``astracraft_local.install``. Every probe is wrapped so a
failure only prints and never interrupts the game.
"""
from __future__ import print_function

import traceback

_INSTALLED = False
_UPDATE_HOOKED = False
_HERO_PROBES = 0
_SCENE_MARK = 0
_POLL_FRAMES = 0
_POLL_DONE = False
_UI_DUMP_COUNT = [0]
_EDITOR_INSTANCE = [None]
_EDITOR_HOOKED = [False]
_BLOCK_HOOKS = [0, 0, 0]


def _log(text):
    try:
        print("[local-diag] " + text)
    except Exception:
        pass


def _flat():
    return traceback.format_exc().replace("\n", " | ")


def _short_dir(obj, limit=200):
    try:
        names = [name for name in dir(obj) if not name.startswith("_")]
    except Exception:
        return "<dir failed: %s>" % _flat()
    return ",".join(names[:limit])


def _vec(value):
    try:
        return "(%r,%r,%r)" % (value.x, value.y, value.z)
    except Exception:
        return repr(value)


def probe():
    _log("probe start")
    try:
        from xgame import entity
        from xgame.scene import scene_mgr
        import math3d
    except Exception:
        _log("import failed: " + _flat())
        return
    try:
        scene = scene_mgr.get_server_scene()
    except Exception:
        _log("get_server_scene failed: " + _flat())
        return
    if scene is None:
        _log("server scene None")
        return
    _log("scene class=%s type=%r match_type=%r" % (
        getattr(scene.__class__, "__name__", "?"),
        getattr(scene, "type", None),
        getattr(scene, "match_type", None)))
    _log("scene dir: " + _short_dir(scene))
    columns = getattr(scene, "scene_col", None)
    if columns is None:
        _log("scene_col None")
    else:
        _log("scene_col class=%s" % getattr(columns.__class__, "__name__", "?"))
        _log("scene_col dir: " + _short_dir(columns))
    try:
        _log("ground(spawn)=%r" % (
            scene.get_ground_height(math3d.vector(221.0, 65.0, 53.0)),))
    except Exception:
        _log("ground(spawn) raised " + _flat())
    for name in ("get_model_count", "get_rigid_body_count"):
        try:
            _log("%s()=%r" % (name, getattr(scene, name)()))
        except Exception:
            pass
    try:
        _log("scene_col.get_rigid_body_count()=%r" % (
            columns.get_rigid_body_count(),))
    except Exception:
        _log("scene_col rigid count failed " + _flat())
    hero = getattr(entity, "tank_hero", None)
    if hero is None:
        _log("tank_hero None")
    else:
        _log("tank_hero id=%r" % (getattr(hero, "id", None),))
        try:
            pos = hero.world_position
            _log("hero pos=%s" % _vec(pos))
            try:
                _log("ground(hero)=%r" % (scene.get_ground_height(pos),))
            except Exception:
                _log("ground(hero) raised " + _flat())
        except Exception:
            _log("hero pos failed " + _flat())
        tank = getattr(hero, "col_tank", None)
        if tank is None:
            _log("col_tank None")
        else:
            for name in ("position", "linear_velocity", "grounded", "group",
                         "mask", "active_collision", "mesh_col_active"):
                try:
                    _log("col_tank.%s=%r" % (name, getattr(tank, name)))
                except Exception:
                    _log("col_tank.%s failed %s" % (name, _flat()))
    try:
        from share import share_const
        start = math3d.vector(221.0, 500.0, 53.0)
        end = math3d.vector(221.0, -500.0, 53.0)
        _log("ray_cast=%r" % (
            scene.ray_cast(start, end, 0, share_const.ColAll),))
    except Exception:
        _log("ray_cast failed " + _flat())
    try:
        from share import share_const
        names = [name for name in dir(share_const) if name.startswith("Col")]
        _log("share_const Col*: " + ",".join(names))
        for name in names:
            try:
                _log("  %s=%r" % (name, getattr(share_const, name)))
            except Exception:
                pass
    except Exception:
        _log("share_const failed " + _flat())
    _log("probe end")


def probe_hero(label=""):
    global _HERO_PROBES
    try:
        from xgame import entity
        from xgame.scene import scene_mgr
        import math3d
    except Exception:
        _log("hero import failed: " + _flat())
        return
    if _HERO_PROBES >= 8:
        return
    hero = getattr(entity, "tank_hero", None)
    if hero is None:
        _log("hero probe[%s]: tank_hero None" % label)
        return
    _HERO_PROBES += 1
    _log("hero probe[%s] start id=%r" % (label, getattr(hero, "id", None)))
    try:
        scene = scene_mgr.get_server_scene()
    except Exception:
        scene = None
        _log("hero probe get_server_scene failed " + _flat())
    try:
        pos = hero.world_position
        _log("hero pos=%s" % _vec(pos))
        if scene is not None:
            try:
                _log("ground(hero)=%r" % (scene.get_ground_height(pos),))
            except Exception:
                _log("ground(hero) raised " + _flat())
            try:
                low = math3d.vector(pos.x, pos.y - 200.0, pos.z)
                _log("ray_down=%r" % (scene.ray_cast(pos, low),))
            except Exception:
                _log("ray_down failed " + _flat())
    except Exception:
        _log("hero pos failed " + _flat())
    tank = getattr(hero, "col_tank", None)
    if tank is None:
        _log("col_tank None")
    else:
        _log("col_tank class=%s" % getattr(tank.__class__, "__name__", "?"))
        _log("col_tank dir: " + _short_dir(tank))
        for name in ("position", "linear_velocity", "grounded", "group",
                     "mask", "active_collision", "mesh_col_active",
                     "enable_client_sync", "kinematic", "shape_num",
                     "shape_count", "mass", "valid", "cid", "flag",
                     "run_side", "in_collision", "gravity", "enable_gravity"):
            try:
                _log("col_tank.%s=%r" % (name, getattr(tank, name)))
            except Exception:
                _log("col_tank.%s failed %s" % (name, _flat()))
    try:
        block_mgr = getattr(hero, "block_mgr", None)
        counts = {}
        for name in ("all_blocks_set", "all_block_ents", "block_ent_set",
                     "block_map", "all_block_instance"):
            try:
                value = getattr(block_mgr, name)
                counts[name] = len(value)
            except Exception:
                continue
        _log("hero.block_mgr=%r blocks=%r" % (block_mgr, counts))
        loaded_blocks = max(counts.values()) if counts else -1
        if loaded_blocks <= 0:
            # A zero-block tank body means the client never handed the plan to
            # this manager; print what it exposes so the trigger can be found.
            _log("zero block_mgr dir: " + _short_dir(block_mgr))
            try:
                members = sorted(
                    name for name in dir(hero)
                    if "block" in name or "tank" in name
                    or "blueprint" in name or "plan" in name)
                _log("hero tank members: %r" % (members,))
            except Exception:
                _log("hero tank members failed " + _flat())
        for name in ("all_block_ent_by_tag", "can_repair", "all_blocks_loaded",
                     "block_ent_list"):
            try:
                value = getattr(block_mgr, name)
                try:
                    value = "list:%d" % len(value)
                except Exception:
                    pass
                _log("block_mgr.%s=%r" % (name, value))
            except Exception:
                _log("block_mgr.%s failed %s" % (name, _flat()))
    except Exception:
        _log("hero block_mgr failed " + _flat())
    try:
        _log("entity total=%r" % (entity.get_total_count(),))
    except Exception:
        _log("entity total failed " + _flat())
    shown = 0
    try:
        for ent in entity._entities.itervalues():
            try:
                model = getattr(ent, "model", None)
            except Exception:
                model = None
            if model is None:
                continue
            try:
                _log("ent id=%r pos=%s mesh_col_active=%r col_group=%r" % (
                    getattr(ent, "id", None),
                    _vec(getattr(ent, "world_position", None)),
                    getattr(model, "mesh_col_active", "<none>"),
                    getattr(model, "col_group", "<none>")))
            except Exception:
                _log("ent dump failed " + _flat())
            shown += 1
            if shown >= 15:
                break
    except Exception:
        _log("entity iterate failed " + _flat())
    _log("hero probe end shown=%d" % shown)


def _on_hero_created(*args, **kwargs):
    _log("tank_hero_created args=%r" % (args,))
    try:
        probe_hero("created")
    except Exception:
        _log("created probe failed " + _flat())


def _summary(label):
    """One compact line per frame checkpoint: pose, mass and block counters."""
    try:
        from xgame import entity
        from xgame.scene import scene_mgr
    except Exception:
        _log("summary import failed " + _flat())
        return
    hero = getattr(entity, "tank_hero", None)
    if hero is None:
        _log("summary[%s] tank_hero None %s" % (label, _login_state()))
        return
    parts = ["summary[%s]" % label]
    try:
        parts.append("pos=%s" % _vec(hero.world_position))
    except Exception:
        parts.append("pos=?")
    tank = getattr(hero, "col_tank", None)
    for name in ("mass", "grounded", "linear_velocity"):
        try:
            parts.append("%s=%r" % (name, getattr(tank, name)))
        except Exception:
            parts.append("%s=?" % name)
    block_mgr = getattr(hero, "block_mgr", None)
    try:
        parts.append("blocks=%d" % len(getattr(block_mgr, "all_blocks_set", []) or []))
    except Exception:
        parts.append("blocks=?")
    try:
        by_tag = block_mgr.all_block_ent_by_tag
        try:
            parts.append("by_tag=%d" % len(by_tag()))
        except Exception:
            parts.append("by_tag=%r" % (by_tag,))
    except Exception:
        pass
    try:
        scene = scene_mgr.get_server_scene()
        parts.append("models=%r" % (scene.get_model_count(),))
        parts.append("bodies=%r" % (scene.scene_col.get_rigid_body_count(),))
    except Exception:
        pass
    parts.append("hooks=%r" % (tuple(_BLOCK_HOOKS),))
    _log(" ".join(parts))


def _install_block_hooks():
    """Count native block callbacks so an empty block manager is explainable."""
    try:
        from xgame.component import component_tank_block_mgr as module
    except Exception:
        _log("block hook import failed " + _flat())
        return
    component = getattr(module, "Component", None)
    if component is None:
        _log("block hook: Component missing")
        return
    try:
        _log("block_mgr dir: " + _short_dir(component))
    except Exception:
        pass
    for index, name in enumerate(("add_block", "add_block_ent",
                                  "on_model_loaded")):
        current = getattr(component, name, None)
        if current is None or getattr(current, "_local_diag_wrapped", False):
            continue
        wrapper = _block_counter(index, current, name)
        setattr(component, name, wrapper)


def _block_counter(index, current, name):
    def counted(self, *args, **kwargs):
        _BLOCK_HOOKS[index] += 1
        try:
            _log("%s call#%d nargs=%d" % (name, _BLOCK_HOOKS[index],
                                          len(args)))
        except Exception:
            pass
        return current(self, *args, **kwargs)

    counted._local_diag_wrapped = True
    return counted


def _on_blocks_loaded(*args, **kwargs):
    _log("blocks_loaded args=%r" % (args,))
    try:
        probe_hero("blocks")
    except Exception:
        _log("blocks probe failed " + _flat())


def _on_tank_update(*args, **kwargs):
    described = []
    for value in args[:3]:
        try:
            described.append("%s:%r" % (type(value).__name__, len(value)))
        except Exception:
            described.append(type(value).__name__)
    _log("tank_update nargs=%d %s" % (len(args), ",".join(described)))
    try:
        probe_hero("tank_update")
    except Exception:
        _log("tank_update probe failed " + _flat())
    _start_poll()


def _poll_tick(*args, **kwargs):
    global _POLL_FRAMES, _POLL_DONE
    if _POLL_DONE:
        return
    _POLL_FRAMES += 1
    if _POLL_FRAMES % 30 == 0:
        try:
            _telemetry(_POLL_FRAMES)
        except Exception:
            _log("telemetry failed " + _flat())
    if _POLL_FRAMES in (10, 30, 60, 120, 240, 480, 900):
        try:
            _summary("poll%d" % _POLL_FRAMES)
        except Exception:
            _log("summary failed " + _flat())
        if _POLL_FRAMES >= 3000:
            _POLL_DONE = True


def _block_count(block_mgr):
    for name in ("all_blocks_set", "all_block_ents", "block_ent_set",
                 "block_map", "all_block_instance"):
        try:
            return len(getattr(block_mgr, name))
        except Exception:
            continue
    return -1


def _login_state():
    """Auth state machine + auth socket state, printed while out of a scene."""
    try:
        from auth import state_mgr as auth_state_mgr
        state = getattr(auth_state_mgr, "g_state", None)
        name = getattr(state, "name", None)
        mods = len(getattr(auth_state_mgr, "g_mods", None) or ())
    except Exception as exc:
        return "auth_probe_failed(%r)" % (exc,)
    try:
        from net import net_mgr
        net = net_mgr.get_auth_net()
        connected = None if net is None else bool(net.is_connected())
        handle = getattr(net, "_handle", None)
    except Exception as exc:
        return "auth=%r mods=%d net_probe_failed(%r)" % (name, mods, exc)
    return "auth=%r mods=%d auth_net=%r handle=%r" % (name, mods, connected, handle)


def _telemetry(frame):
    """Compact line per checkpoint: pose, fall state and nearby tanks."""
    from xgame import entity
    hero = getattr(entity, "tank_hero", None)
    if hero is None:
        _log("telemetry[%d] tank_hero None %s" % (frame, _login_state()))
        return
    tank = getattr(hero, "col_tank", None)
    parts = ["telemetry[%d]" % frame,
             "pos=%s" % _vec(getattr(hero, "world_position", None))]
    try:
        from xgame.scene import scene_mgr
        scene = scene_mgr.get_server_scene()
        parts.append("scene=%r" % (getattr(scene, "scene_id", None),))
        parts.append("match=%r" % (getattr(scene, "match_type", None),))
        pos = hero.world_position
        ground = scene.get_ground_height(pos)
        parts.append("ground=%r" % (ground,))
        if pos.y < ground - 15.0:
            parts.append("VOID_BELOW_GROUND")
    except Exception:
        parts.append("ground=?")
    for name in ("grounded", "mass", "linear_velocity"):
        try:
            parts.append("%s=%r" % (name, getattr(tank, name)))
        except Exception:
            parts.append("%s=?" % name)
    parts.append("blocks=%d" % _block_count(getattr(hero, "block_mgr", None)))
    tanks = []
    try:
        for ent in entity._entities.itervalues():
            if ent is hero:
                continue
            if getattr(ent, "col_tank", None) is None:
                continue
            tanks.append((getattr(ent, "id", None),
                          _vec(getattr(ent, "world_position", None))))
    except Exception:
        parts.append("tanks=?")
    parts.append("tanks=%d" % len(tanks))
    if tanks:
        parts.append("others=%r" % (tanks[:4],))
    _log(" ".join(parts))


def _start_poll():
    global _POLL_FRAMES, _POLL_DONE
    if _POLL_DONE:
        return
    if _POLL_FRAMES:
        return
    _log("poll thread starting")

    def loop():
        global _POLL_FRAMES, _POLL_DONE
        import time
        while not _POLL_DONE:
            time.sleep(1.0)
            try:
                _poll_tick()
            except Exception:
                _log("poll failed " + _flat())
            try:
                import game3d
                import os
                marker = os.path.join(
                    game3d.get_doc_dir(), "local-dump-ui.enable")
                if (os.path.exists(marker)
                        and _UI_DUMP_COUNT[0] < 4
                        and _POLL_FRAMES % 20 == 0):
                    _dump_ui_once()
            except Exception:
                pass

    try:
        import threading
        worker = threading.Thread(target=loop)
        try:
            worker.daemon = True
        except Exception:
            pass
        worker.start()
        _log("poll thread registered")
    except Exception:
        _log("poll thread failed " + _flat())


def _dump_ui_once():
    """Log the live Cocos node tree so a panel can be inspected without eyes."""
    _UI_DUMP_COUNT[0] += 1
    _log("dump_ui begin #%d" % _UI_DUMP_COUNT[0])
    try:
        import cc
    except Exception:
        _log("dump_ui: import cc failed " + _flat())
        return
    try:
        scene = cc.Director.getInstance().getRunningScene()
    except Exception:
        _log("dump_ui: running scene failed " + _flat())
        return
    budget = [900]

    def walk(node, depth):
        if budget[0] <= 0:
            return
        budget[0] -= 1
        try:
            name = node.getName()
        except Exception:
            name = ""
        try:
            tag = node.getTag()
        except Exception:
            tag = ""
        line = "ui %s%s tag=%r" % ("  " * depth, name, tag)
        try:
            pos = node.getPosition()
            size = node.getContentSize()
            line += " pos=(%.0f,%.0f) size=(%.0f,%.0f)" % (
                pos.x, pos.y, size.width, size.height)
        except Exception:
            pass
        try:
            line += " visible=%r" % (node.isVisible(),)
        except Exception:
            pass
        _log(line)
        if depth >= 12:
            return
        try:
            children = node.getChildren()
        except Exception:
            _log("ui getChildren failed " + _flat())
            return
        if depth == 0:
            try:
                _log("ui children type=%r dir=%r" % (
                    type(children).__name__, dir(children)[:24]))
            except Exception:
                pass
        try:
            count = children.count()
        except Exception:
            count = len(children)
        for index in range(count):
            try:
                child = children.objectAtIndex(index)
            except Exception:
                try:
                    child = children[index]
                except Exception:
                    _log("ui child index %d failed" % index)
                    break
            walk(child, depth + 1)

    try:
        walk(scene, 0)
    except Exception:
        _log("dump_ui walk failed " + _flat())
    instance = _EDITOR_INSTANCE[0]
    if instance is not None:
        try:
            names = [name for name in dir(instance)
                     if any(key in name for key in (
                         "list", "block", "module", "item", "scroll",
                         "grid", "tab", "bag", "frame"))]
            _log("editor members=%r" % (names,))
        except Exception:
            names = []
        for name in names:
            try:
                value = getattr(instance, name)
            except Exception:
                continue
            try:
                _log("editor value %s=%r len=%r" % (name, value, len(value)))
            except Exception:
                _log("editor value %s=%r" % (name, value))
        for attr in ("_frame", "frame", "root", "_root"):
            try:
                node = getattr(instance, attr)
            except Exception:
                continue
            _log("editor walk %s" % attr)
            try:
                walk(node, 0)
            except Exception:
                _log("editor walk %s failed %s" % (attr, _flat()))
    for module_name in (
            "xgame.panel.editor",
            "xgame.panel.editor.editor_panel",
            "xgame.panel.lobby.garage_panel",
            "xgame.ui.panel_mgr",
            "xgame.ui",
            "xgame.ui_mgr",
            "xgame.panel_mgr",
            "xgame.scene_mgr",
    ):
        try:
            module = __import__(module_name, fromlist=["*"])
            _log("dump %s dir=%r" % (module_name, dir(module)[:36]))
        except Exception:
            _log("dump %s failed %s" % (module_name, _flat()))
    _log("dump_ui done")


def _install_update_hook():
    global _UPDATE_HOOKED
    if _UPDATE_HOOKED:
        return
    try:
        from net import game_server_call_func as game_call
    except Exception:
        _log("update hook import failed " + _flat())
        return
    current = getattr(game_call, "c_update_tank", None)
    if current is None or getattr(current, "_local_diag_wrapped", False):
        _UPDATE_HOOKED = True
        return

    def c_update_tank(*args, **kwargs):
        result = current(*args, **kwargs)
        try:
            probe_hero("update_tank")
        except Exception:
            _log("hero probe wrapper failed " + _flat())
        return result

    c_update_tank._local_diag_wrapped = True


def _install_bag_hooks():
    """Count the item-arrays the account sync handlers actually receive."""
    try:
        from net import game_server_call_func as game_call
    except Exception:
        _log("bag hook import failed " + _flat())
        return
    try:
        candidates = sorted(
            name for name in dir(game_call)
            if "bag" in name or "unlock" in name or "item" in name
            or "inventory" in name)
        _log("bag candidates: %r" % (candidates[:60],))
    except Exception:
        _log("bag candidates failed " + _flat())
    for name in ("c_item_sync_bag", "c_block_unlock_sync", "c_sync_bag",
                 "c_sync_inventory"):
        current = getattr(game_call, name, None)
        if current is None or getattr(current, "_local_diag_wrapped", False):
            continue

        def make(function, label):
            def wrapped(*args, **kwargs):
                try:
                    first = args[0] if args else None
                    size = len(first) if first is not None else None
                    _log("%s nargs=%d first_len=%r"
                         % (label, len(args), size))
                except Exception:
                    _log(label + " log failed " + _flat())
                return function(*args, **kwargs)

            wrapped._local_diag_wrapped = True
            return wrapped

        setattr(game_call, name, make(current, name))
        _log("bag hook installed: %s" % name)
    game_call.c_update_tank = c_update_tank
    _UPDATE_HOOKED = True
    _log("c_update_tank hook installed")


def _install_bullet_witness(cls, kind):
    original_init = cls.__init__
    original_clear = cls.clear
    if getattr(original_init, "_local_witness", False):
        return

    def record(obj, phase):
        try:
            point = getattr(obj, "cur_pos", None)
            if point is None:
                point = obj.owner.world_position
            _log("flight %s %s module=%s ref=%s fx=%s xyz=%.2f,%.2f,%.2f" % (
                kind, phase, obj.weapon_type, obj.owner.id, bool(obj.sfx_ent_id),
                point.x, point.y, point.z))
        except Exception:
            _log("flight witness error " + _flat())

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        record(self, "create")

    def clear(self):
        record(self, "clear")
        return original_clear(self)

    init._local_witness = True
    cls.__init__ = init
    cls.clear = clear


def _on_scene_loaded(*args, **kwargs):
    global _HERO_PROBES, _SCENE_MARK, _POLL_FRAMES, _POLL_DONE
    _log("scene_loaded args=%r" % (args,))
    try:
        from xgame.component import component_raycast_bullet, component_server_side_bullet
        _install_bullet_witness(component_raycast_bullet.Component, "ray")
        _install_bullet_witness(component_server_side_bullet.Component, "server")
    except Exception:
        _log("flight hooks failed " + _flat())
    _SCENE_MARK += 1
    _HERO_PROBES = 0
    _POLL_FRAMES = 0
    _POLL_DONE = False
    try:
        probe()
    except Exception:
        _log("immediate probe failed " + _flat())
    try:
        _install_update_hook()
    except Exception:
        _log("update hook failed " + _flat())
    try:
        _install_block_hooks()
    except Exception:
        _log("block hooks failed " + _flat())
    try:
        _install_bag_hooks()
    except Exception:
        _log("bag hooks failed " + _flat())
    try:
        probe_hero("scene")
    except Exception:
        _log("hero probe failed " + _flat())


def _hook_bag_module():
    """Log how many items the client's own bag module actually accepted."""
    try:
        from xgame.module import bag as bag_module
    except Exception:
        _log("bag module hook import failed " + _flat())
        return
    module_class = getattr(bag_module, "Module", None)
    original = getattr(module_class, "sync_bag", None) if module_class else None
    if original is None:
        _log("bag module hook: no sync_bag")
        return

    def wrapper(self, items, *args, **kwargs):
        try:
            _log("bag sync_bag items=%r" % (len(items),))
        except Exception:
            _log("bag sync_bag items=<unmeasurable>")
        result = original(self, items, *args, **kwargs)
        try:
            _log("bag sync_bag ok total=%r" % (len(self.items),))
        except Exception:
            pass
        return result

    try:
        module_class.sync_bag = wrapper
        _log("bag module hook installed")
    except Exception:
        _log("bag module hook failed " + _flat())


def _dump_item_table():
    """Dump the client's own item template keys so the catalog can match it."""
    try:
        from xgame.basis import item as item_module
    except Exception:
        _log("item table import failed " + _flat())
        return
    try:
        _log("item module dir=%r" % (dir(item_module)[:40],))
    except Exception:
        pass
    tpls = getattr(item_module, "item_tpls", None)
    if callable(tpls):
        try:
            tpls = tpls()
        except Exception:
            _log("item_tpls() failed " + _flat())
            tpls = getattr(item_module, "_item_tpls", None)
    if tpls is None:
        _log("item_tpls missing")
        return
    try:
        keys = sorted(tpls.keys())
        _log("item_tpls len=%d sample=%r" % (len(keys), keys[:8]))
        _log("item_tpls first=%r" % (tpls[keys[0]],))
    except Exception:
        _log("item_tpls read failed " + _flat())
        return
    try:
        import game3d
        import os
        path = os.path.join(game3d.get_doc_dir(), "local-item-ids.txt")
        with open(path, "w") as handle:
            for key in keys:
                record = tpls.get(key)
                kind = ""
                try:
                    kind = str(record.get("type") or record.get("kind") or "")
                except Exception:
                    kind = ""
                handle.write("%s\t%s\n" % (key, kind))
        _log("item ids written %s" % path)
    except Exception:
        _log("item id dump failed " + _flat())


def _hook_editor_panel():
    """Remember the live editor panel instance so its node tree can be walked."""
    if _EDITOR_HOOKED[0]:
        return
    _EDITOR_HOOKED[0] = True
    try:
        import xgame.panel.editor.editor_panel as module
    except Exception:
        _log("editor hook import failed " + _flat())
        return
    panel = getattr(module, "Panel", None)
    if panel is None:
        _log("editor hook: no Panel class")
        return
    hooked = []
    for name in ("init", "on_open", "on_show", "__init__"):
        original = getattr(panel, name, None)
        if original is None:
            continue

        def make(orig):
            def wrapper(self, *args, **kwargs):
                _EDITOR_INSTANCE[0] = self
                return orig(self, *args, **kwargs)
            return wrapper

        try:
            setattr(panel, name, make(original))
            hooked.append(name)
        except Exception:
            pass
    _log("editor hook installed on %r" % (hooked,))


def install():
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    try:
        from xgame import events
        events.scene_loaded.add(_on_scene_loaded)
        events.tank_hero_created.add(_on_hero_created)
        events.all_blocks_loaded.add(_on_blocks_loaded)
        events.tank_update.add(_on_tank_update)
        _log("installed")
        _start_poll()
        _hook_editor_panel()
        _hook_bag_module()
        _dump_item_table()
    except Exception:
        _log("install failed " + _flat())
