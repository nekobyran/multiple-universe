# -*- coding: utf-8 -*-
"""Action-game state for the private lobby avatar.

The module is deliberately free of engine imports so its timing and combat
state can be checked on the host.  The avatar turns returned events into
physics, the display layer renders them, and the HUD only sends button input.
"""

from __future__ import unicode_literals

CHARACTER_NEWBIE = "newbie"
CHARACTER_PHANTOM = "phantom"
CHARACTER_NIGHTINGALE = "nightingale"
CHARACTER_WINDSOUND = "windsound"
CHARACTER_NETWORM = "networm"

# The user's nine authored 3D character models, in their numbered order.
CHARACTERS = (
    CHARACTER_NEWBIE,
    CHARACTER_PHANTOM,
    CHARACTER_NIGHTINGALE,
    CHARACTER_WINDSOUND,
    CHARACTER_NETWORM,
    "mouse", "heavy", "firefly", "pilot",
)

CHARACTER_NAMES = {
    CHARACTER_NEWBIE: "萌新",
    CHARACTER_PHANTOM: "幻灵",
    CHARACTER_NIGHTINGALE: "夜莺",
    CHARACTER_WINDSOUND: "风声",
    CHARACTER_NETWORM: "网虫",
    "mouse": "铠鼠", "heavy": "大家伙", "firefly": "火萤", "pilot": "铁驭",
}

# Baked skeleton clips from the authored GLBs.  Each entry is
# (clip name, sampled frame count, authored loop duration in seconds).
CHARACTER_CLIPS = (
    ("idle", 6, 4.4),
    ("walk", 14, 34.0 / 30.0),
    ("run", 14, 22.0 / 30.0),
    ("sprint", 4, 19.0 / 30.0),
    ("fly", 6, 42.0 / 30.0),
    ("jump", 7, 1.5),
    ("talk", 8, 88.0 / 30.0),
)

CHARACTER_MODELS = {
    character: "char_" + character for character in CHARACTERS
}

# Right-hand anchor in the 60-unit lobby space, sampled from Hand.R at Idle.
CHARACTER_HAND_RIGHT = {
    "newbie": (-8.31, 32.58, 0.2),
    "phantom": (-9.41, 33.04, 0.18),
    "nightingale": (-8.78, 31.73, 0.18),
    "windsound": (-8.71, 32.8, 0.19),
    "networm": (-8.64, 32.47, 0.21),
    "mouse": (-8.72, 31.7, 0.09),
    "heavy": (-13.23, 34.2, -0.65),
    "firefly": (-10.11, 33.43, -0.14),
    "pilot": (-9.64, 32.18, 0.02),
}

# Maximum sampled height per clip, in the same order as CHARACTER_CLIPS.
# A steady anchor avoids making the name bob with each footstep.
CLIP_INDEX = {spec[0]: i for i, spec in enumerate(CHARACTER_CLIPS)}
CHARACTER_HEIGHTS = {
    "newbie": (60.1, 59.6, 58.4, 56.7, 51.5, 60.1, 60.1),
    "phantom": (60.1, 59.6, 58.4, 56.7, 55.3, 60, 60.1),
    "nightingale": (60.1, 59.7, 58.6, 56.9, 48.4, 60, 60.1),
    "windsound": (60.1, 59.6, 58.4, 56.7, 50.8, 60.1, 60.1),
    "networm": (60.1, 59.5, 58.2, 56.5, 50.3, 60, 60.1),
    "mouse": (60.2, 59.6, 58.6, 56.9, 51, 59.9, 60.2),
    "heavy": (60.1, 59.6, 59, 57.3, 55.7, 60, 60.2),
    "firefly": (60.1, 59.6, 59.6, 57.3, 56, 60.2, 60.1),
    "pilot": (60.1, 59.6, 59.1, 57.3, 52.5, 60.2, 60.1),
}

# Attack button icon per selected authored character.
CHARACTER_ICONS = {
    CHARACTER_NEWBIE: "icon_cube/115",
    CHARACTER_PHANTOM: "icon_cube/244",
    CHARACTER_NIGHTINGALE: "icon_cube/235",
    CHARACTER_WINDSOUND: "icon_cube/241",
    CHARACTER_NETWORM: "icon_cube/10107",
    "mouse": "icon_cube/115", "heavy": "icon_cube/115",
    "firefly": "icon_cube/115", "pilot": "icon_cube/115",
}


def character_attack_icon(character):
    return CHARACTER_ICONS.get(character, CHARACTER_ICONS[CHARACTER_NEWBIE])


SPAWN_MODE_SWITCH = "switch"

