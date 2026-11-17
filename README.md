# meshport

Read and write FBX, glTF, 3DS, USD, Alembic, OBJ, STL, 3MF, PLY, OFF and COLLADA, and read Blender's .blend files and STEP, BREP and IGES CAD files, in pure Python. No FBX SDK, no 3D app, no CAD kernel, no compiled code: just NumPy.

What's new: see the [changelog](CHANGELOG.md).

```
pip install git+https://github.com/puretechteam/meshport
meshport character.fbx character.glb
```

```python
import meshport

scene = meshport.load("character.fbx")
meshport.save(scene, "character.glb")
```

## Why meshport?

To get FBX into or out of Python today, the usual options are:

- driving a 3D app (Blender);
- bindings to a native reader (ufbx, Assimp);
- Autodesk's FBX SDK, which is closed source and not on PyPI.

Here is how they compare on the same **2,079 real-world FBX files** from game asset packs: versions 6.0 to 7.7, binary and ASCII, exported by Autodesk's plugins and by Blender. All runs used one Windows PC with Python 3.13.

| | **meshport** | Blender 5.1 | ufbx 0.0.5 | assimp-py 1.2.0 |
|---|---|---|---|---|
| Install size | **660 KB** ⁴ | 963 MB | 911 KB | 5.1 MB |
| Reads FBX | ✓ 6.x and 7.x, binary and ASCII | binary 7.x only | ✓ | ✓ |
| Writes FBX | ✓ | ✓ | – | – |
| Converts to glTF | ✓ | ✓ | – | – |
| Files read, of the 2,036 with geometry | **2,036** | – ¹ | 2,034 | 2,033 |
| Times it crashed the Python process | **0** | – | 2 ² | 0 |
| Same world-space geometry as ufbx ³ | **2,034 of 2,034** | – | reference | 1,015 of 2,033 |
| Median read time per file | 1.15 ms | – | 0.30 ms | 0.58 ms |
| FBX → GLB, fresh process, at 90 KB / 1.5 MB / 8 MB | **0.24 / 0.29 / 1.06 s** | 1.86 / 1.87 / 3.53 s | – | – |

¹ Blender was measured on a 125-file sample; see below.<br>
² 3 in another run, on the same kind of files. A crash takes down whatever program loaded the file.<br>
³ World-space bounds in meters, Y up, within 0.1%.<br>
⁴ The whole package (every format), as installed; the FBX-only 0.2.0 was 116 KB.

**Against Blender.** meshport is over 1,500 times smaller and converts 3 to 8 times faster. Of 125 sampled files:

- 117 came out identical to Blender's import, vertex for vertex.
- 6 Blender couldn't open: ASCII and FBX 6 files.
- 2 Blender placed wrong. They use geometric rotation, and Unity, which imports through Autodesk's SDK, agrees with meshport.

**Against ufbx.** ufbx is an excellent C reader. meshport's geometry matches it on every one of the 2,034 files both can read, which is independent confirmation that meshport's transform and unit math is right. But ufbx only reads: it doesn't write FBX or convert to glTF. Its Python bindings also crashed the interpreter on 2 files, where meshport would raise a normal exception.

**Against Assimp.** With default settings, 1,018 of the files (half) came back in the file's own units, not meters: 100× too big for files in centimeters and 39× for files in inches. assimp-py only reads. The other Assimp bindings on PyPI (pyassimp, impasse) wouldn't even import on Windows without a separately installed Assimp library.

**Against the Autodesk FBX SDK.** It's the reference implementation, but it's a separate closed-source download. Files written by meshport import through it (via Unity) the same as the originals on all 18 models tested: same counts and bounds to 4 decimals, and embedded textures extract identically.

**Pure Python.** There's nothing compiled, so the same package installs anywhere NumPy does (Python 3.10+), and no native code can crash your program.

**Where the others are ahead.** Blender, ufbx and Assimp read more of what a rig can do (constraints, dual quaternion skinning). ufbx parses about 4 times faster, though at about a millisecond per file for either, that's small next to the 0.15 s it takes just to start Python and import meshport.

To check these numbers on your own files:

```
pip install git+https://github.com/puretechteam/meshport ufbx assimp-py
python benchmarks/compare_readers.py path/to/your/fbx/files
```

The asset-pack files themselves aren't included here because of their licenses.

## USD, Alembic and .blend

The other formats 3D tools trade in. Until now, reading them from Python meant installing Blender (1.01 GB) or, for USD only, Pixar's own library (49 MB). meshport handles all three in 660 KB, the whole package included (curves, text, metaballs and modifiers among it).

