# -*- coding: utf-8 -*-
"""Shared constants and grid-space poses for the rotary extension.

Angles are radians, coordinates are blueprint grid units, and quaternions use
the [x, y, z, w] order emitted by the room's rotary runtime.
"""
from __future__ import unicode_literals

import math

CAPABILITY = "astracraft.rotary"
PROTOCOL = 1
AXIS = 61001
CONNECTOR = 61002
CARRIER = 61003
SPEED = math.pi / 2.0

BLOCKS = {
    AXIS: {"name": "转轴块", "color": (232, 173, 84),
           "ports": ((0, 0, -1), (0, 0, 1))},
    CONNECTOR: {"name": "转轴连接块", "color": (145, 168, 196),
                "ports": ((0, 0, -1), (0, 0, 1))},
    CARRIER: {"name": "转轴承载块", "color": (101, 189, 245),
              "ports": ((0, 0, -1), (0, 0, 1), (1, 0, 0),
                        (-1, 0, 0), (0, 1, 0), (0, -1, 0))},
}


def pose(initial_position, origin, axis, angle_rad):
    """Return (position, delta quaternion) from immutable initial geometry.

    ``axis`` is the unit axis in blueprint space. This is the same right-handed
    rotation used by ``RotaryRuntime::poses`` on the server. The caller must
    compose the returned delta with the block's original orientation.
    """
    offset = tuple(float(initial_position[i]) - float(origin[i]) for i in range(3))
    cross = (axis[1] * offset[2] - axis[2] * offset[1],
             axis[2] * offset[0] - axis[0] * offset[2],
             axis[0] * offset[1] - axis[1] * offset[0])
    projection = sum(axis[i] * offset[i] for i in range(3))
    sine, cosine = math.sin(angle_rad), math.cos(angle_rad)
    position = tuple(float(origin[i]) + offset[i] * cosine + cross[i] * sine
                     + axis[i] * projection * (1.0 - cosine) for i in range(3))
    half_sine = math.sin(angle_rad / 2.0)
    rotation = tuple(axis[i] * half_sine for i in range(3)) + (math.cos(angle_rad / 2.0),)
    return position, rotation


def compose_rotation(delta, initial):
    """Compose two xyzw quaternions, applying the initial orientation first."""
    x, y, z, w = delta
    a, b, c, d = initial
    return (w*a + x*d + y*c - z*b,
            w*b - x*c + y*d + z*a,
            w*c + x*b - y*a + z*d,
            w*d - x*a - y*b - z*c)


def install(namespace):
    """Install editor integration from the existing local bootstrap."""
    import local_rotary_editor
    return local_rotary_editor.install(namespace)