# Ground dash is a short burst; flight dash starts with a large acceleration
# and then stays at one constant speed, matching the requested bullet motion.
GROUND_DASH_SPEED = 520.0
GROUND_DASH_DURATION = 0.24
AIR_DASH_SPEED = 440.0
AIR_DASH_DURATION = 0.22
FLIGHT_DASH_START_SPEED = 460.0
FLIGHT_DASH_ACCELERATION = 11000.0
FLIGHT_DASH_CRUISE_SPEED = 1280.0
FLIGHT_DASH_DURATION = 0.38
DASH_COOLDOWN = 0.72

PRIMARY_INTERVAL = {
    CHARACTER_NEWBIE: 0.16,
    CHARACTER_NETWORM: 0.46,
}
MIDNIGHT_PARTY_MODEL = 115
TRICKSTER_IMAGE_MODEL = 155
GLIDER_MODEL = 248
HELL_BLADE_MODEL = 10107

ORBITAL_GUN_COUNT = 10
ORBITAL_RADIUS = 74.0
ORBITAL_HEIGHT = 42.0
ORBITAL_DURATION = 4.4
ORBITAL_VOLLEY_INTERVAL = 0.72
ORBITAL_SKILL_COOLDOWN = 7.5

SWORD_SWING_TIME = 0.30
SWORD_HIT_TIME = 0.11
SWORD_REACH = 132.0
SWORD_ARC_COS = -0.171  # about 100 degrees total

HOOK_COOLDOWN = 2.4
HOOK_FAIL_COOLDOWN = 0.35
HOOK_RANGE = 760.0
HOOK_PULL_SPEED = 860.0
HOOK_OBJECT_TIME = 0.34

SONIC_BOOM_LIFE = 0.38
TARGET_RADIUS = 22.0
TARGET_REEL_SPEED = 980.0
TARGET_RETURN_TIME = 2.4
TARGET_OFFSETS = (
    (150.0, 190.0),
    (-170.0, 250.0),
    (30.0, 330.0),
)


