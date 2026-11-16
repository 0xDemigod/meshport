"""IGES reading: the file itself (80-column lines, sections, delimiters, strings, units), curves
and surfaces, trimmed surfaces, the closing of loose faces into solids, colours, what gets refused
and damaged files. The files are written by hand in igesfile.py, each with a volume known from its
formula; every check has a control that must fail."""

import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from igesfile import (
    BUMP,
    TWO_PI,
    D,
    IgesWriter,
    ball_part,
    ball_window,
    box,
    bump,
    bump_volume,
    chords_area,
    cone,
    cylinder,
    ellipse_outline,
    hyperbola_outline,
    parabola_outline,
    prism,
)
from test_step import area, open_edges, triangles, volume

import meshport
from meshport import MeshportError, iges

TESTS = Path(__file__).parent


def made(make, *args, **more) -> bytes:
    keys = ("unit", "unit_name", "scale", "resolution", "delimiters", "start", "double")
    w = IgesWriter(**{k: more.pop(k) for k in keys if k in more})
    make(w, *args, **more)
    return w.file()


def mm(scene) -> np.ndarray:
    """The triangles of the STL a scene writes: millimetres, Z up, each mesh where it is put."""
    rec = np.frombuffer(meshport.write(scene, "stl"), np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=84)
    return rec["v"].astype(np.float64)


def meshes(scene) -> list:
    """Each mesh of a scene as its triangles in the file's own lengths (millimetres here)."""
    return [node.mesh.positions[node.mesh.corners.reshape(-1, 3)] for node, _ in scene.walk() if node.mesh is not None]


def solid(tri: np.ndarray, exact: float, rel: float = 1e-3) -> bool:
    """Whether a mesh is closed, faces outward and holds the volume its formula gives."""
    return open_edges(tri) == 0 and abs(volume(tri) - exact) <= rel * exact


# ---- the file itself

def test_a_box_is_twelve_triangles_in_millimetres_z_up():
    data = made(box)
    assert iges.detect(data) and meshport.read(data).roots[0].name == "IGES"   # found by its first line
    tri = mm(iges.read(data))
    assert len(tri) == 12 and open_edges(tri) == 0
    assert volume(tri) == pytest.approx(6000.0, rel=1e-9)
    assert np.allclose(tri.reshape(-1, 3).min(0), 0) and np.allclose(tri.reshape(-1, 3).max(0), [10, 20, 30])
    world = triangles(iges.read(data))   # the scene: metres, Y up
    assert np.allclose(np.ptp(world.reshape(-1, 3), axis=0), [0.010, 0.030, 0.020])
    assert not iges.detect(data[:72] + b"X" + data[73:])   # control: a first line that is not line 1 of a start section
    with pytest.raises(MeshportError, match="not an IGES file"):
        iges.read(data[:72] + b"X" + data[73:])


@pytest.mark.parametrize("unit, name, to_mm", [(2, "MM", 1.0), (1, "INCH", 25.4), (4, "FT", 304.8), (6, "M", 1000.0), (10, "CM", 10.0),
                                               (9, "UM", 0.001), (3, "CM", 10.0), (3, "in", 25.4), (0, "", 25.4)])
def test_units_by_flag_and_by_name(unit, name, to_mm):
    """The units flag decides; the name only when the flag is 3; nothing said is inches."""
    tri = mm(iges.read(made(box, unit=unit, unit_name=name)))
    assert volume(tri) == pytest.approx(6000.0 * to_mm ** 3, rel=1e-6)
    wrong = mm(iges.read(made(box, unit=2, unit_name="INCH")))   # control: a name that disagrees with its flag is not believed
    assert volume(wrong) == pytest.approx(6000.0, rel=1e-6)


def test_a_unit_that_is_only_named_and_not_known_is_refused_by_name():
    with pytest.raises(MeshportError, match="unit it calls 'FURLONG'"):
        iges.read(made(box, unit=3, unit_name="FURLONG"))
    with pytest.raises(MeshportError, match="damaged .*units flag 12"):
        iges.read(made(box, unit=12))


def test_model_scale():
    """The model scale is how many lengths of the file one real length is: a file at scale 2 holds a
    part half the size its numbers say."""
    assert volume(mm(iges.read(made(box, scale=2.0)))) == pytest.approx(6000.0 / 8, rel=1e-6)
    assert volume(mm(iges.read(made(box, scale=0.125)))) == pytest.approx(6000.0 * 512, rel=1e-6)
    with pytest.raises(MeshportError, match="damaged .*scale"):   # control
        iges.read(made(box, scale=0.0))


