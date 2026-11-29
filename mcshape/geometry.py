"""Solid shapes in block coordinates: x east, y up, z south. Block (x, y, z) fills [x, x+1) on each axis.

A shape answers "is this point inside?" and knows its bounding box, so shapes combine freely:

    tower = cylinder((8, 8), 6, 0, 20) - cylinder((8, 8), 5, 0, 20)
    tower = tower - arch(x0=6, x1=10, y0=0, spring=3, z0=0, z1=4)
    roof = cone((8, 8), 7, 20, 29)

These are geometric primitives, not building templates: every structure is composed from scratch.
"""
from __future__ import annotations

import math


class Shape:
    def __init__(self, inside, lo, hi):
        self.inside = inside
        self.lo = tuple(lo)
        self.hi = tuple(hi)

    def contains(self, x, y, z) -> bool:
        lo, hi = self.lo, self.hi
        return lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] and lo[2] <= z <= hi[2] and self.inside(x, y, z)

    def __or__(self, other):
        return Shape(lambda x, y, z: self.contains(x, y, z) or other.contains(x, y, z),
                     map(min, self.lo, other.lo), map(max, self.hi, other.hi))

    def __sub__(self, other):
        return Shape(lambda x, y, z: self.contains(x, y, z) and not other.contains(x, y, z), self.lo, self.hi)

    def __and__(self, other):
        return Shape(lambda x, y, z: self.contains(x, y, z) and other.contains(x, y, z),
                     map(max, self.lo, other.lo), map(min, self.hi, other.hi))

    def move(self, dx=0.0, dy=0.0, dz=0.0):
        return Shape(lambda x, y, z: self.contains(x - dx, y - dy, z - dz),
                     (self.lo[0] + dx, self.lo[1] + dy, self.lo[2] + dz),
                     (self.hi[0] + dx, self.hi[1] + dy, self.hi[2] + dz))

    def mirror_x(self, plane):
        """Mirrored across the plane x = plane."""
        return Shape(lambda x, y, z: self.contains(2 * plane - x, y, z),
                     (2 * plane - self.hi[0], self.lo[1], self.lo[2]), (2 * plane - self.lo[0], self.hi[1], self.hi[2]))

    def mirror_z(self, plane):
        return Shape(lambda x, y, z: self.contains(x, y, 2 * plane - z),
                     (self.lo[0], self.lo[1], 2 * plane - self.hi[2]), (self.hi[0], self.hi[1], 2 * plane - self.lo[2]))

    def repeat(self, count, dx=0.0, dy=0.0, dz=0.0):
        """count copies, each one step further: window bays, columns, crenels."""
        out = self
        for i in range(1, count):
            out = out | self.move(dx * i, dy * i, dz * i)
        return out


def box(x0, y0, z0, x1, y1, z1) -> Shape:
    """The solid between two corners given as coordinates, so box(0,0,0, 3,1,1) is 3 blocks long."""
    return Shape(lambda x, y, z: True, (min(x0, x1), min(y0, y1), min(z0, z1)), (max(x0, x1), max(y0, y1), max(z0, z1)))


def ellipsoid(center, radii) -> Shape:
    cx, cy, cz = center
    rx, ry, rz = radii
    return Shape(lambda x, y, z: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 + ((z - cz) / rz) ** 2 <= 1.0,
                 (cx - rx, cy - ry, cz - rz), (cx + rx, cy + ry, cz + rz))


def sphere(center, radius) -> Shape:
    return ellipsoid(center, (radius, radius, radius))


def dome(center, radius, height=None, thickness=None) -> Shape:
    """The upper half of an ellipsoid standing on center; with a thickness it is hollow."""
    cx, cy, cz = center
    height = radius if height is None else height
    outer = ellipsoid(center, (radius, height, radius)) & box(cx - radius, cy, cz - radius, cx + radius, cy + height, cz + radius)
    if thickness is None:
        return outer
    return outer - ellipsoid(center, (radius - thickness, height - thickness, radius - thickness))


