"""STEP (ISO 10303-21, the AP203, AP214 and AP242 schemas) -> Scene: the solids and surface models
of a CAD file, as triangle meshes.

A STEP solid is a boundary representation: shells of faces, each face a piece of a surface cut
out by loops of edges, each edge a piece of a curve between two points. This follows that chain
(step21.py reads the text, stepgeom.py holds the curves and surfaces, stepmesh.py makes the
triangles) and places every solid where the file's assembly structure puts it. Written from the
standard's own definitions and the CAx-IF recommended practices.

Triangles follow the true surfaces as closely as the detail asked for: "coarse", "normal" or
"fine" (the same levels, and about the same closeness, as Latheport's CAD settings). Lengths come
out in the scene's meters whatever the file's unit. An entity this reader doesn't know is
refused by name, never skipped.
"""

from __future__ import annotations

import os

import numpy as np

from . import step21
from .scene import DAMAGED, MAX_NODES, Budget, Mesh, MeshportError, Node, Scene
from .step21 import Ref, Typed
from .stepgeom import (
    BSplineCurve,
    BSplineSurface,
    Composite,
    Cone,
    Conic,
    Cylinder,
    Extrusion,
    Hyperbola,
    Line,
    Offset,
    Parabola,
    Plane,
    Quality,
    Revolution,
    Sphere,
    Torus,
    expand_knots,
    frame,
    implied_knots,
)
from .stepmesh import Mesher

# the detail setting: (largest triangle as a share of the part's size, least segments per circle)
DETAIL = {"coarse": (20, 12), "normal": (50, 24), "fine": (150, 48)}
# How far a triangle may stand off the true surface, as a share of the part's size. gmsh at the same
# detail comes this close on a part's largest curves at "fine" and nowhere near it at the other two:
# "normal" is what keeps every part's volume within 0.1%, "coarse" what keeps it within 0.1% or as
# close as gmsh's coarse on each of the parts this was measured on.
GAP = {"coarse": 1 / 4000, "normal": 1 / 10000, "fine": 1 / 45000}
MAX_POINTS = 30_000_000     # mesh points one file may make
MAX_TRIANGLES = 30_000_000
MAX_DEPTH = 32              # assemblies inside assemblies, curves that stand for other curves

_PREFIX = {"EXA": 1e18, "PETA": 1e15, "TERA": 1e12, "GIGA": 1e9, "MEGA": 1e6, "KILO": 1e3, "HECTO": 1e2, "DECA": 1e1,
           "DECI": 1e-1, "CENTI": 1e-2, "MILLI": 1e-3, "MICRO": 1e-6, "NANO": 1e-9, "PICO": 1e-12, "FEMTO": 1e-15, "ATTO": 1e-18}
_SOLIDS = ("MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS", "FACETED_BREP", "TESSELLATED_SOLID", "SHELL_BASED_SURFACE_MODEL",
           "TESSELLATED_SHELL")  # what a file may hold as its shape: the first kind found here is the one read
_TRIANGLES = ("TESSELLATED_SOLID", "TESSELLATED_SHELL")
# shapes a representation can hold that this reader has no triangles for
_UNREAD = ("CSG_SOLID", "BOOLEAN_RESULT", "EXTRUDED_AREA_SOLID", "REVOLVED_AREA_SOLID", "SWEPT_DISK_SOLID",
           "SOLID_REPLICA", "BLOCK", "SPHERE", "TORUS", "RIGHT_CIRCULAR_CYLINDER", "RIGHT_CIRCULAR_CONE", "HALF_SPACE_SOLID",
           "FACE_BASED_SURFACE_MODEL", "EXTRUDED_FACE_SOLID", "REVOLVED_FACE_SOLID")
_IMPLIED = {"QUASI_UNIFORM": "QUASI", "BEZIER": "BEZIER", "UNIFORM": "UNIFORM"}
_UP = np.array([[1.0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]])  # CAD's Z up -> the scene's Y up


def _unread(name: str) -> MeshportError:
    return MeshportError(f"This STEP file uses {name or 'an entity'}, which meshport can't read yet")