class ActionState(object):
    """One local player's selectable character and action timers."""

    def __init__(self):
        self.character = CHARACTER_NEWBIE
        self.switch_serial = 0
        self.dash_kind = None
        self.dash_elapsed = 0.0
        self.dash_duration = 0.0
        self.dash_start_speed = 0.0
        self.dash_cooldown = 0.0
        self.primary_down = False
        self.primary_cooldown = 0.0
        self.swing_time = 0.0
        self.swing_hit_pending = False
        self.skill_cooldown = 0.0
        self.orbital_left = 0.0
        self.orbital_volley_in = 0.0
        self.orbital_angle = 0.0
        self.orbital_volleys = 0
        self.hook_cooldown = 0.0
        self.targets = []
        self.effects = []
        self.events = []
        self._swing_serial = 0

    def switch_character(self):
        """Cycle all local cores and clear character-specific action state."""
        index = CHARACTERS.index(self.character)
        self.character = CHARACTERS[(index + 1) % len(CHARACTERS)]
        self.switch_serial += 1
        self.primary_down = False
        self.primary_cooldown = 0.0
        self.swing_time = 0.0
        self.swing_hit_pending = False
        self.orbital_left = 0.0
        self.orbital_volley_in = 0.0
        self.events.append({
            "type": "character_changed",
            "character": self.character,
            "name": CHARACTER_NAMES[self.character],
        })
        return self.character

    def character_name(self):
        return CHARACTER_NAMES[self.character]

    def set_primary(self, pressed):
        """Attack hold state; newbie shoots and networm swings per press.

        The other imported cores accept the button update without inventing
        attacks while their skills are still undecided.
        """
        pressed = bool(pressed)
        if pressed and not self.primary_down:
            if self.character == CHARACTER_NEWBIE:
                # Fire on the press frame without waiting for the interval timer.
                self.primary_cooldown = 0.0
            elif self.character == CHARACTER_NETWORM:
                if self.primary_cooldown <= 0.0 and self.swing_time <= 0.0:
                    self._begin_swing()
        self.primary_down = pressed
        return True

    def _begin_swing(self):
        self.swing_time = SWORD_SWING_TIME
        self.swing_hit_pending = True
        self.primary_cooldown = PRIMARY_INTERVAL[CHARACTER_NETWORM]
        self._swing_serial += 1
        self.events.append({
            "type": "sword_swing",
            "serial": self._swing_serial,
            "duration": SWORD_SWING_TIME,
        })

    def ready_skill(self):
        return self.skill_cooldown <= 0.0

    def activate_skill(self):
        """Start the selected character's advanced skill once."""
        if self.skill_cooldown > 0.0:
            return False
        if self.character == CHARACTER_NEWBIE:
            if self.orbital_left > 0.0:
                return False
            self.orbital_left = ORBITAL_DURATION
            self.orbital_volley_in = 0.0
            self.orbital_angle = 0.0
            self.orbital_volleys = 0
            self.skill_cooldown = ORBITAL_SKILL_COOLDOWN
            self.events.append({
                "type": "orbital_start",
                "count": ORBITAL_GUN_COUNT,
                "radius": ORBITAL_RADIUS,
                "height": ORBITAL_HEIGHT,
            })
            return True
        if self.character == CHARACTER_NETWORM:
            self.skill_cooldown = HOOK_COOLDOWN
            self.events.append({"type": "hook_request"})
            return True
        # Other cores only have imported models; their skills are undecided.
        return False

    def hook_failed(self):
        """Allow a quick retry after the hook ray missed."""
        if self.character == CHARACTER_NETWORM:
            self.skill_cooldown = min(self.skill_cooldown, HOOK_FAIL_COOLDOWN)

    def start_dash(self, flying, grounded, current_speed):
        """Begin a ground/air dash or the bullet-shaped flight dash."""
        if self.dash_kind is not None or self.dash_cooldown > 0.0:
            return None
        if flying:
            kind = "flight_dash"
            duration = FLIGHT_DASH_DURATION
            start_speed = max(float(current_speed), FLIGHT_DASH_START_SPEED)
        elif grounded:
            kind = "ground_dash"
            duration = GROUND_DASH_DURATION
            start_speed = GROUND_DASH_SPEED
        else:
            kind = "air_dash"
            duration = AIR_DASH_DURATION
            start_speed = AIR_DASH_SPEED
        self.dash_kind = kind
        self.dash_elapsed = 0.0
        self.dash_duration = duration
        self.dash_start_speed = start_speed
        self.dash_cooldown = duration + DASH_COOLDOWN
        self.events.append({
            "type": "sonic_boom",
            "flight": kind == "flight_dash",
            "kind": kind,
        })
        return {
            "kind": kind,
            "duration": duration,
            "flight": kind == "flight_dash",
        }

    def flight_dash_speed(self, elapsed):
        """Huge initial acceleration, then a constant cruise speed."""
        elapsed = max(0.0, float(elapsed))
        accelerated = (self.dash_start_speed
                       + FLIGHT_DASH_ACCELERATION * elapsed)
        return min(FLIGHT_DASH_CRUISE_SPEED, accelerated)

    def step_dash(self, dt):
        """Advance dash timing and return (kind, speed) or (None, 0)."""
        if self.dash_kind is None:
            return None, 0.0
        kind = self.dash_kind
        self.dash_elapsed += max(0.0, float(dt))
        elapsed = min(self.dash_elapsed, self.dash_duration)
        if kind == "flight_dash":
            speed = self.flight_dash_speed(elapsed)
        else:
            speed = self.dash_start_speed
        if self.dash_elapsed >= self.dash_duration:
            self.dash_kind = None
            self.events.append({"type": "dash_end", "kind": kind})
        return kind, speed

    def setup_targets(self, positions):
        """Place the three lobby practice cores that can be hooked back."""
        self.targets[:] = []
        for index, position in enumerate(positions):
            home = tuple(float(value) for value in position)
            self.targets.append({
                "id": index,
                "position": home,
                "home": home,
                "radius": TARGET_RADIUS,
                "state": "idle",
                "timer": 0.0,
            })

    def live_targets(self):
        return [target for target in self.targets
                if target["state"] == "idle"]

    def tick_targets(self, dt, hand_position):
        """Reel a hooked object toward the hand and respawn it later."""
        dt = max(0.0, float(dt))
        for target in self.targets:
            if target["state"] == "hooked":
                px, py, pz = target["position"]
                hx, hy, hz = hand_position
                dx, dy, dz = hx - px, hy - py, hz - pz
                distance = (dx * dx + dy * dy + dz * dz) ** 0.5
                step = TARGET_REEL_SPEED * dt
                if distance <= max(TARGET_RADIUS, step):
                    target["state"] = "cooldown"
                    target["timer"] = TARGET_RETURN_TIME
                    target["position"] = (hx, hy, hz)
                    self.events.append({
                        "type": "target_returned",
                        "id": target["id"],
                    })
                else:
                    target["position"] = (
                        px + dx / distance * step,
                        py + dy / distance * step,
                        pz + dz / distance * step,
                    )
            elif target["state"] == "cooldown":
                target["timer"] -= dt
                if target["timer"] <= 0.0:
                    target["state"] = "idle"
                    target["position"] = target["home"]
                    self.events.append({
                        "type": "target_respawn",
                        "id": target["id"],
                    })

    def orbital_positions(self):
        """Return (angle, x, z) for each orbiting Midnight Party gun."""
        import math
        result = []
        for index in range(ORBITAL_GUN_COUNT):
            angle = self.orbital_angle + index * (2.0 * math.pi
                                                  / ORBITAL_GUN_COUNT)
            result.append((angle, ORBITAL_RADIUS * math.cos(angle),
                           ORBITAL_RADIUS * math.sin(angle)))
        return result

    def tick(self, dt):
        """Advance independent timers and queue this frame's action events."""
        dt = max(0.0, min(float(dt), 0.1))
        for name in ("dash_cooldown", "primary_cooldown", "skill_cooldown",
                     "hook_cooldown"):
            value = getattr(self, name)
            if value > 0.0:
                setattr(self, name, max(0.0, value - dt))
        if self.swing_time > 0.0:
            elapsed = SWORD_SWING_TIME - self.swing_time
            self.swing_time = max(0.0, self.swing_time - dt)
            if self.swing_hit_pending and elapsed + dt >= SWORD_HIT_TIME:
                self.swing_hit_pending = False
                self.events.append({
                    "type": "sword_hit",
                    "serial": self._swing_serial,
                })
        if self.character == CHARACTER_NEWBIE and self.primary_down:
            if self.primary_cooldown <= 0.0:
                self.primary_cooldown = PRIMARY_INTERVAL[CHARACTER_NEWBIE]
                self.events.append({
                    "type": "primary_shot",
                    "weapon": "midnight_party",
                })
        if self.character == CHARACTER_NEWBIE and self.orbital_left > 0.0:
            self.orbital_angle = (self.orbital_angle + 1.6 * dt) % (
                2.0 * 3.141592653589793)
            self.orbital_left = max(0.0, self.orbital_left - dt)
            self.orbital_volley_in -= dt
            if self.orbital_volley_in <= 0.0:
                self.orbital_volley_in = ORBITAL_VOLLEY_INTERVAL
                self.orbital_volleys += 1
                self.events.append({
                    "type": "orbital_volley",
                    "index": self.orbital_volleys,
                    "count": ORBITAL_GUN_COUNT,
                    "phase": self.orbital_angle,
                })
            if self.orbital_left <= 0.0:
                self.events.append({"type": "orbital_end"})
        self._age_effects(dt)

    def _age_effects(self, dt):
        alive = []
        for effect in self.effects:
            effect["age"] = effect.get("age", 0.0) + dt
            if effect["age"] < effect.get("life", 0.3):
                alive.append(effect)
        self.effects[:] = alive

    def add_effect(self, effect):
        item = dict(effect)
        item.setdefault("age", 0.0)
        item.setdefault("life", 0.3)
        self.effects.append(item)
        return item

    def drain_events(self):
        events = list(self.events)
        self.events[:] = []
        return events


