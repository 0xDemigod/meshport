"""Small IGES files written by hand, for test_iges.py: each solid has a volume known from its
formula. Laid out as the published specification (IGES 5.3) has it: lines of 80 columns, a start
section, a global section, two directory lines for every entity and its parameters, each line
with its section's letter in column 73 and its number after it."""

import math

import numpy as np

TWO_PI = 2 * math.pi


class D(float):
    """A real number written with a D for its exponent (double precision), as old systems write them."""


def field(value, double: bool = False) -> str:
    if isinstance(value, str):
        return f"{len(value)}H{value}" if value else ""
    if isinstance(value, D) or (double and isinstance(value, (float, np.floating))):
        mantissa, _, exponent = f"{float(value):.15E}".partition("E")
        return f"{mantissa}D{int(exponent)}"
    if isinstance(value, (bool, int, np.integer)):
        return str(int(value))
    if value is None:
        return ""
    return repr(float(value)).upper()


def wrap(text: str, width: int) -> list:
    return [text[i:i + width] for i in range(0, len(text), width)] or [""]


class IgesWriter:
    """The entities of one file. add() gives back the number other entities point to it by (the
    number of its first directory line)."""

    def __init__(self, unit: int = 2, unit_name: str = "MM", scale=1.0, resolution=1e-6, delimiters: str = ",;",
                 start: str = "written by hand for meshport's tests", double: bool = False):
        self.unit, self.unit_name, self.scale, self.resolution = unit, unit_name, scale, resolution
        self.double = double  # every real number with a D for its exponent
        self.pd, self.rd = delimiters
        self.start = start
        self.entries: list = []

    def add(self, kind: int, *params, form: int = 0, matrix: int = 0, status: str = "00000000", colour: int = 0,
            level: int = 0, label: str = "", lines: int | None = None, back: int | None = None) -> int:
        self.entries.append({"kind": kind, "params": list(params), "form": form, "matrix": matrix, "status": status,
                             "colour": colour, "level": level, "label": label, "lines": lines, "back": back})
        return 2 * len(self.entries) - 1

    def record(self, kind: int, params: list) -> list:
        """The parameter lines of one entity: fields are not split over lines, strings are."""
        pieces = [field(kind) + self.pd] + [field(p, self.double) + self.pd for p in params]
        pieces[-1] = pieces[-1][:-1] + self.rd
        lines, cur = [], ""
        for piece in pieces:
            if len(cur) + len(piece) > 64:
                if cur and len(piece) <= 64:
                    lines.append(cur)
                    cur = ""
                while len(cur) + len(piece) > 64:  # a string longer than a line: on to column 1 of the next
                    room = 64 - len(cur)
                    lines.append(cur + piece[:room])
                    cur, piece = "", piece[room:]
            cur += piece
        return [*lines, cur] if cur else lines

    def globals(self) -> str:
        head = "" if (self.pd, self.rd) == (",", ";") else f"1H{self.pd}"
        second = "" if self.rd == ";" else f"1H{self.rd}"
        rest = ["meshport test", "test.igs", "meshport tests", "1", 32, 38, 6, 308, 15, "meshport test", self.scale, self.unit,
                self.unit_name, 1, 0.01, "20260101.000000", self.resolution, 1000.0, "Pure Tech", "Pure Tech", 11, 0,
                "20260101.000000", ""]
        return self.pd.join([head, second, *(field(v) for v in rest)]) + self.rd

    def text(self) -> str:
        out = [f"{line:72s}S{n:7d}" for n, line in enumerate(wrap(self.start, 72), 1)]
        s = len(out)
        g = wrap(self.globals(), 72)
        out += [f"{line:72s}G{n:7d}" for n, line in enumerate(g, 1)]
        records, at = [], 1
        directory = []
        for n, e in enumerate(self.entries):
            lines = self.record(e["kind"], e["params"])
            first = 2 * n + 1
            a = f"{e['kind']:8d}{at:8d}{0:8d}{0:8d}{e['level']:8d}{0:8d}{e['matrix']:8d}{0:8d}{e['status']:>8s}"
            b = f"{e['kind']:8d}{0:8d}{e['colour']:8d}{len(lines) if e['lines'] is None else e['lines']:8d}{e['form']:8d}" \
                f"{'':8s}{'':8s}{e['label']:>8s}{0:8d}"
            directory += [f"{a}D{first:7d}", f"{b}D{first + 1:7d}"]
            for line in lines:
                records.append(f"{line:64s} {first if e['back'] is None else e['back']:7d}P{at:7d}")
                at += 1
        out += directory + records
        out.append(f"{f'S{s:7d}G{len(g):7d}D{len(directory):7d}P{len(records):7d}':72s}T{1:7d}")
        return "\n".join(out) + "\n"

    def file(self) -> bytes:
        return self.text().encode("latin-1")

    # ---- curves and surfaces

    def line(self, a, b, **more) -> int:
        return self.add(110, *a, *b, status="00010000", **more)

    def matrix(self, rows, form: int = 0, **more) -> int:
        return self.add(124, *np.asarray(rows, float)[:3, :4].ravel(), form=form, **more)

    def arc(self, centre, start, end, z: float = 0.0, matrix: int = 0, **more) -> int:
        """In its own plane z = const: counter-clockwise from start to end (the whole circle when they are the same)."""
        return self.add(100, z, *centre, *start, *end, matrix=matrix, status="00010000", **more)

    def composite(self, curves: list, **more) -> int:
        return self.add(102, len(curves), *curves, status="00010000", **more)

    def bspline_curve(self, degree: int, points, knots, weights=None, span=None, **more) -> int:
        points = np.asarray(points, float).reshape(-1, 3)
        n = len(points)
        weights = np.ones(n) if weights is None else np.asarray(weights, float)
        span = (knots[degree], knots[n]) if span is None else span
        flat = bool(np.ptp(points[:, 2]) == 0)
        return self.add(126, n - 1, degree, int(flat), 0, int(bool((weights == 1).all())), 0, *knots, *weights, *points.ravel(),
                        *span, 0.0, 0.0, 1.0 if flat else 0.0, status="00010000", **more)

    def plane(self, normal, d: float, **more) -> int:
        return self.add(108, *normal, d, 0, 0.0, 0.0, 0.0, 0.0, status="00010000", **more)

    def revolution(self, axis: int, curve: int, start: float = 0.0, end: float = TWO_PI, **more) -> int:
        return self.add(120, axis, curve, start, end, status="00010000", **more)

    def tabulated(self, curve: int, far, **more) -> int:
        return self.add(122, curve, *far, status="00010000", **more)

    def bspline_surface(self, pu: int, pv: int, points, ku, kv, weights=None, **more) -> int:
        """points[i][j] is the control point number i along u and j along v; the file lists u fastest."""
        points = np.asarray(points, float)
        nu, nv = points.shape[:2]
        weights = np.ones((nu, nv)) if weights is None else np.asarray(weights, float)
        return self.add(128, nu - 1, nv - 1, pu, pv, 0, 0, int(bool((weights == 1).all())), 0, 0, *ku, *kv,
                        *weights.T.ravel(), *points.transpose(1, 0, 2).ravel(), ku[pu], ku[nu], kv[pv], kv[nv],
                        status="00010000", **more)

    def on_surface(self, surface: int, curve: int = 0, flat: int = 0, prefer: int | None = None, **more) -> int:
        """A curve on a surface (142): the curve in space, the curve in the surface's parameters, or both."""
        prefer = (3 if flat and curve else 1 if flat else 2) if prefer is None else prefer
        return self.add(142, 0, surface, flat, curve, prefer, status="00010500", **more)

    def trimmed(self, surface: int, outer: int, inner=(), status: str = "00000000", **more) -> int:
        return self.add(144, surface, 1 if outer else 0, len(inner), outer, *inner, status=status, **more)

    def face(self, surface: int, loops: list, **more) -> int:
        """A trimmed surface whose boundaries are given as lists of curves in space, the outer one first."""
        bounds = [self.on_surface(surface, self.composite(loop) if len(loop) > 1 else loop[0]) for loop in loops]
        return self.trimmed(surface, bounds[0], bounds[1:], **more)


