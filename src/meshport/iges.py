"""IGES (.igs, .iges: the fixed 80-column text form) -> Scene: the trimmed surfaces of an IGES
file, as triangle meshes.

An IGES file is lines of 80 columns in five sections, told apart by a letter in column 73: a
start section of free text (S), a global section (G) with the two delimiters, the unit and the
finest length the sender meant, a directory (D) with two lines for every entity (its type and
form, where its parameters are, its transformation matrix, colour and status), the parameters
themselves (P), and one closing line (T). Written from the published specification, IGES 5.3, and
from what gmsh makes of hand-written files, and nothing else.

Most files hold their faces as separate trimmed surfaces (entity 144), with no record of which
faces share an edge. To make a closed mesh of them this reader finds the shared edges itself:
the ends of all boundary curves that lie within the file's tolerance of each other become one
corner (and so do the end of one piece of a boundary and the start of the next, which the file
says are one place), two boundary curves between the same two corners that run along the same
path within that tolerance become one edge, and that edge is cut into points once, for both
faces. Faces joined by such edges are one mesh, made by the mesher STEP and BREP files go to
(stepmesh.py), turned so that all its triangles face the same way, out of the solid when it is
closed. An edge that no other face runs along stays free, and its mesh stays open there: nothing
is closed by moving points further than the tolerance. report() says how many edges were shared
and how many stayed free.

A boundary may be given as curves in space, as curves in its surface's parameters, or both. With
both, the one the file prefers is used (the curves in space when it has no preference) unless
that one is at fault and the other is not; report() counts the boundaries whose two forms are
not in one place.

Read: lines, circular and conic arcs, lines of points, parametric and rational B-spline curves and
curves made of those; planes, surfaces of revolution, tabulated cylinders and rational B-spline
surfaces, each under a trimmed surface; transformation matrices, mirroring ones too; colours.
Not read yet, and refused by name when a file shows them: bounded surfaces (143), solids with
topology (186) and their faces and shells, subfigures (408), offset curves and surfaces,
parametric spline surfaces, ruled surfaces, the analytic surfaces 190 to 198, and a surface that
stands by itself. Entities marked as not shown, as parts of other entities, or as notes and
definitions are not drawn; curves and points by themselves are left out.

Lengths are in the unit the global section names (model scale applied); the file's Z-up frame is
turned into the scene's Y-up. How fine each mesh is goes by its own size. What this reader
doesn't know is refused by name, never skipped.
"""

from __future__ import annotations

import itertools
import math
import os

import numpy as np

from .blendcurve import _area, _inside
from .scene import DAMAGED, Budget, Material, Mesh, MeshportError, Node, Scene
from .step import DETAIL, GAP, MAX_POINTS, MAX_TRIANGLES
from .stepgeom import (
    CLOSE,
    MAX_DEGREE,
    MAX_EDGE_POINTS,
    TWO_PI,
    BSplineCurve,
    BSplineSurface,
    Cone,
    Cylinder,
    Extrusion,
    Plane,
    Quality,
    Revolution,
    Sphere,
    Torus,
    frame,
    nearest_param,
    refine_params,
    unit,
)
from .stepmesh import Mesher, _Stereo

MAX_DEPTH = 32            # curves made of curves, matrices that have matrices
MAX_FACES = 2_000_000     # faces one file may place
MAX_SWEPT = 128           # pieces of a curve that is swept or turned into a surface
AGREE = 1e-3              # of a boundary's size: its two forms may be this far apart and still be the same boundary
NOWHERE_NEAR = 0.05       # of a boundary's size: a curve in space this far off its surface is not that surface's boundary
TOLERANCE = 1e-6          # of a model's size: ends and edges this close are one, when the file names nothing coarser
MAX_TOLERANCE = 1e-4      # of a model's size: the coarsest tolerance a file is believed to mean
_UP = np.array([[1.0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]])  # CAD's Z up -> the scene's Y up
_MM = {1: 25.4, 2: 1.0, 4: 304.8, 5: 1_609_344.0, 6: 1000.0, 7: 1_000_000.0, 8: 0.0254, 9: 0.001, 10: 10.0, 11: 0.0000254}
_UNIT_NAMES = {"IN": 1, "INCH": 1, "MM": 2, "FT": 4, "MI": 5, "M": 6, "KM": 7, "MIL": 8, "UM": 9, "CM": 10, "UIN": 11}
_COLOURS = {1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0), 3: (0.0, 1.0, 0.0), 4: (0.0, 0.0, 1.0), 5: (1.0, 1.0, 0.0),
            6: (1.0, 0.0, 1.0), 7: (0.0, 1.0, 1.0), 8: (1.0, 1.0, 1.0)}
_COLOUR_NAMES = {1: "black", 2: "red", 3: "green", 4: "blue", 5: "yellow", 6: "magenta", 7: "cyan", 8: "white"}
_ENTITIES = {
    100: "a circular arc", 102: "a composite curve", 104: "a conic arc", 106: "a line of points", 108: "a plane",
    110: "a line", 112: "a parametric spline curve", 114: "a parametric spline surface", 116: "a point",
    118: "a ruled surface", 120: "a surface of revolution", 122: "a tabulated cylinder", 123: "a direction",
    124: "a transformation matrix", 126: "a rational B-spline curve", 128: "a rational B-spline surface",
    130: "an offset curve", 140: "an offset surface", 141: "a boundary", 142: "a curve on a surface",
    143: "a bounded surface", 144: "a trimmed surface", 186: "a solid with topology", 190: "a plane surface",
    192: "a right circular cylindrical surface", 194: "a right circular conical surface", 196: "a spherical surface",
    198: "a toroidal surface", 308: "a subfigure definition", 314: "a colour definition", 402: "a group",
    406: "a property", 408: "a subfigure instance", 502: "a vertex list", 504: "an edge list", 508: "a loop",
    510: "a face", 514: "a shell",
}
_FACES = (143, 144, 186, 408, 510, 514)  # what is shown as faces; all but the trimmed surface are not read yet
_ALONE = (108, 114, 118, 120, 122, 128, 140, 190, 192, 194, 196, 198)  # surfaces: read as the surface of a trimmed one only
_FRACTIONS = np.array([0.0, 0.25, 0.5, 0.75, 1.0])  # where along an edge it is looked at to tell it from another


def _unread(what: str) -> MeshportError:
    return MeshportError(f"This IGES file has {what}, which meshport doesn't read")


def _called(kind: int) -> str:
    return f"{_ENTITIES.get(kind, 'an entity')} (entity {kind})"


def detect(data: bytes) -> bool:
    """Whether these are the first bytes of an IGES file: a first line that says in columns 73 to 80
    that it is line 1 of the start section (or of the flag section the other two forms begin with)."""
    line = data[:80]
    return len(line) == 80 and line[72:73] in (b"S", b"C", b"B") and line[73:80].strip().lstrip(b"0") == b"1"


def read(data: bytes, base_dir: str | os.PathLike | None = None, detail: str = "normal") -> Scene:
    if detail not in DETAIL:
        raise MeshportError(f"Detail is one of {', '.join(DETAIL)}, not {detail!r}")
    try:
        with np.errstate(all="ignore"):
            return _Reader(data, detail).scene()
    except DAMAGED as e:
        raise MeshportError(f"This IGES file is damaged ({type(e).__name__}: {e})") from e


def report(data: bytes) -> dict:
    """What closing the loose faces of a file came to, without making any triangles: for every mesh
    the file would give, how many faces it has, how many edges two of them share and how many stayed
    free (0 free: closed), and the tolerance, in the file's unit, within which ends and edges were
    taken as one; and how many boundaries the file gives both as curves in space and as curves in
    their surface's parameters, and how many of those are not in one place."""
    try:
        with np.errstate(all="ignore"):
            reader = _Reader(data, "normal")
            reader.scene(mesh=False)
            return {"unit_mm": reader.unit, "meshes": reader.sewn, "boundaries_given_twice": reader.both,
                    "of_those_not_in_one_place": reader.differ}
    except DAMAGED as e:
        raise MeshportError(f"This IGES file is damaged ({type(e).__name__}: {e})") from e


# ---- the file: lines, sections, the directory, the parameters of an entity

class _Text(str):
    """A string field (written with its length and an H before it), told apart from a number."""


