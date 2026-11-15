"""Small STEP files written by hand for the tests: boundary representations of simple solids, as a CAD
system would export them (AP214 text, one product, units as asked)."""

from __future__ import annotations

import math

UNITS = {
    "mm": "(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))",
    "metre": "(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT($,.METRE.))",
}


def num(x) -> str:
    text = repr(float(x))
    return text if "." in text or "e" not in text else text.replace("e", ".e")


class StepWriter:
    def __init__(self):
        self.lines: list[str] = []
        self.edges: dict = {}

    def add(self, text: str) -> str:
        self.lines.append(text)
        return f"#{len(self.lines)}"

    def point(self, p) -> str:
        return self.add(f"CARTESIAN_POINT('',({num(p[0])},{num(p[1])},{num(p[2])}))")

    def direction(self, d) -> str:
        return self.add(f"DIRECTION('',({num(d[0])},{num(d[1])},{num(d[2])}))")

    def placement(self, origin=(0, 0, 0), z=(0, 0, 1), x=(1, 0, 0)) -> str:
        return self.add(f"AXIS2_PLACEMENT_3D('',{self.point(origin)},{self.direction(z)},{self.direction(x)})")

    def vertex(self, p) -> str:
        return self.add(f"VERTEX_POINT('',{self.point(p)})")

    def line(self, a, b, pa, pb) -> str:
        d = [q - p for p, q in zip(pa, pb)]
        vector = self.add(f"VECTOR('',{self.direction(d)},1.)")
        return self.add(f"EDGE_CURVE('',{a},{b},{self.add(f'LINE({chr(39)}{chr(39)},{self.point(pa)},{vector})')},.T.)")

    def circle(self, a, b, placement, radius) -> str:
        return self.add(f"EDGE_CURVE('',{a},{b},{self.add(f'CIRCLE({chr(39)}{chr(39)},{placement},{num(radius)})')},.T.)")

    def arcs(self, a, b, placement, radius, turns=(0.0, 0.4, 1.0)) -> str:
        """A whole circle as an edge again, but given as a composite curve: arcs of it joined end to
        end, the last one written back to front and marked as such."""
        q = "''"
        circle = self.add(f"CIRCLE({q},{placement},{num(radius)})")
        segments = []
        for k in range(len(turns) - 1):
            t0, t1, back = turns[k], turns[k + 1], k == len(turns) - 2
            ends = [f"(PARAMETER_VALUE({num(2 * math.pi * t)}))" for t in ((t1, t0) if back else (t0, t1))]
            flag = ".F." if back else ".T."
            arc = self.add(f"TRIMMED_CURVE({q},{circle},{ends[0]},{ends[1]},{flag},.PARAMETER.)")
            segments.append(self.add(f"COMPOSITE_CURVE_SEGMENT(.CONTINUOUS.,{flag},{arc})"))
        curve = self.add(f"COMPOSITE_CURVE({q},({','.join(segments)}),.F.)")
        return self.add(f"EDGE_CURVE({q},{a},{b},{curve},.T.)")

    def edge(self, a, b, curve, how: str = "plain", t0: float = 0.0, t1: float = 1.0) -> str:
        """An edge from a to b along a curve, which it follows from parameter t0 to t1: on the curve
        itself, on a trimmed curve, or on a composite curve of two pieces (the second one written
        back to front and marked as such)."""
        q = "''"

        def trimmed(u0, u1, flag=".T."):
            return self.add(f"TRIMMED_CURVE({q},{curve},(PARAMETER_VALUE({num(u0)})),(PARAMETER_VALUE({num(u1)})),{flag},.PARAMETER.)")

        if how == "trimmed":
            curve = trimmed(t0, t1)
        elif how == "composite":
            middle = t0 + 0.4 * (t1 - t0)
            pieces = [self.add(f"COMPOSITE_CURVE_SEGMENT(.CONTINUOUS.,.T.,{trimmed(t0, middle)})"),
                      self.add(f"COMPOSITE_CURVE_SEGMENT(.CONTINUOUS.,.F.,{trimmed(t1, middle, '.F.')})")]
            curve = self.add(f"COMPOSITE_CURVE({q},({','.join(pieces)}),.F.)")
        return self.add(f"EDGE_CURVE({q},{a},{b},{curve},.T.)")

    def loop(self, edges) -> str:
        oriented = [self.add(f"ORIENTED_EDGE('',*,*,{e},{'.T.' if forward else '.F.'})") for e, forward in edges]
        return self.add(f"EDGE_LOOP('',({','.join(oriented)}))")

    def face(self, surface, loops, same=True, points=()) -> str:
        bounds = [self.add(f"FACE_BOUND('',{self.loop(edges)},.T.)") for edges in loops]
        bounds += [self.add(f"FACE_BOUND('',{self.add(f'VERTEX_LOOP({chr(39)}{chr(39)},{v})')},.T.)") for v in points]
        return self.add(f"ADVANCED_FACE('',({','.join(bounds)}),{surface},{'.T.' if same else '.F.'})")

    def solid(self, faces) -> str:
        return self.add(f"MANIFOLD_SOLID_BREP('',{self.add(f'CLOSED_SHELL({chr(39)}{chr(39)},({chr(44).join(faces)}))')})")

    def sheet(self, faces) -> str:
        shell = self.add(f"OPEN_SHELL('',({','.join(faces)}))")
        return self.add(f"SHELL_BASED_SURFACE_MODEL('',({shell}))")

    def context(self, unit: str) -> str:
        if unit == "inch":
            mm = self.add(UNITS["mm"])
            measure = self.add(f"LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),{mm})")
            length = self.add(f"(CONVERSION_BASED_UNIT('INCH',{measure}) LENGTH_UNIT() NAMED_UNIT({self.add('DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.)')}))")
        else:
            length = self.add(UNITS[unit])
        angle = self.add("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
        return self.add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNIT_ASSIGNED_CONTEXT(({length},{angle})) "
                        "REPRESENTATION_CONTEXT('','3D'))")

    def product(self, representation: str) -> None:
        app = self.add("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
        product = self.add(f"PRODUCT('part','part','',({self.add(f'PRODUCT_CONTEXT({chr(39)}{chr(39)},{app},{chr(39)}mechanical{chr(39)})')}))")
        formation = self.add(f"PRODUCT_DEFINITION_FORMATION('','',{product})")
        frame = self.add(f"PRODUCT_DEFINITION_CONTEXT('part definition',{app},'design')")
        definition = self.add(f"PRODUCT_DEFINITION('design','',{formation},{frame})")
        shape = self.add(f"PRODUCT_DEFINITION_SHAPE('','',{definition})")
        self.add(f"SHAPE_DEFINITION_REPRESENTATION({shape},{representation})")

    def file(self, items, unit: str = "mm", kind: str = "ADVANCED_BREP_SHAPE_REPRESENTATION", places=None) -> bytes:
        """The whole file: the items in one representation, owned by a product. places: put that
        representation into the product's own at each of these origins instead (mapped items)."""
        context = self.context(unit)
        shape = self.add(f"{kind}('',({','.join(items)}),{context})")
        if places is not None:
            origin = self.placement()
            source = self.add(f"REPRESENTATION_MAP({origin},{shape})")
            mapped = [self.add(f"MAPPED_ITEM('',{source},{self.placement(p)})") for p in places]
            shape = self.add(f"SHAPE_REPRESENTATION('',({','.join(mapped)}),{context})")
        self.product(shape)
        body = "\n".join(f"#{i + 1}={line};" for i, line in enumerate(self.lines))
        return ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('test','',(''),(''),'','','');\n"
                "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n"
                + body + "\nENDSEC;\nEND-ISO-10303-21;\n").encode("ascii")