# ---- solids written as loose trimmed surfaces, with no word of which faces share an edge

def box(w: IgesWriter, lo=(0.0, 0.0, 0.0), hi=(10.0, 20.0, 30.0), skip=(), moved=None, short=None, **more) -> list:
    """Six planes, each trimmed by four lines: volume (hi - lo) multiplied out. skip: faces left out
    (0..5: x low, x high, y low, y high, z low, z high); moved: {face: a shift of that face alone};
    short: {face: (which of its four lines, how far short of its end that line stops)}."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    faces = []
    for axis in range(3):
        for side, at in enumerate((lo[axis], hi[axis])):
            number = 2 * axis + side
            if number in skip:
                continue
            shift = np.asarray((moved or {}).get(number, (0.0, 0.0, 0.0)), float)
            u, v = (axis + 1) % 3, (axis + 2) % 3
            corners = []
            for cu, cv in ((lo[u], lo[v]), (hi[u], lo[v]), (hi[u], hi[v]), (lo[u], hi[v])):
                p = np.zeros(3)
                p[axis], p[u], p[v] = at, cu, cv
                corners.append(p + shift)
            normal = np.zeros(3)
            normal[axis] = 1.0
            plane = w.plane(normal, float(normal @ corners[0]))
            lines = [[corners[k], corners[(k + 1) % 4]] for k in range(4)]
            if number in (short or {}):
                which, by = short[number]
                a, b = lines[which]
                lines[which][1] = b - by * unit(b - a)
            faces.append(w.face(plane, [[w.line(a, b) for a, b in lines]], **more))
    return faces


def unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def turned_about_x(z: float, y: float = 0.0, x: float = 0.0) -> list:
    """The matrix that turns a circle over (half a turn about the x axis) and lifts it to z: a circular
    arc always runs counter-clockwise in its own plane, so one that must run the other way is turned."""
    return [[1.0, 0.0, 0.0, x], [0.0, -1.0, 0.0, y], [0.0, 0.0, -1.0, z]]


def cylinder(w: IgesWriter, radius: float = 5.0, height: float = 20.0, flat: bool = False, prefer: int | None = None,
             whole: bool = False, **more) -> list:
    """A surface of revolution (a line turned about the z axis) and two planes: volume pi r^2 h.
    flat: its boundary also in the surface's parameters (how far along the line, the angle);
    prefer: which of the two the file says to use; whole: the side given no boundary at all (it is
    its surface's own limits)."""
    axis = w.line((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    side = w.revolution(axis, w.line((radius, 0.0, 0.0), (radius, 0.0, height)))
    start = (radius, 0.0)
    top = w.matrix(turned_about_x(height))
    if whole:
        faces = [w.trimmed(side, 0, **more)]
    else:
        loop = w.composite([w.arc((0.0, 0.0), start, start), w.line((radius, 0.0, 0.0), (radius, 0.0, height)),
                            w.arc((0.0, 0.0), start, start, matrix=top), w.line((radius, 0.0, height), (radius, 0.0, 0.0))])
        in_uv = 0
        if flat:
            in_uv = w.composite([w.line((0.0, 0.0, 0.0), (0.0, TWO_PI, 0.0)), w.line((0.0, TWO_PI, 0.0), (1.0, TWO_PI, 0.0)),
                                 w.line((1.0, TWO_PI, 0.0), (1.0, 0.0, 0.0)), w.line((1.0, 0.0, 0.0), (0.0, 0.0, 0.0))])
        faces = [w.trimmed(side, w.on_surface(side, loop, in_uv, prefer), **more)]
    faces.append(w.face(w.plane((0.0, 0.0, 1.0), 0.0), [[w.arc((0.0, 0.0), start, start)]], **more))
    faces.append(w.face(w.plane((0.0, 0.0, 1.0), height), [[w.arc((0.0, 0.0), start, start, z=height)]], **more))
    return faces


BUMP = np.array([[4.0, 4.0, 4.0], [4.0, 10.0, 4.0], [4.0, 4.0, 4.0]])  # the heights of the free-form top's control points


def bump(w: IgesWriter, a: float = 12.0, b: float = 8.0, heights=BUMP, whole: bool = False, **more) -> list:
    """A block whose top is a free-form surface (a Bezier patch of degree 2 by 2 over the a by b
    rectangle, its control points at the heights given): volume a b times the mean of the heights."""
    heights = np.asarray(heights, float)
    knots = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
    net = np.array([[[a * i / 2, b * j / 2, heights[i, j]] for j in range(3)] for i in range(3)])
    top = w.bspline_surface(2, 2, net, knots, knots)
    rims = [net[:, 0], net[2, :], net[::-1, 2], net[0, ::-1]]  # once round the top: y low, x high, y high, x low
    if whole:
        faces = [w.trimmed(top, 0, **more)]
    else:
        faces = [w.face(top, [[w.bspline_curve(2, rim, knots) for rim in rims]], **more)]
    for rim, normal in zip(rims, ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0))):
        start, end = rim[0], rim[-1]
        foot_start, foot_end = (start[0], start[1], 0.0), (end[0], end[1], 0.0)
        loop = [w.line(foot_start, foot_end), w.line(foot_end, end), w.bspline_curve(2, rim[::-1], knots), w.line(start, foot_start)]
        faces.append(w.face(w.plane(normal, float(np.dot(normal, start))), [loop], **more))
    corners = [(0.0, 0.0, 0.0), (a, 0.0, 0.0), (a, b, 0.0), (0.0, b, 0.0)]
    faces.append(w.face(w.plane((0.0, 0.0, 1.0), 0.0), [[w.line(corners[k], corners[(k + 1) % 4]) for k in range(4)]], **more))
    return faces


def bump_volume(a: float = 12.0, b: float = 8.0, heights=BUMP) -> float:
    return a * b * float(np.mean(heights))


def prism(w: IgesWriter, outline, height: float = 6.0, **more) -> list:
    """A flat outline swept straight up: every side a tabulated cylinder (122) over its piece of the
    outline, a plane below and one above. outline: pieces as (make, start, end), where make(z) adds
    that piece's curve at height z and start and end are its (x, y) ends; the pieces run on from
    each other, once round. The pieces of the upper rim are written the way the lower ones run,
    which is the wrong way round for the side's own boundary: a reader has to turn them. (Only a
    piece that closes on itself can't be told to run the wrong way, so that one is written turned
    over: make(z, True).)"""
    faces = []
    for make, start, end in outline:
        closed = tuple(start) == tuple(end)
        side = w.tabulated(make(0.0), (start[0], start[1], height))
        if closed:  # a whole oval: the seam there and back between the two rims
            loop = [make(0.0), w.line((*start, 0.0), (*start, height)), make(height, True), w.line((*start, height), (*start, 0.0))]
        else:
            loop = [make(0.0), w.line((*end, 0.0), (*end, height)), make(height), w.line((*start, height), (*start, 0.0))]
        faces.append(w.face(side, [loop], **more))
    faces.append(w.face(w.plane((0.0, 0.0, 1.0), 0.0), [[make(0.0) for make, _, _ in outline]], **more))
    faces.append(w.face(w.plane((0.0, 0.0, 1.0), height), [[make(height) for make, _, _ in outline]], **more))
    return faces


def conic(w: IgesWriter, coefficients, start, end, z: float = 0.0, form: int = 1, **more) -> int:
    """A conic arc (104) in the standard position: A x^2 + B x y + C y^2 + D x + E y + F = 0 at height z."""
    return w.add(104, *coefficients, z, *start, *end, form=form, status="00010000", **more)


def ellipse_outline(w: IgesWriter, a: float = 6.0, b: float = 3.0) -> list:
    """A whole ellipse as one conic arc that ends where it starts: area pi a b."""
    def oval(z, turned=False):
        if turned:
            return conic(w, (1 / a ** 2, 0.0, 1 / b ** 2, 0.0, 0.0, -1.0), (a, 0.0), (a, 0.0), 0.0, 1, matrix=w.matrix(turned_about_x(z)))
        return conic(w, (1 / a ** 2, 0.0, 1 / b ** 2, 0.0, 0.0, -1.0), (a, 0.0), (a, 0.0), z, 1)

    return [(oval, (a, 0.0), (a, 0.0))]


def parabola_outline(w: IgesWriter, how: str = "conic") -> list:
    """The parabola y = x^2 from x = -2 to 2, closed by a line at y = 4: area 32 / 3. The arc as a conic
    (104), a parametric spline (112) or a Bezier curve (126); or 21 points along it joined by straight
    lines (106, three numbers each), which is another outline: see chords_area()."""
    def arc(z):
        if how == "conic":
            return conic(w, (1.0, 0.0, 0.0, 0.0, -1.0, 0.0), (-2.0, 4.0), (2.0, 4.0), z, 3)
        if how == "spline":  # two pieces in t = x + 2: x = t - 2, y = (t - 2)^2, each written from its own start
            pieces = []
            for t0 in (0.0, 1.5):
                x0 = t0 - 2.0
                pieces += [x0, 1.0, 0.0, 0.0, x0 * x0, 2 * x0, 1.0, 0.0, z, 0.0, 0.0, 0.0]
            return w.add(112, 3, 1, 3, 2, 0.0, 1.5, 4.0, *pieces, 2.0, 1.0, 0.0, 0.0, 4.0, 4.0, 1.0, 0.0, z, 0.0, 0.0, 0.0,
                         status="00010000")
        if how == "points":
            xs = np.linspace(-2.0, 2.0, 21)
            return w.add(106, 2, len(xs), *np.stack([xs, xs * xs, np.full(len(xs), z)], axis=1).ravel(), form=12, status="00010000")
        return w.bspline_curve(2, [(-2.0, 4.0, z), (0.0, -4.0, z), (2.0, 4.0, z)], [0.0, 0.0, 0.0, 1.0, 1.0, 1.0])

    return [(arc, (-2.0, 4.0), (2.0, 4.0)), (lambda z: w.line((2.0, 4.0, z), (-2.0, 4.0, z)), (2.0, 4.0), (-2.0, 4.0))]


def chords_area(count: int = 21) -> float:
    """The area between the line y = 4 and straight lines through count points of y = x^2, x from -2 to 2."""
    xs = np.linspace(-2.0, 2.0, count)
    return float(16.0 - ((xs[1:] - xs[:-1]) * (xs[1:] ** 2 + xs[:-1] ** 2) / 2).sum())


def hyperbola_outline(w: IgesWriter, a: float = 2.0, b: float = 1.5, y1: float = 3.0) -> tuple:
    """(the outline, its area): the branch x > 0 of x^2 / a^2 - y^2 / b^2 = 1 between y = -y1 and y1,
    closed by a line."""
    x1 = a * math.sqrt(1 + y1 * y1 / (b * b))
    area = 2 * x1 * y1 - a * (y1 * math.sqrt(1 + y1 * y1 / (b * b)) + b * math.asinh(y1 / b))
    return [(lambda z: conic(w, (1 / a ** 2, 0.0, -1 / b ** 2, 0.0, 0.0, -1.0), (x1, -y1), (x1, y1), z, 2), (x1, -y1), (x1, y1)),
            (lambda z: w.line((x1, y1, z), (x1, -y1, z)), (x1, y1), (x1, -y1))], area


IN_XZ = [[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, -1.0, 0.0], [0.0, 1.0, 0.0, 0.0]]       # a curve drawn in x and y, stood up: y becomes z
IN_XZ_OVER = [[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, -1.0, 0.0, 0.0]]  # and turned over: y becomes -z


def about_z(rows, angle: float) -> list:
    c, s = math.cos(angle), math.sin(angle)
    return (np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]) @ np.asarray(rows, float)).tolist()