def _tokens(text: str, pd: str, rd: str, at: int = 0) -> list:
    """The fields of one record, from at up to its record delimiter; strings as _Text."""
    out, n = [], len(text)
    while True:
        while at < n and text[at] == " ":
            at += 1
        j = at
        while j < n and text[j].isdigit():
            j += 1
        if at < j < n and text[j] == "H":
            count = int(text[at:j])
            if j + 1 + count > n:
                raise ValueError("a string longer than its record")
            out.append(_Text(text[j + 1:j + 1 + count]))
            at = j + 1 + count
            while at < n and text[at] == " ":
                at += 1
        else:
            ends = [k for k in (text.find(pd, at), text.find(rd, at)) if k >= 0]
            j = min(ends) if ends else n
            out.append(text[at:j].strip())
            at = j
        if at >= n:
            raise ValueError("a record without its end")
        if text[at] == rd:
            return out
        if text[at] != pd:
            raise ValueError("a string with more after it")
        at += 1


def _int(field) -> int:
    if isinstance(field, _Text):
        raise TypeError("a string where a number belongs")
    if not field:
        return 0
    try:
        return int(field)
    except ValueError:
        value = float(field.replace("D", "E").replace("d", "e"))
        if value != int(value):
            raise ValueError(f"{field!r} where a whole number belongs") from None
        return int(value)


def _real(field) -> float:
    if isinstance(field, _Text):
        raise TypeError("a string where a number belongs")
    value = float(field.replace("D", "E").replace("d", "e")) if field else 0.0
    if not math.isfinite(value):
        raise ValueError("a number without a value")
    return value


class _File:
    def __init__(self, data: bytes):
        text = data.decode("latin-1")
        if "\n" not in text[:162] and "\r" not in text[:162] and len(text) >= 160:  # no line ends at all: 80 columns each
            lines = [text[i:i + 80] for i in range(0, len(text), 80)]
        else:
            lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        first = lines[0] if lines else ""
        if first[72:73] == "C":
            raise _unread("the compressed form of IGES")
        if first[72:73] == "B" or (first[:1] == "B" and first[72:73] != "S"):
            raise _unread("the binary form of IGES")
        if first[72:73] != "S":
            raise MeshportError("This is not an IGES file: its first line is not the first of a start section")
        parts: dict = {"S": [], "G": [], "D": [], "P": [], "T": []}
        order, last = "SGDPT", 0
        for line in lines:
            letter = line[72:73]
            where = order.find(letter) if letter else -1
            if where < 0:
                if line.strip():
                    raise ValueError("a line that belongs to no section")
                continue
            if where < last:
                raise ValueError("sections out of order")
            last = where
            parts[letter].append(line)
        if not parts["G"] or not parts["T"]:
            raise ValueError("it ends before its last section" if parts["G"] else "no global section")
        self._globals("".join(line[:72].ljust(72) for line in parts["G"]))
        d = parts["D"]
        if len(d) % 2:
            raise ValueError("half a directory entry")
        self.count = n = len(d) // 2
        self.kind = [0] * n
        self.pd, self.lines, self.matrix, self.level = [0] * n, [0] * n, [0] * n, [0] * n
        self.colour, self.form, self.status, self.label = [0] * n, [0] * n, [""] * n, [""] * n

        def num(s: str) -> int:
            s = s.strip()
            return int(s) if s else 0

        for i in range(n):
            a, b = d[2 * i], d[2 * i + 1]
            self.kind[i], self.pd[i], self.level[i], self.matrix[i] = num(a[0:8]), num(a[8:16]), num(a[32:40]), num(a[48:56])
            self.status[i] = a[64:72].replace(" ", "0").ljust(8, "0")
            self.colour[i], self.lines[i], self.form[i], self.label[i] = num(b[16:24]), num(b[24:32]), num(b[32:40]), b[56:64].strip()
        self.p = parts["P"]

    def _globals(self, text: str) -> None:
        text = text.lstrip()
        pd, rd, at = ",", ";", 0
        if text[:2] == "1H":
            pd, at = text[2:3], 3
        if text[at:at + 1] != pd or not pd:
            raise ValueError("a global section that doesn't begin with its delimiters")
        at += 1
        if text[at:at + 2] == "1H":
            rd, at = text[at + 2:at + 3], at + 3
        if text[at:at + 1] != pd or not rd:
            raise ValueError("a global section that doesn't begin with its delimiters")
        if pd == rd or any(c in " 0123456789+-.DEH" or ord(c) < 32 for c in pd + rd):
            raise ValueError("delimiters that can't be told from the fields")
        self.pd_char, self.rd_char = pd, rd
        g = ["", "", *_tokens(text, pd, rd, at + 1)]
        g += [""] * (26 - len(g))
        self.scale = _real(g[12]) if g[12] else 1.0
        flag = _int(g[13]) or 1
        if flag == 3:
            name = str(g[14]).strip().upper()
            if name not in _UNIT_NAMES:
                raise _unread(f"lengths in a unit it calls {str(g[14])[:40]!r}")
            flag = _UNIT_NAMES[name]
        if flag not in _MM:
            raise ValueError(f"units flag {flag}")
        if not (self.scale > 0 and math.isfinite(self.scale)):
            raise ValueError("a model scale that is not above zero")
        self.unit_mm = _MM[flag]
        self.resolution = abs(_real(g[18])) if g[18] else 0.0

    def at(self, pointer: int) -> int:
        """The place in the directory of the entity a pointer names (its first line's number)."""
        if pointer < 1 or pointer > 2 * self.count or pointer % 2 == 0:
            raise ValueError(f"there is no entity {pointer}")
        return (pointer - 1) // 2

    def fields(self, i: int) -> list:
        """The parameters of entity i after its type number, as written."""
        start, count = self.pd[i] - 1, max(self.lines[i], 1)
        if start < 0 or start >= len(self.p):
            raise ValueError(f"entity {2 * i + 1} has no parameters")
        own = self.p[start][64:72]
        end = start + count
        text = "".join(line[:64].ljust(64) for line in self.p[start:end])
        rd = self.rd_char
        while rd not in text and end < len(self.p) and self.p[end][64:72] == own and end - start < 4_000_000:
            text += self.p[end][:64].ljust(64)  # (more lines than its directory entry counts)
            end += 1
        if "H" in text:
            out = _tokens(text, self.pd_char, rd)
        else:
            stop = text.find(rd)
            if stop < 0:
                raise ValueError(f"entity {2 * i + 1} has parameters without an end")
            out = [f.strip() for f in text[:stop].split(self.pd_char)]
        if _int(out[0]) != self.kind[i]:
            raise ValueError(f"entity {2 * i + 1} has the parameters of another type")
        return out[1:]

    def reals(self, i: int) -> np.ndarray:
        """The parameters of entity i after its type number as numbers (an empty field is 0)."""
        fields = self.fields(i)
        if any(isinstance(f, _Text) for f in fields):
            raise ValueError(f"entity {2 * i + 1} has a string where a number belongs")
        out = np.array([f.replace("D", "E").replace("d", "e") if f else "0" for f in fields], np.float64)
        if not np.isfinite(out).all():
            raise ValueError(f"entity {2 * i + 1} has a number without a value")
        return out


# ---- curves