def box(w: StepWriter, a: float, b: float, c: float, origin=(0.0, 0.0, 0.0)) -> str:
    ox, oy, oz = origin
    corners = [(ox + x, oy + y, oz + z) for x in (0, a) for y in (0, b) for z in (0, c)]
    v = [w.vertex(p) for p in corners]
    edges: dict = {}

    def edge(i, j):
        key = (min(i, j), max(i, j))
        if key not in edges:
            edges[key] = w.line(v[key[0]], v[key[1]], corners[key[0]], corners[key[1]])
        return edges[key], i < j

    faces = []
    for ring, normal, x in (((0, 1, 3, 2), (-1, 0, 0), (0, 1, 0)), ((4, 6, 7, 5), (1, 0, 0), (0, 1, 0)),
                            ((0, 4, 5, 1), (0, -1, 0), (1, 0, 0)), ((2, 3, 7, 6), (0, 1, 0), (1, 0, 0)),
                            ((0, 2, 6, 4), (0, 0, -1), (1, 0, 0)), ((1, 5, 7, 3), (0, 0, 1), (1, 0, 0))):
        plane = w.add(f"PLANE('',{w.placement(corners[ring[0]], normal, x)})")
        faces.append(w.face(plane, [[edge(i, j) for i, j in zip(ring, ring[1:] + ring[:1])]]))
    return w.solid(faces)