def _is_spline(name: str, family: str) -> bool:
    return name in ("B_SPLINE_" + family, f"B_SPLINE_{family}_WITH_KNOTS") or (
        name.endswith("_" + family) and name[:-len(family) - 1] in _IMPLIED)


def read(data: bytes, base_dir: str | os.PathLike | None = None, detail: str = "normal") -> Scene:
    if detail not in DETAIL:
        raise MeshportError(f"Detail is one of {', '.join(DETAIL)}, not {detail!r}")
    try:
        with np.errstate(all="ignore"):
            return _Reader(data, detail).scene()
    except DAMAGED as e:
        raise MeshportError(f"This STEP file is damaged ({type(e).__name__}: {e})") from e


class _Reader:
    def __init__(self, data: bytes, detail: str):
        self.f = step21.File(data)
        self.share, self.steps = DETAIL[detail]
        self.gap = GAP[detail]
        self.cache: dict = {}
        self.angle = 1.0
        self.budget = Budget(MAX_POINTS, f"This STEP file makes too much geometry (over {MAX_POINTS:,} points); it may be "
                                         "damaged or made to stall the reader")

    # ---- values

    def _point(self, ref) -> np.ndarray:
        got = self.cache.get(ref)
        if got is None:
            inst = self.f[ref]
            if inst.name != "CARTESIAN_POINT":
                raise _unread(inst.name)
            got = np.array(inst.args[1], np.float64)
            if got.shape != (3,) or not np.isfinite(got).all():
                raise ValueError(f"#{ref} is not a point in space")
            self.cache[ref] = got
        return got

    def _direction(self, ref) -> np.ndarray | None:
        if ref is None:
            return None
        inst = self.f[ref]
        if inst.name != "DIRECTION":
            raise _unread(inst.name)
        got = np.array(inst.args[1], np.float64)
        if got.shape != (3,):
            raise ValueError(f"#{ref} is not a direction in space")
        return got

    def _placement(self, ref):
        inst = self.f[ref]
        if inst.name != "AXIS2_PLACEMENT_3D":
            raise _unread(inst.name)
        return frame(self._point(inst.args[1]), self._direction(inst.args[2]), self._direction(inst.args[3]))

    def _matrix(self, ref, scale: float) -> np.ndarray:
        o, x, y, z = self._placement(ref)
        m = np.eye(4)
        m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, o * scale
        return m

    def _vector(self, ref) -> np.ndarray:
        inst = self.f[ref]
        if inst.name != "VECTOR":
            raise _unread(inst.name)
        return self._direction(inst.args[1]) * float(inst.args[2])

    def _kind(self, inst, family: str) -> str:
        """The entity name of a simple instance, or of a complex B-spline's own kind."""
        if inst.name:
            return inst.name
        for name in inst.parts:
            if _is_spline(name, family):
                return name
        for name in inst.parts:
            if name.endswith(family) and name not in (family, "BOUNDED_" + family):
                return name
        raise _unread(" + ".join(inst.parts))

    def _spline_parts(self, inst, family: str, base_count: int):
        """(the B-spline's own values, its knot values or None, its weights or None, its kind)."""
        if inst.name:
            return inst.args[1:1 + base_count], inst.args[1 + base_count:], None, inst.name
        base = inst.parts.get("B_SPLINE_" + family)
        if base is None:
            raise _unread(" + ".join(inst.parts))
        weights = inst.parts.get("RATIONAL_B_SPLINE_" + family, [None])[0]
        for name, args in inst.parts.items():
            if _is_spline(name, family) and name != "B_SPLINE_" + family:
                return base, args, weights, name
        raise _unread("B_SPLINE_" + family + " without knots")

    def _curve(self, ref, depth: int = 0):
        """(the curve, whether it runs the way the entity does)."""
        got = self.cache.get(("curve", ref))
        if got is not None:
            return got
        if depth > MAX_DEPTH:
            raise ValueError("curves that stand for each other without end")
        inst = self.f[ref]
        name, a = self._kind(inst, "CURVE"), inst.args
        if name == "LINE":
            got = Line(self._point(a[1]), self._vector(a[2])), True
        elif name == "CIRCLE":
            got = Conic(self._placement(a[1]), a[2], a[2]), True
        elif name == "ELLIPSE":
            got = Conic(self._placement(a[1]), a[2], a[3]), True
        elif name == "HYPERBOLA":
            got = Hyperbola(self._placement(a[1]), a[2], a[3]), True
        elif name == "PARABOLA":
            got = Parabola(self._placement(a[1]), a[2]), True
        elif name in ("SURFACE_CURVE", "SEAM_CURVE", "INTERSECTION_CURVE"):
            got = self._curve(a[1], depth + 1)
        elif name == "TRIMMED_CURVE":
            curve, agree = self._curve(a[1], depth + 1)
            got = curve, agree == (a[4] == "T")
        elif name == "COMPOSITE_CURVE":
            pieces = []
            for segment in a[1]:
                seg = self.f[segment]
                if seg.name != "COMPOSITE_CURVE_SEGMENT":
                    raise _unread(seg.name)
                piece = self.f[seg.args[2]]
                curve, agree = self._curve(seg.args[2], depth + 1)
                if piece.name == "TRIMMED_CURVE":  # it runs from its first end to its second, whichever way that is on its curve
                    ends = [self._trim(curve, piece.args[2]), self._trim(curve, piece.args[3])]
                elif isinstance(curve, BSplineCurve):
                    ends = list(curve.evaluate(np.array([curve.lo, curve.hi]), wrap=False))
                else:
                    raise _unread(f"{self._kind(piece, 'CURVE')} as a piece of a COMPOSITE_CURVE")
                if seg.args[1] != "T":
                    ends, agree = ends[::-1], not agree
                pieces.append((curve, ends[0], ends[1], agree))
            marks = np.array([p for _, start, end, _ in pieces for p in (start, end)])
            reach = 1e-4 * float(np.linalg.norm(marks.max(0) - marks.min(0)))
            if any(np.linalg.norm(marks[i] - marks[i + 1]) > reach for i in range(1, len(marks) - 1, 2)):
                raise ValueError(f"the pieces of composite curve #{ref} don't join end to end")
            got = Composite(pieces), True
        elif _is_spline(name, "CURVE"):
            base, rest, weights, kind = self._spline_parts(inst, "CURVE", 5)
            degree = int(base[0])
            points = np.array([self._point(p) for p in base[1]])
            if kind == "B_SPLINE_CURVE_WITH_KNOTS":
                knots = expand_knots(rest[1], rest[0], len(points), degree)
            elif kind.split("_CURVE")[0] in _IMPLIED:
                knots = implied_knots(_IMPLIED[kind.split("_CURVE")[0]], len(points), degree)
            else:
                raise _unread(kind)
            got = BSplineCurve(degree, points, knots, weights), True
        else:
            raise _unread(name)
        self.cache["curve", ref] = got
        return got

    def _trim(self, curve, ends) -> np.ndarray:
        """Where a trimmed curve starts or ends: the point given, or the point at the parameter given."""
        for end in ends:
            if isinstance(end, Ref):
                return self._point(end)
        for end in ends:
            if isinstance(end, Typed) and end[0] == "PARAMETER_VALUE" and not isinstance(curve, Composite):
                t = float(end[1][0]) * (self.angle if isinstance(curve, Conic) else 1.0)
                return curve.evaluate(np.array([t]))[0]
        raise ValueError("a trimmed curve without ends")

    def _swept(self, ref):
        """The curve a surface is swept from: one curve, not pieces."""
        curve = self._curve(ref)[0]
        if isinstance(curve, Composite):
            raise _unread("a COMPOSITE_CURVE swept into a surface")
        return curve

    def _surface(self, ref, depth: int = 0):
        got = self.cache.get(("surface", ref))
        if got is not None:
            return got
        if depth > MAX_DEPTH:
            raise ValueError("surfaces that stand for each other without end")
        inst = self.f[ref]
        name, a = self._kind(inst, "SURFACE"), inst.args
        if name == "PLANE":
            got = Plane(self._placement(a[1]))
        elif name == "CYLINDRICAL_SURFACE":
            got = Cylinder(self._placement(a[1]), a[2])
        elif name == "CONICAL_SURFACE":
            got = Cone(self._placement(a[1]), a[2], float(a[3]) * self.angle)
        elif name == "SPHERICAL_SURFACE":
            got = Sphere(self._placement(a[1]), a[2])
        elif name == "TOROIDAL_SURFACE":
            got = Torus(self._placement(a[1]), a[2], a[3])
        elif name == "SURFACE_OF_REVOLUTION":
            axis = self.f[a[2]]
            if axis.name != "AXIS1_PLACEMENT":
                raise _unread(axis.name)
            turn = self._direction(axis.args[2])
            curve = self._swept(a[1])
            try:
                got = Revolution(curve, self._point(axis.args[1]), [0.0, 0.0, 1.0] if turn is None else turn)
            except ValueError:
                if not isinstance(curve, (Hyperbola, Parabola)):
                    raise
                raise _unread(f"a {type(curve).__name__.upper()} turned about an axis outside its plane") from None
        elif name == "SURFACE_OF_LINEAR_EXTRUSION":
            got = Extrusion(self._swept(a[1]), self._vector(a[2]))
        elif name == "RECTANGULAR_TRIMMED_SURFACE":
            got = self._surface(a[1], depth + 1)
        elif name == "OFFSET_SURFACE":
            got = Offset(self._surface(a[1], depth + 1), float(a[2]))
        elif _is_spline(name, "SURFACE"):
            base, rest, weights, kind = self._spline_parts(inst, "SURFACE", 7)
            pu, pv = int(base[0]), int(base[1])
            points = np.array([[self._point(p) for p in row] for row in base[2]])
            if points.ndim != 3:
                raise ValueError("a B-spline surface whose control points aren't a grid")
            if kind == "B_SPLINE_SURFACE_WITH_KNOTS":
                ku = expand_knots(rest[2], rest[0], points.shape[0], pu)
                kv = expand_knots(rest[3], rest[1], points.shape[1], pv)
            elif kind.split("_SURFACE")[0] in _IMPLIED:
                ku = implied_knots(_IMPLIED[kind.split("_SURFACE")[0]], points.shape[0], pu)
                kv = implied_knots(_IMPLIED[kind.split("_SURFACE")[0]], points.shape[1], pv)
            else:
                raise _unread(kind)
            got = BSplineSurface(pu, pv, points, ku, kv, weights)
        else:
            raise _unread(name)
        self.cache["surface", ref] = got
        return got

    # ---- units

    def _unit(self, ref, depth: int = 0) -> tuple[float, str]:
        """(how many base units, which base unit) one of this unit is."""
        inst = self.f[ref]
        si = inst.parts.get("SI_UNIT")
        if si:
            return _PREFIX.get(si[-2], 1.0), str(si[-1])
        based = inst.parts.get("CONVERSION_BASED_UNIT")
        if based and depth < MAX_DEPTH:
            for args in self.f[based[-1]].parts.values():
                if len(args) == 2 and isinstance(args[1], Ref):
                    value = args[0][1][0] if isinstance(args[0], Typed) else args[0]
                    factor, base = self._unit(args[1], depth + 1)
                    return float(value) * factor, base
        raise ValueError(f"#{ref} is not a unit meshport knows")

    def _units(self, context) -> tuple[float, float]:
        """(millimetres per length unit, radians per angle unit) of a representation's context."""
        length, angle = 1.0, 1.0
        units = self.f[context].parts.get("GLOBAL_UNIT_ASSIGNED_CONTEXT") if isinstance(context, Ref) else None
        for ref in (units[0] if units else []):
            try:
                factor, base = self._unit(ref)
            except ValueError:
                continue  # solid angles and the like
            if base == "METRE":
                length = factor * 1000
            elif base == "RADIAN":
                angle = factor
        if not (length > 0 and angle > 0 and np.isfinite(length) and np.isfinite(angle)):
            raise ValueError("units without size")
        return length, angle

    # ---- where the solids are: representations, and how they sit in each other

    def _structure(self):
        """(solids as (item, representation), the placements of each representation in the whole)."""
        f = self.f
        reps: dict[int, tuple[list, object]] = {}
        for name in list(f.by_name):
            if name.endswith("SHAPE_REPRESENTATION"):
                for ref in f.by_name[name]:
                    a = f[ref].args
                    if len(a) >= 3 and isinstance(a[1], list):
                        reps[ref] = (a[1], a[2])
        for ref in dict.fromkeys(f.named("SHAPE_REPRESENTATION", "REPRESENTATION")):
            a = f[ref].parts.get("REPRESENTATION")
            if a and len(a) >= 3 and isinstance(a[1], list):
                reps.setdefault(ref, (a[1], a[2]))
        scale = {ref: self._units(ctx) for ref, (_, ctx) in reps.items()}
        group = {ref: ref for ref in reps}  # representations in the same space, joined

        def find(r):
            while group[r] != r:
                group[r] = group[group[r]]
                r = group[r]
            return r

        links = []  # (child, parent, matrix)
        for ref in dict.fromkeys(f.named("SHAPE_REPRESENTATION_RELATIONSHIP", "REPRESENTATION_RELATIONSHIP")):
            inst = f[ref]
            a = inst.args if inst.name else inst.parts.get("REPRESENTATION_RELATIONSHIP")
            if not a or len(a) < 4 or a[2] not in reps or a[3] not in reps:
                continue
            moved = inst.parts.get("REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION")
            if not moved:
                group[find(a[2])] = find(a[3])
                continue
            op = f[moved[0]]
            if op.name != "ITEM_DEFINED_TRANSFORMATION":
                raise _unread(op.name)
            child, parent = self._which_is_part(ref, a[2], a[3])
            first, second = (op.args[2], op.args[3]) if child == a[2] else (op.args[3], op.args[2])
            links.append((child, parent, self._matrix(second, scale[parent][0])
                          @ np.linalg.inv(self._matrix(first, scale[child][0]))))
        solids, unread = [], set()
        for ref, (items, _) in reps.items():
            for item in items:
                if not isinstance(item, Ref) or item not in f.raw:
                    continue
                inst = f[item]
                if inst.name in _SOLIDS:
                    solids.append((item, ref))
                elif inst.name in _UNREAD:
                    unread.add(inst.name)
                elif inst.name == "MAPPED_ITEM":
                    source = f[inst.args[1]]
                    if source.name != "REPRESENTATION_MAP" or source.args[1] not in reps:
                        continue
                    child = source.args[1]
                    if f[inst.args[2]].name != "AXIS2_PLACEMENT_3D" or f[source.args[0]].name != "AXIS2_PLACEMENT_3D":
                        continue  # a camera's view of the shape, for a drawing: not a place in the assembly
                    links.append((child, ref, self._matrix(inst.args[2], scale[ref][0])
                                  @ np.linalg.inv(self._matrix(source.args[0], scale[child][0]))))
        if not solids:
            for name in _UNREAD:
                if f.named(name):
                    unread.add(name)
            if unread:
                raise _unread(min(unread))
            raise MeshportError("This STEP file has no solids or surfaces in it")
        parents: dict[int, list] = {}
        for child, parent, m in links:
            if find(child) != find(parent):
                parents.setdefault(find(child), []).append((find(parent), m))
        # the shapes of products: a solid counts where a chain of links leads up to one of them, so the
        # copies a file keeps for drawings and notes are not meshed a second time
        owned = set()
        for ref in f.by_name.get("SHAPE_DEFINITION_REPRESENTATION", []):
            a = f[ref].args
            shape = f[a[0]] if len(a) >= 2 and isinstance(a[0], Ref) and a[0] in f.raw else None
            if shape is not None and shape.name == "PRODUCT_DEFINITION_SHAPE" and a[1] in reps \
                    and isinstance(shape.args[2], Ref) and f[shape.args[2]].name.startswith("PRODUCT_DEFINITION"):
                owned.add(find(a[1]))
        placed: dict[int, list] = {}
        nodes = Budget(MAX_NODES, f"This STEP file places too many parts (over {MAX_NODES:,}); it may be damaged")

        def placements(g, anywhere, above=()):
            if (g, anywhere) in placed:
                return placed[g, anywhere]
            if g in above or len(above) > MAX_DEPTH:
                raise ValueError("an assembly that holds itself")
            if g not in parents:
                out = [np.eye(4)] if anywhere or g in owned else []
            else:
                out = [w @ m for p, m in parents[g] for w in placements(p, anywhere, (*above, g))]
                if not out and g in owned:
                    out = [np.eye(4)]
            nodes.spend(len(out))
            placed[g, anywhere] = out
            return out

        for anywhere in (False, True):  # a file that ties no solid to a product: every solid where it stands
            found: dict[int, tuple] = {}
            for item, ref in solids:
                seen = found.setdefault(item, ({}, scale[ref]))[0]
                for m in placements(find(ref), anywhere):
                    seen.setdefault(tuple(np.round(m, 9).ravel()), m)
            if any(seen for seen, _ in found.values()):
                break
        out = [(item, list(seen.values()), units) for item, (seen, units) in found.items() if seen]
        # Solids before surfaces, exact shapes before triangles: loose surfaces next to solids are
        # construction and datum geometry, not the part (gmsh, which takes only the solids of such a
        # file, leaves them out as well), and triangles next to a solid are the same shape again.
        ranks = [(0 if name in _SOLIDS[:3] else _SOLIDS.index(name)) for name in (f[item].name for item, _, _ in out)]
        return [row for row, rank in zip(out, ranks) if rank == min(ranks)]

    def _which_is_part(self, relationship, first, second):
        """Of the two representations an assembly link joins, (the part's, the assembly's)."""
        f = self.f
        if "by_rep" not in self.cache:
            owner, by_link = {}, {}
            for ref in f.by_name.get("SHAPE_DEFINITION_REPRESENTATION", []):
                a = f[ref].args
                shape = f[a[0]]
                if shape.name == "PRODUCT_DEFINITION_SHAPE":
                    owner[a[1]] = shape.args[2]
            for ref in f.by_name.get("CONTEXT_DEPENDENT_SHAPE_REPRESENTATION", []):
                a = f[ref].args
                usage = f[f[a[1]].args[2]]
                if usage.name == "NEXT_ASSEMBLY_USAGE_OCCURRENCE":
                    by_link[a[0]] = usage.args[4]  # the product definition of the part
            self.cache["by_rep"] = owner, by_link
        owner, by_link = self.cache["by_rep"]
        part = by_link.get(relationship)
        if part is not None and owner.get(second) == part and owner.get(first) != part:
            return second, first
        return first, second

    # ---- one solid: its faces, loops and edges

    def _faces(self, ref, flip: bool = False, depth: int = 0) -> list:
        """(face values, turned inside out) for every face of a shell."""
        inst = self.f[ref]
        if inst.name in ("ORIENTED_CLOSED_SHELL", "ORIENTED_OPEN_SHELL") and depth < MAX_DEPTH:
            return self._faces(inst.args[-2], flip != (inst.args[-1] != "T"), depth + 1)
        if inst.name not in ("CLOSED_SHELL", "OPEN_SHELL"):
            raise _unread(inst.name)
        out = []
        for face in inst.args[1]:
            fi, turned = self.f[face], flip
            if fi.name == "ORIENTED_FACE":
                fi, turned = self.f[fi.args[-2]], flip != (fi.args[-1] != "T")
            if fi.name not in ("ADVANCED_FACE", "FACE_SURFACE"):
                raise _unread(fi.name)
            out.append((fi.args, turned))
        return out

    def _solid(self, ref) -> list:
        inst = self.f[ref]
        if inst.name == "SHELL_BASED_SURFACE_MODEL":
            shells = list(inst.args[1])
        else:
            shells = [inst.args[1]] + (list(inst.args[2]) if inst.name == "BREP_WITH_VOIDS" else [])
        return [face for shell in shells for face in self._faces(shell)]

    def _topology(self, faces: list):
        """Every face as (surface, turned, loops of (edge, forward), loose vertices), and the box
        around the solid, from its corner points and from what closes without any."""
        f, out, corners, boxes = self.f, [], set(), []
        for (_, bounds, geometry, same), turned in faces:
            surface = self._surface(geometry)
            loops, loose = [], []
            for bound in bounds:
                b = f[bound]
                if b.name not in ("FACE_BOUND", "FACE_OUTER_BOUND"):
                    raise _unread(b.name)
                loop = f[b.args[1]]
                if loop.name == "VERTEX_LOOP":
                    loose.append(loop.args[1])
                    corners.add(loop.args[1])
                    continue
                if loop.name == "POLY_LOOP":  # a faceted solid: the corners themselves, straight edges between
                    points = list(loop.args[1]) if b.args[2] == "T" else list(loop.args[1])[::-1]
                    for point in points:
                        boxes.append(self._point(point)[None])
                    loops.append(("points", points))
                    continue
                if loop.name != "EDGE_LOOP":
                    raise _unread(loop.name)
                edges = []
                for oriented in loop.args[1]:
                    o = f[oriented]
                    if o.name != "ORIENTED_EDGE":
                        raise _unread(o.name)
                    edge = f[o.args[3]]
                    if edge.name != "EDGE_CURVE":
                        raise _unread(edge.name)
                    edges.append((o.args[3], o.args[4] == "T"))
                    corners.update(edge.args[1:3])
                    if edge.args[1] == edge.args[2]:
                        boxes.append(self._curve(edge.args[3])[0].box())
                if b.args[2] != "T":
                    edges = [(e, not forward) for e, forward in reversed(edges)]
                loops.append(edges)
            if not loops:
                boxes.append(surface.box())
            out.append((surface, turned != (same != "T"), loops, loose, same == "T"))
        points = [self._vertex_point(v) for v in corners]
        boxes = [b for b in boxes if len(b)] + ([np.array(points)] if points else [])
        if not boxes:
            raise MeshportError("This STEP file has a solid without any points")
        stacked = np.concatenate(boxes)
        return out, stacked.min(0), stacked.max(0)

    def _tessellated(self, ref) -> tuple[np.ndarray, np.ndarray]:
        """(positions, triangles) of a shape the file holds as triangles already (AP242's tessellated
        geometry): the faces' strips and fans opened out, each triangle turned to face the way its
        normals say."""
        lists: dict = {}
        positions, triangles, count = [], [], 0
        for face in self.f[ref].args[1]:
            fi = self.f[face]
            if fi.name not in ("TRIANGULATED_FACE", "COMPLEX_TRIANGULATED_FACE", "TRIANGULATED_SURFACE_SET",
                               "COMPLEX_TRIANGULATED_SURFACE_SET"):
                raise _unread(fi.name)
            a = fi.args if "FACE" in fi.name else [*fi.args[:4], None, *fi.args[4:]]  # (a set has no link to a face)
            if a[1] not in lists:
                pts = np.array(self.f[a[1]].args[2], np.float64)
                if pts.ndim != 2 or pts.shape[1] != 3 or not np.isfinite(pts).all():
                    raise ValueError(f"#{a[1]} is not a list of points")
                self.budget.spend(len(pts))
                lists[a[1]] = (count, pts)
                positions.append(pts)
                count += len(pts)
            base, pts = lists[a[1]]
            if fi.name.startswith("COMPLEX"):
                tri = [(s[k + k % 2], s[k + 1 - k % 2], s[k + 2]) for s in a[6] for k in range(len(s) - 2)]
                tri += [(fan[0], fan[k], fan[k + 1]) for fan in a[7] for k in range(1, len(fan) - 1)]
            else:
                tri = a[6]
            tri = np.array(tri, np.int64).reshape(-1, 3) - 1
            index = np.array(a[5], np.int64) - 1 if a[5] else np.arange(len(pts))
            if len(tri) and (tri.min() < 0 or tri.max() >= len(index) or index.min() < 0 or index.max() >= len(pts)):
                raise ValueError(f"#{face} points past its list of points")
            normals = np.array(a[3], np.float64).reshape(-1, 3) if a[3] else np.zeros((0, 3))
            corners = pts[index[tri]]
            facing = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
            if len(normals) == len(index):
                against = np.einsum("ij,ij->i", facing, normals[tri].sum(1)) < 0
            elif len(normals) == 1:
                against = facing @ normals[0] < 0
            else:
                against = np.zeros(len(tri), bool)
            tri[against] = tri[against][:, ::-1]
            triangles.append(index[tri] + base)
        if not positions:
            raise MeshportError("This STEP file has a tessellated shape without any points")
        tri = np.concatenate(triangles)
        tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 2] != tri[:, 0])]
        return np.concatenate(positions), tri

    def _vertex_point(self, ref) -> np.ndarray:
        inst = self.f[ref]
        if inst.name != "VERTEX_POINT":
            raise _unread(inst.name)
        return self._point(inst.args[1])

    def _mesh(self, faces: list, q: Quality):
        mesher = Mesher(q, self.budget, MAX_TRIANGLES)
        vertices: dict = {}
        edges: dict = {}

        def vertex(ref):
            got = vertices.get(ref)
            if got is None:
                got = vertices[ref] = (mesher.new_points(1)[0], self._vertex_point(ref))
            return got

        def edge(ref):
            got = edges.get(ref)
            if got is None:
                _, start, end, geometry, same = self.f[ref].args
                (g0, p0), (g1, p1) = vertex(start), vertex(end)
                curve, agree = self._curve(geometry)
                closed = start == end or float(np.linalg.norm(p1 - p0)) <= q.snap
                pts = curve.sample(p0, p1, (same == "T") == agree, closed, q)
                if not np.isfinite(pts).all():
                    raise ValueError(f"edge #{ref} has no shape")
                got = edges[ref] = (np.concatenate([[g0], mesher.new_points(len(pts) - 2), [g1]]), pts)
            return got

        corners: dict = {}

        def corner(ref):
            got = corners.get(ref)
            if got is None:
                got = corners[ref] = (mesher.new_points(1)[0], self._point(ref))
            return got

        for surface, turned, loops, loose, same in faces:
            segs = []
            for loop in loops:
                if loop and loop[0] == "points":
                    ends = [corner(ref) for ref in loop[1]]
                    segs.append([(np.array([g0, g1]), np.stack([p0, p1])) for (g0, p0), (g1, p1) in zip(ends, ends[1:] + ends[:1])])
                    continue
                segs.append([edge(ref) if forward else tuple(x[::-1] for x in edge(ref)) for ref, forward in loop])
            mesher.face(surface, turned, segs, [vertex(v) for v in loose], same)
        return mesher.finish()

    def scene(self) -> Scene:
        ready, low, high = [], [], []
        for item, placements, (scale, angle) in self._structure():
            self.angle = angle
            if self.f[item].name in _TRIANGLES:
                faces = self._tessellated(item)
                lo, hi = faces[0].min(0), faces[0].max(0)
            else:
                faces, lo, hi = self._topology(self._solid(item))
            box = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) * scale
            for m in placements:
                moved = box @ m[:3, :3].T + m[:3, 3]
                low.append(moved.min(0))
                high.append(moved.max(0))
            ready.append((item, faces, placements, scale))
        size = float(np.linalg.norm(np.max(high, axis=0) - np.min(low, axis=0)))
        if not (size > 0 and np.isfinite(size)):
            raise MeshportError("This STEP file has solids without size")
        root = Node("STEP", _UP @ np.diag([0.001, 0.001, 0.001, 1.0]))  # millimetres -> meters
        for n, (item, faces, placements, scale) in enumerate(ready):
            q = Quality(size * self.gap / scale, self.steps, size / 5000 / scale)
            positions, tri = faces if self.f[item].name in _TRIANGLES else self._mesh(faces, q)
            if not np.isfinite(positions).all():
                raise ValueError("points without a place")
            if not len(tri):
                continue
            name = self.f[item].args[0]
            mesh = Mesh(name if isinstance(name, str) and name else f"solid {n + 1}", positions * scale,
                        np.full(len(tri), 3, np.int64), tri.ravel().astype(np.int64))
            for m in placements:
                root.children.append(Node(mesh.name, m, mesh))
        if not root.children:
            raise MeshportError("This STEP file has no solids or surfaces in it")
        return Scene([root])