class _Curve:
    """A curve of the file, where the file puts it: evaluate(t) for lo <= t <= hi.

    kind: "line" (info: its two ends), "arc" (info: centre, the two directions its angle runs from
    and towards, radius), "points" (straight pieces between the parameters in marks) or "curve"
    (anything else; marks: parameters between which it is smooth)."""
    __slots__ = ("f", "hi", "info", "kind", "lo", "marks", "period", "spline")

    def __init__(self, f, lo: float, hi: float, kind: str = "curve", info=None, marks=None, spline=None):
        if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
            raise ValueError(f"a curve that runs from {lo} to {hi}")
        self.f, self.lo, self.hi, self.kind, self.info, self.marks, self.spline = f, float(lo), float(hi), kind, info, marks, spline
        self.period = None

    def evaluate(self, t):
        t = np.asarray(t, np.float64)
        if self.period:
            t = self.lo + np.mod(t - self.lo, self.period)
        return self.f(np.clip(t, self.lo, self.hi))

    def slope(self, t):
        t = np.asarray(t, np.float64)
        h = 1e-6 * (self.hi - self.lo)
        if self.period:
            return self.evaluate(t), (self.evaluate(t + h) - self.evaluate(t - h)) / (2 * h)
        a, b = np.clip(t - h, self.lo, self.hi), np.clip(t + h, self.lo, self.hi)
        return self.evaluate(t), (self.f(b) - self.f(a)) / (b - a)[:, None]

    def box(self):
        return self.f(np.linspace(self.lo, self.hi, 33))

    def ends(self):
        return self.f(np.array([self.lo, self.hi]))

    def closes(self) -> None:
        """Marks the curve as one that comes round to its start, when it does: a surface made by
        sweeping it then knows that it closes too."""
        pts = self.box()
        size = float(np.ptp(pts, axis=0).max()) or 1.0
        self.period = self.hi - self.lo if float(np.linalg.norm(pts[0] - pts[-1])) <= CLOSE * size else None

    def moved(self, r: np.ndarray, t: np.ndarray) -> _Curve:
        f = self.f
        kind, info, spline = self.kind, self.info, None
        if kind == "line":
            info = tuple(r @ p + t for p in info)
        elif kind == "arc":
            centre, x, y, radius = info
            x, y = r @ x, r @ y
            grow = float(np.linalg.norm(x))
            if abs(float(np.linalg.norm(y)) - grow) > 1e-9 * grow or abs(float(x @ y)) > 1e-9 * grow * grow:
                kind, info = "curve", None
            else:
                info = (r @ centre + t, x / grow, y / grow, radius * grow)
        if self.spline is not None:
            s = self.spline
            spline = BSplineCurve(s.p, s.points @ r.T + t, s.knots, s.cw[:, 3])
            return _Curve(lambda u: spline.evaluate(u, wrap=False), self.lo, self.hi, kind, info, self.marks, spline)
        return _Curve(lambda u: f(u) @ r.T + t, self.lo, self.hi, kind, info, self.marks)

    def points(self, q: Quality) -> np.ndarray:
        """The curve cut into points from its start to its end, close enough together for q."""
        lo, hi = self.lo, self.hi
        if self.kind == "line":
            ts = np.array([lo, hi])
        elif self.kind == "arc":
            n = max(math.ceil((hi - lo) / q.angle(self.info[3]) - 1e-9), 3 if hi - lo > 0.75 * TWO_PI else 1)
            ts = lo + (hi - lo) * np.arange(n + 1) / n
        elif self.kind == "points":
            ts = self.marks
        else:
            marks = np.linspace(lo, hi, 9) if self.marks is None else self.marks
            ts = refine_params(self.f, marks, q)
        if len(ts) > MAX_EDGE_POINTS + 1:
            raise ValueError("an edge of too many points")
        pts = self.f(ts)
        if not np.isfinite(pts).all():
            raise ValueError("a curve without a shape")
        return pts


def _check_knots(knots: np.ndarray, degree: int, count: int) -> None:
    if not (1 <= degree <= MAX_DEGREE and degree < count):
        raise ValueError("a B-spline with an impossible degree or point count")
    if len(knots) != count + degree + 1 or (np.diff(knots) < 0).any() or not knots[degree] < knots[count]:
        raise ValueError("B-spline knots out of order")


def _marks(knots: np.ndarray, degree: int, lo: float, hi: float) -> np.ndarray:
    """Parameters to begin cutting a spline at: its knots between lo and hi, and steps between them."""
    inner = np.unique(knots)
    near = 1e-9 * (hi - lo)
    marks = np.concatenate([[lo], inner[(inner > lo + near) & (inner < hi - near)], [hi]])
    steps = np.arange(max(degree, 2)) / max(degree, 2)
    return np.concatenate([(marks[:-1, None] + np.diff(marks)[:, None] * steps[None]).ravel(), [hi]])


def _turn(points: np.ndarray, origin: np.ndarray, z: np.ndarray, angle) -> np.ndarray:
    """points turned about the axis through origin along z, each by its own angle (the right-hand way)."""
    d = points - origin
    h = d @ z
    rad = d - h[:, None] * z
    angle = np.asarray(angle, np.float64)[:, None]
    return origin + h[:, None] * z + rad * np.cos(angle) + np.cross(z, rad) * np.sin(angle)


class _Surface:
    """A surface of the file: geom is what the mesher takes; at (when the specification gives the
    surface parameters) gives the point at (u, v), and domain is (u0, u1, v0, v1), the whole of it."""
    __slots__ = ("at", "domain", "geom")

    def __init__(self, geom, at=None, domain=None):
        self.geom, self.at, self.domain = geom, at, domain


class _Edge:
    """One piece of one face's boundary. After sewing: same is the edge that stands for all that run
    along it (itself, when it is the first), and turned whether this one runs against that one."""
    __slots__ = ("a", "b", "curve", "face", "looks", "same", "turned", "va", "vb")

    def __init__(self, curve: _Curve, face: int):
        self.curve, self.face = curve, face
        self.looks = curve.f(curve.lo + (curve.hi - curve.lo) * _FRACTIONS)
        if not np.isfinite(self.looks).all():
            raise ValueError("a curve without a shape")
        self.a, self.b = self.looks[0], self.looks[-1]
        self.same, self.turned, self.va, self.vb = None, False, -1, -1


class _Face:
    __slots__ = ("colour", "entity", "inside", "loops", "name", "surface")

    def __init__(self, surface: _Surface, entity: int, colour, name: str):
        self.surface, self.entity, self.colour, self.name = surface, entity, colour, name
        self.inside = None  # a point of the face, where one is known and needed (on a sphere)
        self.loops: list = []  # each a list of (edge number, whether the loop runs the way the edge does)


# ---- the reader