def cylinder(w: StepWriter, r: float, h: float, seam: bool = True, offset: float = 0.0, pieces: bool = False) -> str:
    """seam: the side is one loop that runs up and down a seam (as most systems write it), or else
    two loops, the bottom and the top circle. offset: the side is given as a surface that far off a
    thinner cylinder. pieces: the two circles are given as composite curves."""
    a, b = w.vertex((r, 0, 0)), w.vertex((r, 0, h))
    circle = w.arcs if pieces else w.circle
    bottom, top = circle(a, a, w.placement(), r), circle(b, b, w.placement((0, 0, h)), r)
    side = w.add(f"CYLINDRICAL_SURFACE('',{w.placement()},{num(r - offset)})")
    if offset:
        side = w.add(f"OFFSET_SURFACE('',{side},{num(offset)},.F.)")
    if seam:
        line = w.line(a, b, (r, 0, 0), (r, 0, h))
        wall = w.face(side, [[(bottom, True), (line, True), (top, False), (line, False)]])
    else:
        wall = w.face(side, [[(bottom, True)], [(top, False)]])
    floor = w.face(w.add(f"PLANE('',{w.placement((0, 0, 0), (0, 0, -1))})"), [[(bottom, False)]])
    roof = w.face(w.add(f"PLANE('',{w.placement((0, 0, h))})"), [[(top, True)]])
    return w.solid([wall, floor, roof])


def sphere(w: StepWriter, r: float) -> str:
    surface = w.add(f"SPHERICAL_SURFACE('',{w.placement()},{num(r)})")
    return w.solid([w.face(surface, [], points=[w.vertex((0, 0, -r))])])


def cone(w: StepWriter, r: float, h: float) -> str:
    """A cone standing on its base, its side one face around the base circle up to the tip."""
    a, tip = w.vertex((r, 0, 0)), w.vertex((0, 0, h))
    base = w.circle(a, a, w.placement(), r)
    side = w.add(f"CONICAL_SURFACE('',{w.placement((0, 0, h), (0, 0, -1))},0.,{num(math.atan2(r, h))})")
    # seen from outside the base circle runs clockwise about the cone's own axis, which points down
    wall = w.face(side, [[(base, True)]], points=[tip])
    floor = w.face(w.add(f"PLANE('',{w.placement((0, 0, 0), (0, 0, -1))})"), [[(base, False)]])
    return w.solid([wall, floor])


def torus(w: StepWriter, major: float, minor: float) -> str:
    a = w.vertex((major + minor, 0, 0))
    around = w.circle(a, a, w.placement(), major + minor)
    tube = w.circle(a, a, w.placement((major, 0, 0), (0, -1, 0)), minor)
    surface = w.add(f"TOROIDAL_SURFACE('',{w.placement()},{num(major)},{num(minor)})")
    return w.solid([w.face(surface, [[(around, True), (tube, True), (around, False), (tube, False)]])])


def bump(w: StepWriter, height: float, lift: float = 0.0, shift: float = 0.0) -> str:
    """A unit square sheet that rises to a bump in the middle: one B-spline surface, straight edges.
    lift: the surface floats that far above its own edges, shift: and lies that far to one side of
    them (files are only so exact)."""
    grid = [[w.point((i / 2 + shift, j / 2, lift + (height if i == j == 1 else 0.0))) for j in range(3)] for i in range(3)]
    rows = ",".join("(" + ",".join(row) + ")" for row in grid)
    surface = w.add(f"B_SPLINE_SURFACE_WITH_KNOTS('',2,2,({rows}),.UNSPECIFIED.,.F.,.F.,.F.,(3,3),(3,3),(0.,1.),(0.,1.),.UNSPECIFIED.)")
    corners = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    v = [w.vertex(p) for p in corners]
    ring = [(w.line(v[i], v[(i + 1) % 4], corners[i], corners[(i + 1) % 4]), True) for i in range(4)]
    return w.sheet([w.face(surface, [ring])])