def test_delimiters_strings_and_exponents():
    """Other delimiters than comma and semicolon; strings that hold delimiters, an H and blanks, and
    run over the end of a line; numbers with a D for their exponent."""
    plain = mm(iges.read(made(box)))
    odd = made(box, delimiters="|!", start="a start section; with, delimiters 3Hin it")
    assert b"1H||1H!|" in odd and np.array_equal(mm(iges.read(odd)), plain)
    for pair in (",!", "|;"):
        assert np.array_equal(mm(iges.read(made(box, delimiters=pair))), plain)
    w = IgesWriter(unit=3, unit_name="MM", double=True)
    w.start = "x" * 200   # three lines of start section
    box(w)
    w.add(110, D(0.0), D(0.0), D(0.0), D(1.5e-7), D(0.0), D(0.0))
    text = w.text()
    assert "1.000000000000000D1," in text and "D-7," in text and sum(line[72:73] == "S" for line in text.splitlines()) == 3
    assert np.allclose(mm(iges.read(text.encode())), plain)
    w = IgesWriter()
    name = "a name, with; delimiters 5Hand an H in it, long enough to run over the end of its line and on"
    shade = w.add(314, 20.0, 40.0, 60.0, name)
    box(w, colour=-shade)
    node = iges.read(w.file()).roots[0].children[0]
    assert [m.name for m in node.materials] == [name] and node.materials[0].base_color == pytest.approx((0.2, 0.4, 0.6, 1.0))
    with pytest.raises(MeshportError, match="damaged .*delimiters"):   # control: a delimiter that could be part of a number
        iges.read(made(box).replace(b",,13H", b"1H.,,", 1))


def test_line_ends_and_lines_without_any():
    data = made(cylinder)
    plain = mm(iges.read(data))
    assert np.array_equal(mm(iges.read(data.replace(b"\n", b"\r\n"))), plain)
    assert np.array_equal(mm(iges.read(data.replace(b"\n", b"\r"))), plain)
    assert np.array_equal(mm(iges.read(data.replace(b"\n", b""))), plain)   # 80 columns each, nothing between them
    stripped = b"\n".join(line.rstrip() for line in data.split(b"\n")) + b"\n\n\n"   # (every line still has its column 73)
    assert np.array_equal(mm(iges.read(stripped)), plain)
    with pytest.raises(MeshportError, match="damaged"):   # control: one column gone out of the middle of the file
        iges.read(data.replace(b"\n", b"")[:1000] + data.replace(b"\n", b"")[1001:])


def test_a_record_longer_than_its_directory_entry_says_is_still_read():
    """The directory counts the lines of each entity's parameters; a count that is too small or not
    there is not believed over the record's own end mark."""
    w = IgesWriter()
    bump(w)
    for e in w.entries:
        if e["kind"] in (126, 128):
            assert len(w.record(e["kind"], e["params"])) > 1
            e["lines"] = 1 if e["kind"] == 128 else 0
    data = w.file()
    assert solid(meshes(iges.read(data))[0], bump_volume())
    at = data.rindex(b";")   # control: a record without its end mark is not read on into the next entity's
    with pytest.raises(MeshportError, match="damaged .*without an end"):
        iges.read(data[:at] + b"," + data[at + 1:])


def test_the_compressed_and_the_binary_form_are_refused_by_name():
    data = made(box)
    flagged = b" " * 72 + b"C      1\n" + data
    with pytest.raises(MeshportError, match="compressed form of IGES"):
        iges.read(flagged)
    assert iges.detect(flagged) and meshport.read  # (still told to be IGES, so the refusal is the reader's)
    with pytest.raises(MeshportError, match="compressed form of IGES"):
        meshport.read(flagged)
    with pytest.raises(MeshportError, match="binary form of IGES"):
        iges.read(b" " * 72 + b"B      1\n" + data)
    assert len(mm(iges.read(data))) == 12   # control


# ---- curves and surfaces

@pytest.mark.parametrize("detail, most", [("coarse", 2.5e-3), ("normal", 1e-3), ("fine", 2.5e-4)])
def test_cylinder_at_each_detail(detail, most):
    tri = mm(iges.read(made(cylinder), detail=detail))
    exact = math.pi * 25 * 20
    assert open_edges(tri) == 0 and 0 < exact - volume(tri) <= most * exact
    assert area(tri) == pytest.approx(2 * math.pi * 25 + TWO_PI * 5 * 20, rel=most)


def test_detail_levels_differ_and_a_wrong_one_is_refused():
    data = made(cylinder)
    counts = [len(mm(iges.read(data, detail=d))) for d in ("coarse", "normal", "fine")]
    assert counts[0] < counts[1] < counts[2]
    assert len(mm(meshport.read(data, detail="fine"))) == counts[2] and len(mm(meshport.read(data))) == counts[1]
    with pytest.raises(MeshportError, match="Detail is one of"):
        iges.read(data, detail="finest")


@pytest.mark.parametrize("how", [{}, {"flat": True}, {"flat": True, "prefer": 1}, {"flat": True, "prefer": 2}, {"whole": True}])
def test_a_boundary_in_space_in_the_surface_or_not_given(how):
    """The side of a cylinder with its boundary as curves in space, as curves in the surface's own
    parameters (used when the file prefers them), with both, and with none at all (the surface's
    own limits are then its boundary): the same solid every time."""
    tri = meshes(iges.read(made(cylinder, **how)))
    assert len(tri) == 1 and solid(tri[0], math.pi * 25 * 20)
    assert np.allclose(tri[0].reshape(-1, 3).min(0), [-5, -5, 0], atol=0.01) and np.allclose(tri[0].reshape(-1, 3).max(0), [5, 5, 20], atol=0.01)