def cylinder(center_xz, radius, y0, y1) -> Shape:
    cx, cz = center_xz
    return Shape(lambda x, y, z: (x - cx) ** 2 + (z - cz) ** 2 <= radius ** 2,
                 (cx - radius, y0, cz - radius), (cx + radius, y1, cz + radius))


def cone(center_xz, radius, y0, y1) -> Shape:
    cx, cz = center_xz
    return Shape(lambda x, y, z: math.hypot(x - cx, z - cz) <= radius * (y1 - y) / (y1 - y0),
                 (cx - radius, y0, cz - radius), (cx + radius, y1, cz + radius))


def prism(points_xz, y0, y1) -> Shape:
    """A floor plan polygon pulled up from y0 to y1."""
    pts = [(float(x), float(z)) for x, z in points_xz]

    def inside(x, y, z):
        hit = False
        for (ax, az), (bx, bz) in zip(pts, pts[1:] + pts[:1]):
            if (az > z) != (bz > z) and x < ax + (z - az) / (bz - az) * (bx - ax):
                hit = not hit
        return hit

    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    return Shape(inside, (min(xs), y0, min(zs)), (max(xs), y1, max(zs)))


def arch(x0, x1, y0, spring, z0, z1, pointed=0.0, rise=None, axis="z") -> Shape:
    """An arched opening: straight sides from y0 up to `spring`, then a round or pointed head.

    The opening spans x0..x1 and goes through z0..z1; axis="x" swaps those two directions.
    pointed 0 is a round (or elliptical) head, 1 a strongly pointed one. rise is the head height
    (default half the width).
    """
    half = (x1 - x0) / 2.0
    mid = x0 + half
    rise = half if rise is None else rise

    def inside(x, y, z):
        across = (z if axis == "x" else x)
        d = abs(across - mid) / half
        if d > 1:
            return False
        if y <= spring:
            return True
        # Blend between an elliptical head and a straight-sided (gothic) one.
        limit = (1 - pointed) * math.sqrt(1 - d * d) + pointed * (1 - d ** 1.6)
        return y - spring <= rise * limit

    if axis == "x":
        return Shape(inside, (z0, y0, x0), (z1, spring + rise, x1))
    return Shape(inside, (x0, y0, z0), (x1, spring + rise, z1))


def _roof_top(y, inward, slope):
    """Height of a roof surface `inward` blocks from the eave. Pitches of a half or less are laid in
    level courses on half block heights, which gives clean slabs; steeper ones slope smoothly."""
    if slope <= 0.5:
        course = math.floor(max(inward, 0.0)) + 1
        return y + max(0.5, math.floor(course * slope * 2) / 2)
    return y + slope * inward + 1.0


def gable_roof(x0, z0, x1, z1, y, slope=1.0, ridge="x", thickness=1.0) -> Shape:
    """Two slopes rising from the eaves at height y. slope is blocks up per block in: 1.0 gives
    stairs, 0.5 (with thickness 0.5) alternating slabs. ridge="x" runs the ridge east-west.
    thickness=None fills the attic."""
    def inside(x, py, z):
        top = _roof_top(y, min(z - z0, z1 - z) if ridge == "x" else min(x - x0, x1 - x), slope)
        return py <= top and (thickness is None or py > top - thickness)

    span = (z1 - z0) if ridge == "x" else (x1 - x0)
    return Shape(inside, (x0, y, z0), (x1, y + slope * span / 2 + 1.0, z1))


def hip_roof(x0, z0, x1, z1, y, slope=1.0, thickness=1.0) -> Shape:
    """Slopes on all four sides; on a square it is a pyramid."""
    def inside(x, py, z):
        top = _roof_top(y, min(x - x0, x1 - x, z - z0, z1 - z), slope)
        return py <= top and (thickness is None or py > top - thickness)

    return Shape(inside, (x0, y, z0), (x1, y + slope * min(x1 - x0, z1 - z0) / 2 + 1.0, z1))