def half_cone(w: StepWriter, r: float, h: float, side: int = 1) -> str:
    """Half of a cone standing on its base, cut through its axis (side: the half where y is positive,
    or -1 for the other): its curved face runs over the tip, where its two straight edges meet half
    a turn apart."""
    a, b, tip = w.vertex((r, 0, 0)), w.vertex((-r, 0, 0)), w.vertex((0, 0, h))
    arc = w.circle(a, b, w.placement(), r) if side > 0 else w.circle(b, a, w.placement(), r)
    up_a, up_b, across = w.line(a, tip, (r, 0, 0), (0, 0, h)), w.line(b, tip, (-r, 0, 0), (0, 0, h)), w.line(a, b, (r, 0, 0), (-r, 0, 0))
    cone_surface = w.add(f"CONICAL_SURFACE('',{w.placement((0, 0, h), (0, 0, -1))},0.,{num(math.atan2(r, h))})")
    floor = w.add(f"PLANE('',{w.placement((0, 0, 0), (0, 0, -1))})")
    cut = w.add(f"PLANE('',{w.placement((0, 0, 0), (0, -side, 0))})")
    if side > 0:
        loops = ([(arc, True), (up_b, True), (up_a, False)], [(arc, False), (across, True)], [(up_a, True), (up_b, False), (across, False)])
    else:
        loops = ([(arc, True), (up_a, True), (up_b, False)], [(arc, False), (across, False)], [(up_b, True), (up_a, False), (across, True)])
    return w.solid([w.face(surface, [loop]) for surface, loop in zip((cone_surface, floor, cut), loops)])


def bullnose(w: StepWriter, big: float, small: float, height: float) -> str:
    """A round post whose top edge is rounded over: the rounding is a band of a torus between two
    circles, with no seam."""
    top, rim, foot = w.vertex((big, 0, small)), w.vertex((big + small, 0, 0)), w.vertex((big + small, 0, -height))
    c_top = w.circle(top, top, w.placement((0, 0, small)), big)
    c_rim = w.circle(rim, rim, w.placement(), big + small)
    c_foot = w.circle(foot, foot, w.placement((0, 0, -height)), big + small)
    faces = [
        w.face(w.add(f"PLANE('',{w.placement((0, 0, small))})"), [[(c_top, True)]]),
        w.face(w.add(f"TOROIDAL_SURFACE('',{w.placement()},{num(big)},{num(small)})"), [[(c_rim, True)], [(c_top, False)]]),
        w.face(w.add(f"CYLINDRICAL_SURFACE('',{w.placement()},{num(big + small)})"), [[(c_foot, True)], [(c_rim, False)]]),
        w.face(w.add(f"PLANE('',{w.placement((0, 0, -height), (0, 0, -1))})"), [[(c_foot, False)]]),
    ]
    return w.solid(faces)


BOX_FACES = (((0, 1, 3, 2), (-1, 0, 0)), ((4, 6, 7, 5), (1, 0, 0)), ((0, 4, 5, 1), (0, -1, 0)), ((2, 3, 7, 6), (0, 1, 0)),
             ((0, 2, 6, 4), (0, 0, -1)), ((1, 5, 7, 3), (0, 0, 1)))


def tessellated_box(w: StepWriter, a: float, b: float, c: float) -> str:
    """A box the file holds as triangles (AP242 tessellated geometry): strips, a fan and plain
    triangles, one face wound backwards with only its normal to say which way it faces."""
    corners = [(x, y, z) for x in (0, a) for y in (0, b) for z in (0, c)]
    coords = w.add("COORDINATES_LIST('',8,(" + ",".join("(" + ",".join(num(v) for v in p) + ")" for p in corners) + "))")
    faces = []
    for k, (ring, normal) in enumerate(BOX_FACES):
        points = ",".join(str(i + 1) for i in ring)
        facing = "((" + ",".join(num(v) for v in normal) + "))"
        if k < 3:
            faces.append(w.add(f"COMPLEX_TRIANGULATED_FACE('',{coords},4,{facing},$,({points}),((1,2,4,3)),())"))
        elif k == 3:
            faces.append(w.add(f"COMPLEX_TRIANGULATED_FACE('',{coords},4,{facing},$,({points}),(),((1,2,3,4)))"))
        elif k == 4:
            faces.append(w.add(f"TRIANGULATED_FACE('',{coords},4,{facing},$,({points}),((1,2,3),(1,3,4)))"))
        else:
            faces.append(w.add(f"TRIANGULATED_FACE('',{coords},4,{facing},$,({points}),((3,2,1),(4,3,1)))"))
    return w.add(f"TESSELLATED_SOLID('',({','.join(faces)}),$)")