def test_a_boundary_given_only_in_the_parameters_of_a_plane_is_refused_by_name():
    w = IgesWriter()
    plane = w.plane((0.0, 0.0, 1.0), 0.0)
    square = w.composite([w.line(a, b) for a, b in (((0, 0, 0), (1, 0, 0)), ((1, 0, 0), (1, 1, 0)), ((1, 1, 0), (0, 1, 0)), ((0, 1, 0), (0, 0, 0)))])
    w.trimmed(plane, w.on_surface(plane, 0, square))
    with pytest.raises(MeshportError, match="only in the parameters of a plane"):
        iges.read(w.file())
    w = IgesWriter()   # control: the same curves, said to be in space
    plane = w.plane((0.0, 0.0, 1.0), 0.0)
    square = w.composite([w.line(a, b) for a, b in (((0, 0, 0), (1, 0, 0)), ((1, 0, 0), (1, 1, 0)), ((1, 1, 0), (0, 1, 0)), ((0, 1, 0), (0, 0, 0)))])
    w.trimmed(plane, w.on_surface(plane, square))
    assert area(meshes(iges.read(w.file()))[0]) == pytest.approx(1.0)


@pytest.mark.parametrize("whole", [False, True])
def test_a_free_form_face(whole):
    """A block with a Bezier patch on top: its volume is the rectangle times the mean height of the
    patch's control points."""
    tri = meshes(iges.read(made(bump, whole=whole)))
    assert len(tri) == 1 and solid(tri[0], bump_volume())
    flat = np.full((3, 3), 4.0)   # control: the patch without its bump holds another volume
    assert solid(meshes(iges.read(made(bump, heights=flat, whole=whole)))[0], 12 * 8 * 4.0, 1e-9)
    assert bump_volume() != pytest.approx(12 * 8 * 4.0, rel=0.1) and float(BUMP.max()) == 10.0


@pytest.mark.parametrize("how", ["conic", "spline", "bezier", "points"])
def test_a_parabola_four_ways(how):
    """y = x^2 between x = -2 and 2 under a line, swept 6 up: as a conic arc, a parametric spline, a
    Bezier curve and a line of 21 points (which holds a little less). The upper rim is written the
    way the lower one runs."""
    tri = meshes(iges.read(made(lambda w: prism(w, parabola_outline(w, how)))))
    exact = (chords_area() if how == "points" else 32 / 3) * 6
    assert len(tri) == 1 and solid(tri[0], exact, 2e-4 if how == "points" else 1e-3)
    assert np.allclose(tri[0].reshape(-1, 3).min(0), [-2, 0, 0], atol=1e-3)
    assert 32 / 3 - chords_area() > 2e-3 * 32 / 3   # control: the two outlines are told apart by their volumes


def test_a_surface_swept_from_too_many_straight_pieces_is_refused_by_name():
    def many(w):
        xs = np.linspace(-2.0, 2.0, 400)
        path = w.add(106, 2, len(xs), *np.stack([xs, xs * xs, np.zeros(len(xs))], axis=1).ravel(), form=12, status="00010000")
        w.trimmed(w.tabulated(path, (-2.0, 4.0, 6.0)), 0)

    with pytest.raises(MeshportError, match="swept from a curve of 399 pieces"):
        iges.read(made(many))


def test_an_ellipse_and_a_hyperbola():
    tri = meshes(iges.read(made(lambda w: prism(w, ellipse_outline(w, 6.0, 3.0)))))
    assert len(tri) == 1 and solid(tri[0], math.pi * 6 * 3 * 6)
    w = IgesWriter()
    outline, flat = hyperbola_outline(w)
    prism(w, outline)
    tri = meshes(iges.read(w.file()))
    assert len(tri) == 1 and solid(tri[0], flat * 6)
    assert flat * 6 != pytest.approx(math.pi * 6 * 3 * 6, rel=0.5)   # control: two different solids


def test_a_conic_out_of_the_standard_position_is_refused_by_name():
    def turned(w):
        outline = ellipse_outline(w)
        prism(w, outline)
        for e in w.entries:
            if e["kind"] == 104:
                e["params"][1] = 0.01   # an x y term: the ellipse is turned in its plane
    with pytest.raises(MeshportError, match="conic arc turned in its plane"):
        iges.read(made(turned))


def test_matrices_turn_shift_mirror_and_place_each_other():
    """A cylinder whose every entity is placed by a matrix: turned and shifted, mirrored (form 1), and
    by a matrix that is itself placed by another."""
    def placed(w, rows, form=0, outer=None):
        m = w.matrix(rows, form, matrix=0 if outer is None else w.matrix(outer))
        first = len(w.entries)
        cylinder(w)
        for e in w.entries[first + 2:]:   # (not the axis and the line turned about it: they go where their surface goes)
            if e["kind"] == 124 or (e["kind"] in (100, 110, 108, 120) and not e["matrix"]):
                e["matrix"] = m   # (the upper rim has a matrix of its own: that one is placed by the one for everything)

    exact = math.pi * 25 * 20
    turn = [[0.0, 0.0, 1.0, 100.0], [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]   # z -> x, x -> y, y -> z
    tri = meshes(iges.read(made(placed, turn)))[0]
    assert solid(tri, exact) and np.allclose(tri.reshape(-1, 3).min(0), [100, -5, -5], atol=0.01)
    mirror = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, -1.0, 0.0]]
    tri = meshes(iges.read(made(placed, mirror, 1)))[0]
    assert solid(tri, exact) and np.allclose(tri.reshape(-1, 3).min(0), [-5, -5, -20], atol=0.01)
    lift = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 7.0]]
    tri = meshes(iges.read(made(placed, turn, 0, lift)))[0]
    assert solid(tri, exact) and np.allclose(tri.reshape(-1, 3).min(0), [100, -5, 2], atol=0.01)
    with pytest.raises(MeshportError, match="damaged .*flattens"):   # control
        iges.read(made(placed, [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0]]))