| | **meshport** | Blender 5.1 | Pixar's USD (usd-core 26.11) |
|---|---|---|---|
| Install size | **660 KB** (everything) | 1.01 GB | 49 MB |
| USD: `.usda`, `.usdc`, `.usdz` | ✓ read and write | ✓ | ✓ |
| Alembic `.abc` | ✓ read and write | ✓ | – |
| `.blend` | ✓ read | ✓ | – |
| Same geometry as Pixar on 17 USD files built to trip readers up | **17 of 17** | – | reference |
| Same geometry as Blender's own conversion of Blender's files | **19 of 19** | reference | – |
| Problems Pixar's validators find in its USD files | **0** | 0 | reference |
| To GLB in a fresh process (median over Blender's files) | **0.28–0.34 s** | 1.90–2.10 s | – |

**Against Pixar's library.** `benchmarks/make_usd_corpus.py` uses Pixar's library to write files that use the parts of USD readers most often get wrong: references to other files and within the file, payloads, sublayers, variant selections made on the referencing stage, instancing, every transform op (pivots and their inverses, `orient`, `resetXformStack`), left-handed meshes, holes, indexed primvars in every interpolation, time samples, Z up in centimeters, packages, and binary files in crate versions 0.7, 0.8, 0.9 and 0.10. `benchmarks/compare_usd.py` composes each with Pixar's library and with meshport: all 17 come out with the same world-space points, to within float precision (under a micrometer). In the other direction, Pixar's library reads meshport's `.usda`, `.usdc` and `.usdz` to the same geometry, and all of its validators (including the USDZ package rules) find nothing to report.

**Against Blender.** `benchmarks/compare_blender.py` converts files to GLB with Blender, the way Latheport used to, and with meshport, then compares the two. On Blender's own exports of three scenes (a few objects, 41 objects with 5 materials, and 660,000 triangles) as USD, USDZ, Alembic and .blend, plus the four .blend files with meshes that ship with Blender (saved by Blender 4.3 to 5.1), all 19 agree. meshport is 6 to 7 times faster, because Blender takes about 2 seconds just to start. Blender also reads meshport's USD and Alembic files to the same geometry. Rerun with modifiers applied on both sides (`--apply-modifiers`, meshport's default for .blend files), 15 of 16 files from that set agree. The exception is Blender's Sculpting template: its level-6 Subdivision Surface is past Blender's default Quality, where Blender approximates the surface (raising Quality to 6 makes the two agree). The modifier and curve test files are compared object by object in `tests/test_blend.py`. Older Blenders agree too: the same three benchmark scenes saved as .blend by Blender 2.83, 2.93, 3.3 and 3.5 (12 files) convert to the same geometry as each version's own conversion, and so do the test scene and the modifier and curve test files written by each of them (`tests/test_blend_corpus.py`).

**File size.** Written from the same scenes, meshport's files are as small as Blender's or smaller: USDZ 672 KB vs 759 KB, Alembic 909 KB vs 1.03 MB. Like USD and Alembic themselves, meshport stores repeated arrays once.

**What `.blend` reading covers.** Mesh, curve, text and metaball objects in the open scene, with their hierarchy, every rotation mode and collection instances; meshes stored any of the three ways Blender has used since 2.8 (checked with files saved by 2.83, 2.93, 3.3 and 3.5); UV maps, color attributes, per-face materials and Blender's shading: flat and smooth faces, sharp edges (and, in files from before 4.1, Auto Smooth and its angle), edges three faces share and neighbours wound opposite ways, with each corner's normal weighted by its angle as Blender weights it (six test objects match Blender 5.1's own corner normals to 1e-5; `tests/data/make_normals_fixture.py`). Custom split normals and the Smooth by Angle modifier are left out, and sharp edges are kept only on meshes no modifier rebuilds; Principled BSDF materials with an image texture (packed in the file or next to it). Compressed .blend files (the default since Blender 3.0) need Python 3.14 or the `backports.zstd` package, and text objects need `fonttools`; both come with `pip install "meshport[blend] @ git+https://github.com/puretechteam/meshport"`.

**Modifiers** that are on in Blender's viewport are applied in order, as Blender shows them (`blend.read(..., modifiers=False)` leaves them off, as Blender's glTF export does by default). Six are covered, and others are skipped while the rest of the stack still applies:

- **Triangulate**, **Weld** (All and Connected), **Mirror** (any axes, merging, bisecting, a mirror object, UV flips and offsets) and **Array** (fixed count or fit length; relative, constant and object offsets; merging, also of the last copy with the first; UV offsets; start and end caps, merged with the ends too) give the same points as Blender, to float precision.
- **Solidify** (simple mode, even thickness, rims, flipped normals, rim only, material offsets) gives the same points too. Complex mode is approximated by simple mode with even thickness.
- **Subdivision Surface** (Catmull-Clark or simple, at the viewport level) puts points on the exact limit surface, which is where Blender puts them up to its Quality setting (3 by default). Past that, Blender approximates near points where three or five faces meet, so at level 6 the two differ by up to 0.3% of the model's size. Boundaries follow the Boundary Smooth setting. UVs are smoothed as Blender smooths them (Keep Boundaries, the default, as well as None, Keep Corners and All; the Junctions variants are taken as Keep Corners). Edge and vertex creases (in files from Blender 4.0 on, when the modifier uses them) are semi-sharp creases, as in OpenSubdiv: creases of 1.0, 0.5 and 0.3 match Blender's points exactly; a 0.7 crease beside a creased corner, three levels down, comes out up to 6% of the object's size sharper. Creases are kept only when the Subdivision Surface comes before any modifier that rebuilds the mesh.
- Not applied: Array's fit-to-curve, vertex groups, and every other modifier (Bevel, Boolean, Geometry Nodes, ...).

**Curves, text and metaballs** become meshes the way Blender's viewport shows them:

- **Curves:** Bezier, poly and NURBS splines (uniform, endpoint and Bezier knots) at their resolution, with a round bevel, an extrusion or both, fill modes, fill caps, per-point radius and tilt, and minimum-twist or Z-up frames. 2D curves are filled, with curves inside others cut out as holes. Every curve in the test file gives Blender's points to float precision, except an open NURBS curve with an extrusion, whose frames start about 3° apart from Blender's. Closed 3D curves with minimum twist come out turned a constant angle about the curve from Blender's (0.2° to 57° on six probe curves), since Blender starts their frames differently. Not applied: bevel and taper objects, custom bevel profiles, the Tangent twist (treated as Minimum), bevel start and end, path offset and text on a curve. NURBS surfaces are skipped.
- **Text:** laid out as Blender does (character, word and line spacing, alignment, offsets, shear), in the font packed in the file, next to it or installed on the system, which gives Blender's points to float precision. Blender's built-in font isn't in the file, so meshport uses a similar installed font (Inter, Arial, Liberation Sans, Helvetica, DejaVu Sans or Segoe UI), scaled so capitals come out as tall as Blender's; widths differ by a few percent. Text boxes, small caps, underlines and kerning are left out.
- **Metaballs:** balls, capsules, planes, ellipsoids and cubes, negative ones included, joined by family (`Mball`, `Mball.001`, ...) as in Blender, at the viewport resolution. meshport finds the same surface, with its own points: measured against a fine reference, its mesh is as close to the true surface as Blender's (8.6 cm for both at Blender's default 0.4 m resolution).

**What USD and Alembic reading leave out.** Curves and points (animated transforms, USD skeletons, blend shapes and animated points come along, see [Animation](#what-it-does)). USD composition covers sublayers, inherits, variants, references, payloads and specializes in USD's strength order, and point instancers become one node per instance sharing the prototype's meshes. Alembic files from before 2013 (HDF5) are refused with a clear error.

## STEP

CAD files hold exact solids: faces cut out of planes, cylinders, cones, spheres, tori and free-form surfaces by loops of edges. meshport reads them without a CAD kernel and makes triangles that follow the true surfaces as closely as asked for, with every edge cut into points once and shared by the faces on both sides of it, so a closed solid comes out closed.

```
meshport part.step part.stl
meshport part.step part.stl --detail fine     # coarse, normal (the default) or fine
```

```python
import meshport
scene = meshport.load("part.step", detail="fine")   # or step.read(data, detail="fine") on the file's bytes
meshport.save(scene, "part.stl")                    # written a part at a time: the file is never held in memory
```

The detail sets how far a triangle may stand off the true surface: a 4,000th of the part's size at coarse, a 10,000th at normal, a 45,000th at fine.

It is measured against gmsh (OpenCASCADE) on 49 parts: 28 of NIST's MBE PMI test cases (CTC, FTC and STC, as AP203 and AP242 files exported by several CAD systems) and 21 parts built to have a known volume, 18 of them from a formula. gmsh is run two ways: as Latheport 1.5.1 runs it (sewing the faces, then rebuilding the solids), and with a second try without those two steps where the first fails (as Latheport 1.5.2 does). Each engine converts each part in a fresh Python, taking turns: three times at "normal" detail, once at "coarse" and at "fine". The reference for volume is the CAD kernel's own figure for the part, the reference for the surface a much finer gmsh mesh of it.

At "normal" detail:

| | **meshport** | gmsh 4.15.2, as Latheport 1.5.1 runs it | gmsh, with the second try |
|---|---|---|---|
| Size | **142 KB** of Python | 141 MB | |
| Parts opened, of 49 | **49** | 28 | 47 |
| Closed meshes (every edge shared by exactly two triangles) | **49 of 49** | 28 of 28 | 47 of 47 |
| Volume within 0.1% of the reference | **47 of 47** | 18 of 28 | 35 of 47 |
| Surface within 0.1% of the part's size of the reference, everywhere | **46 of 46** | 26 of 27 | 45 of 46 |
| Volume within 0.1% of the exact value (18 parts with a formula) | **18 of 18** | 8 of 14 | 10 of 18 |
| Triangles per part, median ¹ | **7,024** | | 77,784 |
| Time per part, fresh process, median ¹ | **0.46 s** | | 2.65 s |
| Peak memory, median ¹ | **44 MB** | | 77 MB |

¹ On the 47 parts both opened.

At all three levels (closed, volume and surface as in the table above; the time is the median on the parts both opened):

| Detail | meshport: closed | volume | surface | time | gmsh as 1.5.1: opened | with the second try: opened | closed | volume | surface | time |
|---|---|---|---|---|---|---|---|---|---|---|
| coarse | 49 of 49 | 32 of 47 | 46 of 46 | 0.42 s | 28 | 47 | 47 of 47 | 16 of 47 | 10 of 46 | 1.39 s |
| normal | 49 of 49 | 47 of 47 | 46 of 46 | 0.46 s | 28 | 47 | 47 of 47 | 35 of 47 | 45 of 46 | 2.65 s |
| fine | 49 of 49 | 47 of 47 | 46 of 46 | 0.75 s | 26 | 44 | 44 of 44 | 44 of 44 | 44 of 44 | 7.77 s |

Coarse is for speed and small files, and nobody holds the 0.1% volume mark there: meshport is over it on 15 parts (0.21% off at worst), gmsh on 31 (3.36% off at worst). On every one of those 15 parts meshport's volume is at least as close as gmsh's on the same part.

At no level does any part take meshport twice as long as gmsh, and on no part does it use more memory. The closest it comes on time: spline_vase at coarse (0.35 s against 0.35 s) and at normal (0.50 s against 0.51 s), torus at fine (0.84 s against 1.17 s). At fine gmsh does not finish 3 of the parts it can open within the 300 s a conversion is given. gmsh needs about three hours for the 28 NIST parts, so in the latest round its rows for them are carried over from an earlier round's run (the results file says which rows); on the 21 parts with a known volume both were converted and timed again, taking turns.

Three controls are run first and must fail: a part scaled by 1% (volume), a mesh with one triangle taken out (closed), a part moved by 1% of its size (surface). Two parts have no volume to check against (the file that holds triangles only, and nist_stc_07, which gmsh cannot read) and three no reference surface (those two and nist_ftc_07_asme1_rd, which gmsh could not mesh finely enough): they count as not measured.

**Sets kept aside.** The reader was worked on against the 49 parts above, so sets of 30 more parts were made from a seeded random recipe and scored once each, with nothing changed afterwards on a set's account. The first (blocks with holes, bosses and rounded edges; turned profiles; heaps of spheres, cylinders, cones, tori and boxes joined and cut; blocks cut by a free-form patch; spline profiles; in millimetres, inches and metres) found a gap: meshport opened 27 of the 30 and refused 3 by name, the ones with a hyperbola, the edge a plane cuts from a cone. Hyperbolas and parabolas were then added, that set became a development set like any other (meshport now opens all 30 of it, closed and within both marks at normal and fine), and the recipe was widened with cones cut by planes along their axis, along their side and across. The second set, from the widened recipe and another seed, was scored with the reader frozen: meshport opened all 30 (gmsh 24, and 30 with the second try); closed, 30 of 30, 30 of 30 and 30 of 30 at coarse, normal and fine (gmsh: 29 of 30, 29 of 30, 30 of 30); surface within 0.1% on all 30 at every level; volume within 0.1% on 29 of 30 at normal and 30 of 30 at fine (gmsh: 20 of 30 and 29 of 30). The one part over the mark at normal, a heap of primitives, is 0.104% off where gmsh is 0.49% off; at coarse 6 parts are over it, each closer than gmsh's. No part took twice as long as gmsh (median 0.27 s against 0.54 s at normal) or more memory. Two controls guard the reference itself and are counted apart: a part whose file gmsh's kernel reads back with another volume than the model it was written from (the kernel does not always read its own files as it wrote them) is held to the model's volume and its surface goes unmeasured, and a part whose volume the kernel's own fine mesh misses is not tested for volume; neither came up in these two sets.

A third set (seed 20261116, the recipe widened once more: closed spline outlines drilled through, and cut into a block) was made and scored once with everything frozen, each engine converting each part three times at every level: meshport opened all 30 (gmsh 25, and 30 with the second try); closed, 30 of 30 at every level (gmsh: 29, 28 and 29 of 30); surface within 0.1% on all 30 at every level; volume within 0.1% on 29 of 30 at normal and 30 of 30 at fine (gmsh: 21 and 29 of 30), and on 24 of 30 at coarse, the 6 over the mark each closer than gmsh's. No part took twice as long as gmsh (median 0.27 s against 0.52 s at normal) or more memory. This set is less new than it was meant to be. The recipe numbers its parts from the seed upward, so a seed one above the second set's draws the same numbers, and 20 of the 30 parts are the very models of the second set, the heap that is 0.104% off at normal among them. The 10 new parts (6 spline parts, 3 cut cones and a block) are closed and within both marks at every level, 0.08% off in volume at worst.

So a fourth set was made from a seed far from every other (20261216) and scored once the same way, still with everything frozen. It found a gap: at fine meshport refuses one of the 30 parts, a spline profile turned about an axis ("a face of this STEP file (a surface of revolution) couldn't be brought within the tolerance"). It reads that part at coarse and at normal; gmsh reads it at all three. Nothing was changed on the set's account when it was scored; the cause was found and mended afterwards (the mesher gave up after 80 rounds of cutting, and this part needs 101: see the changelog), and the set is a development set from then on. As it was scored: opened 30, 30 and 29 of 30 at coarse, normal and fine (gmsh 29 at each, and 30 with the second try); every mesh it made closed (gmsh's too); surface within 0.1% on every part with a reference surface (29, 29 and 28); volume within 0.1% on 30 of 30 at normal and 29 of 29 at fine (gmsh: 25 and 29 of 30), and on 25 of 30 at coarse, the 5 over the mark each closer than gmsh's. No part took twice as long as gmsh (median 0.26 s against 0.61 s at normal) or more memory. One part's reference failed its control (gmsh's kernel reads its own file back 34% off in volume): it is held to the volume of the model it was written from, which meshport meets at normal and fine (0.05% and 0.01% off) and gmsh misses by 34%.

Both things the fourth set found were then looked into, which makes it a development set like the others. The part refused at fine needed 101 rounds of cutting where the mesher gave up after 80: where a turned profile runs straight for a stretch, the cutting walks round the part about one triangle a round. The limit of 80 now applies only to a face that is cutting edges of no length, which is what a torn surface makes it do; the part is read at every level, closed and within both marks (0.08%, 0.03% and 0.007% off in volume at coarse, normal and fine), and every other mesh comes out the same to the last bit. The four sets and two development sets (210 parts) were scored again, gmsh's rows carried over: nothing went backwards on any part at any level (`benchmarks/compare_scores.py`, 0 rows), and the 49 parts above stand as they stood. One of the development sets (50 parts) had never been through the scorer: all 50 open and are closed at every level, with the volume within 0.1% on 49 of 49 at normal and fine, and one part, a block with rounded edges, was over the surface mark at every level (0.30% of its size, where gmsh is 0.32%, 0.07% and 0.01%). That is settled: the reference was at fault, not the mesh. Two small three-sided patches, where a rounded edge runs out into the top face, are 604.7 square millimetres each by the file (the surface summed inside its loop of edges); the kernel reads them back as 743.6 and 815.1 (two figures for two mirror images), and its fine mesh has 5,614 triangles there that lie on those patches' surfaces past their edges, up to 8.6 mm inside the part. The whole area tells the same: the model the file was written from had 3,971,208 square millimetres, meshport's fine mesh has 3,971,154 and the kernel reading its file back 3,971,561. The part is now held to its model's volume and area (0.0015% and 0.0014% off at fine) and its surface goes unmeasured; the evidence is kept with the part in the results file.

A fifth set (seed 58271943) was made after that, with the recipe changed so that two sets can no longer share parts (each part is drawn from a number of its own, the seed times 100,000 plus its place in the set), and scored once with everything frozen, every engine three times at every level: meshport opened all 30 (gmsh 25, and 30 with the second try); closed, 30 of 30 at every level (gmsh: 29, 29 and 30 of 30); surface within 0.1% on all 29 parts with a reference surface, at every level; volume within 0.1% on 30 of 30 at normal and at fine (gmsh: 23 and 29 of 30), and on 23 of 30 at coarse, the 7 over the mark (0.19% at worst) each closer than gmsh's on the same part (2.13% at worst). No part took twice as long as gmsh (median 0.27 s against 0.57 s at normal; the closest, one part at coarse, 0.66 s against 0.59 s) or more memory. One part's reference failed its control (gmsh's kernel reads its own file back 94% off in volume): held to the volume of its model, meshport is 0.04% and 0.01% off at normal and fine. Nothing was changed afterwards.

**Assemblies, names and colours.** A STEP assembly comes out as the file has it: a node for each product at the top, under it a node for every use of a part, as deep as the file nests them, each with the placement the file gives it. The placements stay on the nodes, in the file's millimetres, under one root node that turns the file's Z up into the scene's Y up and millimetres into meters. Both ways of writing a use are read: a usage occurrence whose two representations are tied by a transformation (whichever of the two is written first) and a mapped item, with each representation in its own units; a use placed by a Cartesian transformation operator may be mirrored or evenly scaled (uneven scaling is refused by name). A part is made into triangles once however often it is used, and every use shows the one mesh: a file that uses one part 1,000 times was read in 0.56 s where a file with one use of it was read in 0.41 s, the mesher running once in both (with the STL written, 4.75 million triangles of it, 1.25 s against 0.54 s). A product or a use that holds a single solid is that solid's node.

Nodes are named by the product (its name, else its id, else the name of the use or of a representation), meshes by the solid, else by the product; no name comes out empty, and names written in the format's codes for characters outside its basic set come out as text. Surface colours become materials: a solid's colour, a face's own colour over it, and another colour for one use of a part (an override in the context of that use, or a style on its mapped item). See-through colours keep their opacity (`alpha_mode` is BLEND). Colour values are taken as written, as OBJ's are. A colour written in a way meshport cannot follow leaves the part uncoloured; it is never a reason to refuse a file. Solids, surface models and uses that the file marks invisible (themselves, their style or their layer) are left out, and a file with everything hidden is refused in plain words; single faces of a solid are never left out, hidden or not.

Written out again, the tree, the names, the placements and the colours come through GLB and glTF (a part shown in two colours becomes two meshes there, because a glTF mesh holds its materials itself); OBJ, which has no tree, keeps a named object for every use, in its place, with its colours; STL, which has neither names nor colours, has every part in its place and facing out, mirrored ones too. meshport has no 3MF writer.

How fine a solid is made goes by its own size, not the whole file's (BREP likewise), because a part should come out of an assembly as it would come out of a file of its own: a screw of 1 mm radius on a plate of a metre used to get 24 flat sides, 1.14% short of its volume, and is within 0.1% now. A file with one solid in one place is not touched by this: all 1,785 conversions of the parts measured above (595 STEP and BREP files at three levels) come out the same to the last bit as before.

It is measured on assemblies with known truth: the seeded parts of the kept-aside recipe, wrapped in a product structure written by hand (`benchmarks/make_step_assembly.py`: a top product, up to two sub-assemblies, each part used one to three times at drawn placements, the uses written one way or the other, units mixed, names, colours on solids, on faces and on single uses, now and then a mirrored or a hidden use), where the truth gives every use its names, its matrix, its volume and its colours. `benchmarks/score_step_assembly.py` counts, use by use: found under its names; placed right (every point where the truth's matrix puts the same point of the part read alone); named right; coloured right on every triangle; closed; volume within 0.1% of the part's own. gmsh is counted on the same scale from its kernel's own figures for each volume, with its labels on. A set of 20 assemblies kept aside (seed 73519264: 138 uses, two of them mirrored, one use hidden) was made and scored once with everything frozen, every engine three times at every level:

| 138 uses in 20 assemblies | meshport | gmsh |
|---|---|---|
| assemblies opened | 20 | 20 |
| uses found | 138 | 133 |
| placed right | 138 | 132 |
| names right | 138 | 89 |
| colours right | 138 | 107 |
| closed (each use's mesh) | 138 | not measured use by use |
| volume within 0.1% (coarse, normal, fine) | 91, 138, 138 | 133 (the kernel's own figure, not a mesh's) |
| the whole assembly as one STL: closed | 20, 20, 20 | 15, 15, 15 |
| the whole STL's volume within 0.1% | 14, 20, 20 | 3, 4, 9 |
| median time (coarse, normal, fine) | 0.32, 0.36, 0.53 s | 0.72, 0.84, 1.32 s |

meshport made no mesh too many, placed both mirrored uses, and coloured all 26 recoloured uses, all 15 see-through ones and the faces of all 38 uses with a face colour. At coarse 47 uses are over the volume mark (0.15% at worst), as single parts are at coarse. No assembly took twice as long as gmsh (the closest, one at fine, 2.74 s against 1.77 s) or more memory (39 MB against 60). Where gmsh and the file disagree the file's own text decides, and each case is of one of these kinds: gmsh lost 5 uses in one of the two assemblies that mix both ways of writing a use (parts placed by relationships inside a sub-assembly that is brought in by a mapped item); it placed one mirrored use unmirrored; it shows the hidden use; its labels carry no product name for the 43 uses written as mapped items; it shows no use in its own colour (0 of 26), no face colour inside an assembly (0 of 36) and no opacity at all. A development set of 12 assemblies (92 uses) stands the same: 92 of 92 on every count at normal and fine. On that set, where parts stand further apart, 6 of the 12 took more than twice as long as gmsh at fine (median 2.10 s against 1.03 s): meshport makes each part as fine as it would alone (141,000 triangles at the median, all 12 closed and within 0.1% as a whole), gmsh sizes its triangles by the whole assembly (16,000; 6 of 12 closed, 10 within 0.1%).

The NIST files are single parts with one solid each (none is an assembly), 28 of the 33 with a colour on the solid and 7 with colours on faces. On the 31 that both engines read, the area in each colour agrees on 28. On the other 3 the file decides: two files give their solid a colour that gmsh does not report, and in one gmsh colours 1,349 square millimetres of the solid like a hidden construction surface although the file styles no face of the solid. Two limits of this evidence: no assembly written by a CAD program is among the files measured, so the two ways of writing a use and the forms of a per-use colour are proved on hand-written files and on the generated sets only; and gmsh's kernel shows none of the per-use colours meshport reads, so those rest on the standard's own definitions.

**What it reads.** AP203, AP214 and AP242 files: solids (with voids) and surface models; faceted solids; shapes a file holds as triangles (AP242's tessellated solids and shells); planes, cylinders, cones, spheres, tori, B-spline surfaces (rational too), surfaces of revolution and of extrusion (of parabolas and hyperbolas too: paraboloids and hyperboloids), offset surfaces; lines, circles, ellipses, hyperbolas, parabolas, B-spline curves and composite curves; millimetres, inches, meters or any other unit the file names; assemblies, with their names and colours (above). Surface models beside a solid, in the same part or as products of their own at the top of the file, are left out as construction geometry; a part of an assembly that has only surface models is read as open meshes, as is a file that has nothing else; curves and points without surfaces are left out, and a file of only those says so. A sphere's face that a file lists on the wrong side of its loop is taken where the seam edges of its own loop lie (see the BREP section). A torus with a hole on its seam is read whichever way round its file walks the seams: the standard has the face to the left of its bounds either way, the torus less the hole. One development part is written the way that used to be refused. Counted on a grid of points from the primitives it was made of, without any CAD kernel, its volume is 4,449.97 m³; meshport makes 4,439.5, 4,445.2 and 4,448.1 m³ of it at coarse, normal and fine (0.23%, 0.11% and 0.04% under), where gmsh's kernel reads 3,527.6 m³ from the file (21% under) and gives the same face a negative area in its own model.

**What it doesn't, yet.** IGES files; the names of faces, and layers (a scene has no place for either); a hyperbola or parabola turned about an axis that is not in its own plane, offset curves, polylines and solids given as recipes (CSG), each refused by name, never skipped; a face that is cut open along its surface's seam and runs on past it in a way that can't be folded back (none has turned up) is refused as well, and so is a face that can't be brought within the tolerance asked for because its surface is torn or is not where its edges are (none has turned up in a file from a CAD system).

To run it on your own files: `python benchmarks/make_step_corpus.py CORPUS/generated` (needs gmsh), put STEP files in `CORPUS/nist/files`, then `python benchmarks/score_step2.py CORPUS` (needs gmsh, scipy and psutil). A kept-aside set is `python benchmarks/make_step_holdout.py HELDOUT --seed N` (a seed of 1,000 or more, into a folder of its own: the recipe does not write into a folder that already holds a set), then `python benchmarks/score_step2.py HELDOUT --out heldout.json`. The scorer keeps each reference with the fingerprint of the file it was made from and stops when a kept reference was made from another file. All 11 sets above were scored again after the assembly work, for meshport only (gmsh's rows carried over): nothing went backwards on any part at any level (`benchmarks/compare_scores.py` on each of the 11 pairs: 1,268 rows the same, 0 backwards), every part has the triangles it had, no part took twice as long as gmsh or more memory, and no set's median time rose by more than 0.002 s (the 49 parts: 0.36, 0.42 and 0.58 s at coarse, normal and fine; this run timed meshport alone, without gmsh taking turns, so where its times are lower than those above that is the quieter machine, not the code). Those files are `m5-step-round6.json`, `m5-brep-round4.json` and the ones ending in `-dev3.json`, `-dev-a2.json` and `-dev-b2.json`; the assembly sets are `m5-step-assembly-heldout.json` (as found) and `m5-step-assembly-dev-b.json`. To make and score a set of assemblies: `python benchmarks/make_step_assembly.py SET --seed N`, then `python benchmarks/score_step_assembly.py SET --out assemblies.json`. The figures above are in `benchmarks/results/m5-step-round5.json` (the 49 parts), `m5-step-heldout.json`, `m5-step-heldout2.json`, `m5-step-heldout3.json`, `m5-step-heldout4.json` and `m5-step-heldout5.json` (the five sets as first scored), `m5-step-heldout-dev2.json`, `m5-step-heldout2-dev2.json`, `m5-step-heldout3-dev2.json` and `m5-step-heldout4-dev2.json` (the first four scored again, as development sets) and `m5-step-dev-a.json` and `m5-step-dev-b.json` (two development sets); `m5-step-round4.json`, `m5-step-round3.json`, `m5-step-round2.json` and `m5-step.json` hold the earlier rounds, and `python benchmarks/compare_scores.py OLD.json NEW.json` says whether anything went backwards between two of them.

## BREP

OpenCASCADE's own file format (`.brep`, `.brp`: what FreeCAD, gmsh and other programs built on OpenCASCADE save a shape as) holds the same kind of exact solid as STEP, written as tables: placements, curves, surfaces, and then the shapes, each listing what it is made of. meshport reads the text kind from the format's published description alone and hands its faces to the same mesher STEP files go to, so a closed solid comes out closed here too. Every solid of a file is a mesh of its own, made once and shown by a node at each place the file puts it (the format has no names or colours); how fine it is made goes by the solid's own size, as in STEP.

```
meshport part.brep part.stl
meshport part.brep part.stl --detail fine     # coarse, normal (the default) or fine
```

```python
scene = meshport.load("part.brep", detail="fine")   # or brep.read(data, detail="fine") on the file's bytes
```

A BREP file names no unit: its lengths are taken as millimetres, as gmsh takes them.

It is measured against gmsh (OpenCASCADE) reading the same `.brep` files: the parts of the STEP corpus above as gmsh wrote them back, 47 of the 49 (26 of NIST's and the 21 with a known volume; gmsh could not write the file that holds triangles only, nor nist_stc_07, which it cannot read). gmsh is run the same two ways, and each engine converts each part in a fresh Python, taking turns: three times at "normal" detail, once at "coarse" and at "fine". The reference is gmsh's kernel reading that same `.brep`: its own volume for the part, and a much finer mesh of it for the surface.

At "normal" detail:

| | **meshport** | gmsh 4.15.2, as Latheport 1.5.1 runs it | gmsh, with the second try |
|---|---|---|---|
| Size | **46 KB** of Python on top of the STEP reader's | 141 MB | |
| Parts opened, of 47 | **47** | 27 | 46 |
| Closed meshes (every edge shared by exactly two triangles) | **47 of 47** | 27 of 27 | 46 of 46 |
| Volume within 0.1% of the reference | **47 of 47** | 17 of 27 | 34 of 46 |
| Surface within 0.1% of the part's size of the reference, everywhere | **46 of 46** | 25 of 26 | 44 of 45 |
| Volume within 0.1% of the exact value (parts with a formula) | **18 of 18** | 8 of 14 | 10 of 18 |
| Triangles per part, median ¹ | **7,010** | | 76,862 |
| Time per part, fresh process, median ¹ | **0.46 s** | | 3.45 s |
| Peak memory, median ¹ | **42 MB** | | 71 MB |

¹ On the 46 parts both opened.

At all three levels (the time is the median on the parts both opened):

| Detail | meshport: opened | closed | volume | surface | time | gmsh as 1.5.1: opened | with the second try: opened | closed | volume | surface | time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| coarse | 47 | 47 of 47 | 33 of 47 | 46 of 46 | 0.40 s | 28 | 47 | 47 of 47 | 14 of 47 | 10 of 46 | 1.68 s |
| normal | 47 | 47 of 47 | 47 of 47 | 46 of 46 | 0.46 s | 27 | 46 | 46 of 46 | 34 of 46 | 44 of 45 | 3.45 s |
| fine | 47 | 47 of 47 | 47 of 47 | 46 of 46 | 0.69 s | 26 | 44 | 44 of 44 | 44 of 44 | 44 of 44 | 9.79 s |

A first round of this left 3 parts refused by name, each for a periodic B-spline curve (a closed spline outline); they are read now, and nothing else moved between the rounds, nor in the third round, made after the mesher's two fixes described below (`benchmarks/compare_scores.py` holds one results file against another, with a control). At coarse nobody holds the 0.1% volume mark: meshport is over it on 14 parts (0.21% off at worst), gmsh on 33 (3.36% off at worst), and on every one of those 14 meshport's volume is at least as close as gmsh's on the same part. At no level does any part take meshport twice as long as gmsh, and on no part does it use more memory. The closest it comes on time: spline_vase at normal (0.53 s against 0.53 s) and at coarse (0.35 s against 0.36 s), torus at fine (0.91 s against 1.21 s). gmsh does not finish 1 part at normal and 3 at fine within the 300 s a conversion is given. The same three controls are run first and must fail; one part has no reference surface (nist_ftc_07_asme1_rd, which gmsh could not mesh finely enough) and counts as not measured there. As for STEP, gmsh's rows of the NIST parts are carried over from the first round's run (the results file says which rows), and the 21 parts with a known volume were timed again for both, taking turns.

**Sets kept aside.** The 60 parts of the first two kept-aside STEP sets were written as BREP only when the first reader was committed and frozen, and scored once. meshport opened 48 and refused 12 by name, every one of them for a periodic B-spline curve (gmsh opened 50, and all 60 with the second try): closed spline outlines are one part in five there, so that was the gap that mattered. Periodic B-splines were then added with these parts in view, which makes the two sets development sets from then on. Scored again (gmsh's rows carried over from the first scoring) meshport opens all 60: closed, 60 of 60 at every level (gmsh: 59, 58 and 59 of 60 at coarse, normal and fine); surface within 0.1% on all 60 at every level; volume within 0.1% on 58 of 59 at normal and 59 of 59 at fine (gmsh: 37 and 56 of 59), the one part over the mark at normal 0.104% off where gmsh is 0.49% off, and at coarse on 44 of 59, the 15 over the mark each closer than gmsh's on the same part (0.25% at worst, where gmsh is 2.03% off). One part's reference failed its own control (the kernel's fine mesh is 57% off the kernel's volume), so its volume is not tested. No part took twice as long as gmsh (median 0.33 s against 0.85 s at normal) or more memory.

The third set (seed 20261116, see the STEP section: 20 of its 30 parts repeat parts of the second set, 10 are new) was written as BREP and scored once with everything frozen: meshport opened all 30 and refused none (gmsh 25, and 30 with the second try); closed, 30 of 30 at every level (gmsh: 29, 29 and 28 of 30); surface within 0.1% on all 30 at every level; volume within 0.1% on 29 of 30 at normal and 30 of 30 at fine (gmsh: 21 and 29 of 30), the one over the mark at normal the same heap again (0.104%, gmsh 0.49%), and on 24 of 30 at coarse, each of the 6 over it closer than gmsh's. No part took twice as long as gmsh (median 0.26 s against 0.49 s at normal) or more memory. The 10 new parts, 3 of them with periodic B-splines, are closed and within both marks at every level.

The fourth set (seed 20261216, new throughout; 7 of its 30 parts hold periodic B-splines) as BREP, with everything frozen, shows the same gap as in STEP: the turned spline profile is refused at fine and read at coarse and normal. Opened 30, 30 and 29 of 30 (gmsh 29 at each level, and 30 with the second try); every mesh closed (gmsh's too); surface within 0.1% on every part with a reference surface (29, 29 and 28); volume within 0.1% on 29 of 30 at normal and 28 of 29 at fine (gmsh: 25 and 29 of 30), and on 25 of 30 at coarse. The part over the volume mark at normal and fine is the one whose reference failed its control: gmsh's kernel reads the STEP file it wrote itself 34% off in volume, and the BREP file it then wrote holds that misreading, one face of a sphere turned the other way. Held to the volume of the model, meshport is 17% off on that BREP file and gmsh 34% off; from the STEP file meshport is 0.05% off. The 4 other parts over the mark at coarse are each closer than gmsh's. No part took twice as long as gmsh (median 0.26 s against 0.60 s at normal) or more memory. This set was scored twice as BREP: the first scoring took the third set's reference files, kept under the same part names, for its own, so every figure of it was thrown out; the reader was the same both times.

Both were mended afterwards. The turned spline profile is read at fine (see the STEP section). The file that came out 17% off is one of three found so far that gmsh writes after misreading a sphere's face from a STEP file: the face is listed as turned over and its wire is walked the other way to match, which by the format's rules is the other part of the sphere, facing in. Read as written, a ball joined to a ring is the ring with the ball cut out of it: a closed solid, and not the model. Such a wire still runs along the sphere's seam to its poles and straight back, and an edge walked both ways lies in its face, since the face is on both its sides; where those edges and the flags disagree, meshport now believes the edges. That file is 0.15%, 0.05% and 0.01% off its model's volume at coarse, normal and fine (gmsh: 36%, 35% and 34%), and a second one, in a development set, went from 48% off to 0.06%. The rule acts on those files and on no other of 232 BREP and 304 STEP test files; a void, whose sphere is rightly listed as turned over, is read as before. Scored again as development sets (gmsh's rows carried over), the 120 parts of the four sets show nothing gone backwards at any level.

The fifth set (seed 58271943, see the STEP section: 30 parts no other set has) as BREP, with everything frozen and scored once: meshport opened all 30 (gmsh 25, and 30 with the second try); closed, 30 of 30 at every level (gmsh: 29, 29 and 30 of 30); surface within 0.1% on all 29 parts with a reference surface, at every level; volume within 0.1% on 30 of 30 at normal and at fine (gmsh: 23 and 29 of 30), and on 23 of 30 at coarse, each of the 7 over the mark closer than gmsh's. No part took twice as long as gmsh (median 0.26 s against 0.55 s at normal) or more memory. One of its files is the third of the kind described above (gmsh's kernel reads it 94% off its model's volume): meshport is 0.08%, 0.04% and 0.01% off at coarse, normal and fine.

To run it on your own files: `python benchmarks/make_brep_corpus.py CORPUS` (needs gmsh) writes `CORPUS/brep`, then `python benchmarks/score_step2.py CORPUS --format brep`; a kept-aside set is `--sets NAME` on both. The figures above are in `benchmarks/results/m5-brep-round3.json` (the 47 parts; `m5-brep-round2.json` and `m5-brep.json` are the earlier rounds), `m5-brep-heldout.json` (the first two sets as first scored), `m5-brep-heldout3.json`, `m5-brep-heldout4.json` and `m5-brep-heldout5.json` (the third, fourth and fifth as first scored), and `m5-brep-heldout-dev2.json`, `m5-brep-heldout3-dev2.json` and `m5-brep-heldout4-dev2.json` (the first four scored again, as development sets; `m5-brep-heldout-dev.json` is an earlier such scoring).

**What it reads.** Versions 1, 2 and 3 of the text format: solids, and where a file has none its shells and loose faces; planes, cylinders, cones, spheres, tori, Bezier and B-spline surfaces (rational and periodic too), surfaces of revolution and of extrusion, surfaces cut to a rectangle of their parameters and offset surfaces; lines, circles, ellipses, parabolas, hyperbolas, Bezier and B-spline curves (periodic ones, closed spline outlines, too), curves cut to length and offset curves; edges that have no curve in space, only a curve in the parameters of a surface (lines, circles, ellipses, parabolas, hyperbolas, Bezier and B-spline curves there); edges that are one point (the tip of a cone, the ends of a sphere); copies of a shape placed by locations, shifted, turned, scaled or mirrored, a location made of others included. The tables of triangles and of points along edges that a file may carry from an earlier meshing are read past: the triangles are made anew. In version 3 the description and OpenCASCADE itself disagree on one detail (whether the end points of a curve on a surface are written out after it): meshport reads such a file either way. The description does not say how a periodic B-spline's poles and knots are laid out either: that was worked out by having gmsh open hand-written files and comparing the points it gave (22 curves and surfaces, each fitting to 3e-16 of its size), and is written down with its evidence in `brep.py`.

**What it doesn't, yet.** Each of these is refused by name, never skipped: the binary kind of BREP; a face without a surface (triangles only); an edge with neither kind of curve; shapes marked internal or external; a left-handed set of axes; an offset curve in a surface's parameters or swept into a surface; a mirrored placement inside a solid (one that places a whole solid is read).

## IGES

IGES (`.igs`, `.iges`) is the oldest of the neutral CAD formats still in use: lines of 80 columns, a directory with two lines for every entity, and each entity's numbers after it. meshport reads it from the published specification (IGES 5.3) alone. Most programs write every face as a trimmed surface (entity 144), which is a surface and the curves that bound it, with no word on which faces share an edge; others write solids with topology (entity 186), whose faces say which edges they share, or bounded surfaces (143). meshport reads all three, with subfigures (a part defined once and placed many times) and names. The faces go to the same mesher STEP and BREP files go to, at the same three detail levels, each mesh as fine as its own size asks. What it does not read is listed at the end and refused by name.

```
meshport part.igs part.stl
meshport part.igs part.stl --detail fine     # coarse, normal (the default) or fine
```

```python
scene = meshport.load("part.igs", detail="fine")   # or iges.read(data, detail="fine") on the file's bytes
print(meshport.iges.report(data))                   # how the loose faces closed: per mesh, the edges shared and the edges left free
```

Lengths are in the unit the file's global section names (by its flag, or by name when the flag says so; inches when it says nothing), divided by the model scale it gives, and come out in metres with the file's Z turned up into the scene's Y. Face colours (the eight numbered ones and colour definitions) become materials. Entities a file marks as not shown, as parts of other entities, or as notes and definitions are not drawn; curves and points standing by themselves are left out, as a STEP file's wires are.

**Closing loose faces.** A closed mesh needs the two faces at an edge to be cut at the same points, and a file of trimmed surfaces does not say which faces meet. meshport finds out. The ends of all boundary curves that lie within the file's tolerance of each other are one corner, and so are the end of one piece of a boundary and the start of the next, which the file itself says are one place. Two boundary curves between the same two corners that run along the same path within that tolerance are one edge, cut into points once and used by both faces. The tolerance is the finest length the file's global section names, or a millionth of the model's size where that is more, and never more than a ten-thousandth of the size. Faces joined by shared edges are one mesh, made as fine as its own size asks and turned so that all of it faces one way: out of the solid when it is closed (a trimmed surface does not say which of its sides is the outside). Nothing is closed by moving anything further than the tolerance. Faces that only lie near each other stay apart; two solids that touch along a whole face, where four boundary curves run along each edge, stay two meshes; a model that is an open sheet stays open; and `iges.report()` gives for each mesh its faces, the edges two faces share and the edges left free. The tests have each of these with a control: a box, a cylinder and a block with a free-form top written as loose faces and closed to their formula's volume (with the matching switched off, six faces and 24 free edges), a box without its lid (4 free edges, reported open), two boxes with a face in common (two closed meshes of 6,000 mm³ each), boxes a hundredth of a millimetre apart (not joined), and a lid moved sideways by less and by more than the tolerance (closed up to it, 8 free edges beyond it).

**Edges in pieces.** Two faces may cut a shared edge differently: one has it in one piece, the other in two or three. An edge left without a partner is cut at the corners of the other free edges that lie on it, within the same tolerance and never more, and the pieces look for partners again. The tests: a box whose lid has one edge in two pieces closes to 6,000 mm³ when the corner between the pieces lies on the edge or off it by less than the tolerance, and is left with 3 free edges when it lies 2e-4 of the model's size off it; a cylinder whose top disc has its circle in two or three arcs starting elsewhere than the side's one closes to its formula's volume (with the cutting switched off, nothing closes). One effect of this: edges that run along each other for only part of their length are joined over that part (a lid moved 0.05 mm along two of its edges is one mesh with 8 free edges, not two meshes).

A boundary may come twice, as curves in space and as curves in its surface's own parameters. meshport uses the one the file prefers (the curves in space when it states no preference), checks the two against each other, and where they are not in one place leaves the one at fault: a boundary whose pieces do not meet end to end, or a curve in space that is nowhere near its surface. On a sphere, where a closed curve has the sphere on both its sides, the face is the side the boundary encloses in the sphere's parameters: the place of the sphere found furthest from the boundary, in both the forms the file gives and clearly further from both than they are apart, is in the face or not as the boundary in the parameters encloses it, and the way the boundary runs round that place gives the side. (A point taken a little inside the boundary is not enough: where its curve in the parameters bends into the face, a polygon through a few of its points runs outside the face; that took a cap of 12.8 mm² for the other 1,304 mm² of its sphere in a part kept aside, below.) An angle the file counts from another start than meshport (the specification counts a circular arc's from 0 to a whole turn at its start, meshport from the arc's start, between minus and plus half a turn) is moved back by whole turns. The tests: a small face of a sphere whose boundary bends into it, one whose boundary in the parameters is drawn a little outside the one in space, and one counted from the arc's start (also where the file asks for the boundary in the parameters), at every level, each the rest of the sphere (or, the last, a reader running past 1.5 GB) before; and an eighth of a sphere whose boundary in the parameters leaves out the pole's own edge, as files write it, so that it jumps along the line of the pole in one long step (which a first form of this rule took for a boundary too near every place, giving the other seven eighths). The control, the other side of the same boundary, is told apart by its area. And on eleven hand-written files every face covers, within 1%, the area its boundary encloses in its surface's parameters, worked out from the surface itself: the check a closed mesh of the wrong shape cannot pass. A face on a spline surface that closes on itself or runs into a point (a cone, a ball or a torus written as a spline) is laid out in the file's own parameters: each point cut from its edges in space is put where its curve in the parameters has it, at a point of the surface the edge of the point is put in where the file leaves it out, and a face that gmsh writes reaching past the surface's seam is read on the right side of it. The tests have cones, cones with a cap, balls, an eighth of a ball, a torus and a slanted cone written this way, each closed and within 0.2% of its formula's volume at normal detail and each laid out in the parameters (without its first face, each but the ball is open: the control). A spline surface that is straight along its second parameter (a cylinder or a cone written as a spline: each line of control points that way straight, the points at the same shares along every line, the weights in proportion, and the straight lines all parallel or all through one point) is cut as a cylinder is, with triangles running along its straight lines, which lie in the surface: a test cylinder written so takes 210, 258 and 514 triangles on its side at coarse, normal and fine where it took 6,790, 16,242 and 73,656 (written as a surface of revolution, 128, 202 and 426), as close to its formula's volume as before; a side that bulges is not taken as straight, nor one whose straight lines twist past each other (a saddle, which is not flat between two of them; 12 surfaces of the 4,599 straight one way in the measured files are such, in two NIST parts), and these are the controls. Tori and spheres written as splines are still cut finer than as tori and spheres (14% to 36% more triangles on the torus faces of heldout/held_22 at fine), where the mesher lays them out by length both ways.

**Solids with topology, bounded surfaces, subfigures and names.** A solid with topology (186, with its shells 514, faces 510, loops 508, edge lists 504 and vertex lists 502) says which faces share each edge, so nothing is looked for: each solid is one mesh, turned out of the solid when it is closed and its voids the other way; a shell that is left open faces the way the file's flags say. Bounded surfaces (143, with their boundaries 141) are loose faces, closed as trimmed ones are. A subfigure (308) is made into triangles once and shown by a node at each place an instance of it (408) puts it, with the definition's matrix, the instance's scale, its matrix and its shift. A mesh is named by a name property (406 form 15) or by the entity's label; loose faces sewn into one mesh take the name all of them share. The surfaces read now also include ruled surfaces (118), offset surfaces (140), parametric spline surfaces (114) and the analytic surfaces 190 to 198 (plane, cylinder, cone, sphere, torus), and the curves offset curves (130) and conic arcs anywhere in their plane. Each of these has hand-written test files with a control. No file from another program was at hand for these, so each hand-written file was also opened by gmsh as a black box, both ways Latheport runs it. gmsh agrees with meshport on the order of the 16 numbers of each coordinate in a parametric spline surface's patch (with the power of the first parameter going up fastest, as meshport reads the description, both make a block of 512 mm³ 511.99 mm³; written the other way round, which is another surface, meshport gives 443.8 mm³ and gmsh no answer in 120 seconds), on a solid with a void, on faces whose surface or whose flag looks into the solid, on which way an open shell's face looks, on bounded surfaces with curves written backwards and on a subfigure turned by a matrix. Three files gmsh does not read where meshport follows the description: a solid with topology on a sphere (196; gmsh makes no shape of it), a subfigure placed at scale 2 (gmsh leaves it out: 24,000 mm³ of the five blocks' 72,000) and name properties on solids with topology (as Latheport runs it, gmsh's mesh of the four blocks adds up to no volume; with the second try it keeps two of the four). Levels are not kept (the scene has no place for them), and a group (402) is not kept as structure: its entities are read each by itself.

**Measured against gmsh.** Every IGES file measured here was written by gmsh (OpenCASCADE) from the parts of the STEP corpus and of the STEP development sets: no IGES file from another program was at hand, and none was fetched. gmsh writes IGES one way only, loose trimmed surfaces, whichever of its options are set (21 were tried one by one; solids with topology, entity 186, cannot be had from it). What can be varied is the geometry it is given, so each part was written twice: as read (planes, surfaces of revolution, tabulated cylinders, lines, arcs, conics and whatever splines the part has) and with every curve and surface turned into a rational B-spline first. Of the corpus's 49 parts gmsh wrote 47 (26 of NIST's and the 21 with a known volume; it cannot read nist_stc_07 nor the file that holds triangles only) and all 264 parts of the eight development sets, 618 files with the spline copies. They hold thirteen kinds of entity and nothing else: lines (110), circular arcs (100), conic arcs (104: ellipses, hyperbolas and parabolas), rational B-spline curves (126), composite curves (102), planes (108), surfaces of revolution (120), tabulated cylinders (122), rational B-spline surfaces (128), transformation matrices (124, mirroring ones in 153 files), curves on surfaces (142), trimmed surfaces (144) and one group (402) per file. Each IGES part is held to the STEP part it was written from: that part's volume, and its fine reference mesh for the surface. gmsh reads the same `.igs` the two ways Latheport runs it (faces sewn and solids rebuilt; and, where that fails, once more without), each engine converts each part in a fresh Python, taking turns, with 60 seconds allowed per conversion.

At "normal" detail, on the 47 parts of the corpus written as read (three conversions each, the median taken):

| | **meshport** | gmsh 4.15.2, as Latheport 1.5.1 runs it | gmsh, with the second try |
|---|---|---|---|
| Size | **127 KB** of Python on top of the STEP reader's | 141 MB | |
| Parts opened, of 47 | **47** | 21 | 35 |
| Closed meshes (every edge shared by exactly two triangles) | **47 of 47** | 21 of 21 | 32 of 35 |
| Volume within 0.1% of the model's | **47 of 47** | 13 of 21 | 24 of 35 |
| Surface within 0.1% of the part's size of the reference, everywhere | **46 of 46** | 21 of 21 | 33 of 35 |
| Volume within 0.1% of the exact value (parts with a formula) | **18 of 18** | 8 of 12 | 11 of 17 |
| Triangles per part, median ¹ | **4,476** | | 14,972 |
| Time per part, fresh process, median ¹ | **0.38 s** | | 1.30 s |
| Peak memory, median ¹ | **43 MB** | | 64 MB |

¹ On the 35 parts both opened.

Of the 12 parts gmsh did not open at "normal" even with its second try, 6 were still running after 60 seconds (the torus among them: on that file gmsh gives no answer in 300 seconds either) and 6 ended with gmsh's own refusal of its one-dimensional mesh. At "fine" meshport opened and closed all 47 with the volume within 0.1% on 47 and the surface on 46 of 46; gmsh with its second try opened 30 (closed 29, volume 29). At "coarse" meshport opened and closed all 47, the surface within the mark on 46 of 46 and the volume on 34: the other 13 are 0.11% to 0.21% off, and gmsh is further off on every one of the 10 it opened (0.23% to 55%). No part took meshport twice gmsh's time at any level (the closest 1.24 times; medians 0.45 s against 0.89 s at coarse and 0.50 s against 2.05 s at fine, on the 39 and 30 parts both opened), and none took more memory (43 against 61 MB, 45 against 91 MB). meshport's slowest part in this run took 6.4 s at normal and 7.8 s at fine (nist_ftc_10, the same meshes as before to the triangle); timed again in turns with the reader as it was before the second part of the IGES work, it takes 3.35 s against 3.36 s at normal: the files written as read are read as fast as before.

The 21 parts with a known volume written as splines (every curve a 126, every surface a 128): meshport opened and closed all 21 at every level, with the volume within 0.1% on 18, 21 and 21 at coarse, normal and fine, the 18 exact volumes met on 16, 18 and 18, and the surface within the mark on 21 of 21 at every level. The three over the volume mark at coarse are 0.12% to 0.16% off (branch_pipe, cross_pipes, torus), where gmsh is 1.2% and 1.5% off or does not open the file. block_fillet, which missed the surface at every level and had 2 open edges at normal before its fillet was laid out in the file's own parameters, is now 0.009% of the part's size off at normal. gmsh with its second try opened 18 of the 21. The medians are 0.48, 0.59 and 1.23 s against gmsh's 0.45, 0.55 and 1.71 s; five parts took more memory at fine (cross_pipes, revolved, sphere, sphere_flat, spline_vase: 68 to 105 MB against 57 to 104), each with more triangles than gmsh. No part was over twice gmsh's time in the scored run, but one is when timed in turns: sphere_flat at fine, 1.30 s against 0.54 s (2.4 times; it was 2.3 times before this change too).

**NIST and the development sets as splines.** NIST's 26 parts and the 264 development parts, written with every curve and surface a spline, one conversion per engine and level, taking turns; the same files read by meshport before and after the second part of the IGES work (faces on closed and pointed spline surfaces laid out in the file's own parameters, edges in pieces), each scored the same way:

| | coarse | normal | fine |
|---|---|---|---|
| NIST as splines, 26 parts: **meshport** opened, before → after | 26 → **26** | 26 → **26** | 23 → **24** |
| closed | 25 → **26** | 25 → **26** | 23 → **24** |
| volume within 0.1% of the model's, of those opened | 22 → **22** | 26 → **26** | 23 → **24** |
| surface within 0.1% of the part's size | 24 of 25 → **25 of 25** | 24 of 25 → **25 of 25** | 21 of 22 → **23 of 23** |
| gmsh with the second try: opened | 15 | 11 | 8 |
| Development sets as splines, 264 parts: **meshport** opened | 259 → **264** | 259 → **264** | 258 → **264** |
| closed | 254 → **264** | 255 → **264** | 254 → **264** |
| volume within 0.1% of the model's | 224 of 257 → **230 of 262** | 249 of 257 → **259 of 262** | 251 of 256 → **262 of 262** |
| surface within 0.1% of the part's size | 250 of 256 → **259 of 259** | 250 of 256 → **259 of 259** | 249 of 255 → **259 of 259** |
| gmsh with the second try: opened | 225 | 223 | 223 |
| time per part, median, where both opened (after) | **0.61 s** against 0.65 s | **0.73 s** against 0.80 s | **1.32 s** against 2.08 s |

The NIST parts meshport does not open at fine are still running after 60 seconds (two of the larger ones; three before), where gmsh opens 8 of 26. The 3 development parts over the volume mark at normal are 0.10% to 0.12% off, the same three as written as read. Six results moved back, all inside the marks, each on a part with faces now laid out in the file's own parameters: one volume (0.010% off before, 0.016% now) and five surfaces (the worst distance 0.005% to 0.010% of the part's size before, 0.013% to 0.017% now, where the mark is 0.1%); and one NIST part (nist_stc_10 at fine) that opened in 23 s before ran out of the 60 seconds in the scored run. That one is the cost of the new layout: the reader is 1.1 to 1.5 times slower on spline files than before (timed again in turns on ten parts; on files written as read it is as fast as before), because each point of a boundary is looked for along every piece of its curve in the parameters. nist_stc_10 takes 46 s against 36 s at fine timed that way. In the scored run eight more parts took over twice gmsh's time at some level (none did before); timed again in turns, seven of them are under (0.3 to 1.4 times) and one is at or over twice, heldout-nurbs/held_22 (1.8 s against 0.82 s at coarse, 7.6 s against 3.8 s at fine: 2.2 and 2.0 times, where the reader before was 1.5 and 1.6 times). At fine 37 of 223 parts took more memory than gmsh (35 before), all but one with more triangles than gmsh. Of the two new ones, heldout4-nurbs/held_20 is 65 MB against 64 (64 against 65 before), and heldout5-nurbs/held_10 (88 MB against gmsh's 82 when timed again; 70 MB before) was open and 0.8% off before and is closed and right now: the extra memory is the step that turns a closed mesh to face out of its solid, which an open mesh skips.

**Faster and lighter since.** The search that cost that time now places the points of all a face's edges at once, by the same steps as before, and the reader evaluates its splines without the slopes it does not use; the step that turns a mesh to face out of its solid no longer holds every side of every triangle several times over. Every mesh is the same as before to the last bit (all 622 IGES files at the three levels, 1,866 of 1,866 conversions, compared as numbers and as STL bytes). Read in turns file by file, the spline copies take 0.59, 0.67 and 0.81 of the time they took at coarse, normal and fine, the files written as read 0.83, 0.77 and 0.86. heldout/held_22 at fine peaks at 76 MB where it took 141 (gmsh: 76; the STEP reader on the same part: 76), its spline copy at 86 MB where it took 161; of the 55 results of the last scoring (every IGES set, every level) where meshport took more memory than gmsh, 52 take less now when converted again. Timed again in turns with the reader before the second part of the IGES work (f47a69d) and the one after it (058ce50), on the 21 slowest spline results of that scoring: 20 are faster now than both, the slowest of them nist_stc_10 at fine (10.3 s, where it took 32.8 and 38.9 s), and one is 1.14 times f47a69d's time (dev-a-nurbs/held_31 at fine, 3.6 s against 3.2). heldout-nurbs/held_22 takes 1.6 and 1.7 times gmsh's time at coarse and fine (1.43 s against 0.87, 6.84 s against 3.98). One result is still over twice gmsh's time in turns: generated-nurbs/sphere_flat at fine, 1.30 s against 0.56 (2.3 times, 2.25 times at f47a69d), with 97,352 triangles where gmsh makes 8,276: a ball cut to within 1/45,000 of its size with even triangles needs about 81,500, so that is what the level asks. Since then a spline surface works out the places the mesher asks for 4,096 at a time (16,384 at once before), each by the same arithmetic: sphere_flat at fine peaks at 53 MB, under gmsh's 57 (61 before); heldout-nurbs/held_22 at fine stays at 82 MB against 75, its peak in the steps that make and turn its 343,594 triangles (written as read it has 279,680 and peaks at 76 MB). sphere_flat stays over twice gmsh's time at fine (1.24 s against 0.54, in turns), and that is the level's doing: gmsh's 8,276 triangles are 0.114% off the volume (over the 0.1% mark) and 0.023% of the part's size off the surface, meshport's 97,352 are 0.0097% and 0.0043% off, at 10.6 microseconds a triangle, as fast as the other spline parts (heldout-nurbs/held_22: 18.7). Timed against gmsh at equal accuracy (gmsh's fine setting made finer, engines in turns, three rounds, reading, meshing and writing timed inside each process), gmsh needs 0.97 s and 32,656 triangles (0.029% off the volume) just to come within the 0.1% mark, against meshport's 1.12 s at 0.0097%, and 2.22 s (72,564 triangles, 0.013% off) or 4.06 s (128,926 triangles, 0.0072% off) to come as close as meshport.

**Scored again.** The spline copies were then scored again with the spline surfaces that are straight one way cut along their straight lines: meshport converted anew (each part one conversion per level), gmsh's rows carried over from the scoring before (gmsh and the files are the same). The 47 parts of the corpus as splines (NIST's 26 and the 21 with a known volume) and the 264 development parts as splines, before → now:

| | coarse | normal | fine |
|---|---|---|---|
| Corpus as splines, 47 parts: **meshport** opened and closed | 47 → **47** | 47 → **47** | 45 → **47** |
| volume within 0.1% of the model's | 40 of 47 → **41 of 47** | 47 of 47 → **47 of 47** | 45 of 45 → **47 of 47** |
| surface within 0.1% of the part's size | 46 of 46 → **46 of 46** | 46 of 46 → **46 of 46** | 44 of 44 → **46 of 46** |
| time per part, median, where both opened (gmsh with the second try) | 0.81 → **0.57 s** against 1.00 s | 0.85 → **0.76 s** against 1.21 s | 1.80 → **1.18 s** against 2.17 s |
| peak memory, median | 45 → **46 MB** against 68 MB | 46 → **46 MB** against 68 MB | 67 → **46 MB** against 80 MB |
| Development sets as splines, 264 parts: **meshport** opened and closed | 264 → **264** | 264 → **264** | 264 → **264** |
| volume within 0.1% of the model's | 230 of 262 → **235 of 262** | 259 of 262 → **261 of 262** | 262 of 262 → **262 of 262** |
| surface within 0.1% of the part's size | 259 of 259 → **259 of 259** | 259 of 259 → **259 of 259** | 259 of 259 → **259 of 259** |
| time per part, median, where both opened | 0.61 → **0.38 s** against 0.65 s | 0.73 → **0.43 s** against 0.80 s | 1.32 → **0.55 s** against 2.08 s |
| peak memory, median | 40 → **40 MB** against 55 MB | 42 → **40 MB** against 57 MB | 55 → **41 MB** against 69 MB |
| parts taking more memory than gmsh, both sets | 1 → **0** | 2 → **0** | 41 → **2** |

gmsh with its second try opened 33, 29 and 26 of the 47 and 225, 223 and 223 of the 264. In this run five results took over twice the time of gmsh's carried-over rows; timed again in turns with gmsh (five rounds), four are under: generated-nurbs/spline_patch at normal 0.73 times, spline_vase 1.38 and 1.64 times at normal and fine, heldout3-nurbs/held_03 at coarse 1.11 times; sphere_flat at fine is 2.27 times (see above). The two parts taking more memory than gmsh at fine are sphere_flat (61 MB against 57) and heldout-nurbs/held_22 (83 MB against 75 in turns; 1.84 times gmsh's time). The two NIST parts that ran out of the 60 seconds at fine now open in it (nist_ctc_02's rc file and nist_stc_10's ap242-e2 file). Against the scoring before, 314 figures moved forward and 28 back. Of those 28, two are dev-a-nurbs/held_06's volume at coarse, which went from passing to failing: 0.097% off before, 0.112% now (written as read, 0.139%; gmsh does not open it). Two are nist_ctc_03 at coarse, over the volume mark before and further over now (its two files 0.18% and 0.17% before, 0.27% and 0.26% now, where gmsh is 0.19% and 0.21% off and the file written as read 0.01%). The other 24 are inside the marks: 19 volumes a little further off (branch_pipe at normal 0.052% before, 0.064% now, with 818 triangles where it had 20,344; most of them now about as far off as the file written as read, or less), and five surfaces with the worst distance 0.007% to 0.028% of the part's size before and 0.013% to 0.038% now, where the mark is 0.1%. Each of these parts has cones or cylinders written as splines, now cut along their straight lines. Measured face by face against the true cylinders of the file written as read (nist_ctc_03's ap242-e2 file at coarse), no points are missing: the spline copy's circles, cut by halving until each chord is within the level's gap, get more points than the arcs of the file written as read (20 against 12 on a boss of radius 8.3 mm), so its bosses lose 641 mm³ of volume where the arcs lose 1,656, while its holes gain about as much as written as read (1,545 mm³ against 1,568). Written as read the two nearly cancel (0.01% off), as splines they do not (0.27%; the rc file: 632 against 1,657 lost, 1,528 against 1,572 gained). Every cylinder face of the spline copy stands as close to its surface as written as read, or closer; what is left is the coarse level's own gap, and gmsh is 0.19% and 0.21% off on the two files.

**A sixth set kept aside.** With the reader frozen (at 75bd622), 30 new parts were made from the same recipes as the STEP sets kept aside (seed 91846207, each part drawn from a number of its own, none of them seen before), written as IGES by gmsh both ways (as read and as splines) and scored once: engines taking turns on each part, three conversions at normal and one at coarse and fine, 60 seconds allowed, nothing carried over, the controls caught. Nothing was changed afterwards.

| | coarse | normal | fine |
|---|---|---|---|
| As read: **meshport** opened, closed | **30, 30** | **30, 30** | **30, 30** |
| volume within 0.1% of the model's | **26 of 30** | **29 of 30** | **29 of 30** |
| surface within 0.1% of the part's size | **29 of 30** | **29 of 30** | **29 of 30** |
| gmsh as Latheport runs it (and with the second try): opened, closed | 27, 27 (27, 27) | 27, 27 (27, 27) | 27, 27 (27, 27) |
| gmsh: volume, surface within the marks | 9, 2 of 27 | 23, 25 of 27 | 27, 27 of 27 |
| time per part, median, where both opened | **0.76 s** against 0.99 s | **0.81 s** against 1.26 s | **0.96 s** against 3.59 s |
| peak memory, median | **39 MB** against 57 MB | **40 MB** against 58 MB | **41 MB** against 76 MB |
| As splines: **meshport** opened, closed | **30, 30** | **30, 30** | **30, 30** |
| volume within 0.1% of the model's | **28 of 30** | **30 of 30** | **30 of 30** |
| surface within 0.1% of the part's size | **30 of 30** | **30 of 30** | **30 of 30** |
| gmsh as Latheport runs it (and with the second try): opened, closed | 26, 25 (27, 25) | 26, 25 (26, 25) | 26, 25 (26, 25) |
| gmsh: volume, surface within the marks | 8, 3 of 26 | 17, 22 of 26 | 26, 26 of 26 |
| time per part, median, where both opened (second try) | **0.37 s** against 0.57 s | **0.41 s** against 0.79 s | **0.55 s** against 2.29 s |
| peak memory, median | **40 MB** against 61 MB | **41 MB** against 60 MB | **42 MB** against 73 MB |

meshport opened every part gmsh opened, and no part took it twice gmsh's time. One part came out wrong: held_25 as read (a heap of spheres, tori, cylinders and boxes) was closed but 47.6% short of its volume at every level, where gmsh is 0.88%, 0.18% and 0.02% off. Its smallest face, a cap of 12.8 mm² on a sphere written as a surface of revolution, came out as the rest of the sphere (1,304 mm²): the point that told the two sides apart was taken a hundredth of the boundary's longest stretch in from a polygon through eight points of each of its pieces in the sphere's parameters, and the piece there bends into the face, so the point lay 0.015 mm outside it (the file's two forms of that boundary are only 0.005 mm apart: not the cause, as first thought). The same part written as splines was right. Mended since (the side rule under "A boundary may come twice" above). The set is a development set now; scored again the same way (meshport anew, gmsh's rows carried over), held_25 is 0.087%, 0.036% and 0.008% off its volume at coarse, normal and fine and 0.027%, 0.010% and 0.011% of the part's size off its surface, and at fine it peaks at 54 MB against gmsh's 67 (0.98 s against 1.65, timed in turns). As read, the set now has the volume within 0.1% on 27, 30 and 30 of 30 and the surface on 30 of 30 at every level: 87 results the same, 12 better (held_25's), none back; as splines 90 of 90 the same. Those results are in `m5-iges-heldout6-dev.json` and `m5-iges-heldout6-nurbs-dev.json`. The other parts over a mark are over the volume mark at coarse only: held_04 (0.200% as read, 0.173% as splines; gmsh does not open it), held_03 (0.217% and 0.131%, where gmsh is 1.59% and 1.96% off) and held_27 as read (0.127%, gmsh 0.51%). The results are in `benchmarks/results/m5-iges-heldout6.json` and `m5-iges-heldout6-nurbs.json`.

**A census for wrong shapes.** No count of open edges finds a closed mesh of the wrong shape, so every IGES file measured here (682: the corpus, the eight development sets and the sixth set, each as read and as splines) was read at the three levels with a check beside the reader: each face whose boundaries the file gives in its surface's parameters (14,667 faces a level) has its meshed area held against the area those boundaries enclose there, worked out from the surface by summing over rows of the parameters, and on a sphere or a torus against the other side's too; and each part's volume against its STEP reference. With the reader before the mend: one face on the wrong side (held_25's cap, at every level) and one part more than 1% off (the same part). With the reader now: none of either, and every mesh but held_25's the same to the last bit (2,043 of 2,046 conversions, compared as numbers and as STL bytes). 26 faces a level are flagged both times and are not wrong: each has the same area as the same face in the part's other copy within 0.15%, and its boundary in the parameters runs more than once round its surface (gmsh writes some faces so) or crosses itself, which the check cannot read. A first form of the new rule put 372 faces of 14 files on the wrong side (8 parts more than 1% off, one NIST file refused); the test suite passed it, the census did not, and it was mended before anything was scored. The check in small is a test now: on eleven hand-written files every face covers, within 1%, the area its boundary encloses in its surface's parameters.

**A seventh set kept aside.** With the reader frozen again (at 29a07c4, after the mend and the census), 50 new parts were made from the same recipes (seed 36094721, each part from a number of its own: 15 blocks, 10 cut cones, 9 heaps, 8 spline parts, 6 patch blocks, 2 turned; 26 in millimetres, 14 in inches, 10 in metres), written as IGES by gmsh both ways and scored once in the same way as the sixth: engines taking turns, three conversions at normal and one at coarse and fine, 60 seconds allowed, nothing carried over, the controls caught. Nothing was changed afterwards.

| | coarse | normal | fine |
|---|---|---|---|
| As read: **meshport** opened, closed | **50, 48** | **50, 48** | **50, 48** |
| volume within 0.1% of the model's | **42 of 50** | **49 of 50** | **49 of 50** |
| surface within 0.1% of the part's size | **48 of 49** | **48 of 49** | **48 of 49** |
| gmsh as Latheport runs it (and with the second try): opened, closed | 40, 39 (40, 39) | 40, 39 (40, 39) | 40, 39 (40, 39) |
| gmsh: volume, surface within the marks | 13, 3 of 40 | 36, 38 of 40 | 39, 38 of 40 |
| time per part, median, where both opened | **0.26 s** against 0.39 s | **0.27 s** against 0.48 s | **0.32 s** against 1.48 s |
| peak memory, median | **39 MB** against 56 MB | **39 MB** against 57 MB | **41 MB** against 74 MB |
| As splines: **meshport** opened, closed | **49, 48** | **49, 48** | **49, 48** |
| volume within 0.1% of the model's | **45 of 49** | **48 of 49** | **48 of 49** |
| surface within 0.1% of the part's size | **49 of 49** | **49 of 49** | **49 of 49** |
| gmsh as Latheport runs it (and with the second try): opened, closed | 39, 37 (39, 37) | 39, 37 (39, 37) | 39, 37 (39, 37) |
| gmsh: volume, surface within the marks | 15, 3 of 39 | 30, 35 of 39 | 38, 38 of 39 |
| time per part, median, where both opened | **0.33 s** against 0.46 s | **0.35 s** against 0.64 s | **0.45 s** against 1.74 s |
| peak memory, median | **40 MB** against 55 MB | **40 MB** against 56 MB | **41 MB** against 72 MB |

meshport opened every part gmsh opened, no part took it twice gmsh's time or more memory, and the census found no face on the wrong side and no closed part of the wrong shape (one sphere face is flagged at every level, held_28's as read, whose boundary in the parameters encloses 1,428 mm² of a sphere of 922: it runs more than once round, which the check cannot read; the part is closed and 0.013% off its model at fine). The parts over a mark: held_09 (a heap), both ways, is left with a hole bounded by four free edges on three sphere faces (408 to 551 open edges at the three levels, the volume 3.2% to 4.0% off its reference): the STEP part it was written from does not make a solid in the kernel either (its volume read back is 0, its area the model's, 1,772.30 mm², as the IGES files'), and gmsh opens neither IGES file. held_30 as read (a cut cone) is open where gmsh wrote a hole's curve 0.43 mm from where the same file's curve in the cylinder's parameters puts it, the fault of the six development files above (gmsh's own mesh closes it and is 0.84% to 0.97% off the surface; meshport 0.76% to 1.01%); its spline copy is closed and within the marks. held_28 as splines is refused by name (a face cut open along its spline surface's seam that runs on past it); the kernel reads that part 135.5% off its model's volume, so its reference is marked unsound, and gmsh opens neither file. At coarse, 7 parts as read and 3 as splines are over the volume mark (0.100% to 0.170%), where gmsh is further off (0.39% to 0.63%) or does not open the file. The results are in `benchmarks/results/m5-iges-heldout7.json` and `m5-iges-heldout7-nurbs.json`.
**The development sets.** The 264 parts of the eight STEP development sets (parts with a known volume, from the recipes the STEP reader was built on), written as read; one conversion per engine and level, taking turns:

| | coarse | normal | fine |
|---|---|---|---|
| **meshport**: opened, of 264 | **264** | **264** | **264** |
| closed | **258** | **258** | **258** |
| volume within 0.1% of the model's, of 256 measured | **196** | **253** | **256** |
| surface within 0.1% of the part's size, of 253 measured | **253** | **253** | **253** |
| gmsh as Latheport 1.5.1 runs it: opened | 216 | 216 | 216 |
| gmsh with the second try: opened | 223 | 223 | 223 |
| closed | 213 | 215 | 215 |
| volume within 0.1%, of 216 measured | 54 | 170 | 211 |
| time per part, median, where both opened | **0.32 s** against 0.47 s | **0.33 s** against 0.59 s | **0.39 s** against 1.86 s |
| peak memory, median, where both opened | **39 MB** against 57 MB | **40 MB** against 58 MB | **41 MB** against 75 MB |

The 6 parts meshport does not close are the six files in which gmsh wrote a hole's curve in the wrong place (next paragraph); 2 more parts go unmeasured in volume and 5 more in surface because the kernel's own reading of the STEP part is no reference (as in the STEP scores). Of the 60 parts over the volume mark at coarse, gmsh is nearer on none. The 3 over it at normal are 0.10% to 0.12% off, where the STEP reader is 0.10% to 0.11% off on the same three parts, and gmsh opened none of the three. In the scored run one part took meshport more than twice gmsh's time, heldout5/held_13 at fine (4.4 s for 1,100 triangles); timed again in turns it takes 0.28 s against gmsh's 1.48 s. Otherwise the closest was 1.69 times. One part took more memory than gmsh at normal (66 against 59 MB) and five at fine (82 to 140 MB against 74 to 81), each where meshport makes more triangles than gmsh (113,000 to 280,000 against 61,000 to 83,000 at fine) and is still the quicker. Compared part by part and level by level with the scores of the reader before the second part of the IGES work, 792 of 792 results come out the same (no check changed and no figure moved past the scorer's band for a tie).

The results are in `benchmarks/results/m5-iges.json` (the corpus, as read and as splines), `m5-iges-dev.json` (the development sets), `m5-iges-nist-nurbs.json` and `m5-iges-dev-nurbs.json` (NIST and the development sets as splines, with the 21 corpus parts as splines in the first for the scorer's controls) and the same two with `-before` for the reader before the second part. To make them again: `python benchmarks/make_iges_corpus.py CORPUS --sets generated,nist` writes the IGES files with gmsh, and `python benchmarks/score_step2.py CORPUS --format iges --sets generated,generated-nurbs,nist` scores them.

**gmsh and its own IGES files.** gmsh is the baseline here, and it is not at home in the files it writes. Its own kernel, sewing the faces of a file it has just written, makes a solid of 74 of the 311 files written as read and of 139 of the 311 written as splines; where it makes none, Latheport's second try meshes the loose faces, which is why most of its meshes above still close. It reads the face of its own torus file back with no area and then does not finish meshing it. In 6 of the 264 development parts (a cylinder cut by a slanted plane, where the cut is an ellipse written as a spline) gmsh wrote the curve in space of that edge a quarter turn round from where the same file's curve in the cylinder's parameters puts it, up to 1,199 mm away: meshport reads the cylinder from its parameters, but the plane next to it has only the misplaced curve for its hole, so the file's faces do not close. gmsh makes no solid of these files either; its mesh of the loose faces still closes for the two where the curve is only 0.5 and 0.6 mm out (within 0.05% of the model's volume), where meshport, which joins nothing further apart than its tolerance, leaves two edges free. The six are marked in the results as files that are another shape than their model, with the figures, and held to nothing. A file's model scale, which the specification says divides its lengths, is applied by meshport and ignored by gmsh (a hand-written box at scale 2 is 750 mm³ here and 6,000 there), and a parabola written the specification's first way (A x² + E y = 0) is read by gmsh as another curve; gmsh writes its own parabolas the other way, which both read.

**What it doesn't read.** Each of these is refused by name when a file shows it, never skipped: a surface that stands by itself and not as the surface of a face, an offset curve whose distance another curve gives (130 form 3), an offset surface placed by a matrix of its own, a transformation matrix of another form than 0 or 1, a surface swept from (or ruled between) curves of more than 128 pieces, and the compressed and binary forms of the format (nothing here writes them). Levels are not kept, and groups (402) are not kept as structure: the entities of a group are read each by itself.

**Limits of the evidence.** Every IGES file measured was written by one program, which writes trimmed surfaces only. Solids with topology, bounded surfaces, subfigures, names, ruled, offset, parametric spline and analytic surfaces, offset curves and edges split differently on the two faces they join are read from the specification and checked on hand-written files only; files from other CAD systems would bring them, with looser tolerances than a millionth of the model's size. The six files gmsh wrote with a hole's curve in the wrong place stay open: two of them gmsh's own mesh closes, and a rule that would join them (the curve in space the file left out, against a neighbour's free edge that runs exactly along it) also joins the file where the curve is 1,199 mm out, so it is not in.

## STL, 3MF, PLY, OFF and COLLADA

The files 3D printers, slicers, CAD programs and scanners exchange. STL and 3MF are millimetres with Z up (unless a 3MF file names another unit); they come out in the scene's meters with Y up, and go back the same way. PLY and OFF have no unit or up direction: as for OBJ, a unit is a meter and Y is up. COLLADA names its unit and up axis, and both are applied.

**STL.** A binary file is told from a text one by its size (an 80-byte header, a count, 50 bytes a triangle), not by whether its header starts with "solid", which some binary files' headers do. Binary files padded after their triangles are read by their count. Each solid of a text file becomes a part named after it, and the numbers keep the precision they are written with (text files often hold more than the 32 bits a binary one does). Corners at the same place, to the last bit, become one point, so a mesh comes out joined where its triangles meet; the file's normals are left out, its triangles' winding says which way they face. Colours in the two attribute bytes are read as the two conventions in use write them: VisCAM and SolidView's (bit 15 set on a triangle with a colour, blue in the low bits) and Materialise Magics' (`COLOR=` in the header for the part, bit 15 clear on a triangle with its own colour, red in the low bits). Writing gives binary STL, every part in its place, mirrored ones turned to face out. A file cut short, a count larger than the file, a facet of two corners or a number that isn't one is refused by name.

**3MF.** The package's relationships name the model; its objects become meshes (one used several times is read once and shared), components become child nodes and build items root nodes, each with its transform (a mirrored one stays mirrored; writers turn its faces out). An item is named by its part number, else by its object's name; meshes by their objects. Base materials become materials, with their names and display colours (sRGB in the file, so see-through ones keep their opacity); colour groups give each corner its colour; composite materials their base colours mixed; texture coordinate groups each corner's texture coordinates, with the picture from the package as the material's texture. Objects in other model parts of the package, which the production extension allows and some slicers use, are read from there. The unit is the model's own (micron to meter). Writing makes an object of every mesh (a shared one once), components of the node tree and a build item of every root, base materials of the materials and a colour group of corner colours (times their material's colour); numbers are written so that a file read and written again gives the same positions to the last bit, and numbers of up to 15 significant digits (what most programs write) come back as the same text. Reading is guarded: only the parts named are unpacked, at most 2 GB each and never more than 200 times their packed size (a zip bomb is refused before it is unpacked), XML with a document type declaration is refused as the specification allows (so no entity can be declared, let alone expanded, and nothing outside the package is ever read), components that hold themselves or would make more than a million nodes are refused before any is made.

**PLY.** Text, binary little-endian and binary big-endian files, with any properties: the vertex element's x, y and z, its normals (nx, ny, nz), colours (red, green, blue, alpha: 8 or 16-bit whole numbers or floats, sRGB) and texture coordinates (s and t, u and v, or texture_u and texture_v); the face element's corner lists of any length (vertex_indices or vertex_index), kept as polygons, with a colour for each face or texture coordinates for each corner (`texcoord`, as MeshLab writes them). Other elements and properties are read past. A file without faces is a cloud of points, each with its colour (`mesh.point_colors`): it is written back to PLY and OFF as points, and formats without points say there is no mesh. Binary rows of one length are read as one block, and faces of mixed lengths a run at a time. Writing gives one binary mesh of every part in its place (mirrored ones turned to face out), points as 32-bit floats where that holds every one exactly and 64-bit where it doesn't, so positions come back to the last bit; faces of mixed lengths are made into triangles, since trimesh and other readers take only lists of one length. Counts larger than the file, lists running past their line or their element, corners that aren't points of the file and numbers that aren't numbers are refused by name.

**OFF.** OFF, COFF, NOFF and STOFF files (points with colours, normals and texture coordinates), comments anywhere, the counts on the keyword's line or their own, faces of any number of corners with or without a colour (0 to 1, or out of 255 as MeshLab writes them). The binary form and the four and n-dimensional kinds are refused by name. Writing gives one mesh with every digit its numbers need, so positions come back to the last bit, and a colour for each face (or each point, COFF, where a face's corners differ).

**COLLADA.** Versions 1.4 and 1.5: the visual scene's node tree, each node's transforms in order (matrix, translate, rotate, scale, lookat, skew), instances of geometry, of nodes in the node library (a node used twice is two nodes, a geometry used twice one shared mesh, each use with the materials its bindings choose) and of controllers (a skin or a morph is read as the geometry it bends, a skin's bind shape applied); triangles, polylists, polygons (holes left out), triangle fans and strips, with normals, the first texture coordinate set and colours; materials from the common profile (diffuse colour or texture, emission, transparency); the unit (meters per unit) and the up axis (Y, Z or X). Animations, cameras, lights and lines are left out. Texture files are looked for as for the other formats, never outside the model's folder and the one above. The XML is guarded as 3MF's is: a document type declaration is refused, so no entity can be declared or expanded and no other file is ever read through the XML. Writing gives COLLADA 1.4.1 in meters with Y up, so numbers are written as the scene holds them and come back to the last bit: the node tree with each node's matrix, a geometry for each mesh (shared ones once), polygons as polylists, normals, UVs and colours, and a material for each material, with its texture saved next to the file by `save()`.

**Against trimesh.** On a corpus of generated meshes of 1k to 5M triangles (a sphere, a torus knot and a part of thousands of separate boxes) written by trimesh in every one of these formats and as STL by meshport, scenes of named, coloured and mirrored parts, and hand-written files of every kind above (`benchmarks/make_mesh_corpus.py`; 97 files in these formats), each engine read every file and wrote it back in its format, in a Python of its own, the two taking turns file by file, three rounds (`benchmarks/compare_mesh_formats.py`, results in `benchmarks/results/m6-mesh-formats.json`; trimesh used as Latheport 1.5 uses it). Medians of read and write time and the process's peak memory (imports included: 35 MB for meshport, 95 MB for trimesh):

| File | meshport read / write, peak | trimesh read / write, peak |
|---|---|---|
| STL binary, 100k triangles | 0.033 / 0.017 s, 63 MB | 0.077 / 0.023 s, 148 MB |
| STL text, 100k | 0.37 / 0.018 s, 190 MB | 0.65 / 0.022 s, 281 MB |
| PLY binary, 100k | 0.006 / 0.013 s, 51 MB | 0.023 / 0.019 s, 117 MB |
| PLY text, 100k | 0.088 / 0.014 s, 86 MB | 0.28 / 0.019 s, 157 MB |
| OFF, 100k | 0.099 / 0.064 s, 87 MB | 0.14 / 0.12 s, 158 MB |
| 3MF, 100k | 0.19 / 0.18 s, 81 MB | 0.30 / 0.23 s, 243 MB |
| COLLADA, 100k | 0.14 / 0.19 s, 118 MB | 0.23 / 0.28 s, 208 MB |
| STL binary, 1M | 0.46 / 0.17 s, 310 MB | 0.95 / 0.23 s, 633 MB |
| STL text, 1M (277 MB) | 4.5 / 0.25 s, 750 MB | 30.3 / 0.42 s, 1,955 MB |
| PLY binary, 1M | 0.047 / 0.075 s, 188 MB | 0.24 / 0.17 s, 318 MB |
| PLY text, 1M | 0.91 / 0.077 s, 401 MB | 4.05 / 0.29 s, 711 MB |
| OFF, 1M | 0.93 / 0.62 s, 413 MB | 1.98 / 2.55 s, 738 MB |
| 3MF, 1M | 1.76 / 2.31 s, 401 MB | 6.59 / 4.70 s, 1,567 MB |
| COLLADA, 1M | 1.26 / 2.44 s, 755 MB | 6.98 / 5.55 s, 1,151 MB |
| STL binary, 5M | 3.04 / 1.32 s, 1,416 MB | 9.43 / 1.98 s, 2,782 MB |
| PLY binary, 5M | 0.21 / 0.36 s, 798 MB | 1.47 / 0.96 s, 1,210 MB |
| 3MF, 5M (written by meshport) | 14.8 / 16.0 s, 1,837 MB | 93.6 / 24.8 s, 8,385 MB |

On every file of 100k triangles and more (43 files), meshport read and wrote faster and took less memory: reading 1.4 (OFF) to 6.9 times (binary PLY) as fast. On files of about a thousand triangles both take milliseconds; meshport's first read of a 3MF, OFF or text STL file takes 10 to 25 ms where trimesh takes 2 to 6 (the modules it loads on first use). meshport read all 97 files; trimesh refused 3 hand-written ones (a binary STL padded after its triangles, and PLY files with texture coordinates in a list on each face, in either byte order), which the formats' descriptions allow. Both kept every triangle, part and position of what both read; on top of that meshport kept the colours of STL attribute bytes, OFF faces and points, 3MF base materials and colour groups (trimesh keeps no 3MF colour), units of 3MF and COLLADA files and COLLADA's up axis (trimesh takes the numbers as they are: a COLLADA file in centimetres with Z up comes out 100 times too big and lying on its side), and COLLADA's numbers to 64 bits (pycollada, which trimesh reads COLLADA with, keeps 32: up to 4.2e-8 of the model's size off). Read and written back, every file's positions came back to the last bit with meshport, but for text STL (written back as binary, so 32-bit). `benchmarks/crosscheck_mesh_formats.py` (results in `m6-mesh-formats-crosscheck.json`) has trimesh read every file meshport wrote and compares both readings of every file, triangle by triangle with its winding: of the 93 files up to 1M triangles (trimesh passes 2 GB on the 5M ones) they agree on every one trimesh reads, to 2.2e-16 of the model's size (to the last bit on PLY and OFF), and on COLLADA to 4.2e-8 (pycollada's 32 bits); the one other difference is that trimesh splits a COLLADA geometry with two kinds of primitive into two parts.

## Where it came from

meshport was written for [Latheport](https://github.com/puretechteam/Latheport), a drag-and-drop file converter and editor (called ConvertAll until 1.5). Latheport used to need Blender for FBX:

- Users had to install 963 MB of 3D software just to convert one format.
- Every conversion waited about 2 seconds for Blender to start.
- ASCII and FBX 6 files didn't open at all.

With meshport, FBX is built into Latheport:

- **Size:** the app grew by 74 KB.
- **Speed:** all 12 conversions measured (three real models to GLB, STL, OBJ and 3MF, full app runs) got faster, by 1.6× to 4.9×.

  | Model | Before (Blender) | After (meshport) |
  |---|---|---|
  | Car, 90 KB → GLB | 2.28 s | 0.46 s |
  | Material ball, 1.5 MB → GLB | 2.35 s | 0.49 s |
  | Nature scene, 7.8 MB → 3MF | 6.68 s | 2.73 s |

- **Coverage:** files Blender couldn't open now convert.

With USD, Alembic and .blend, Latheport no longer needs Blender at all. Every conversion between those
formats and the others got faster, by 1.8 to 5.5 times, in full app runs on this PC:

  | Conversion | Before (Blender) | After (meshport) |
  |---|---|---|
  | .blend, 3 objects → GLB | 2.13 s | 0.43 s |
  | .blend, 660,000 triangles → GLB | 2.41 s | 0.93 s |
  | USDZ → 3MF | 3.33 s | 1.31 s |
  | Alembic → STL | 2.01 s | 1.13 s |
  | GLB → USDZ | 2.31 s | 0.44 s |
  | GLB → Alembic | 2.23 s | 0.40 s |

## What it does

| Format | Read | Write |
|---|---|---|
| FBX binary, 6.x and 7.x (2006 onward, either byte order) | ✓ | ✓ (7.4, the version every importer accepts) |
| FBX ASCII, 6.x and 7.x | ✓ | ✓ (7.4: `meshport --ascii`, or `save(..., ascii=True)`) |
| glTF 2.0 (`.gltf`, `.glb`) | ✓ | ✓ (everything embedded in one file) |
| Autodesk 3DS (`.3ds`) | ✓ | ✓ (with texture files; big meshes split to fit the format) |
| USD (`.usda`, `.usdc`, `.usd`, `.usdz`) | ✓ (with composition: references, payloads, sublayers, variants) | ✓ (textures inside `.usdz`, or in a `textures` folder next to the others) |
| Alembic (`.abc`, the Ogawa kind written since 2013) | ✓ | ✓ |
| Blender (`.blend`, 2.8 onward) | ✓ | – |
| Wavefront OBJ | ✓ (with its .mtl files and textures) | ✓ (with .mtl and texture files) |
| STEP (`.step`, `.stp`: AP203, AP214, AP242) | ✓ (solids and surface models, as triangle meshes) | – |
| OpenCASCADE BREP (`.brep`, `.brp`: the text kind) | ✓ (solids and surface models, as triangle meshes) | – |
| IGES (`.igs`, `.iges`: files of trimmed surfaces) | ✓ (loose faces closed into solids where they close, as triangle meshes) | – |
| STL (binary and text) | ✓ (millimetres, Z up; each solid of a text file a part; colours kept in the attribute bytes) | ✓ (binary, millimetres, Z up) |
| PLY (`.ply`: text and binary, either byte order) | ✓ (polygons, normals, colours, texture coordinates; clouds of points) | ✓ (binary; one mesh, every part in its place) |
| OFF (`.off`: OFF, COFF, NOFF, STOFF) | ✓ (polygons, colours of points and faces, normals, texture coordinates; clouds of points) | ✓ (one mesh, colours) |
| COLLADA (`.dae`, 1.4 and 1.5) | ✓ (the node tree, instanced geometry, polygons, normals, UVs, colours, materials with textures, units, up axis) | ✓ (1.4.1, meters, Y up; with texture files) |
| 3MF (`.3mf`) | ✓ (objects, components, build items with their transforms, units, base materials, colour groups, textures, model parts of their own) | ✓ (millimetres, Z up; components, materials and corner colours) |

What comes across in both directions:

- **Hierarchy and transforms.** FBX transforms are applied in full: pivots, offsets, pre/post rotation (when the model's RotationActive is on, as Autodesk's FBX SDK has it), all six rotation orders, and geometric transforms. Axis systems (Y-up, Z-up, mirrored) and units (cm, m, inches) are converted.
- **Geometry.** Polygons are kept as polygons until a format needs triangles. Concave faces are triangulated correctly, and mirrored geometry keeps its faces pointing outward.
- **Normals, every UV set, vertex colors.**
- **Instancing.** One mesh used by several nodes stays shared.
- **Materials.** Per-face materials, base color, opacity, emissive, roughness (from FBX shininess), and base color, normal and emissive textures. FBX textures can be embedded or external. External ones are found even when the file still points at the original artist's drive: meshport looks next to the model, in `Textures/` folders there and one level up, and anywhere under the folder above the model.

**Animation** of nodes (translation, rotation and scale) is read from every format that has it and written to glTF, FBX, USD and Alembic. glTF and FBX hold several animations a file; USD and Alembic have one time line, so the first is written.

- glTF keeps all three of its interpolations: step, linear (rotations slerped) and cubic splines.
- FBX curves come in every kind FBX has: constant (both kinds), linear and cubic (with weighted handles too). FBX rotations are euler angles inside the model's pivots and pre/post rotation, so each model is posed at every key and every frame between (where its curves turn), then split into translation, rotation and scale. Only 7.x animation stacks are read, and where several layers animate one property, the first layer's curves are used.
- Writing FBX, rotations become euler curves that turn continuously, keyed at every frame of the animation's frame rate (the rate its keys sit on, or 30 frames per second); steps are held frame by frame too, since Blender blends FBX's constant keys. Translation and scale that are already linear keep their own keys.
- USD: every xform op's time samples, interpolated as USD does (linearly, quaternions slerped), and retimed through layer offsets on sublayers, references and payloads and each layer's timeCodesPerSecond. Writing gives each animated node translate, orient and scale ops with time samples; USD's blending is glTF's linear, so linear keys stay as they are and steps and cubic splines get a sample every frame. A mesh whose points have time samples plays them too, as a blend shape per sample (Pixar's library poses a test mesh as meshport does at every time code checked).
- Alembic: an Xform's samples at their time sampling's times (uniform, cyclic or acyclic). Writing puts a transform sample every frame on one uniform time sampling.
- 3DS (read): the keyframer's position, rotation and scale tracks, at 30 frames a second (3ds Max's default). Each rotation key turns on from the one before, and keys blend in a straight line: that's how 3ds Max's own poses, stored in files saved part way through an animation, come out (checked to float precision on two such files). The spline terms on keys are read past.
- .blend (read): each object's action, the F-curves of Blender up to 4.3 and the layered actions of 4.4 on, at the scene's frame rate: Bezier keys (handles shortened as Blender shortens them), linear, constant and every easing mode, with constant or linear extrapolation (followed to the end of the scene's frame range), driving location, every rotation mode, scale and the delta transforms. Easing uses Robert Penner's published equations with Blender's own changes to exponential and elastic easing, so every mode lands where Blender puts it (within 4e-6 on the test file). F-curve modifiers apply too: Cycles (repeat, with offset or mirrored, for a number of cycles or for ever), Stepped, Limits and Generator, each with its frame range, blend in and out, and influence; nine test objects match Blender's poses within 7e-6. Noise and Envelope modifiers, drivers and the NLA are left out.

**Skins and blend shapes** (glTF's skins and morph targets) are read from glTF, FBX, USD and .blend and written to glTF, FBX and USD, with blend shape weights animated like any other channel. A skinned vertex follows up to any number of joints by weight; the mesh's own node then plays no part, as in glTF.

- glTF: skins (every JOINTS_n and WEIGHTS_n set, inverse bind matrices), morph targets (positions and normals, the targets' names Blender and three.js write, default weights on the mesh or the node) and weights channels in all three interpolations. A skin is written only if its joints are in the scene.
- FBX: Skin deformers with a cluster per bone (a cluster's Transform is the inverse bind matrix; Total1 clusters leave the rest of each vertex with the mesh's node, as Autodesk's FBX SDK does, and other weights are normalized), BlendShape deformers (in-between shapes included: each becomes a target of its own, weighted so the blend is FBX's, linear between neighbouring shapes; Autodesk's SDK blends them the same) and their DeformPercent curves. Writing adds skeleton (LimbNode) models, a bind pose (the armature included) with TransformAssociateModel, and shapes holding only the vertices they move; a skinned mesh is written where its joints bound it, so importers that rebuild the bind from the bones (Blender's) agree.
- USD (UsdSkel): Skeletons with their SkelAnimation, meshes bound to them (jointIndices and jointWeights, skel:joints, geomBindTransform) and BlendShapes (in-between shapes included, as for FBX) weighted by the animation's blendShapeWeights, matched by name. Writing makes the root prim a SkelRoot with a Skeleton per skin (sampled every frame while its joints move) and, for a mesh with blend shapes but no skin, a Skeleton without joints to carry its weights; bindTransforms are the joints at rest and geomBindTransform where the mesh was bound, and a skinned mesh under moved prims is written under the SkelRoot, where Blender's reading of geomBindTransform agrees with UsdSkel's. Pixar's own skinning (UsdSkel.BakeSkinning) poses meshport's files exactly as meshport does, and its compliance checker finds nothing.
- .blend (read): armatures (bones become nodes, posed by the action's pose bone curves in every rotation mode), the armature modifier's vertex groups (normalized as Blender normalizes them; a vertex in no bone's group stays with the mesh), and relative shape keys (offsets from the key each is relative to, scaled by its vertex group, animated by the shape keys' own action). Bones follow Blender's inheritance options (inherit rotation off; inherit scale Full, Average, None and None (Legacy)) exactly, as Blender poses them; inherit rotation off with Full scale, Fix Shear and Aligned are exact while the parent scales evenly, and under uneven scaling (a pose with shear, which animation channels can't hold) come out close. Envelopes, preserve volume and constraints aren't followed.
- Alembic: a mesh its skin or blend shapes bend over time gets its points every frame (a point cache), which Blender plays as meshport poses it; reading, a point cache (points changing, faces not) becomes a blend shape per stored sample, weighted so they play back as Alembic does. That takes the samples' offsets plus a row of weights per sample, up to 30 million values in all (`alembic.CACHE_BUDGET`); a bigger cache stands as its first sample.
- Formats without skins (3DS, OBJ, and Alembic for what doesn't move) get each mesh bent where it stands, its shape keys at their weights.

**Lights** (point, spot and sun) are read from .blend files and glTF (KHR_lights_punctual) and written to glTF, in glTF's units: Blender's watts become candela, and a sun's W/m² lux, at 683 lm/W, as Blender's own glTF export has it, so meshport's lights from a .blend file are Blender's exactly, and Blender reads them back as it wrote them. Area lights have no glTF kind and are left out (Blender's export leaves them out too), and so are lights in other formats.

Not handled: cameras. glTF files compressed with Draco or meshopt are refused with a clear error. meshport's GLBs pass Khronos' glTF Validator: a skinned mesh is written as a root without a transform (as glTF recommends), inverse bind matrices end in an exact (0, 0, 0, 1), and keys closer than 32-bit times can tell apart are one key.

3DS is an old format with hard limits, so a few things change on the way out:

- Meshes are triangles, with at most 65,535 vertices and 65,535 faces per object. Bigger meshes are split into several objects.
- There is one UV set, and normals are stored as smoothing groups. Vertices are split wherever a UV or normal changes, so hard edges stay hard.
- There is no hierarchy: every mesh is written as its own object, in place.
- Object names are cut to 10 characters and material names to 16, kept unique. Texture files get 8.3 names, which every 3DS reader accepts.

OBJ has no hierarchy or units, so each object (`o`, or `g` in a file without objects) becomes a node of its own, in meters with Y up, as OBJ files are written. Reading takes polygons, normals, one UV set and vertex colors (sRGB in the file), negative indices, lines joined by `\`, and materials from every `.mtl` file named: base color, opacity (`d` or `Tr`), emissive, the PBR extension's `Pr` and `Pm`, and base color, emissive and normal textures (texture options such as `-s 2 2` are read past). Roughness and metallic without `Pr` and `Pm` are taken as Blender's importer takes them: roughness from `Ns` (0 to 1000), metallic from `Ka` where `illum` turns reflection on. Where a file gives no normals, its smoothing groups shade it as Blender does: faces in a group share normals across the edges between them, weighted by their angle at each vertex. Blender reads 12 objects written by its own exporter (with normals, and with smoothing groups instead) to the same points, normals, UVs, colors and materials as meshport, within 0.0002 (`tests/data/make_obj_fixture.py`). A 64 MB OBJ with a million triangles reads in 1.9 s, against 9.5 s for trimesh. Writing gives roughness both ways (`Ns` and `Pr`), so Blender and other readers get the same value back. Lines, points, curves and surfaces are skipped.

When reading 3DS, the keyframer section supplies the hierarchy, pivots, dummy groups and instances. Animated files open at their first frame, as in Blender and Assimp, with the objects' animation as channels (above). Lights, cameras and cameras' animation are skipped; a camera that other objects hang from is kept as an empty group.

Textures that glTF can't hold (TGA, PSD, TIFF, ...) are re-encoded to PNG when [Pillow](https://pypi.org/project/Pillow/) is installed (`pip install "meshport[images] @ git+https://github.com/puretechteam/meshport"`), and left out otherwise. Binary USD files are read and written with real LZ4 when the [lz4](https://pypi.org/project/lz4/) package is installed (`pip install "meshport[usd] @ git+https://github.com/puretechteam/meshport"`); without it they are read with a slower decoder in Python and written without compression.

Linked files are followed carefully, since a model from the internet can name any file. Texture paths (FBX, 3DS, OBJ, USD, .blend), font paths (.blend), OBJ's `.mtl` files and USD sublayers, references and payloads are only read from the model's own folder and the folder above it, and below them: a relative path that stays in there is tried as written, and for textures and fonts the file name is looked for in those folders (for fonts also in the system's font folders, so a font from the machine the file was made on is still found). Absolute paths, network paths (`\\server\share\...`), URLs (`file:` included) and paths reaching further out are never opened, and a chain of USD references can't walk outward from one file to the next. Only files that really are images are taken as textures. glTF files may only point to paths relative to themselves: their buffers must sit in the model's own folder, and their images, like every other format's textures, in it or the folder above. Writing never overwrites a different file next to the output: a texture whose name is taken by another file there (or by another texture in the same model) gets a name of its own (`wood_1.png`).

Hostile files can't stall meshport or fill the memory either: what one file can make it build is limited far above what real models need (a million nodes, `scene.MAX_NODES`, instances and glTF nodes listed under several parents included; 100,000 frames on an animation's frame grid, `scene.MAX_FRAMES`; and limits on decoding, decompressing and composing for each format). Reaching one raises `MeshportError` with a plain message. `tests/test_hostile.py` builds a file for every case, and `tests/test_fuzz.py` reads thousands of damaged and cut-short USD, Alembic, OBJ and .blend files.

## The scene model

Every reader produces the same `Scene` and every writer takes one, so adding a format means writing one reader and one writer.

```python
scene.roots                  # [Node]
node.name, node.matrix       # local 4x4 transform, column vectors
node.mesh, node.materials    # Mesh or None; material slots for the mesh's faces
node.light                   # Light or None: kind, color, intensity, range, cone angles
node.children
mesh.positions               # (V, 3)
mesh.face_sizes, mesh.corners  # polygons: corners per face, vertex index per corner
mesh.normals, mesh.uvs, mesh.colors  # per corner
mesh.point_colors            # (V, 4) for a cloud of points (a mesh without faces)
mesh.face_materials          # slot per face
scene.animations             # [Animation]
animation.name, animation.channels   # Channel(node, path, times, values, interpolation)
channel.sample(t)            # a "translation", "rotation" (x, y, z, w) or "scale" value at t seconds
animation.local_matrix(node, t), animation.bake(rate)
scene.walk_at(t)             # (node, world matrix) posed at t, like scene.walk()
node.skin                    # Skin(joints, inverse_binds, indices, weights) or None: bends the mesh with joints
mesh.targets                 # [Morph(name, positions, normals)]: blend shapes, as offsets
mesh.target_weights          # their weights when nothing animates them; "weights" channels animate them
scene.posed_points(t)        # (node, world-space points) with blend shapes and skins applied at t
scene.deformed()             # the scene with skins and blend shapes applied where they stand
```

Conventions are glTF's: right-handed, +Y up, 1 unit = 1 meter. UVs have v = 0 at the bottom of the image.

## How it's tested

- **Real-world files.** 2,079 FBX files from game asset packs, exported by Autodesk's FBX plugins and by Blender: versions 6.0 to 7.7, binary in both byte orders, and ASCII. All 2,036 that contain geometry are read; the other 43 are animation-only clips and get a clear error saying so. Each file is also written back as FBX and GLB and re-read, with identical bounds.
- **Against the Autodesk FBX SDK.** In Unity, which imports through the FBX SDK, files rewritten by meshport import the same as the originals: same vertex, triangle, material and node counts, same UV sets, vertex colors and embedded textures, and bounds equal to 4 decimals.
- **FBX animation against the Autodesk FBX SDK.** `tests/test_autodesk_fbx.py` (set `MESHPORT_UNITY`) has Unity sample, at every frame, the SDK's evaluation of probe files: cubic keys with their own slopes and with weighted handles, both kinds of constant key, and models with rotation and scaling offsets and pivots, pre and post rotation and ZXY order, with RotationActive on and off. meshport poses all of them as the SDK does (within 0.1 mm), and the SDK poses meshport's own animated files as meshport does. Unity's own pivot conversion (which runs after the SDK) moves a model with a post rotation and a rotation pivot, scaling offset or scaling pivot; Blender reads those as meshport does, so they're checked apart.
- **Against Blender's importer.** 117 of 125 sampled files matched Blender vertex for vertex. Of the other 8:
  - **6 Blender can't open:** ASCII, FBX 6.0 and FBX 6.1 files.
  - **2 Blender gets wrong:** both are copies of one model that uses geometric rotation, and Unity agrees with meshport.

  Where a file has back-to-back duplicate faces (two-sided walls), Blender deletes them and meshport keeps them.
- **3DS against Autodesk's own reader.** Unity imports `.3ds` through Autodesk's FBX SDK, whose 3DS reader is built on Autodesk's 3DS File Toolkit. `tests/test_autodesk_3ds.py` runs it (set `MESHPORT_UNITY` to Unity.exe):
  - Files written by meshport (rotated, mirrored, textured, and a mesh split in two) import with every point, normal and UV where meshport put it.
  - Keyframer cases (rotation keys, pivots, a non-uniformly scaled parent) are placed the same way by both.
  - Assimp's 15 sample `.3ds` files, mostly from 3ds Max, and meshport's re-saved copies of them: same points, normals and UVs, with one exception. Autodesk's reader ignores a camera's aim when placing an object hung from it. 3ds Max doesn't: the one such file stores the object exactly where meshport puts it.
- **3DS against Blender.** Blender's 3DS add-on reads meshport's files with the same counts and positions, and meshport reads Blender's. On the sample files, positions, UVs and materials agree. Normals differ on some, because Blender weights faces by angle and adds sharp edges of its own; meshport follows Autodesk's rule.
- **Real-world 3DS files, on their own.** Every file saved on its first frame comes out exactly as its stored geometry, hierarchy included; one saved part way through comes out, posed on that frame, as the geometry 3ds Max stored; and normals match a literal implementation of the smoothing-group rule. To rerun on your own files: `MESHPORT_3DS_CORPUS=path/to/folder pytest tests/test_corpus_3ds.py` (add `MESHPORT_UNITY` to compare with Autodesk's reader too).
- **STEP against gmsh (OpenCASCADE).** See [STEP](#step) and `benchmarks/score_step2.py`: NIST's MBE PMI test cases and parts with a known volume, every check with a control that must fail. `tests/test_step.py` writes its own small STEP files (`tests/stepfile.py`) with volumes and areas known from their formulas, and a loop of cut-short and bit-flipped files that may only be refused.
- **BREP against gmsh (OpenCASCADE).** See [BREP](#brep) and `benchmarks/score_step2.py --format brep`: the same parts, written as BREP by gmsh (`benchmarks/make_brep_corpus.py`). `tests/test_brep.py` writes its own small BREP files (`tests/brepfile.py`) with volumes known from their formulas, each check with a control that must fail, and a loop of cut-short and bit-flipped files that may only be refused. gmsh's kernel reads the hand-written boxes, cylinders, cone, sphere and torus back with the formula's volume.
- **IGES against gmsh (OpenCASCADE).** See [IGES](#iges) and `benchmarks/score_step2.py --format iges`: the same parts, written as IGES by gmsh two ways (`benchmarks/make_iges_corpus.py`), each held to the STEP part it was written from. `tests/test_iges.py` writes its own small IGES files (`tests/igesfile.py`) with volumes known from their formulas: 135 tests, each with a control that must fail, among them a loop of 3,000 cut-short and bit-flipped files (24,000 in a longer run: 0 crashes, the slowest 0.47 s).
- **STL, 3MF, PLY, OFF and COLLADA against trimesh (and pycollada).** `benchmarks/make_mesh_corpus.py` makes a corpus of generated meshes of 1k to 5M triangles written by trimesh and by meshport, and hand-written files of every kind above; `benchmarks/compare_mesh_formats.py` has both read and write each file, taking turns, and counts what each keeps; `benchmarks/crosscheck_mesh_formats.py` has trimesh read what meshport writes and compares both readings triangle by triangle (see the table above). `tests/test_stl.py`, `tests/test_3mf.py`, `tests/test_ply_off.py` and `tests/test_dae.py` write their own files from the formats' descriptions, each check with a control that fails, damaged and hostile files (cut short, wrong counts, zip bombs, entity bombs, components nested to make billions of nodes) among them.
- **Against ufbx and Assimp.** See [Why meshport?](#why-meshport) and `benchmarks/compare_readers.py`.
- **USD against Pixar's library.** `tests/test_usd_interop.py` (set `MESHPORT_PXR_PYTHON` to a Python with `usd-core`) has Pixar's library read meshport's files and run its validators, and builds the 17-file corpus above for meshport to read. With the copy of Pixar's library inside Blender, set `PXR_WORK_THREAD_LIMIT=1` too: its validators trip over their own threads otherwise. See [USD, Alembic and .blend](#usd-alembic-and-blend).
- **USD, Alembic and .blend against Blender.** Run whenever Blender is installed: Blender reads meshport's USD and Alembic, meshport reads Blender's USD, Alembic and .blend, and both sides agree point for point. `tests/data/scene.blend` (rebuilt by `tests/data/make_blend_fixture.py`) covers every rotation mode, parenting with an inverse matrix, negative scale, a collection instance, a packed texture and two UV maps. `tests/data/modifiers.blend` (23 objects: every supported modifier and setting, a stack, a modifier that's off and one meshport skips) and `tests/data/curves.blend` (25 objects: every kind of curve, fill, text in a packed font and in Blender's own, and metaball families) are compared with Blender's GLB exports of them object by object. `tests/data/scene_283.blend` and `scene_35.blend` are the same scene saved by Blender 2.83 and 3.5, which store meshes the old way. `tests/test_blend_corpus.py` (with `MESHPORT_BLEND_CORPUS`) checks a folder of .blend files against Blender's exports of them, object by object; the three fixture scripts take `-- OUT_DIR NAME` to write their files with any Blender from 2.83 on.
- **Real rigs.** `tests/test_real_rigs.py` (set `MESHPORT_REAL_RIGS` to a folder of Khronos' sample models: CesiumMan, BrainStem, Fox, RiggedFigure, RiggedSimple, SimpleSkin, AnimatedMorphCube, MorphStressTest, MorphPrimitivesTest) poses each as Blender's own import does, round-trips each through GLB, FBX, USDC and USDZ, has Blender pose meshport's FBX and USD of each, and, with `MESHPORT_PXR_PYTHON`, `MESHPORT_UNITY` and `MESHPORT_GLTF_VALIDATOR` (Khronos' gltf_validator) set, has Pixar's UsdSkel, Autodesk's FBX SDK and the validator check them too: every one agrees to 1e-4 of the model's size (most to 1e-6), and the validator finds no errors and no warnings the originals don't have.
- **The test suite** (`pytest`) builds its own files. It checks round trips, hand-written ASCII 6 and 7 files, every transform feature, glTF corner cases (interleaved buffers, sparse accessors, strips, external buffers), animation in every format (sampling, every kind of FBX key, pivots under animation, USD layer offsets, Alembic time samplings, 3DS keyframer tracks, Blender's actions in both layouts, round trips, damaged channels, curves and samples; skins and blend shapes in glTF, FBX, USD and .blend, a skinned, shape-keyed tube from `tests/data/make_skin_fixture.py` posed as Blender poses it at every frame from Blender's glTF, FBX, USD and .blend (5.1 and 2.83) and Blender posing meshport's, Pixar's UsdSkel baking meshport's USD skins, damaged skins, clusters, bindings and targets; Blender in both directions for glTF, FBX, USD and Alembic, meshport posing Blender's exports as Blender does at every frame and Blender posing meshport's; and Pixar's own library, the copy inside Blender, posing meshport's USD and its layer offsets as meshport does, with its compliance checker finding nothing), 3DS smoothing groups and mesh splitting, damaged and hostile files in every format (each must give `MeshportError` and nothing else, not even a numpy warning: any warning fails the suite) and, when Blender is installed, both directions of Blender interop.

## Development

```
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
.venv\Scripts\python -m pytest
```

Code layout:

- `src/meshport/fbxtree.py`: FBX as a raw record tree (binary and ASCII, parsing and writing).
- `src/meshport/fbx.py`: the record tree ↔ `Scene`.
- `src/meshport/fbxanim.py`: FBX animation curves.
- `src/meshport/blendanim.py`: Blender actions and their F-curves.
- `src/meshport/blendskin.py`: Blender armatures, vertex groups and shape keys.
- `src/meshport/gltf.py`: glTF ↔ `Scene`.
- `src/meshport/max3ds.py`: 3DS ↔ `Scene`.
- `src/meshport/obj.py`: OBJ ↔ `Scene`.
- `src/meshport/usdlayer.py`: one USD layer in memory; `usda.py` and `usdcrate.py`: text and binary layers ↔ that; `usd.py`: composing layers into a `Scene`, a `Scene` into a layer, and `.usdz` packages.
- `src/meshport/alembic.py`: Alembic ↔ `Scene`.
- `src/meshport/blend.py`: `.blend` → `Scene`.
- `src/meshport/blendmods.py`: Blender's modifiers, applied to those meshes.
- `src/meshport/blendcurve.py`: curve, text and metaball objects, made into meshes.
- `src/meshport/step21.py`: STEP files as text (the instances of ISO 10303-21).
- `src/meshport/step.py`: the solids of a STEP file → `Scene`.
- `src/meshport/brep.py`: the solids of a BREP file → `Scene`.
- `src/meshport/iges.py`: the trimmed surfaces of an IGES file, closed into solids → `Scene`.
- `src/meshport/stepgeom.py`: the curves and surfaces of STEP and BREP files, each as its formula both ways.
- `src/meshport/stepmesh.py`: triangles from the faces of a solid, for both.
- `src/meshport/stl.py`: STL ↔ `Scene`.
- `src/meshport/threemf.py`: 3MF ↔ `Scene`.
- `src/meshport/ply.py` and `off.py`: PLY and OFF ↔ `Scene`.
- `src/meshport/dae.py`: COLLADA ↔ `Scene`.
- `src/meshport/geometry.py`: transforms and triangulation.

## License

MIT, see [LICENSE](LICENSE).