def faceted_box(w: StepWriter, a: float, b: float, c: float) -> str:
    """A box as a faceted solid: flat faces whose bounds are lists of corner points."""
    points = [w.point((x, y, z)) for x in (0, a) for y in (0, b) for z in (0, c)]
    corners = [(x, y, z) for x in (0, a) for y in (0, b) for z in (0, c)]
    faces = []
    for ring, normal in BOX_FACES:
        x = (0, 1, 0) if normal[0] else (1, 0, 0)
        plane = w.add(f"PLANE('',{w.placement(corners[ring[0]], normal, x)})")
        loop = w.add(f"POLY_LOOP('',({','.join(points[i] for i in ring)}))")
        bound = w.add(f"FACE_OUTER_BOUND('',{loop},.T.)")
        faces.append(w.add(f"FACE_SURFACE('',({bound}),{plane},.T.)"))
    return w.add(f"FACETED_BREP('',{w.add('CLOSED_SHELL(' + chr(39) * 2 + ',(' + ','.join(faces) + '))')})")


def cut_cone(w: StepWriter, r: float, h: float, d: float, how: str = "plain") -> str:
    """A cone standing on its base with everything beyond the plane x = d cut away: the cut meets
    the cone in a hyperbola."""
    s = math.sqrt(r * r - d * d)
    a, b, tip = w.vertex((d, -s, 0)), w.vertex((d, s, 0)), w.vertex((0, 0, h))
    arc = w.circle(b, a, w.placement(), r)  # the long way round, from b to a
    chord = w.line(a, b, (d, -s, 0), (d, s, 0))
    curve = w.add(f"HYPERBOLA('',{w.placement((d, 0, h), (1, 0, 0), (0, 0, -1))},{num(h * d / r)},{num(d)})")
    reach = math.acosh(r / d)
    brow = w.edge(a, b, curve, how, -reach, reach)
    side = w.add(f"CONICAL_SURFACE('',{w.placement((0, 0, h), (0, 0, -1))},0.,{num(math.atan2(r, h))})")
    wall = w.face(side, [[(arc, True), (brow, True)]], points=[tip])
    floor = w.face(w.add(f"PLANE('',{w.placement((0, 0, 0), (0, 0, -1))})"), [[(chord, False), (arc, False)]])
    cut = w.face(w.add(f"PLANE('',{w.placement((d, 0, 0), (1, 0, 0), (0, 1, 0))})"), [[(chord, True), (brow, False)]])
    return w.solid([wall, floor, cut])


def cut_cone_volume(r: float, h: float, d: float) -> float:
    s = math.sqrt(r * r - d * d)
    gone = h / r * (r ** 3 / 3 * math.acos(d / r) - 2 / 3 * d * r * s + d ** 3 / 3 * math.log((r + s) / d))
    return math.pi * r * r * h / 3 - gone


def parabola_prism(w: StepWriter, f: float, c: float, t: float, how: str = "plain") -> str:
    """The piece between the parabola y^2 = 4 f x and the line x = c, t thick: its curved side is the
    parabola swept straight up. Its volume is Archimedes': two thirds of the box around it."""
    y = 2 * math.sqrt(f * c)
    reach = math.sqrt(c / f)
    a0, b0, a1, b1 = w.vertex((c, -y, 0)), w.vertex((c, y, 0)), w.vertex((c, -y, t)), w.vertex((c, y, t))
    low = w.add(f"PARABOLA('',{w.placement()},{num(f)})")
    high = w.add(f"PARABOLA('',{w.placement((0, 0, t))},{num(f)})")
    par0, par1 = w.edge(a0, b0, low, how, -reach, reach), w.edge(a1, b1, high, how, -reach, reach)
    line0, line1 = w.line(a0, b0, (c, -y, 0), (c, y, 0)), w.line(a1, b1, (c, -y, t), (c, y, t))
    up_a, up_b = w.line(a0, a1, (c, -y, 0), (c, -y, t)), w.line(b0, b1, (c, y, 0), (c, y, t))
    vector = w.add(f"VECTOR('',{w.direction((0, 0, 1))},1.)")
    swept = w.add(f"SURFACE_OF_LINEAR_EXTRUSION('',{low},{vector})")
    bottom = w.face(w.add(f"PLANE('',{w.placement((0, 0, 0), (0, 0, -1))})"), [[(par0, True), (line0, False)]])
    top = w.face(w.add(f"PLANE('',{w.placement((0, 0, t))})"), [[(line1, True), (par1, False)]])
    flat = w.face(w.add(f"PLANE('',{w.placement((c, 0, 0), (1, 0, 0), (0, 1, 0))})"),
                  [[(line0, True), (up_b, True), (line1, False), (up_a, False)]])
    curved = w.face(swept, [[(par1, True), (up_b, False), (par0, False), (up_a, True)]], same=False)
    return w.solid([bottom, top, flat, curved])