# ---- closing loose faces

def test_loose_faces_are_closed_into_a_solid_and_the_report_counts_the_edges(monkeypatch):
    data = made(box)
    found = iges.report(data)
    assert [(m["faces"], m["shared_edges"], m["free_edges"], m["closed"]) for m in found["meshes"]] == [(6, 12, 0, True)]
    assert found["meshes"][0]["tolerance"] == pytest.approx(1e-6 * math.sqrt(10 ** 2 + 20 ** 2 + 30 ** 2))
    assert iges.read(data).roots[0].children[0].name == "solid 1"
    for other, exact in ((cylinder, math.pi * 25 * 20), (bump, bump_volume())):
        found = iges.report(made(other))["meshes"]
        assert len(found) == 1 and found[0]["free_edges"] == 0 and found[0]["closed"]
        assert solid(meshes(iges.read(made(other)))[0], exact)
    # control: with no edge taken for another, every face is a mesh of its own and nothing is closed
    monkeypatch.setattr(iges, "_along", lambda one, other, tol: None)
    found = iges.report(data)["meshes"]
    assert [(m["faces"], m["shared_edges"], m["free_edges"]) for m in found] == [(1, 0, 4)] * 6
    assert [open_edges(tri) for tri in meshes(iges.read(data))] == [4] * 6


def test_a_sheet_stays_open_and_is_reported_open():
    """A box without its lid is an open sheet: nothing is closed over, and the report says which
    edges are free."""
    data = made(box, skip=(5,))
    found = iges.report(data)["meshes"]
    assert [(m["faces"], m["shared_edges"], m["free_edges"], m["closed"]) for m in found] == [(5, 8, 4, False)]
    scene = iges.read(data)
    tri = meshes(scene)[0]
    assert open_edges(tri) == 4 and len(tri) == 10 and area(tri) == pytest.approx(2200.0 - 200.0)
    assert scene.roots[0].children[0].name == "surface 1"
    assert open_edges(meshes(iges.read(made(box)))[0]) == 0   # control: with its lid it is closed


def test_two_solids_that_touch_are_not_merged():
    """Two boxes with a whole face in common: four boundary pieces run along each edge of that face.
    Each box is closed by its own six faces, and they stay two meshes."""
    def two(w, gap=0.0):
        box(w)
        box(w, lo=(10.0 + gap, 0.0, 0.0), hi=(20.0 + gap, 20.0, 30.0))

    data = made(two)
    found = iges.report(data)["meshes"]
    assert [(m["faces"], m["shared_edges"], m["free_edges"]) for m in found] == [(6, 12, 0), (6, 12, 0)]
    parts = meshes(iges.read(data))
    assert len(parts) == 2 and all(solid(p, 6000.0, 1e-9) for p in parts)
    assert sorted(float(p[..., 0].min()) for p in parts) == [0.0, 10.0]
    apart = meshes(iges.read(made(two, gap=5.0)))   # control: the same two boxes apart
    assert len(apart) == 2 and all(solid(p, 6000.0, 1e-9) for p in apart)


def test_solids_that_only_lie_near_each_other_are_not_joined():
    """Two boxes a hundredth of a millimetre apart (far more than the tolerance, far less than their
    size) and a sheet a hundredth above a box: nothing of one is taken for the other's."""
    def near(w):
        box(w)
        box(w, lo=(10.01, 0.0, 0.0), hi=(20.01, 20.0, 30.0))
        box(w, lo=(0.0, 0.0, 30.01), hi=(10.0, 20.0, 40.0), skip=(0, 1, 2, 3, 4))   # one loose face over the first box

    found = iges.report(made(near))["meshes"]
    assert sorted((m["faces"], m["shared_edges"], m["free_edges"]) for m in found) == [(1, 0, 4), (6, 12, 0), (6, 12, 0)]
    parts = meshes(iges.read(made(near)))
    assert sorted(len(p) for p in parts) == [2, 12, 12]
    assert all(solid(p, 6000.0, 1e-9) for p in parts if len(p) == 12)


@pytest.mark.parametrize("shift, closed", [(1e-7, True), (2e-5, True), (2e-4, False), (0.05, False)])
def test_a_face_off_its_neighbours_by_less_and_by_more_than_the_tolerance(shift, closed):
    """The lid of a box moved sideways: within the tolerance (a millionth of the model's size, 3.7e-5
    here) its edges are its neighbours' edges and the solid is closed; beyond it they are not, the
    lid's four edges and its neighbours' four stay free, and the mesh is left open, as the file is."""
    data = made(box, moved={5: (shift, 0.0, 0.0)})
    found = iges.report(data)["meshes"]
    tri = np.concatenate(meshes(iges.read(data)))
    if closed:
        assert [(m["faces"], m["shared_edges"], m["free_edges"]) for m in found] == [(6, 12, 0)]
        assert open_edges(tri) == 0 and volume(tri) == pytest.approx(6000.0, rel=1e-5)
    else:
        assert sorted((m["faces"], m["shared_edges"], m["free_edges"]) for m in found) == [(1, 0, 4), (5, 8, 4)]
        assert open_edges(tri) == 8