def melee_targets(origin, direction, targets, reach=SWORD_REACH):
    """Select hookable targets inside the sword's forward cone."""
    import math
    ox, oy, oz = origin
    dx, dy, dz = direction
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length <= 0.0:
        return []
    dx, dy, dz = dx / length, dy / length, dz / length
    hits = []
    for target in targets:
        tx, ty, tz = target["position"]
        vx, vy, vz = tx - ox, ty - oy, tz - oz
        distance = math.sqrt(vx * vx + vy * vy + vz * vz)
        radius = float(target.get("radius", 0.0))
        if distance > reach + radius or distance <= 0.0:
            continue
        if distance <= radius:
            hits.append(target)
            continue
        cosine = (vx * dx + vy * dy + vz * dz) / distance
        if cosine >= SWORD_ARC_COS:
            hits.append(target)
    return hits


def hook_target(origin, direction, targets, max_range=HOOK_RANGE):
    """Return the nearest hookable object inside the narrow aim cone."""
    import math
    ox, oy, oz = origin
    dx, dy, dz = direction
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length <= 0.0:
        return None
    dx, dy, dz = dx / length, dy / length, dz / length
    best, best_distance = None, max_range
    for target in targets:
        tx, ty, tz = target["position"]
        vx, vy, vz = tx - ox, ty - oy, tz - oz
        along = vx * dx + vy * dy + vz * dz
        if along <= 0.0 or along > best_distance:
            continue
        closest_x = vx - along * dx
        closest_y = vy - along * dy
        closest_z = vz - along * dz
        radius = float(target.get("radius", 16.0))
        if (closest_x * closest_x + closest_y * closest_y
                + closest_z * closest_z) <= radius * radius:
            best, best_distance = target, along
    return best


def hook_ground_anchor(origin, direction, distance=320.0):
    """Ground point ahead of the player for the ground-pull hook."""
    import math
    ox, oy, oz = origin
    length = math.hypot(direction[0], direction[2])
    if length <= 0.0:
        return None
    return (ox + direction[0] / length * distance,
            oy,
            oz + direction[2] / length * distance)