class _Reader:
    def __init__(self, data: bytes, detail: str):
        self.file = _File(data)
        self.share, self.steps = DETAIL[detail]
        self.gap = GAP[detail]
        self.unit = self.file.unit_mm / self.file.scale  # millimetres to one length of the file
        self.budget = Budget(MAX_POINTS, f"This IGES file makes too much geometry (over {MAX_POINTS:,} points); it may be "
                                         "damaged or made to stall the reader")
        self.placed = Budget(MAX_FACES, f"This IGES file places too many faces (over {MAX_FACES:,}); it may be damaged")
        self.curves: dict = {}
        self.surfaces: dict = {}
        self.matrices: dict = {}
        self.sewn: list = []
        self.both = self.differ = 0  # boundaries given both in space and in their surface's parameters; of those, not in one place

    # ---- placements

    def _matrix(self, i: int, depth: int = 0):
        """The (rotation, shift) entity i is placed by, or None: its directory entry's matrix, and that
        matrix's own matrix after it."""
        pointer = self.file.matrix[i]
        if not pointer:
            return None
        if depth > MAX_DEPTH:
            raise ValueError("matrices that place each other without end")
        m = self.file.at(pointer)
        got = self.matrices.get(m)
        if got is None:
            if self.file.kind[m] != 124:
                raise ValueError(f"entity {pointer} is used as a transformation matrix and is {_called(self.file.kind[m])}")
            if self.file.form[m] not in (0, 1):
                raise _unread(f"a transformation matrix of form {self.file.form[m]}")
            v = self.file.reals(m)
            if len(v) < 12:
                raise ValueError("a transformation matrix of fewer than twelve numbers")
            rows = v[:12].reshape(3, 4)
            r, t = rows[:, :3].copy(), rows[:, 3].copy()
            if abs(float(np.linalg.det(r))) < 1e-12:
                raise ValueError("a transformation matrix that flattens what it places")
            outer = self._matrix(m, depth + 1)
            if outer is not None:
                r, t = outer[0] @ r, outer[0] @ t + outer[1]
            got = self.matrices[m] = (r, t)
        return got

    # ---- curves

    def _pieces(self, pointer: int, depth: int = 0) -> list:
        """The curve an entity stands for, as the simple curves it is made of, in order."""
        i = self.file.at(pointer)
        got = self.curves.get(i)
        if got is not None:
            return got
        if depth > MAX_DEPTH:
            raise ValueError("curves made of each other without end")
        kind = self.file.kind[i]
        if kind == 102:
            f = self.file.fields(i)
            count = _int(f[0])
            if count < 1 or count > len(f) - 1:
                raise ValueError("a composite curve that lists more curves than it has")
            got = [piece for p in f[1:1 + count] for piece in self._pieces(_int(p), depth + 1)]
        else:
            make = getattr(self, f"_curve_{kind}", None)
            if make is None:
                if kind in (130,):
                    raise _unread(_called(kind))
                raise ValueError(f"entity {pointer} is used as a curve and is {_called(kind)}")
            got = make(i, self.file.reals(i))
            got = got if isinstance(got, list) else [got]
        placement = self._matrix(i)
        if placement is not None:
            got = [c.moved(*placement) for c in got]
        self.curves[i] = got
        return got

    def _curve(self, pointer: int) -> _Curve:
        """The curve an entity stands for as one curve, its pieces' parameters one after the other."""
        pieces = self._pieces(pointer)
        if len(pieces) == 1:
            return pieces[0]
        starts = np.concatenate([[0.0], np.cumsum([c.hi - c.lo for c in pieces])])

        def f(t):
            k = np.clip(np.searchsorted(starts, t, side="right") - 1, 0, len(pieces) - 1)
            out = np.empty((len(t), 3))
            for j in np.unique(k):
                rows = k == j
                out[rows] = pieces[j].f(np.clip(pieces[j].lo + t[rows] - starts[j], pieces[j].lo, pieces[j].hi))
            return out

        marks = np.concatenate([starts[j] + np.linspace(0.0, c.hi - c.lo, 9)[:-1] for j, c in enumerate(pieces)] + [starts[-1:]])
        return _Curve(f, 0.0, float(starts[-1]), marks=marks)

    def _curve_110(self, i: int, v: np.ndarray) -> _Curve:
        if len(v) < 6:
            raise ValueError("a line without its two ends")
        a, b = v[:3].copy(), v[3:6].copy()
        return _Curve(lambda t: a + t[:, None] * (b - a), 0.0, 1.0, "line", (a, b))

    def _curve_100(self, i: int, v: np.ndarray) -> _Curve:
        if len(v) < 7:
            raise ValueError("a circular arc of fewer than seven numbers")
        centre = np.array([v[1], v[2], v[0]])
        radius = math.hypot(v[3] - v[1], v[4] - v[2])
        if not radius > 0:
            raise ValueError("a circular arc without radius")
        lo = math.atan2(v[4] - v[2], v[3] - v[1])
        hi = math.atan2(v[6] - v[2], v[5] - v[1])
        if math.hypot(v[5] - v[3], v[6] - v[4]) <= 1e-9 * radius:
            hi = lo + TWO_PI  # it ends where it starts: the whole circle
        elif hi <= lo:
            hi += TWO_PI
        x, y = np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
        return _Curve(lambda t: centre + radius * (np.cos(t)[:, None] * x + np.sin(t)[:, None] * y), lo, hi, "arc", (centre, x, y, radius))

    def _curve_104(self, i: int, v: np.ndarray) -> _Curve:
        if len(v) < 11:
            raise ValueError("a conic arc of fewer than eleven numbers")
        a, b, c, d, e, f, z, x1, y1, x2, y2 = v[:11]
        big = max(abs(a), abs(c), 1e-300)
        if abs(b) > 1e-9 * big:
            raise _unread("a conic arc turned in its plane (not in the standard position)")

        def lift(x, y):
            return np.stack([x, y, np.full(len(x), z)], axis=1)

        if a * c > 0:  # an ellipse about the origin: counter-clockwise from its start to its end
            if abs(d) > 1e-9 * big or abs(e) > 1e-9 * big or not f * a < 0:
                raise _unread("a conic arc that is not centred (not in the standard position)")
            p, q = math.sqrt(-f / a), math.sqrt(-f / c)
            lo, hi = math.atan2(y1 / q, x1 / p), math.atan2(y2 / q, x2 / p)
            if math.hypot(x2 - x1, y2 - y1) <= 1e-9 * max(p, q):
                hi = lo + TWO_PI
            elif hi <= lo:
                hi += TWO_PI
            if abs(p - q) <= 1e-12 * p:
                centre, x, y = np.array([0.0, 0.0, z]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
                return _Curve(lambda t: lift(p * np.cos(t), q * np.sin(t)), lo, hi, "arc", (centre, x, y, p))
            return _Curve(lambda t: lift(p * np.cos(t), q * np.sin(t)), lo, hi, marks=np.linspace(lo, hi, max(9, math.ceil((hi - lo) * 4) + 1)))
        if a * c < 0:  # a hyperbola about the origin: the branch its start is on, from its start to its end
            if abs(d) > 1e-9 * big or abs(e) > 1e-9 * big or f == 0:
                raise _unread("a conic arc that is not centred (not in the standard position)")
            if f * a < 0:  # x^2 / p^2 - y^2 / q^2 = 1
                p, q, side = math.sqrt(-f / a), math.sqrt(f / c), 1.0 if x1 >= 0 else -1.0
                lo, hi = math.asinh(y1 / q), math.asinh(y2 / q)
                return _Curve(lambda t: lift(side * p * np.cosh(lo + t * (hi - lo)), q * np.sinh(lo + t * (hi - lo))), 0.0, 1.0)
            p, q, side = math.sqrt(-f / c), math.sqrt(f / a), 1.0 if y1 >= 0 else -1.0
            lo, hi = math.asinh(x1 / q), math.asinh(x2 / q)
            return _Curve(lambda t: lift(q * np.sinh(lo + t * (hi - lo)), side * p * np.cosh(lo + t * (hi - lo))), 0.0, 1.0)
        # a parabola with its tip at the origin
        if a != 0 and e != 0 and abs(d) <= 1e-9 * abs(e) and abs(f) <= 1e-9 * abs(e):
            k = -a / e
            return _Curve(lambda t: lift(x1 + t * (x2 - x1), k * (x1 + t * (x2 - x1)) ** 2), 0.0, 1.0)
        if c != 0 and d != 0 and abs(e) <= 1e-9 * abs(d) and abs(f) <= 1e-9 * abs(d):
            k = -c / d
            return _Curve(lambda t: lift(k * (y1 + t * (y2 - y1)) ** 2, y1 + t * (y2 - y1)), 0.0, 1.0)
        raise _unread("a conic arc that is neither an ellipse, a hyperbola nor a parabola in the standard position")

    def _curve_106(self, i: int, v: np.ndarray) -> list:
        form = self.file.form[i]
        if form not in (1, 2, 3, 11, 12, 13, 63):
            raise _unread(f"a line of points of form {form}")
        if len(v) < 2:
            raise ValueError("a line of points without points")
        width, count = {1: 2, 2: 3, 3: 6}.get(int(v[0]), 0), int(v[1])
        if not width or count < 2:
            raise ValueError("a line of points without points")
        if width == 2:
            if len(v) < 3 + 2 * count:
                raise ValueError("a line of points with fewer points than it counts")
            flat = v[3:3 + 2 * count].reshape(count, 2)
            pts = np.concatenate([flat, np.full((count, 1), v[2])], axis=1)
        else:
            if len(v) < 2 + width * count:
                raise ValueError("a line of points with fewer points than it counts")
            pts = v[2:2 + width * count].reshape(count, width)[:, :3].copy()
        keep = np.concatenate([[True], np.linalg.norm(np.diff(pts, axis=0), axis=1) > 0])
        pts = pts[keep]
        if len(pts) < 2:
            raise ValueError("a line of points that are all one point")
        # so many straight lines, each a piece of its own: a neighbour's edge along one of them is found
        return [self._curve_110(i, np.concatenate([a, b])) for a, b in itertools.pairwise(pts)]

    def _curve_112(self, i: int, v: np.ndarray) -> _Curve:
        if len(v) < 4:
            raise ValueError("a parametric spline curve without its counts")
        n = int(v[3])
        if n < 1 or len(v) < 4 + (n + 1) + 12 * n:
            raise ValueError("a parametric spline curve with fewer pieces than it counts")
        breaks = v[4:5 + n].copy()
        if (np.diff(breaks) <= 0).any():
            raise ValueError("a parametric spline curve whose pieces are out of order")
        coeff = v[5 + n:5 + n + 12 * n].reshape(n, 3, 4)  # piece, coordinate, power

        def f(t):
            k = np.clip(np.searchsorted(breaks, t, side="right") - 1, 0, n - 1)
            s = (t - breaks[k])[:, None]
            c = coeff[k]
            return c[:, :, 0] + s * (c[:, :, 1] + s * (c[:, :, 2] + s * c[:, :, 3]))

        marks = np.concatenate([breaks[j] + (breaks[j + 1] - breaks[j]) * np.arange(4) / 4 for j in range(n)] + [breaks[-1:]])
        return _Curve(f, float(breaks[0]), float(breaks[-1]), marks=marks)

    def _curve_126(self, i: int, v: np.ndarray) -> _Curve:
        if len(v) < 6:
            raise ValueError("a B-spline curve without its counts")
        count, degree = int(v[0]) + 1, int(v[1])
        if count < 2 or degree < 1 or len(v) < 6 + (count + degree + 1) + 4 * count + 2:
            raise ValueError("a B-spline curve with fewer numbers than it counts")
        at = 6
        knots = v[at:at + count + degree + 1].copy()
        at += count + degree + 1
        weights = v[at:at + count]
        at += count
        points = v[at:at + 3 * count].reshape(count, 3).copy()
        at += 3 * count
        _check_knots(knots, degree, count)
        if not (weights > 0).all():
            raise ValueError("a B-spline curve with a weight that is not above zero")
        spline = BSplineCurve(degree, points, knots, None if (weights == weights[0]).all() else weights.copy())
        lo, hi = max(float(v[at]), spline.lo), min(float(v[at + 1]), spline.hi)
        if not lo < hi:
            lo, hi = spline.lo, spline.hi
        return _Curve(lambda t: spline.evaluate(t, wrap=False), lo, hi, marks=_marks(knots, degree, lo, hi), spline=spline)

    # ---- surfaces

    def _surface(self, pointer: int, depth: int = 0) -> _Surface:
        i = self.file.at(pointer)
        got = self.surfaces.get(i)
        if got is not None:
            return got
        if depth > MAX_DEPTH:
            raise ValueError("surfaces made of each other without end")
        kind = self.file.kind[i]
        make = getattr(self, f"_surface_{kind}", None)
        if make is None:
            if kind in (114, 118, 140, 143, 190, 192, 194, 196, 198):
                raise _unread(_called(kind))
            raise ValueError(f"entity {pointer} is used as a surface and is {_called(kind)}")
        got = self.surfaces[i] = make(i, self._matrix(i))
        return got

    @staticmethod
    def _placed(placement, points: np.ndarray) -> np.ndarray:
        return points if placement is None else points @ placement[0].T + placement[1]

    def _surface_108(self, i: int, placement) -> _Surface:
        v = self.file.reals(i)
        if len(v) < 4:
            raise ValueError("a plane of fewer than four numbers")
        normal = v[:3]
        len2 = float(normal @ normal)
        if not len2 > 0:
            raise ValueError("a plane without a direction")
        origin = normal * v[3] / len2
        if placement is not None:
            origin, normal = placement[0] @ origin + placement[1], np.linalg.inv(placement[0]).T @ normal
        return _Surface(Plane(frame(origin, normal)))

    def _surface_128(self, i: int, placement) -> _Surface:
        v = self.file.reals(i)
        if len(v) < 9:
            raise ValueError("a B-spline surface without its counts")
        nu, nv, pu, pv = int(v[0]) + 1, int(v[1]) + 1, int(v[2]), int(v[3])
        if nu < 2 or nv < 2 or pu < 1 or pv < 1 or len(v) < 9 + (nu + pu + 1) + (nv + pv + 1) + 4 * nu * nv + 4:
            raise ValueError("a B-spline surface with fewer numbers than it counts")
        at = 9
        ku = v[at:at + nu + pu + 1].copy()
        at += nu + pu + 1
        kv = v[at:at + nv + pv + 1].copy()
        at += nv + pv + 1
        weights = v[at:at + nu * nv].reshape(nv, nu).T
        at += nu * nv
        points = self._placed(placement, v[at:at + 3 * nu * nv].reshape(-1, 3)).reshape(nv, nu, 3).transpose(1, 0, 2)
        at += 3 * nu * nv
        _check_knots(ku, pu, nu)
        _check_knots(kv, pv, nv)
        if not (weights > 0).all():
            raise ValueError("a B-spline surface with a weight that is not above zero")
        geom = BSplineSurface(pu, pv, points.copy(), ku, kv, None if (weights == weights[0, 0]).all() else weights.copy())
        u0, u1, v0, v1 = (float(x) for x in v[at:at + 4])
        u0, u1, v0, v1 = max(u0, geom.lo[0]), min(u1, geom.hi[0]), max(v0, geom.lo[1]), min(v1, geom.hi[1])
        if not (u0 < u1 and v0 < v1):
            u0, v0, u1, v1 = (*geom.lo, *geom.hi)
        return _Surface(geom, geom.evaluate, (u0, u1, v0, v1))

    def _swept(self, pointer: int, placement) -> _Curve:
        pieces = len(self._pieces(pointer))
        if pieces > MAX_SWEPT:
            raise _unread(f"a surface swept from a curve of {pieces:,} pieces")
        curve = self._curve(pointer)
        if placement is not None:
            curve = curve.moved(*placement)
        curve.closes()
        return curve

    def _surface_120(self, i: int, placement) -> _Surface:
        f = self.file.fields(i)
        if len(f) < 4:
            raise ValueError("a surface of revolution of fewer than four fields")
        axis = self._pieces(_int(f[0]))
        if len(axis) != 1 or axis[0].kind != "line":
            raise ValueError("a surface of revolution about something that is not a line")
        start, end = _real(f[2]), _real(f[3])
        if not start < end:
            raise ValueError(f"a surface of revolution turned from {start} to {end}")
        a0, a1 = axis[0].info
        z0 = unit(a1 - a0)
        raw = self._curve(_int(f[1]))

        def at(uv):
            return self._placed(placement, _turn(raw.evaluate(uv[:, 0]), a0, z0, uv[:, 1]))

        # the shape itself, where the file puts it
        o = self._placed(placement, a0[None])[0]
        z = unit(self._placed(placement, a1[None])[0] - o)
        curve = self._swept(_int(f[1]), placement)
        geom = None
        size = float(np.abs(curve.box() - o).max()) or 1.0
        near = 1e-9 * size

        def split(p):  # (how far along the axis, the way out from it, how far out)
            d = p - o
            h = float(d @ z)
            out = d - h * z
            return h, out, float(np.linalg.norm(out))

        if curve.kind == "line":
            (h0, out0, r0), (h1, out1, r1) = split(curve.info[0]), split(curve.info[1])
            r0, r1 = (r0 if r0 > near else 0.0), (r1 if r1 > near else 0.0)  # (an end on the axis, to the last digit or not)
            # in one plane with the axis, and on one side of it: a cylinder or a cone
            flat = not (r0 and r1) or (float(np.linalg.norm(np.cross(out0, out1))) <= 1e-9 * r0 * r1 and float(out0 @ out1) > 0)
            ref = out0 if r0 >= r1 else out1
            if abs(h1 - h0) <= near and max(r0, r1) > near:
                geom = Plane(frame(o + h0 * z, z, ref))
            elif flat and abs(r1 - r0) <= near and r0 > near:
                geom = Cylinder(frame(o, z, ref), r0)
            elif flat and abs(h1 - h0) > near and max(r0, r1) > near:
                wide, height = (r0, h0) if r0 >= r1 else (r1, h1)  # (placed at its wider end, as STEP files have their cones)
                geom = Cone(frame(o + height * z, z, ref), wide, math.atan((r1 - r0) / (h1 - h0)))
        elif curve.kind == "arc":
            centre, x, y, radius = curve.info
            normal = np.cross(x, y)
            h, out, away = split(centre)
            if abs(float(normal @ z)) <= 1e-9 and abs(float((centre - o) @ normal)) <= near:
                if away <= near:
                    geom = Sphere(frame(centre, z), radius)
                elif away > radius * (1 + 1e-9):
                    geom = Torus(frame(o + h * z, z, out), away, radius)
        if geom is None:
            geom = Revolution(curve, o, z)
        return _Surface(geom, at, (raw.lo, raw.hi, start, min(end, start + TWO_PI)))  # (a whole turn at most is the whole of it)

    def _surface_122(self, i: int, placement) -> _Surface:
        f = self.file.fields(i)
        if len(f) < 4:
            raise ValueError("a tabulated cylinder of fewer than four fields")
        raw = self._curve(_int(f[0]))
        far = np.array([_real(f[1]), _real(f[2]), _real(f[3])])
        sweep0 = far - raw.ends()[0]
        if not float(np.linalg.norm(sweep0)) > 0:
            raise ValueError("a tabulated cylinder swept nowhere")
        lo, span = raw.lo, raw.hi - raw.lo

        def at(uv):
            return self._placed(placement, raw.evaluate(lo + uv[:, 0] * span) + uv[:, 1:] * sweep0)

        curve = self._swept(_int(f[0]), placement)
        sweep = sweep0 if placement is None else placement[0] @ sweep0
        geom = None
        if curve.kind == "line":
            a, b = curve.info
            normal = np.cross(b - a, sweep)
            if float(np.linalg.norm(normal)) > 1e-12 * float(np.linalg.norm(b - a)) * float(np.linalg.norm(sweep)):
                geom = Plane(frame(a, normal, b - a))
        elif curve.kind == "arc":
            centre, x, y, radius = curve.info
            normal = unit(np.cross(x, y))
            if float(np.linalg.norm(np.cross(normal, unit(sweep)))) <= 1e-9:
                geom = Cylinder(frame(centre, normal, x), radius)
        if geom is None:
            geom = Extrusion(curve, sweep)
        return _Surface(geom, at, (0.0, 1.0, 0.0, 1.0))

    # ---- faces

    def _shown(self, i: int) -> bool:
        """Whether entity i is something to show by itself: not blanked, not only a part of another
        entity, and geometry (not a note, a definition or a helper)."""
        s = self.file.status[i]
        return s[0:2] == "00" and s[2:4] in ("00", "02") and s[4:6] == "00"

    def _boundary(self, face: _Face, number: int, pointer: int, edges: list) -> None:
        """One closed boundary of a trimmed surface (a curve on a surface), added to the face as a loop."""
        i = self.file.at(pointer)
        if self.file.kind[i] != 142:
            raise ValueError(f"entity {pointer} is used as a boundary and is {_called(self.file.kind[i])}")
        f = self.file.fields(i)
        if len(f) < 4:
            raise ValueError("a curve on a surface of fewer than four fields")
        flat, solid, prefer = _int(f[2]), _int(f[3]), _int(f[4]) if len(f) > 4 else 0
        surface = face.surface
        if not solid and not (flat and surface.at is not None):
            if not flat:
                raise ValueError("a curve on a surface that names no curve")
            raise _unread(f"a boundary given only in the parameters of {_called(self.file.kind[self.file.at(_int(f[1]))])}")
        lifted = self._lifted(surface, flat) if flat and surface.at is not None else None
        groups = self._groups(solid) if solid else None
        if lifted is not None and not face.loops and surface.geom.kind == "sphere":
            face.inside = self._within(surface, flat)
        if lifted is not None and groups is not None:
            # Both forms: the one the file prefers (the curve in space when it has no preference), unless
            # that one is at fault and the other is not. At fault is a boundary whose pieces don't meet
            # end to end, and a curve in space that is nowhere near its surface (the curve in the
            # surface's parameters can't leave it). A curve in space that is only a little off its
            # surface is kept: it is the one the face next door has too.
            self.both += 1
            same = self._agree(groups, lifted) and self._agree(lifted, groups)
            in_space = self._chains(groups) and (same or self._lies_on(surface, groups))
            in_surface = self._chains(lifted)
            self.differ += not (same and in_space and in_surface)
            if (prefer == 1 and (in_surface or not in_space)) or (prefer != 1 and not in_space and in_surface):
                groups = lifted
        self._loop(face, number, lifted if groups is None else groups, edges)

    def _within(self, surface: _Surface, pointer: int):
        """A point of the face whose outer boundary this is, from the boundary as it runs in the surface's
        parameters: a little to the inside of the middle of one of its longer stretches. None when
        none is found."""
        uv = np.concatenate([c.f(c.lo + (c.hi - c.lo) * np.arange(8) / 8)[:, :2] for group in self._groups(pointer) for c in group])
        if len(uv) < 3 or not np.isfinite(uv).all():
            return None
        step = np.roll(uv, -1, axis=0) - uv
        length = np.linalg.norm(step, axis=1)
        turn = 1.0 if _area(uv) > 0 else -1.0
        for k in np.argsort(-length)[:8]:
            if not length[k] > 0:
                break
            inward = turn * np.array([-step[k, 1], step[k, 0]]) / length[k]
            for share in (1e-2, 1e-3, 1e-4):
                at = (uv[k] + uv[(k + 1) % len(uv)]) / 2 + inward * share * float(length.max())
                if _inside(at, uv):
                    point = surface.at(at[None])[0]
                    return point if np.isfinite(point).all() else None
        return None

    def _lifted(self, surface: _Surface, pointer: int) -> list:
        """A boundary given in a surface's parameters, as curves in space: the surface at the curve."""
        at = surface.at
        groups = []
        for group in self._groups(pointer):
            pieces = []
            for c in group:
                def lifted(t, c=c):
                    return at(c.f(t)[:, :2])
                pieces.append(_Curve(lifted, c.lo, c.hi, marks=np.linspace(c.lo, c.hi, 9) if c.marks is None else c.marks))
            groups.append(pieces)
        return groups

    @staticmethod
    def _looks(groups: list, count: int = 5) -> np.ndarray:
        at = np.linspace(0.0, 1.0, count)
        return np.concatenate([c.f(c.lo + (c.hi - c.lo) * at) for group in groups for c in group])

    def _agree(self, one: list, other: list) -> bool:
        """Whether two forms of one boundary are in the same place: every point looked at on one within
        a thousandth of the boundary's size of the other (17 points of each of its pieces, joined by
        lines, and what such lines cut off a round piece)."""
        a, b = self._looks(one), self._looks(other, 17)
        if not (np.isfinite(a).all() and np.isfinite(b).all()):
            return False
        step = np.diff(b, axis=0)
        len2 = np.maximum(np.einsum("ij,ij->i", step, step), 1e-300)
        reach = AGREE * float(np.linalg.norm(np.ptp(np.concatenate([a, b]), axis=0))) + 0.06 * float(np.sqrt(len2.max()))
        for p in a:
            along = np.clip(np.einsum("ij,ij->i", p - b[:-1], step) / len2, 0.0, 1.0)
            if float(np.linalg.norm(b[:-1] + along[:, None] * step - p, axis=1).min()) > reach:
                return False
        return True

    def _lies_on(self, surface: _Surface, groups: list) -> bool:
        pts = self._looks(groups)
        if not np.isfinite(pts).all():
            return False
        g = surface.geom
        off = np.linalg.norm(g.evaluate(g.invert(pts)) - pts, axis=1)
        return float(off.max()) <= NOWHERE_NEAR * float(np.linalg.norm(np.ptp(pts, axis=0)))

    def _chains(self, groups: list) -> bool:
        """Whether the members of a boundary meet end to end, once round (either end of each: a member
        may be written the other way round)."""
        pts = self._looks(groups)
        if not np.isfinite(pts).all():
            return False
        reach = AGREE * float(np.linalg.norm(np.ptp(pts, axis=0)))
        ends = [(group[0].ends()[0], group[-1].ends()[1]) for group in groups if group]
        for k, (a, b) in enumerate(ends):
            c, d = ends[(k + 1) % len(ends)]
            if len(ends) == 1:
                return _gap(a, b) <= reach
            if min(_gap(a, c), _gap(a, d), _gap(b, c), _gap(b, d)) > reach:
                return False
        return True

    def _groups(self, pointer: int) -> list:
        """The pieces of a boundary's curve, those of each member of a composite curve together."""
        pieces = self._pieces(pointer)
        i = self.file.at(pointer)
        if self.file.kind[i] != 102:
            return [pieces]
        f = self.file.fields(i)
        groups, at = [], 0
        for p in f[1:1 + _int(f[0])]:
            count = len(self._pieces(_int(p)))
            groups.append(pieces[at:at + count])
            at += count
        return groups

    def _loop(self, face: _Face, number: int, groups: list, edges: list) -> None:
        loop, end = [], None
        made = [[_Edge(c, number) for c in group] for group in groups if group]
        for k, group in enumerate(made):
            # Each member runs on from where the one before it ends. A member written the other way round
            # is turned, all its pieces with it: only when that is clearly nearer, so that one which
            # closes on itself (a whole circle), or runs straight back along the one before it (a seam),
            # is taken the way it is written.
            forward = True
            a, b = group[0].a, group[-1].b
            slack = 1e-6 * max(float(np.linalg.norm(e.looks - a, axis=1).max()) for e in group)
            if len(made) > 1 and _gap(a, b) > slack:
                if k == 0:
                    na, nb = made[1][0].a, made[1][-1].b
                    forward = min(_gap(b, na), _gap(b, nb)) <= min(_gap(a, na), _gap(a, nb)) + slack
                else:
                    forward = _gap(end, a) <= _gap(end, b) + slack
            end = b if forward else a
            for e in (group if forward else group[::-1]):
                loop.append((len(edges), forward))
                edges.append(e)
        face.loops.append(loop)

    def _trimmed(self, i: int, faces: list, edges: list) -> None:
        f = self.file.fields(i)
        if len(f) < 4:
            raise ValueError("a trimmed surface of fewer than four fields")
        self.placed.spend()
        inner = _int(f[2])
        if inner < 0 or inner > len(f) - 4:
            raise ValueError("a trimmed surface that lists more boundaries than it has")
        surface = self._surface(_int(f[0]))
        face = _Face(surface, i, self.file.colour[i], self.file.label[i])
        outer = _int(f[3])
        if _int(f[1]) and outer:
            self._boundary(face, len(faces), outer, edges)
        else:
            self._whole(face, len(faces), edges)
        for p in f[4:4 + inner]:
            self._boundary(face, len(faces), _int(p), edges)
        faces.append(face)

    def _whole(self, face: _Face, number: int, edges: list) -> None:
        """The boundary of a surface that is trimmed by nothing but its own limits: the four sides of
        its parameters, once round."""
        surface = face.surface
        if surface.at is None or surface.domain is None:
            raise _unread("a surface without limits that is used whole")
        u0, u1, v0, v1 = surface.domain
        at = surface.at
        corners = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        pieces = []
        for k in range(4):
            a, b = np.array(corners[k]), np.array(corners[(k + 1) % 4])

            def side(t, a=a, b=b):
                return at(a + t[:, None] * (b - a))

            pieces.append(_Curve(side, 0.0, 1.0, marks=np.linspace(0.0, 1.0, 17)))
        self._loop(face, number, [pieces], edges)

    # ---- closing loose faces: which boundary pieces are one edge

    def _sew(self, faces: list, edges: list) -> tuple:
        """Finds the corners and the edges that faces share. Gives (the faces in groups that hang
        together, the tolerance used). Every edge then knows the edge that stands for it (same)."""
        looks = np.concatenate([e.looks for e in edges]) if edges else np.zeros((0, 3))
        size = float(np.linalg.norm(np.ptp(looks, axis=0))) if len(looks) else 0.0
        tol = min(max(self.file.resolution, TOLERANCE * size), MAX_TOLERANCE * size)
        # a piece without length (the tip of a cone, written as a line) bounds nothing
        live = [k for k, e in enumerate(edges) if float(np.linalg.norm(e.looks - e.a, axis=1).max()) > tol]
        if len(live) < len(edges):
            kept = set(live)
            for face in faces:
                face.loops = [[use for use in loop if use[0] in kept] for loop in face.loops]
        # corners: the ends that lie within the tolerance of each other
        ends = np.array([p for k in live for p in (edges[k].a, edges[k].b)]).reshape(-1, 3)
        corner = _clusters(ends, tol).tolist()
        # ... and the end of each piece of a boundary and the start of the next: a boundary is one closed
        # curve, so they are one corner by what the file says, however exactly its numbers put them
        # (up to the coarsest tolerance a file is believed to mean)
        place = {k: n for n, k in enumerate(live)}

        def top(c):
            while corner[c] != c:
                corner[c] = corner[corner[c]]
                c = corner[c]
            return c

        for face in faces:
            for loop in face.loops:
                for (k, forward), (j, onward) in zip(loop, loop[1:] + loop[:1]):
                    end, start = 2 * place[k] + (1 if forward else 0), 2 * place[j] + (0 if onward else 1)
                    if _gap(ends[end], ends[start]) <= MAX_TOLERANCE * size:
                        a, b = top(end), top(start)
                        corner[max(a, b)] = min(a, b)
        corner = [top(c) for c in range(len(corner))]
        for n, k in enumerate(live):
            edges[k].va, edges[k].vb = corner[2 * n], corner[2 * n + 1]
        self.corners = {}
        for n, c in enumerate(corner):
            self.corners.setdefault(c, ends[n])
        # edges between the same two corners that run along the same path
        between: dict = {}
        for k in live:
            e = edges[k]
            between.setdefault((min(e.va, e.vb), max(e.va, e.vb)), []).append(k)
        group = list(range(len(faces)))  # which faces hang together

        def find(x):
            while group[x] != x:
                group[x] = group[group[x]]
                x = group[x]
            return x

        def pair(k, j, against):
            edges[j].same, edges[j].turned = k, against != edges[k].turned
            group[find(edges[j].face)] = find(edges[k].face)

        crowded = []
        for members in between.values():
            alike: list = []  # (the edges that run along one path, whether each runs against the first)
            for k in members:
                for path in alike:
                    way = _along(edges[path[0][0]], edges[k], tol)
                    if way is not None:
                        path.append((k, way < 0))
                        break
                else:
                    alike.append([(k, False)])
            for path in alike:
                if len(path) == 2:
                    pair(path[0][0], path[1][0], path[1][1])
                elif len(path) > 2:
                    crowded.append(path)
        # More than two along one path (two solids that touch there, a sheet standing on an edge): two
        # of them are one edge when they are of one face (a seam) or of faces that hang together
        # already; then a face that hangs on nothing yet goes to one that does; then whatever is left.
        sizes: dict = {}
        for path in crowded:
            for x in range(len(faces)):
                sizes[find(x)] = sizes.get(find(x), 0) + 1
            left = list(path)

            def rank(p, q):
                fp, fq = find(edges[p[0]].face), find(edges[q[0]].face)
                if fp == fq:
                    return 0
                lone = (sizes.get(fp, 1) == 1) + (sizes.get(fq, 1) == 1)
                return {1: 1, 0: 2, 2: 3}[lone]

            while len(left) > 1:
                best = min(((rank(p, q), a, b) for a, p in enumerate(left) for b, q in enumerate(left) if a < b))
                _, a, b = best
                p, q = left[a], left[b]
                edges[q[0]].same, edges[q[0]].turned = p[0], (p[1] != q[1]) != edges[p[0]].turned
                group[find(edges[q[0]].face)] = find(edges[p[0]].face)
                left = [m for n, m in enumerate(left) if n not in (a, b)]
                sizes.clear()
                for x in range(len(faces)):
                    sizes[find(x)] = sizes.get(find(x), 0) + 1
        together: dict = {}
        for x in range(len(faces)):
            together.setdefault(find(x), []).append(x)
        return list(together.values()), tol

    # ---- one mesh: faces that hang together

    def _mesh(self, faces: list, edges: list, members: list, q: Quality):
        mesher = Mesher(q, self.budget, MAX_TRIANGLES, "IGES")
        corners: dict = {}
        cut: dict = {}

        def corner(c):
            got = corners.get(c)
            if got is None:
                got = corners[c] = (mesher.new_points(1)[0], self.corners[c])
            return got

        def points(k):
            got = cut.get(k)
            if got is None:
                e = edges[k]
                pts = e.curve.points(q)
                (ga, pa), (gb, pb) = corner(e.va), corner(e.vb)
                pts[0], pts[-1] = pa, pb
                got = cut[k] = (np.concatenate([[ga], mesher.new_points(len(pts) - 2), [gb]]).astype(np.int64), pts)
            return got

        for number in members:
            face = faces[number]
            segs = []
            for loop in face.loops:
                seg = []
                for k, forward in loop:
                    e = edges[k]
                    gids, pts = points(k if e.same is None else e.same)
                    if forward == e.turned:
                        gids, pts = gids[::-1], pts[::-1]
                    seg.append((gids, pts))
                if seg:
                    segs.append(seg)
            mesher.tag = number
            mesher.face(face.surface.geom, False, segs, (), self._side(face, segs))
        positions, tri = mesher.finish()
        return positions, _facing(positions, tri, mesher.owners), mesher.owners

    @staticmethod
    def _side(face: _Face, segs: list) -> bool:
        """Whether a face's boundary runs with the face on its left, seen from outside. It matters on
        a sphere, where a closed curve has the sphere on both its sides. An IGES face is the part of
        its surface's parameters that its boundary encloses. So a point that the boundary encloses in
        those parameters is in the face (found when the file gives the boundary that way); and the
        face never reaches over the line where the parameters begin and end (a boundary may run along
        that line, not across it), so a point of that line that is not on the boundary is outside it."""
        surface = face.surface
        s = surface.geom
        if s.kind != "sphere" or surface.at is None or surface.domain is None or not segs:
            return True
        loops = [np.concatenate([pts[:-1] for _, pts in seg]) for seg in segs]
        loops = [loop for loop in loops if len(loop) >= 3]
        if not loops:
            return True
        every = np.concatenate(loops)
        if face.inside is not None:  # seen from the far side of the sphere: is the point inside the outer boundary?
            away = -(face.inside - s.o) / s.r
            if float(np.linalg.norm(every - (s.o + s.r * away), axis=1).min()) > 1e-3 * s.r:
                chart = _Stereo(s, away)
                outer = chart.points(loops[0])
                return (_area(outer) > 0) == bool(_inside(chart.points(face.inside[None])[0], outer))
        u0, u1, v0, _ = surface.domain
        us = np.linspace(u0, u1, 33)
        seam = surface.at(np.stack([us, np.full(len(us), v0)], axis=1))
        clear = np.array([float(np.linalg.norm(every - p, axis=1).min()) for p in seam])
        best = int(clear.argmax())
        if not clear[best] > 1e-3 * s.r:
            return True
        chart = _Stereo(s, (seam[best] - s.o) / s.r)
        areas = [_area(chart.points(loop)) for loop in loops]
        return bool(areas[int(np.argmax(np.abs(areas)))] > 0)

    def scene(self, mesh: bool = True) -> Scene:
        file = self.file
        faces: list = []
        edges: list = []
        for i in range(file.count):
            kind = file.kind[i]
            if kind not in _FACES and kind not in _ALONE:
                continue  # (curves, points and notes by themselves are left out, as a STEP file's wires are)
            if not self._shown(i) or (kind == 108 and file.form[i] == 0):
                continue
            if kind == 144:
                self._trimmed(i, faces, edges)
            elif kind in _FACES:
                raise _unread(_called(kind))
            else:
                raise _unread(f"{_called(kind)} that stands by itself, not as the surface of a trimmed one")
        if not faces:
            raise MeshportError("This IGES file has no surfaces in it")
        groups, tol = self._sew(faces, edges)
        root = Node("IGES", _UP @ np.diag([0.001 * self.unit, 0.001 * self.unit, 0.001 * self.unit, 1.0]))
        for count, members in enumerate(groups, 1):
            used = {k for n in members for loop in faces[n].loops for k, _ in loop}
            shared = {edges[k].same for k in used if edges[k].same is not None}
            free = sum(1 for k in used if edges[k].same is None and k not in shared)
            name = f"solid {count}" if not free else f"surface {count}"
            self.sewn.append({"name": name, "faces": len(members), "shared_edges": len(shared), "free_edges": free,
                              "closed": free == 0, "tolerance": tol})
            if not mesh:
                continue
            looks = np.concatenate([edges[k].looks for k in used]) if used else np.zeros((0, 3))
            if not len(looks):
                looks = np.concatenate([faces[n].surface.geom.box() for n in members])
            own = float(np.linalg.norm(np.ptp(looks, axis=0))) if len(looks) else 0.0
            if not (own > 0 and math.isfinite(own)):
                raise MeshportError("This IGES file has surfaces without size")
            positions, tri, owners = self._mesh(faces, edges, members, Quality(own * self.gap, self.steps, own / 5000))
            if not np.isfinite(positions).all():
                raise ValueError("points without a place")
            if not len(tri):
                continue
            made = Mesh(name, positions, np.full(len(tri), 3, np.int64), tri.ravel().astype(np.int64))
            node = Node(name, np.eye(4), made)
            self._paint(node, faces, owners)
            root.children.append(node)
        if mesh and not root.children:
            raise MeshportError("This IGES file has no surfaces in it")
        return Scene([root])

    # ---- colours

    def _colour(self, value: int):
        """(name, red, green, blue) of a directory entry's colour: one of the eight numbered colours, or
        (negative) a pointer to a colour definition; None when it has none or it can't be followed."""
        if value in _COLOURS:
            return (_COLOUR_NAMES[value], *_COLOURS[value])
        if value >= 0:
            return None
        try:
            i = self.file.at(-value)
            if self.file.kind[i] != 314:
                return None
            f = self.file.fields(i)
            rgb = tuple(min(max(_real(x) / 100.0, 0.0), 1.0) for x in (f + ["", "", ""])[:3])
            name = str(f[3]).strip() if len(f) > 3 and isinstance(f[3], _Text) else ""
            return (name or "colour {:g} {:g} {:g}".format(*rgb), *rgb)
        except DAMAGED:
            return None

    def _paint(self, node: Node, faces: list, owners: np.ndarray) -> None:
        used = np.unique(owners).tolist()
        looks = {n: self._colour(faces[n].colour) for n in used}
        if not any(looks.values()):
            return
        keys = list(dict.fromkeys(looks.values()))
        node.materials = [Material("default") if k is None else Material(k[0], (k[1], k[2], k[3], 1.0)) for k in keys]
        if len(keys) > 1:
            slot = np.zeros(max(used) + 1, np.int64)
            for n in used:
                slot[n] = keys.index(looks[n])
            node.mesh.face_materials = slot[owners]


def _gap(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(a - b))


def _clusters(points: np.ndarray, tol: float) -> np.ndarray:
    """For each point the number of the group of points it belongs to: points within tol of each
    other are one group (and so are points joined by a chain of such)."""
    n = len(points)
    label = list(range(n))
    if not n:
        return np.zeros(0, np.int64)

    def find(x):
        while label[x] != x:
            label[x] = label[label[x]]
            x = label[x]
        return x

    cell = max(tol, 1e-300) * 2.0
    keys = np.floor(points / cell).astype(np.int64)
    boxes: dict = {}
    for k, key in enumerate(map(tuple, keys.tolist())):
        boxes.setdefault(key, []).append(k)
    around = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)]
    for (x, y, z), mine in boxes.items():
        near = [j for dx, dy, dz in around for j in boxes.get((x + dx, y + dy, z + dz), ())]
        if len(near) < 2:
            continue
        there = points[near]
        for k in mine:
            close = np.flatnonzero(np.linalg.norm(there - points[k], axis=1) <= tol)
            for j in close:
                a, b = find(k), find(near[j])
                if a != b:
                    label[max(a, b)] = min(a, b)
    return np.array([find(k) for k in range(n)], np.int64)