def test_the_tolerance_a_file_names_is_used_up_to_a_limit():
    """A file that says its finest length is 0.001 closes a gap of 0.0005; one that claims a
    tolerance of a tenth of the model is not believed past a ten-thousandth of its size."""
    gap = {5: (5e-4, 0.0, 0.0)}
    assert not iges.report(made(box, moved=gap))["meshes"][0]["closed"]   # control: at the usual tolerance it stays open
    found = iges.report(made(box, moved=gap, resolution=1e-3))["meshes"]
    assert len(found) == 1 and found[0]["closed"] and found[0]["tolerance"] == pytest.approx(1e-3)
    wide = iges.report(made(box, moved={5: (0.05, 0.0, 0.0)}, resolution=4.0))["meshes"]
    assert len(wide) == 2 and wide[0]["tolerance"] == pytest.approx(1e-4 * math.sqrt(1400), rel=1e-2)


def test_the_pieces_of_one_boundary_meet_at_one_corner():
    """A boundary is one closed curve: where one of its pieces ends and the next begins is one corner
    by what the file says, also when its numbers put the two a little apart (a line of the lid that
    stops 0.001 short, 27 times the tolerance for ends found by nearness). A gap wider than the
    coarsest tolerance a file is believed to mean (a ten-thousandth of the size) is left a gap."""
    data = made(box, short={5: (1, 1e-3)})
    found = iges.report(data)["meshes"]
    assert [(m["faces"], m["shared_edges"], m["free_edges"]) for m in found] == [(6, 12, 0)]
    tri = meshes(iges.read(data))[0]
    assert open_edges(tri) == 0 and volume(tri) == pytest.approx(6000.0, rel=1e-4)
    wide = iges.report(made(box, short={5: (1, 0.01)}))["meshes"]   # control
    assert sum(m["free_edges"] for m in wide) > 0


def test_faces_are_turned_to_face_out_of_the_solid():
    """A trimmed surface does not say which side is the outside: every solid comes out with a
    positive volume, whichever way its planes look and its boundaries run."""
    def inward(w, flip):
        first = len(w.entries)
        box(w)
        planes = [e for e in w.entries[first:] if e["kind"] == 108]
        for k in flip:
            planes[k]["params"][:4] = [-float(v) for v in planes[k]["params"][:4]]   # the same plane, looking the other way

    for flip in ((), (0, 3, 5), (0, 1, 2, 3, 4, 5)):
        tri = meshes(iges.read(made(inward, flip)))[0]
        assert open_edges(tri) == 0 and volume(tri) == pytest.approx(6000.0, rel=1e-9)
        normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        centre = tri.reshape(-1, 3).mean(0)
        assert (np.einsum("ij,ij->i", normals, tri.mean(1) - centre) > 0).all()


# ---- colours, hidden faces, parts of other entities

def test_colours_by_number_and_by_definition():
    w = IgesWriter()
    teal = w.add(314, 20.0, 40.0, 60.0, "teal")
    first = len(w.entries)
    box(w)
    faces = [e for e in w.entries[first:] if e["kind"] == 144]
    for k, e in enumerate(faces):
        e["colour"] = (2, 2, -teal, -teal, 0, 0)[k]   # red on x, teal on y, none on z
    node = iges.read(w.file()).roots[0].children[0]
    looks = {m.name: m.base_color for m in node.materials}
    assert looks == {"red": (1.0, 0.0, 0.0, 1.0), "teal": pytest.approx((0.2, 0.4, 0.6, 1.0)), "default": looks["default"]}
    tri = node.mesh.positions[node.mesh.corners.reshape(-1, 3)]
    by_name = {}
    for slot, material in enumerate(node.materials):
        by_name[material.name] = area(tri[node.mesh.face_materials == slot])
    assert by_name == pytest.approx({"red": 2 * 600.0, "teal": 2 * 300.0, "default": 2 * 200.0})
    plain = iges.read(made(box)).roots[0].children[0]   # control: a file without colours has no materials
    assert plain.materials == [] and plain.mesh.face_materials is None
    one = iges.read(made(box, colour=5)).roots[0].children[0]
    assert [m.name for m in one.materials] == ["yellow"] and one.mesh.face_materials is None


def test_blanked_faces_and_parts_of_other_entities_are_left_out():
    """A face marked as not shown is left out, and so is one that is only a part of another entity,
    a note or a definition: a box with one more face of each kind over it is still the box."""
    def more(w, status):
        box(w)
        box(w, lo=(0.0, 0.0, 40.0), hi=(10.0, 20.0, 50.0), skip=(0, 1, 2, 3, 4), status=status)

    for status in ("01000000", "00010000", "00000100", "00000200", "00030600"):
        tri = meshes(iges.read(made(more, status)))
        assert len(tri) == 1 and solid(tri[0], 6000.0, 1e-9), status
    for status in ("00000000", "00020000", "00000003"):   # control: shown, by itself or as a member of a group
        assert len(meshes(iges.read(made(more, status)))) == 2, status
    with pytest.raises(MeshportError, match="no surfaces"):
        iges.read(made(box, status="01000000"))