def ball(w: IgesWriter, radius: float = 7.0) -> int:
    """A sphere as a half circle turned about the z axis (120): its first parameter is the angle up
    from the equator, -pi/2 to pi/2, its second the angle round."""
    half = w.arc((0.0, 0.0), (0.0, -radius), (0.0, radius), matrix=w.matrix(IN_XZ))
    return w.revolution(w.line((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)), half)


def ball_part(w: IgesWriter, radius: float = 7.0, cut: float = 3.0, upper: bool = True, flat: bool = True, **more) -> list:
    """A ball cut by the plane z = cut: the part above it or the part below, as a face of the sphere
    and a disc. The sphere face's boundary runs round the cut and up (or down) the line where the
    sphere's parameters begin and end, to the pole and back. Volume of the upper part:
    pi h^2 (3 r - h) / 3 with h = r - cut. flat: the boundary also in the sphere's parameters."""
    side = ball(w, radius)
    rim = math.sqrt(radius * radius - cut * cut)
    level = math.asin(cut / radius)
    circle = w.arc((0.0, 0.0), (rim, 0.0), (rim, 0.0), z=cut)
    if upper:
        there = w.arc((0.0, 0.0), (rim, cut), (0.0, radius), matrix=w.matrix(IN_XZ))
        back = w.arc((0.0, 0.0), (0.0, -radius), (rim, -cut), matrix=w.matrix(IN_XZ_OVER))
        pole = math.pi / 2
    else:
        there = w.arc((0.0, 0.0), (rim, -cut), (0.0, radius), matrix=w.matrix(IN_XZ_OVER))
        back = w.arc((0.0, 0.0), (0.0, -radius), (rim, cut), matrix=w.matrix(IN_XZ))
        pole = -math.pi / 2
    in_uv = 0
    if flat:
        in_uv = w.composite([w.line((level, 0.0, 0.0), (level, TWO_PI, 0.0)), w.line((level, TWO_PI, 0.0), (pole, TWO_PI, 0.0)),
                             w.line((pole, TWO_PI, 0.0), (pole, 0.0, 0.0)), w.line((pole, 0.0, 0.0), (level, 0.0, 0.0))])
    faces = [w.trimmed(side, w.on_surface(side, w.composite([circle, there, back]), in_uv), **more)]
    faces.append(w.face(w.plane((0.0, 0.0, 1.0), cut), [[w.arc((0.0, 0.0), (rim, 0.0), (rim, 0.0), z=cut)]], **more))
    return faces