def pitted_cylinder(w: StepWriter, r: float, h: float, pit: float, depth: float) -> str:
    """A cylinder with a cone-shaped pit in its top, written as a CAD kernel writes a cone's tip: one
    loop around the rim, down a seam to the tip and straight back up it. The cone faces into the pit,
    so the face looks the other way than its surface."""
    a, b, c, tip = w.vertex((r, 0, 0)), w.vertex((r, 0, h)), w.vertex((pit, 0, h)), w.vertex((0, 0, h - depth))
    bottom, top = w.circle(a, a, w.placement(), r), w.circle(b, b, w.placement((0, 0, h)), r)
    rim = w.circle(c, c, w.placement((0, 0, h)), pit)
    seam, dive = w.line(a, b, (r, 0, 0), (r, 0, h)), w.line(c, tip, (pit, 0, h), (0, 0, h - depth))
    side = w.add(f"CYLINDRICAL_SURFACE('',{w.placement()},{num(r)})")
    cone_ = w.add(f"CONICAL_SURFACE('',{w.placement((0, 0, h - depth))},0.,{num(math.atan2(pit, depth))})")
    wall = w.face(side, [[(bottom, True), (seam, True), (top, False), (seam, False)]])
    floor = w.face(w.add(f"PLANE('',{w.placement((0, 0, 0), (0, 0, -1))})"), [[(bottom, False)]])
    roof = w.face(w.add(f"PLANE('',{w.placement((0, 0, h))})"), [[(top, True)], [(rim, False)]])
    hollow = w.face(cone_, [[(rim, True), (dive, True), (dive, False)]], same=False)
    return w.solid([wall, floor, roof, hollow])


def paraboloid(w: StepWriter, f: float, r: float, axis=(0, 0, 1)) -> str:
    """A bowl: the parabola z = x^2 / (4 f) turned about its own axis, closed by a lid at the rim.
    Half of the cylinder around it."""
    h = r * r / (4 * f)
    c, tip = w.vertex((r, 0, h)), w.vertex((0, 0, 0))
    rim = w.circle(c, c, w.placement((0, 0, h)), r)
    curve = w.add(f"PARABOLA('',{w.placement((0, 0, 0), (0, 1, 0), (0, 0, 1))},{num(f)})")
    axis = w.add(f"AXIS1_PLACEMENT('',{w.point((0, 0, 0))},{w.direction(axis)})")
    bowl = w.face(w.add(f"SURFACE_OF_REVOLUTION('',{curve},{axis})"), [[(rim, False)]], points=[tip])
    lid = w.face(w.add(f"PLANE('',{w.placement((0, 0, h))})"), [[(rim, True)]])
    return w.solid([bowl, lid])


def hyperboloid(w: StepWriter, a: float, b: float, h: float) -> str:
    """A cooling tower: the hyperbola x = a cosh t, z = b sinh t turned about the z axis, between
    z = -h and z = h. Its volume is pi a^2 2 h (1 + h^2 / (3 b^2))."""
    r = a * math.sqrt(1 + h * h / (b * b))
    lo, hi = w.vertex((r, 0, -h)), w.vertex((r, 0, h))
    bottom, top = w.circle(lo, lo, w.placement((0, 0, -h)), r), w.circle(hi, hi, w.placement((0, 0, h)), r)
    curve = w.add(f"HYPERBOLA('',{w.placement((0, 0, 0), (0, -1, 0), (1, 0, 0))},{num(a)},{num(b)})")
    axis = w.add(f"AXIS1_PLACEMENT('',{w.point((0, 0, 0))},{w.direction((0, 0, 1))})")
    wall = w.face(w.add(f"SURFACE_OF_REVOLUTION('',{curve},{axis})"), [[(bottom, True)], [(top, False)]])
    floor = w.face(w.add(f"PLANE('',{w.placement((0, 0, -h), (0, 0, -1))})"), [[(bottom, False)]])
    roof = w.face(w.add(f"PLANE('',{w.placement((0, 0, h))})"), [[(top, True)]])
    return w.solid([wall, floor, roof])