# ---- refusals, damaged and hostile files

def test_what_is_not_read_is_refused_by_name():
    w = IgesWriter()
    plane = w.plane((0.0, 0.0, 1.0), 0.0)
    w.trimmed(w.add(140, 0.0, 0.0, 1.0, 2.0, plane, status="00010000"), 0)
    with pytest.raises(MeshportError, match=r"an offset surface \(entity 140\), which meshport doesn't read"):
        iges.read(w.file())
    w = IgesWriter()
    plane = w.plane((0.0, 0.0, 1.0), 0.0)
    w.face(plane, [[w.add(130, w.line((0, 0, 0), (1, 0, 0)), 1, 0, 0, 0, 0.1, 0.0, 0.1, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, status="00010000")]])
    with pytest.raises(MeshportError, match=r"an offset curve \(entity 130\)"):
        iges.read(w.file())
    w = IgesWriter()
    w.add(116, 1.0, 2.0, 3.0, 0)
    w.line((0, 0, 0), (1, 0, 0), )
    with pytest.raises(MeshportError, match="no surfaces in it"):
        iges.read(w.file())
    # geometry beside faces that are read is not skipped: a solid with topology, a bounded surface, a
    # subfigure, a surface that stands by itself
    knots = [0.0, 0.0, 1.0, 1.0]
    patch = [[(0.0, 0.0, 50.0), (0.0, 1.0, 50.0)], [(1.0, 0.0, 50.0), (1.0, 1.0, 50.0)]]
    for kind, params, words in ((186, (1, 1, 0), r"a solid with topology \(entity 186\)"), (143, (0, 1, 0), r"a bounded surface \(entity 143\)"),
                                (408, (1, 0.0, 0.0, 0.0, 1.0), r"a subfigure instance \(entity 408\)")):
        w = IgesWriter()
        box(w)
        w.add(kind, *params)
        with pytest.raises(MeshportError, match=words + ", which meshport doesn't read"):
            iges.read(w.file())
    w = IgesWriter()
    box(w)
    w.entries[(w.bspline_surface(1, 1, patch, knots, knots) - 1) // 2]["status"] = "00000000"
    with pytest.raises(MeshportError, match=r"a rational B-spline surface \(entity 128\) that stands by itself"):
        iges.read(w.file())
    for status in ("00010000", "01000000", "00000200"):   # control: as a part of another entity, not shown, or a definition
        w = IgesWriter()
        box(w)
        w.entries[(w.bspline_surface(1, 1, patch, knots, knots) - 1) // 2]["status"] = status
        w.add(186, 1, 1, 0, status=status)
        w.add(110, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0)   # (a curve by itself is left out)
        assert len(mm(iges.read(w.file()))) == 12


@pytest.mark.parametrize("damage, why", [
    (lambda d: d[:len(d) // 2], "damaged"),
    (lambda d: d[:len(d) - 81], "damaged .*ends before"),
    (lambda d: d.replace(b"110,", b"11O,", 1), "damaged"),
    (lambda d: d.replace(b",10.0,", b", INF,", 1), "damaged .*without a value"),
    (lambda d: d.replace(b",10.0,", b", NAN,", 1), "damaged .*without a value"),
    (lambda d: d.replace(b"144,1,1,0,13;   ", b"144,9999,1,0,13;", 1), "damaged .*no entity 9999"),
    (lambda d: d.replace(b"144,1,1,0,", b"144,3,1,0,", 1), "damaged .*used as a surface and is a line"),
    (lambda d: d.replace(b"102,4,3,5,7,9;  ", b"102,400,3,5,7,9;", 1), "damaged .*composite"),
    (lambda d: d.replace(b"     110", b"     999", 2), "damaged"),
])
def test_damaged_files_give_a_clear_error(damage, why):
    data = made(box)
    assert len(mm(iges.read(data))) == 12   # control: undamaged it reads
    with pytest.raises(MeshportError, match=why):
        iges.read(damage(data))


def test_hostile_files_are_bounded():
    w = IgesWriter()   # a curve made of itself
    plane = w.plane((0.0, 0.0, 1.0), 0.0)
    loop = w.composite([0, 0])
    w.entries[-1]["params"] = [2, loop, loop]
    w.trimmed(plane, w.on_surface(plane, loop))
    with pytest.raises(MeshportError, match="without end"):
        iges.read(w.file())
    w = IgesWriter()   # a matrix placed by itself
    m = w.matrix(np.eye(4))
    w.entries[-1]["matrix"] = m
    cylinder(w)
    for e in w.entries:
        if e["kind"] == 120:
            e["matrix"] = m
    with pytest.raises(MeshportError, match="without end"):
        iges.read(w.file())
    w = IgesWriter()   # counts far past the file's end
    cylinder(w)
    for e in w.entries:
        if e["kind"] == 102:
            e["params"][0] = 400_000_000
        if e["kind"] == 120:
            e["params"][3] = 4.0e9
    with pytest.raises(MeshportError, match="damaged"):
        iges.read(w.file())
    data = made(cylinder)   # a circle of 5e12 on a height of 20
    huge = data.replace(b"5.0,0.0,5.0,0.0;  ", b"5E12,0.0,5E12,0.0;")
    assert huge != data and len(huge) == len(data)
    try:
        iges.read(huge, detail="fine")
    except MeshportError:
        pass


_DAMAGE = r"""
import random, sys, time
import meshport
from meshport import MeshportError, iges
from igesfile import IgesWriter, box, bump, cylinder, ellipse_outline, hyperbola_outline, parabola_outline, prism
rounds = int(sys.argv[1])
files = []
for make in (lambda w: box(w, colour=3), lambda w: cylinder(w, flat=True, prefer=1), lambda w: cylinder(w, whole=True), bump,
             lambda w: bump(w, whole=True), lambda w: prism(w, ellipse_outline(w)), lambda w: prism(w, hyperbola_outline(w)[0]),
             lambda w: prism(w, parabola_outline(w, "spline")), lambda w: prism(w, parabola_outline(w, "conic")),
             lambda w: (box(w), box(w, lo=(10, 0, 0), hi=(20, 20, 30)))):
    w = IgesWriter()
    make(w)
    files.append(w.file())
rng = random.Random(33)
read = refused = 0
bad, slowest, start = [], 0.0, time.perf_counter()
for i in range(rounds):
    b = bytearray(files[i % len(files)])
    r = rng.random()
    if r < 0.3:
        b = b[:rng.randrange(len(b))]
    else:
        for _ in range(rng.randint(1, 6)):
            at = rng.randrange(len(b))
            b[at] = b[at] ^ (1 << rng.randrange(8)) if r < 0.7 else rng.choice(b"0123456789+-,;.EDH \n")
    t = time.perf_counter()
    try:
        iges.read(bytes(b), detail="coarse")
        read += 1
    except MeshportError:
        refused += 1
    except BaseException as e:
        bad.append(f"{i}: {type(e).__name__}: {e}")
    slowest = max(slowest, time.perf_counter() - t)
print(f"read {read} refused {refused} crashed {len(bad)} slowest {slowest:.2f}s total {time.perf_counter() - start:.1f}s")
for line in bad[:5]:
    print(line)
sys.exit(1 if bad or slowest > 20 else 0)
"""


def test_damaged_file_loop():
    """Cut-short and bit-flipped files: 0 crashes and 0 hangs is the pass mark (its own Python, so a
    hang fails this test instead of stopping the run)."""
    here = str(Path(meshport.__file__).resolve().parents[1])
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in (here, os.environ.get("PYTHONPATH")) if p)}
    proc = subprocess.Popen([sys.executable, "-c", _DAMAGE, "3000"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, cwd=TESTS, env=env)
    try:
        out, _ = proc.communicate(timeout=300)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        pytest.fail("still running after 300 s")
    assert proc.returncode == 0, out
    assert " crashed 0 " in out, out
    assert int(out.split()[1]) > 20 and int(out.split()[3]) > 1000, out   # control: some still read, most are refused


def test_iges_on_the_command_line(tmp_path, capsys):
    from meshport.__main__ import main

    part = tmp_path / "part.igs"
    part.write_bytes(made(cylinder))
    sizes = {}
    for detail in ("coarse", "normal", "fine"):
        assert main([str(part), str(tmp_path / f"{detail}.stl"), "--detail", detail]) == 0
        sizes[detail] = (tmp_path / f"{detail}.stl").stat().st_size
    assert sizes["coarse"] < sizes["normal"] < sizes["fine"]
    assert main([str(part), str(tmp_path / "plain.stl")]) == 0   # normal when nothing is said
    assert (tmp_path / "plain.stl").read_bytes() == (tmp_path / "normal.stl").read_bytes()
    raw = (tmp_path / "plain.stl").read_bytes()
    rec = np.frombuffer(raw, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=84)
    assert np.allclose(np.ptp(rec["v"].reshape(-1, 3), axis=0), [10, 10, 20], atol=0.05)   # millimetres, Z up
    assert volume(rec["v"].astype(np.float64)) == pytest.approx(math.pi * 25 * 20, rel=1e-3)
    other = tmp_path / "part.iges"   # the other ending, and by its first line whatever the ending
    other.write_bytes(part.read_bytes())
    odd = tmp_path / "part.dat"
    odd.write_bytes(part.read_bytes())
    assert len(triangles(meshport.load(other))) == len(triangles(meshport.load(odd))) == len(rec)
    assert len(triangles(meshport.load(part, detail="fine"))) > len(rec)
    assert main([str(part), str(tmp_path / "part.glb")]) == 0 and (tmp_path / "part.glb").stat().st_size > 1000
    # controls: a level there isn't, a damaged file, writing, and help that names the format
    with pytest.raises(SystemExit) as stop:
        main([str(part), str(tmp_path / "x.stl"), "--detail", "finest"])
    assert stop.value.code == 2 and not (tmp_path / "x.stl").exists()
    with pytest.raises(MeshportError, match="reads IGES files but can't write them"):
        meshport.write(meshport.load(part), "igs")
    part.write_bytes(part.read_bytes()[:900])
    capsys.readouterr()
    assert main([str(part), str(tmp_path / "y.stl")]) == 1
    assert "IGES file is damaged" in capsys.readouterr().err and not (tmp_path / "y.stl").exists()
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "IGES" in capsys.readouterr().out
    assert "igs" in meshport.FORMATS and "iges" in meshport.FORMATS


# ---- faces of spheres and cones, and boundaries given twice

@pytest.mark.parametrize("upper", [True, False])
@pytest.mark.parametrize("flat", [True, False])
def test_a_ball_cut_in_two(upper, flat):
    """The part of a ball above a plane and the part below it: the same circle bounds both faces of
    the sphere, and which one is meant is told by the line to the pole that the boundary runs along
    and back, and by the boundary in the sphere's own parameters when the file has it."""
    cap = math.pi * 4 ** 2 * (3 * 7 - 4) / 3
    exact = cap if upper else 4 / 3 * math.pi * 7 ** 3 - cap
    tri = meshes(iges.read(made(ball_part, upper=upper, flat=flat)))
    assert len(tri) == 1 and solid(tri[0], exact)
    assert cap != pytest.approx(4 / 3 * math.pi * 7 ** 3 - cap, rel=0.5)   # control: the two parts are told apart by volume


@pytest.mark.parametrize("backwards", [False, True])
def test_a_face_of_a_sphere_lies_on_the_side_its_parameters_enclose(backwards, monkeypatch):
    """A window on a sphere, its boundary given in space only: a closed curve on a sphere has the
    sphere on both sides, and the face is the side that does not reach over the line where the
    sphere's parameters begin and end, whichever way round the boundary is written."""
    window = 49.0 * (math.sin(0.9) - math.sin(0.2)) * 1.2
    data = made(ball_window, backwards=backwards)
    assert area(meshes(iges.read(data))[0]) == pytest.approx(window, rel=2e-3)
    # control: going by the way the boundary runs alone, one of the two ways round gives the rest of the sphere
    monkeypatch.setattr(iges._Reader, "_side", staticmethod(lambda face, segs: True))
    sides = [area(meshes(iges.read(made(ball_window, backwards=way)))[0]) for way in (False, True)]
    assert sorted(sides) == pytest.approx([window, 4 * math.pi * 49.0 - window], rel=2e-3)


@pytest.mark.parametrize("tip", [0.0, -1.6e-10, 1e-10])
def test_a_cone_whose_line_ends_on_the_axis_to_the_last_digit_or_not(tip):
    """A line turned about an axis it ends on is a cone, also when the file's numbers put that end a
    hair to either side of the axis; its boundary may start with the line to the tip and back."""
    tri = meshes(iges.read(made(cone, tip=tip)))
    assert len(tri) == 1 and solid(tri[0], math.pi * 36 * 10 / 3)
    assert not solid(meshes(iges.read(made(cone, height=5.0, tip=tip)))[0], math.pi * 36 * 10 / 3)   # control: half as high


def test_a_surface_of_revolution_written_past_a_whole_turn():
    def wide(w):
        cylinder(w)
        for e in w.entries:
            if e["kind"] == 120:
                e["params"][2:4] = [-1.0, 7.5]

    tri = meshes(iges.read(made(wide)))
    assert len(tri) == 1 and solid(tri[0], math.pi * 25 * 20)
    with pytest.raises(MeshportError, match="damaged .*turned from 2.0 to 1.0"):   # control
        iges.read(made(wide).replace(b"-1.0,7.5;", b"2.0,1.0; "))


def test_a_boundary_given_twice_that_is_not_in_one_place():
    """A boundary may come both as curves in space and as curves in its surface's parameters. Where the
    two are not in one place, the one at fault is left: a curve in space whose pieces don't meet
    (the upper rim of a cylinder's side, written 3 to one side), or a curve in the parameters that
    doesn't close when the file prefers that one. The report counts both."""
    def shifted(w, **how):
        cylinder(w, **how)
        rim = next(e for e in w.entries if e["kind"] == 124)
        rim["params"][3] = 3.0

    exact = math.pi * 25 * 20
    for prefer in (None, 2, 0):   # (whatever the file prefers but the parameters)
        data = made(shifted, flat=True, prefer=prefer)
        found = iges.report(data)
        assert (found["boundaries_given_twice"], found["of_those_not_in_one_place"]) == (1, 1)
        assert [m["closed"] for m in found["meshes"]] == [True]
        tri = meshes(iges.read(data))
        assert len(tri) == 1 and solid(tri[0], exact)
    sound = iges.report(made(cylinder, flat=True))   # control: the same file with its rim in place
    assert (sound["boundaries_given_twice"], sound["of_those_not_in_one_place"]) == (1, 0)
    alone = iges.report(made(shifted))   # control: without the second form there is nothing to go by, and the solid stays open
    assert alone["boundaries_given_twice"] == 0 and not all(m["closed"] for m in alone["meshes"])

    def torn(w):   # the boundary in the parameters stops short of where it began, and the file prefers it
        cylinder(w, flat=True, prefer=1)
        lines = [e for e in w.entries if e["kind"] == 110 and e["params"][2] == 0.0 and e["params"][5] == 0.0 and e["params"][4] == TWO_PI]
        lines[1]["params"][3] = 0.5

    data = made(torn)
    found = iges.report(data)
    assert (found["boundaries_given_twice"], found["of_those_not_in_one_place"]) == (1, 1)
    assert solid(meshes(iges.read(data))[0], exact)