def ball_window(w: IgesWriter, radius: float = 7.0, up=(0.2, 0.9), round_=(0.5, 1.7), backwards: bool = False, **more) -> int:
    """One face of a sphere, away from its poles and from the line where its parameters begin and end:
    between two heights (angles up from the equator) and two angles round. Area
    r^2 (sin up1 - sin up0) (round1 - round0). Its boundary is given in space only, once round, or
    backwards: the other way round."""
    side = ball(w, radius)
    pieces = []
    for level in up:  # the two level arcs, each counter-clockwise seen from above
        r, z = radius * math.cos(level), radius * math.sin(level)
        pieces.append(w.arc((0.0, 0.0), (r * math.cos(round_[0]), r * math.sin(round_[0])),
                            (r * math.cos(round_[1]), r * math.sin(round_[1])), z=z))
    for angle in round_:  # the two arcs upward
        start = (radius * math.cos(up[0]), radius * math.sin(up[0]))
        end = (radius * math.cos(up[1]), radius * math.sin(up[1]))
        pieces.append(w.arc((0.0, 0.0), start, end, matrix=w.matrix(about_z(IN_XZ, angle))))
    loop = [pieces[0], pieces[3], pieces[1], pieces[2]]
    return w.face(side, [loop[::-1] if backwards else loop], **more)


def cone(w: IgesWriter, radius: float = 6.0, height: float = 10.0, tip: float = 0.0, **more) -> list:
    """A line from the rim to the tip, turned about the z axis, and a disc: volume pi r^2 h / 3. tip:
    how far from the axis the line ends (a file's numbers put it there to the last digit or not).
    The side's boundary starts with the line to the tip and straight back, then the rim."""
    side = w.revolution(w.line((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)), w.line((radius, 0.0, 0.0), (tip, 0.0, height)))
    loop = [w.line((radius, 0.0, 0.0), (tip, 0.0, height)), w.line((tip, 0.0, height), (radius, 0.0, 0.0)),
            w.arc((0.0, 0.0), (radius, 0.0), (radius, 0.0))]
    return [w.face(side, [loop], **more),
            w.face(w.plane((0.0, 0.0, 1.0), 0.0), [[w.arc((0.0, 0.0), (radius, 0.0), (radius, 0.0))]], **more)]