def _along(one: _Edge, other: _Edge, tol: float):
    """Whether two edges between the same corners run along the same path: +1 when they do and the
    same way, -1 the other way, None when they are two paths."""
    closed = one.va == one.vb
    ways = (1, -1) if closed else ((1,) if one.va == other.va else (-1,))
    for way in ways:  # the same curve, cut the same way: its points fall on each other
        if float(np.linalg.norm(one.looks - other.looks[::way], axis=1).max()) <= tol:
            return way
    span = float(np.linalg.norm(np.diff(other.looks, axis=0), axis=1).sum())
    if float(np.linalg.norm(other.looks - one.looks[2], axis=1).min()) > span:
        return None
    where = []
    for a, b in ((one, other), (other, one)):
        c = b.curve
        t = nearest_param(c.f, c.lo, c.hi, a.looks[1:4])
        if float(np.linalg.norm(c.f(t) - a.looks[1:4], axis=1).max()) > tol:
            return None
        where.append(t)
    if not closed:
        return ways[0]
    return 1 if where[0][2] > where[0][0] else -1


def _facing(positions: np.ndarray, tri: np.ndarray, owners: np.ndarray) -> np.ndarray:
    """tri with the triangles of each face turned so that across every edge two faces share they
    face the same way, and all of them out of the solid when the mesh is closed. (A trimmed surface
    doesn't say which of its sides is the outside.)"""
    if not len(tri):
        return tri
    n = int(tri.max()) + 1
    a, b = tri.ravel(), tri[:, [1, 2, 0]].ravel()
    key = np.minimum(a, b).astype(np.int64) * n + np.maximum(a, b)
    order = np.argsort(key, kind="stable")
    ks = key[order]
    start = np.flatnonzero(np.concatenate([[True], ks[1:] != ks[:-1]]))
    count = np.diff(np.concatenate([start, [len(ks)]]))
    two = start[count == 2]
    h1, h2 = order[two], order[two + 1]
    f1, f2 = owners[h1 // 3], owners[h2 // 3]
    against = (a[h1] < b[h1]) == (a[h2] < b[h2])  # both run along the edge the same way: one of the two faces is turned
    differ = f1 != f2
    links = np.unique(np.stack([f1[differ], f2[differ], against[differ]], axis=1), axis=0)
    next_to: dict = {}
    for p, q, turn in links.tolist():
        next_to.setdefault(p, []).append((q, turn))
        next_to.setdefault(q, []).append((p, turn))
    turned: dict = {}
    for first in np.unique(owners).tolist():
        if first in turned:
            continue
        turned[first] = False
        todo = [first]
        while todo:
            p = todo.pop()
            for q, turn in next_to.get(p, ()):
                if q not in turned:
                    turned[q] = turned[p] != bool(turn)
                    todo.append(q)
    flip = np.zeros(int(owners.max()) + 1, bool)
    for face, state in turned.items():
        flip[face] = state
    tri = tri.copy()
    rows = flip[owners]
    tri[rows] = tri[rows][:, ::-1]
    if (count == 2).all():  # closed: out of the solid
        p = positions[tri] - positions.mean(0)
        if float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum()) < 0:
            tri = tri[:, ::-1]
    return tri
