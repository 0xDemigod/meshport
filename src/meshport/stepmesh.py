"""Triangles from the faces of a solid as STEP stores it (a boundary representation).

Every edge is cut into points once, and both faces that meet there use those same points, so the
mesh has no gaps. A face is laid out flat in its surface's own parameters (u, v): its edge
loops become outlines there, an outline with holes is cut into triangles, edges are swapped
until the triangles are well shaped, and triangles standing too far off the true surface are
split at points taken from the surface until none are left.

Laying a face out is where surfaces that close on themselves need care. Walking along a loop,
the parameters are carried on without jumps, so a loop that goes once around a cylinder ends
one period from where it began. Two such loops bound a band, one bounds a cap that ends in a
pole (the tip of a cone, the end of a sphere), and either is closed into an outline by a cut
whose points both of its sides share. A loop that reaches a pole gets the pole's line of
parameters added as an edge without length.
"""

from __future__ import annotations

import math

import numpy as np

from .blendcurve import _area, _inside
from .scene import Budget, MeshportError
from .stepgeom import Quality, refine_params

MAX_ROUNDS = 80
SLACK = 1.5            # how much rounder than the outline's own steps an edge inside a face may be
FLAT_CORNER = 2.9      # radians: a triangle with a corner this wide is nearly a line
BEND = 0.05            # the sine of the least turn that makes a point of an outline a corner
MAX_OUTLINE = 40_000   # points around one face


class _Loop:
    __slots__ = ("gid", "uv", "wind", "xyz")

    def __init__(self, uv, gid, xyz, wind=(0, 0)):
        self.uv, self.gid, self.xyz, self.wind = uv, gid, xyz, wind


def _cross(o, a, b):
    return (a[..., 0] - o[..., 0]) * (b[..., 1] - o[..., 1]) - (a[..., 1] - o[..., 1]) * (b[..., 0] - o[..., 0])


def _blocked(p, q, a, b, eps=1e-13) -> bool:
    """Whether the cut from p to q crosses any of the edges a -> b, or runs through one of their ends."""
    d1, d2 = _cross(p, q, a), _cross(p, q, b)
    d3, d4 = _cross(a, b, p), _cross(a, b, q)
    if ((d1 * d2 < 0) & (d3 * d4 < 0) & (np.abs(d1) > eps) & (np.abs(d2) > eps) & (np.abs(d3) > eps) & (np.abs(d4) > eps)).any():
        return True
    along = q - p
    for pt, d in ((a, d1), (b, d2)):  # an end of an edge lying on the cut, between its two ends
        t = (pt - p) @ along
        if ((np.abs(d) <= eps) & (t > eps) & (t < along @ along - eps)).any():
            return True
    return False


def _join_holes(pts: np.ndarray, ring: list, holes: list) -> list:
    """The counter-clockwise ring with every (clockwise) hole joined in by a cut there and back, from
    a point of the hole to a point of the ring that it can see past everything else."""
    left = sorted(holes, key=lambda h: -pts[h, 0].max())
    stuck = 0
    while left:
        hole = left.pop(0)
        r = np.array(ring)
        h = np.array(hole)
        a, b = pts[r], pts[np.roll(r, -1)]
        others = [np.array(o) for o in left] + [h]
        ea = np.concatenate([a] + [pts[o] for o in others])
        eb = np.concatenate([b] + [pts[np.roll(o, -1)] for o in others])
        prev, nxt = pts[np.roll(r, 1)], b
        gaps = np.linalg.norm(pts[h][:, None, :] - a[None], axis=2)
        order = np.argsort(gaps, axis=None, kind="stable")[:48 if stuck <= len(left) else 1]
        found = None
        for flat in order:
            i, j = divmod(int(flat), len(r))
            p, q = pts[h[i]], a[j]
            # the cut must leave the ring's corner on the inside (a point met twice has two corners)
            turn, one, two = _cross(prev[j], q, nxt[j]), _cross(prev[j], q, p), _cross(q, nxt[j], p)
            inside = (one > 0 and two > 0) if turn > 0 else (one > 0 or two > 0)
            if stuck > len(left) or (inside and not _blocked(p, q, ea, eb)):
                found = (i, j)
                break
        if found is None:  # hidden behind the other holes for now: after them
            left.append(hole)
            stuck += 1
            continue
        i, j = found
        stuck = 0
        ring = ring[:j + 1] + hole[i:] + hole[:i] + [hole[i]] + ring[j:]
    return ring


def _clip(pts: np.ndarray, ring: list, xyz: np.ndarray) -> np.ndarray:
    """Triangles of a counter-clockwise ring that may touch itself along cuts to its holes. Every
    point of the ring ends up in a triangle (a point on a straight stretch in one without area), so
    the faces next door still meet this one point for point."""
    idx, out, eps, last = list(ring), [], 1e-13, 0
    while len(idx) > 3:
        n = len(idx)
        q = pts[idx]
        prev, nxt = np.roll(q, 1, axis=0), np.roll(q, -1, axis=0)
        turn = (q[:, 0] - prev[:, 0]) * (nxt[:, 1] - prev[:, 1]) - (q[:, 1] - prev[:, 1]) * (nxt[:, 0] - prev[:, 0])
        if not (turn < -eps).any():  # nothing bends inward: every corner is an ear
            _strip(idx, q, xyz[idx].tolist(), out, eps)
            idx = []
            break
        # a real corner first: an ear cut where the outline only curves is a triangle that is nearly a line
        real = turn > BEND * np.linalg.norm(q - prev, axis=1) * np.linalg.norm(nxt - q, axis=1)
        rq = q[turn <= eps]  # what may block an ear: corners bending inward, and points on a straight stretch
        cut = -1
        for group in (np.flatnonzero(real), np.flatnonzero((turn > eps) & ~real)):
            for i in np.roll(group, -int(np.searchsorted(group, last))):
                a, b, c = prev[i], q[i], nxt[i]
                d1 = (b[0] - a[0]) * (rq[:, 1] - a[1]) - (b[1] - a[1]) * (rq[:, 0] - a[0])
                d2 = (c[0] - b[0]) * (rq[:, 1] - b[1]) - (c[1] - b[1]) * (rq[:, 0] - b[0])
                d3 = (a[0] - c[0]) * (rq[:, 1] - c[1]) - (a[1] - c[1]) * (rq[:, 0] - c[0])
                own = (rq == a).all(1) | (rq == b).all(1) | (rq == c).all(1)
                if not ((d1 >= -eps) & (d2 >= -eps) & (d3 >= -eps) & ~own).any():
                    cut = int(i)
                    break
            if cut >= 0:
                break
        if cut < 0:  # no ear: a flat corner, or else the most convex one, is cut anyway
            flat = np.flatnonzero(np.abs(turn) <= eps)
            cut = int(flat[0]) if len(flat) else int(turn.argmax())
        out.append((idx[cut - 1], idx[cut], idx[(cut + 1) % n]))
        idx.pop(cut)
        # next the corner before the cut or the one after, whichever leaves the shorter cut on the solid:
        # a strip between the two sides, not a fan from one corner
        n -= 1
        a, c = idx[(cut - 2) % n], idx[(cut - 1) % n]
        last = cut - 1 if _norm((xyz[a] - xyz[idx[cut % n]])[None])[0] < _norm((xyz[c] - xyz[idx[(cut + 1) % n]])[None])[0] else cut
    if len(idx) == 3:
        out.append(tuple(idx))
    return np.array(out, np.int64).reshape(-1, 3)


def _strip(idx: list, q: np.ndarray, p: list, out: list, eps: float) -> None:
    """Triangles of a ring with no corner bending inward, appended to out (p: where its points are
    on the solid). After a cut, the corner before it or the one after is cut next, whichever leaves
    the shorter cut on the solid: that makes a strip between two sides rather than a fan, and pairs
    the points of the sides by where they are, not by their count. A corner counts when it really
    turns and when what is left after cutting it still has area: not when the next point along sits
    on the cut. Only when a whole round finds none is a slight turn, then anything, taken."""
    xs, ys = q[:, 0].tolist(), q[:, 1].tolist()
    n = len(idx)
    i, misses = 0, 0
    while n > 3:
        i %= n
        a, c = (i - 1) % n, (i + 1) % n
        level = misses // n
        ax, ay, cx, cy = xs[i] - xs[a], ys[i] - ys[a], xs[c] - xs[i], ys[c] - ys[i]
        ok = ax * cy - ay * cx > (BEND * math.sqrt((ax * ax + ay * ay) * (cx * cx + cy * cy)) if level == 0 else eps)
        for near, far, beyond in ((a, c, (a - 1) % n), (c, a, (c + 1) % n)) if ok else ():
            dx, dy, ex, ey = xs[far] - xs[near], ys[far] - ys[near], xs[beyond] - xs[near], ys[beyond] - ys[near]
            straight = BEND * math.sqrt((dx * dx + dy * dy) * (ex * ex + ey * ey)) if level == 0 else eps
            if abs(dx * ey - dy * ex) <= straight and dx * ex + dy * ey > 0:
                ok = False
        if ok or level >= 2:
            out.append((idx[a], idx[i], idx[c]))
            for seq in (idx, xs, ys, p):
                seq.pop(i)
            n -= 1
            before, a, c, after = p[(i - 2) % n], p[(i - 1) % n], p[i % n], p[(i + 1) % n]
            shorter = math.dist(before, c) < math.dist(a, after)
            i, misses = (i - 1 if shorter else i), 0
        else:
            i += 1
            misses += 1
    if n == 3:
        out.append(tuple(idx))


def _corner(xyz, at, a, b):
    """The angle at one point between two others."""
    u, w = xyz[a] - xyz[at], xyz[b] - xyz[at]
    return np.arctan2(np.linalg.norm(np.cross(u, w), axis=1), np.einsum("ij,ij->i", u, w))


def _area2(p, a, b, c):
    return (p[b, 0] - p[a, 0]) * (p[c, 1] - p[a, 1]) - (p[b, 1] - p[a, 1]) * (p[c, 0] - p[a, 0])


def _norm(v):
    return np.linalg.norm(v, axis=1)


def _apart(score, t1, t2, count: int) -> np.ndarray:
    """Of edges between triangles t1 and t2, those that score highest in both their triangles: no
    two of them touch the same triangle."""
    rank = np.empty(len(score))
    rank[np.argsort(score, kind="stable")] = np.arange(1.0, len(score) + 1)
    best = np.zeros(count)
    np.maximum.at(best, t1, rank)
    np.maximum.at(best, t2, rank)
    return (best[t1] == rank) & (best[t2] == rank)


def _drop_lines(tri: np.ndarray, positions: np.ndarray) -> np.ndarray:
    """tri without the triangles whose three corners lie on one line, wherever taking them out leaves
    every edge they touch with two triangles or none. They cover nothing, but two of them back to
    back along one edge (up a cone to its tip, say) make that edge one that four triangles share."""
    p = positions[tri]
    e = np.stack([p[:, 1] - p[:, 0], p[:, 2] - p[:, 1], p[:, 0] - p[:, 2]], axis=1)
    lines = np.flatnonzero(_norm(np.cross(e[:, 0], e[:, 2])) <= 1e-6 * np.einsum("ijk,ijk->ij", e, e).max(1))
    if not len(lines) or len(lines) > 200_000:
        return tri
    n = int(tri.max()) + 1
    keys = np.minimum(tri, tri[:, [1, 2, 0]]) * n + np.maximum(tri, tri[:, [1, 2, 0]])
    uniq, counts = np.unique(keys, return_counts=True)
    uses = dict(zip(uniq.tolist(), counts.tolist()))
    rows = dict(zip(lines.tolist(), keys[lines].tolist()))
    group = {i: i for i in rows}  # the line triangles that share edges go or stay together

    def find(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    first: dict = {}
    for i, edges in rows.items():
        for k in edges:
            if k in first:
                group[find(i)] = find(first[k])
            else:
                first[k] = i
    members: dict = {}
    for i in rows:
        members.setdefault(find(i), []).append(i)
    keep = np.ones(len(tri), bool)
    for together in members.values():
        gone: dict = {}
        for i in together:
            for k in rows[i]:
                gone[k] = gone.get(k, 0) + 1
        if all(uses[k] - d in (0, 2) for k, d in gone.items()):
            for k, d in gone.items():
                uses[k] -= d
            keep[together] = False
    return tri[keep]


class Mesher:
    """Collects the faces of one solid, then makes its triangles: face() for each, then finish()."""

    def __init__(self, quality: Quality, budget: Budget, max_triangles: int):
        self.q, self.budget, self.max_triangles = quality, budget, max_triangles
        self.count = 0   # points made so far; a point's number is the same in every face that uses it
        self.pole_tol = quality.shortest * 0.05
        self.surfaces, self.flips = [], []
        self._uv, self._nuv, self._gid, self._xyz, self._vface, self._tri, self._tface = [], [], [], [], [], [], []
        self._nv = 0

    def new_points(self, n: int) -> np.ndarray:
        self.budget.spend(n)
        first = self.count
        self.count += n
        return np.arange(first, first + n)

    # ---- one face: its loops laid out in (u, v), then cut into triangles

    def face(self, surface, flip: bool, loops: list, loose=()) -> None:
        """loops: for each edge loop, its edges in order as (point numbers, positions), each running
        the way the loop does; loose: the (number, position) of bounds that are a single point."""
        s = surface
        made = [lp for lp in (self._loop(s, segs) for segs in loops) if lp is not None]
        closed = [lp for lp in made if lp.wind == (0, 0)]
        winding = [lp for lp in made if lp.wind != (0, 0)]
        if winding:
            axes = {0 if lp.wind[1] == 0 else 1 for lp in winding}
            if len(axes) != 1 or any(abs(lp.wind[0]) + abs(lp.wind[1]) != 1 for lp in winding):
                raise MeshportError(f"A face of this STEP file winds around its {s.kind} in a way meshport can't lay out")
            outer = self._band(s, axes.pop(), winding, loose, flip)
        elif closed:
            outer = closed.pop(int(np.argmax([abs(_area(lp.uv)) for lp in closed])))
        elif s.full:
            outer = self._whole(s)
        else:
            raise MeshportError(f"A face of this STEP file is a {s.kind} with no edges around it")
        for hole in closed:  # onto the same turn of the surface as the outline
            if not any(s.period):
                break
            for k in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1), (2, 0), (-2, 0), (0, 2), (0, -2)):
                if all(s.period[c] or not k[c] for c in (0, 1)):
                    shift = np.array([k[0] * (s.period[0] or 0.0), k[1] * (s.period[1] or 0.0)])
                    if _inside(hole.uv[0] + shift, outer.uv):
                        hole.uv = hole.uv + shift
                        break
        rings = [outer, *closed]
        uv = np.concatenate([lp.uv for lp in rings])
        if len(uv) > MAX_OUTLINE:
            raise MeshportError(f"A face of this STEP file has too many points around it ({len(uv):,})")
        if len(outer.uv) < 3:
            return
        low, size = uv.min(0), np.ptp(uv, axis=0)
        nuv = (uv - low) / np.where(size > 0, size, 1.0)
        starts = np.cumsum([0] + [len(lp.uv) for lp in rings])
        ring = list(range(starts[1]))
        if _area(nuv[:starts[1]]) < 0:
            ring.reverse()
        holes = []
        for k in range(1, len(rings)):
            if len(rings[k].uv) < 3:
                continue
            hole = list(range(starts[k], starts[k + 1]))
            if _area(nuv[starts[k]:starts[k + 1]]) > 0:
                hole.reverse()
            holes.append(hole)
        xyz = np.concatenate([lp.xyz for lp in rings])
        tri = _clip(nuv, _join_holes(nuv, ring, holes) if holes else ring, xyz)
        index = len(self.surfaces)
        self._uv.append(uv)
        self._nuv.append(nuv)
        self._gid.append(np.concatenate([lp.gid for lp in rings]))
        self._xyz.append(xyz)
        self._vface.append(np.full(len(uv), index))
        self._tri.append(tri + self._nv)
        self._tface.append(np.full(len(tri), index))
        self._nv += len(uv)
        self.surfaces.append(s)
        self.flips.append(bool(flip))

    def _loop(self, s, segs) -> _Loop | None:
        per = s.period
        if not segs:
            return None
        xyz_all = np.concatenate([x for _, x in segs])
        uv_all = s.invert(xyz_all)
        which = np.full(len(xyz_all), -1)
        for k, (_, _, point) in enumerate(s.poles):
            which[_norm(xyz_all - point) <= self.pole_tol] = k
        pieces, pos = [], 0
        for gid, xyz in segs:
            n = len(gid)
            uv, at = uv_all[pos:pos + n].copy(), which[pos:pos + n]
            pos += n
            if n < 2 or (at >= 0).all() or (n == 2 and gid[0] == gid[1]):
                continue  # an edge without length
            if (at >= 0).any():  # at a pole one parameter means nothing: it takes its neighbour's
                free = np.flatnonzero(at < 0)
                for i in np.flatnonzero(at >= 0):
                    fixed, value, _ = s.poles[at[i]]
                    uv[i, fixed] = value
                    uv[i, 1 - fixed] = uv[free[np.abs(free - i).argmin()], 1 - fixed]
            for c in (0, 1):
                if per[c]:
                    d = np.diff(uv[:, c])
                    uv[1:, c] = uv[0, c] + np.cumsum(d - per[c] * np.round(d / per[c]))
            pieces.append((uv, gid, xyz, int(at[0]), int(at[-1])))
        if not pieces:
            return None
        uvs, gids, xyzs = [], [], []

        def emit(uv, gid, xyz):
            uvs.append(uv)
            gids.append(gid)
            xyzs.append(xyz)

        for i, piece in enumerate(pieces):
            if i:
                self._join(s, pieces[i - 1], piece, emit)
            emit(piece[0][:-1], piece[1][:-1], piece[2][:-1])
        first, last = pieces[0], pieces[-1]
        start, end = first[0][0], last[0][-1]
        pole = last[4] if last[4] >= 0 and last[4] == first[3] else -1
        wind = [0, 0]
        for c in (0, 1):
            if per[c] and not (pole >= 0 and c == 1 - s.poles[pole][0]):
                wind[c] = round(float(end[c] - start[c]) / per[c])
        if pole >= 0:
            c = 1 - s.poles[pole][0]
            if abs(end[c] - start[c]) > 1e-9 * s.span[c]:
                emit(end[None], last[1][-1:], last[2][-1:])
                self._pole_run(s, c, end, start, last[1][-1], last[2][-1], emit)
        return _Loop(np.concatenate(uvs), np.concatenate(gids), np.concatenate(xyzs), tuple(wind))

    def _join(self, s, prev, piece, emit) -> None:
        """Put piece where prev ends; when they meet at a pole, add the pole's own edge between them."""
        per = s.period
        end, uv = prev[0][-1], piece[0]
        for c in (0, 1):
            if per[c]:
                uv[:, c] += per[c] * np.round((end[c] - uv[0, c]) / per[c])
        if prev[4] < 0 or prev[4] != piece[3]:
            return
        fixed, value, _ = s.poles[prev[4]]
        c = 1 - fixed
        gap = uv[0, c] - end[c]
        if per[c] and abs(gap) < 1e-9 * per[c] and len(prev[1]) == len(piece[1]) and (prev[1] == piece[1][::-1]).all():
            # up a seam to the pole and straight back down it: the face goes all the way around
            toward = 1.0 if value >= prev[0][-2, fixed] else -1.0
            gap = -toward * per[c] if c == 0 else toward * per[c]
            uv[:, c] += gap
        if abs(gap) > 1e-9 * s.span[c]:
            emit(end[None], prev[1][-1:], prev[2][-1:])
            self._pole_run(s, c, end, uv[0], prev[1][-1], prev[2][-1], emit)

    def _pole_run(self, s, c, a, b, gid, xyz, emit) -> None:
        """The points between a and b along a pole (not a and b themselves): all the same place."""
        n = math.ceil(abs(float(b[c] - a[c])) / (s.span[c] / self.q.steps) - 1e-9)
        if n > 1:
            t = np.arange(1, n) / n
            emit(a + t[:, None] * (b - a), np.full(n - 1, gid), np.tile(xyz, (n - 1, 1)))

    def _seam(self, s, a, b):
        """A cut through the face from a to b in (u, v), as new points between them fine enough to
        follow the surface: (uv, positions, numbers)."""
        ts = refine_params(lambda t: s.evaluate(a + np.asarray(t)[:, None] * (b - a)), np.array([0.0, 1.0]), self.q)[1:-1]
        uv = a + ts[:, None] * (b - a)
        return uv, s.evaluate(uv), self.new_points(len(ts))

    def _band(self, s, c: int, loops: list, loose, flip: bool) -> _Loop:
        """The outline of a face whose loops go around the surface along parameter c."""
        period = s.period[c]
        e = np.zeros(2)
        e[c] = period
        if len(loops) == 2 and loops[0].wind[c] == -loops[1].wind[c]:  # a band between two loops
            a, b = loops if loops[0].wind[c] > 0 else loops[::-1]
            target = a.uv[0] + e
            j = int(np.abs(np.mod(b.uv[:, c] - target[c] + period / 2, period) - period / 2).argmin())
            buv = b.uv.copy()
            buv[:, c] += period * np.round((target[c] - buv[j, c]) / period)
            other = s.period[1 - c]
            if other:  # closed the other way too (a torus): the band on the side the face lies, left of its loop
                side = 1.0 if (flip != (c == 0)) else -1.0
                apart = (buv[:, 1 - c].mean() - a.uv[:, 1 - c].mean()) * side
                buv[:, 1 - c] += side * other * (math.floor(-apart / other) + 1)
            order = np.r_[j:len(buv), 0:j]
            seq = np.concatenate([buv[j:], buv[:j] - e])
            suv, sxyz, sgid = self._seam(s, target, seq[0])
            return _Loop(np.concatenate([a.uv, target[None], suv, seq, (seq[0] - e)[None], suv[::-1] - e]),
                         np.concatenate([a.gid, a.gid[:1], sgid, b.gid[order], b.gid[j:j + 1], sgid[::-1]]),
                         np.concatenate([a.xyz, a.xyz[:1], sxyz, b.xyz[order], b.xyz[j:j + 1], sxyz[::-1]]))
        poles = [p for p in s.poles if p[0] == 1 - c]
        if len(loops) != 1 or not poles:
            raise MeshportError(f"A face of this STEP file is a {s.kind} that is open at one end")
        a = loops[0]
        sign = a.wind[c]
        pole, gid = None, None
        for g, x in loose:  # a bound that is one point says which pole
            for p in poles:
                if np.linalg.norm(x - p[2]) <= 1e3 * self.pole_tol:
                    pole, gid = p, g
        if pole is None:  # the face lies to the left of its loop, seen from outside
            high = ((sign > 0) != flip) == (c == 0)
            pole = max(poles, key=lambda p: p[1]) if high else min(poles, key=lambda p: p[1])
        if gid is None:
            gid = self.new_points(1)[0]
        far = a.uv[0] + sign * e
        tip_far, tip_near = far.copy(), a.uv[0].copy()
        tip_far[1 - c] = tip_near[1 - c] = pole[1]
        suv, sxyz, sgid = self._seam(s, far, tip_far)
        uvs, gids, xyzs = [a.uv, far[None], suv, tip_far[None]], [a.gid, a.gid[:1], sgid, [gid]], [a.xyz, a.xyz[:1], sxyz, pole[2][None]]

        def emit(uv, g, xyz):
            uvs.append(uv)
            gids.append(g)
            xyzs.append(xyz)

        self._pole_run(s, c, tip_far, tip_near, gid, pole[2], emit)
        emit(tip_near[None], [gid], pole[2][None])
        emit(suv[::-1] - sign * e, sgid[::-1], sxyz[::-1])
        return _Loop(np.concatenate(uvs), np.concatenate(gids).astype(np.int64), np.concatenate(xyzs))

    def _whole(self, s) -> _Loop:
        """The outline of a surface that is a face all by itself: a whole sphere or torus."""
        u0, u1, v0, v1 = s.full
        uvs, gids, xyzs = [], [], []

        def emit(uv, g, xyz):
            uvs.append(uv)
            gids.append(np.asarray(g, np.int64))
            xyzs.append(xyz)

        if len(s.poles) == 2 and s.period[0] and not s.period[1]:
            (_, _, south), (_, _, north) = sorted(s.poles, key=lambda p: p[1])
            gs, gn = self.new_points(2)
            a, b, c, d = np.array([u0, v0]), np.array([u1, v0]), np.array([u1, v1]), np.array([u0, v1])
            suv, sxyz, sgid = self._seam(s, b, c)
            emit(a[None], [gs], south[None])
            self._pole_run(s, 0, a, b, gs, south, emit)
            emit(b[None], [gs], south[None])
            emit(suv, sgid, sxyz)
            emit(c[None], [gn], north[None])
            self._pole_run(s, 0, c, d, gn, north, emit)
            emit(d[None], [gn], north[None])
            emit(suv[::-1] - [u1 - u0, 0.0], sgid[::-1], sxyz[::-1])
        elif s.period[0] and s.period[1]:
            a, b, c = np.array([u0, v0]), np.array([u1, v0]), np.array([u1, v1])
            corner = s.evaluate(a[None])
            g = self.new_points(1)
            buv, bxyz, bgid = self._seam(s, a, b)
            ruv, rxyz, rgid = self._seam(s, b, c)
            emit(a[None], g, corner)
            emit(buv, bgid, bxyz)
            emit(b[None], g, corner)
            emit(ruv, rgid, rxyz)
            emit(c[None], g, corner)
            emit(buv[::-1] + [0.0, v1 - v0], bgid[::-1], bxyz[::-1])
            emit(np.array([[u0, v1]]), g, corner)
            emit(ruv[::-1] - [u1 - u0, 0.0], rgid[::-1], rxyz[::-1])
        else:
            raise MeshportError(f"A face of this STEP file is a {s.kind} with no edges around it")
        return _Loop(np.concatenate(uvs), np.concatenate(gids), np.concatenate(xyzs))

    # ---- all faces together: better triangles, then enough of them

    def finish(self) -> tuple[np.ndarray, np.ndarray]:
        """(positions, triangles): the triangles wound to face out of the solid."""
        if not self._tri:
            return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
        self.uv, self.nuv, self.xyz = np.concatenate(self._uv), np.concatenate(self._nuv), np.concatenate(self._xyz)
        self.gid, self.vface = np.concatenate(self._gid).astype(np.int64), np.concatenate(self._vface)
        self.tri, self.tface = np.concatenate(self._tri), np.concatenate(self._tface)
        self.curved = np.array([not s.flat for s in self.surfaces], bool)
        self.normals = np.zeros_like(self.xyz)  # of the surface at each point (none kept on flat faces)
        starts = np.cumsum([0] + [len(u) for u in self._uv])
        for f, surface in enumerate(self.surfaces):
            if not surface.flat:
                self.normals[starts[f]:starts[f + 1]] = surface.point_normal(self._uv[f])[1]
        self._flip(None)
        self._refine()
        tri = self.gid[self.tri]
        flipped = np.array(self.flips, bool)[self.tface]
        tri[flipped] = tri[flipped][:, ::-1]
        tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 2] != tri[:, 0])]
        positions = np.zeros((self.count, 3))
        positions[self.gid] = self.xyz
        tri = _drop_lines(tri, positions)
        used, tri = np.unique(tri, return_inverse=True)
        return positions[used], tri.reshape(-1, 3)

    def _turned(self, a, b, c):
        """Which triangles face against their surface. One laid out the right way round can still
        come out turned over on the solid: at a pole, or thin along a curve of a saddle. Only asked of
        triangles small enough for the surface to face one way at all three corners."""
        n = np.cross(self.xyz[b] - self.xyz[a], self.xyz[c] - self.xyz[a])
        m = self.normals[a] + self.normals[b] + self.normals[c]
        return (np.einsum("ij,ij->i", m, m) > 7.3) & (np.einsum("ij,ij->i", n, m) < 0)

    def _pairs(self, sub):
        """The edges two triangles share, as the two half-edges (triangle * 3 + side) of each."""
        a, b = sub.ravel(), sub[:, [1, 2, 0]].ravel()
        key = np.minimum(a, b) * len(self.xyz) + np.maximum(a, b)
        order = np.argsort(key, kind="stable")
        ks = key[order]
        i = np.flatnonzero(ks[1:] == ks[:-1])
        if len(i) > 1:
            touch = i[1:] == i[:-1] + 1
            lone = np.ones(len(i), bool)
            lone[1:] &= ~touch
            lone[:-1] &= ~touch
            i = i[lone]
        h1, h2 = order[i], order[i + 1]
        ok = (a[h1] == b[h2]) & (b[h1] == a[h2])
        return h1[ok], h2[ok], a, b

    def _flip(self, sel) -> None:
        """Swap the edge between two triangles for the other diagonal of their four corners, wherever
        that brings the mesh closer to the surface (a diagonal across a cylinder cuts through it, one
        along it lies on it), or keeps it as close and shapes the triangles better: the corners facing
        the edge add up to more than a half turn (Delaunay's rule, measured on the solid itself)."""
        xyz, nuv, uv, low = self.xyz, self.nuv, self.uv, 0.25 * self.q.tol
        work = np.arange(len(self.tri)) if sel is None else sel
        for _ in range(60):
            if not len(work):
                return
            sub = self.tri[work]
            h1, h2, a, b = self._pairs(sub)
            if not len(h1):
                return
            va, vb = a[h1], b[h1]
            vc, vd = sub[h1 // 3, (h1 % 3 + 2) % 3], sub[h2 // 3, (h2 % 3 + 2) % 3]
            one, two = _area2(nuv, va, vd, vc), _area2(nuv, vd, vb, vc)
            valid = (one > 1e-13) & (two > 1e-13) & (np.minimum(one, two) > 0.03 * (one + two))  # no new slivers
            valid &= ~(self._turned(va, vd, vc) | self._turned(vd, vb, vc))
            righting = valid & (self._turned(va, vb, vc) | self._turned(vb, va, vd))  # a turned triangle put right
            total = _corner(xyz, vc, va, vb) + _corner(xyz, vd, va, vb)
            old, new = np.zeros(len(h1)), np.zeros(len(h1))
            k = np.flatnonzero(valid & self.curved[self.vface[va]])
            if len(k):
                face = self.vface[va[k]]
                old[k] = self._gap(face, (uv[va[k]] + uv[vb[k]]) / 2, (xyz[va[k]] + xyz[vb[k]]) / 2)[1]
                new[k] = self._gap(face, (uv[vc[k]] + uv[vd[k]]) / 2, (xyz[vc[k]] + xyz[vd[k]]) / 2)[1]
            closer = (new < 0.5 * old) & (old > low)
            # (never into an edge the next round would split again: that goes round in circles)
            shapely = (total > math.pi + 1e-7) & (new <= np.maximum(old, low)) \
                & ~self.q.split(new, _norm(xyz[vc] - xyz[vd]), SLACK)
            ci = np.flatnonzero(valid & (righting | closer | shapely))
            if not len(ci):
                return
            t1, t2 = h1[ci] // 3, h2[ci] // 3
            score = np.where(righting[ci], 1e30, np.where(closer[ci], 10.0 + old[ci], total[ci]))
            pick = _apart(score, t1, t2, len(sub))  # no triangle in two swaps at once
            ci, t1, t2 = ci[pick], t1[pick], t2[pick]
            sub[t1] = np.stack([va[ci], vd[ci], vc[ci]], axis=1)
            sub[t2] = np.stack([vd[ci], vb[ci], vc[ci]], axis=1)
            self.tri[work] = sub
            hot = np.zeros(len(sub), bool)  # next time: only the swapped triangles and the ones around them
            hot[t1] = hot[t2] = True
            near = hot[h1 // 3] | hot[h2 // 3]
            hot[h1[near] // 3] = hot[h2[near] // 3] = True
            work = work[hot]

    def _gap(self, faces, uv, chord, quick=False):
        """(the surface at uv, how far the chord points are off the surface there): the larger of the
        chord point's own distance to the surface and of how far the surface at uv stands above or
        below it. The first alone would pass a chord whose two ends are one point, reached by going
        all the way around; the second alone would pass one that cuts across a torus's hole."""
        pts, normals, away = np.empty((len(uv), 3)), np.empty((len(uv), 3)), np.empty(len(uv))
        order = np.argsort(faces, kind="stable")
        ordered = faces[order]
        cuts = np.flatnonzero(np.diff(ordered)) + 1
        for lo, hi in zip(np.r_[0, cuts], np.r_[cuts, len(order)]):
            if hi > lo:
                idx = order[lo:hi]
                s = self.surfaces[ordered[lo]]
                pts[idx], normals[idx] = s.point_normal(uv[idx])
                # (the first measure costs a search on free-form surfaces: left out where only a rough
                # figure is wanted)
                away[idx] = 0.0 if quick and s.wavy else s.distance(chord[idx], uv[idx])
        d = pts - chord
        gap = np.abs(np.einsum("ij,ij->i", d, normals))
        bare = np.einsum("ij,ij->i", normals, normals) < 0.25  # no normal there: the whole distance
        gap[bare] = _norm(d[bare])
        return pts, np.maximum(gap, away), normals

    def _eval(self, faces, uv) -> np.ndarray:
        out = np.empty((len(uv), 3))
        order = np.argsort(faces, kind="stable")
        ordered = faces[order]
        cuts = np.flatnonzero(np.diff(ordered)) + 1
        for lo, hi in zip(np.r_[0, cuts], np.r_[cuts, len(order)]):
            if hi > lo:
                idx = order[lo:hi]
                out[idx] = self.surfaces[ordered[lo]].evaluate(uv[idx])
        return out

    def _refine(self) -> None:
        """Split triangles until every edge inside a face is within the tolerance of its surface."""
        q = self.q
        wavy = np.array([s.wavy for s in self.surfaces], bool)
        active = np.array([not s.flat for s in self.surfaces], bool)
        for _ in range(MAX_ROUNDS):
            sel = np.flatnonzero(active[self.tface])
            if not len(sel):
                return
            sub, subface = self.tri[sel], self.tface[sel]
            h1, h2, a, b = self._pairs(sub)
            va, vb = a[h1], b[h1]
            face = self.vface[va]
            pa, pb = self.xyz[va], self.xyz[vb]
            length = _norm(pb - pa)
            mid_uv = (self.uv[va] + self.uv[vb]) / 2
            mid, gap, mid_normal = self._gap(face, mid_uv, (pa + pb) / 2)
            w = np.flatnonzero(wavy[face])
            if len(w):  # a chord may cross such a surface at its middle and still be far off elsewhere
                for f in (1 / 3, 2 / 3):
                    off = self._gap(face[w], self.uv[va[w]] * (1 - f) + self.uv[vb[w]] * f, pa[w] * (1 - f) + pb[w] * f, True)[1]
                    gap[w] = np.maximum(gap[w], 1.125 * off)
            cut = q.split(gap, length, SLACK)
            # The long side of a triangle that is nearly a line is left alone: a split would put a second
            # point on the corner across from it, and the splitting after that never ends. (Joining that
            # corner to the one beyond the edge instead went round in circles on faces with seams and poles.)
            vc, vd = sub[h1 // 3, (h1 % 3 + 2) % 3], sub[h2 // 3, (h2 % 3 + 2) % 3]
            cut &= (_corner(self.xyz, vc, va, vb) <= FLAT_CORNER) & (_corner(self.xyz, vd, va, vb) <= FLAT_CORNER)
            busy = np.zeros(len(sub), bool)
            flat = np.abs(_area2(self.nuv, sub[:, 0], sub[:, 1], sub[:, 2])) <= 1e-13
            cut &= ~(flat[h1 // 3] & flat[h2 // 3])  # between two triangles without area nothing can be gained
            centre = np.zeros(len(sub), bool)
            centre_uv = centre_xyz = centre_normal = None
            wt = np.flatnonzero(wavy[subface] & ~busy)
            if len(wt):  # and a triangle may bulge in its middle with all its edges in place
                pair = np.full(len(sub) * 3, -1)
                pair[h1] = pair[h2] = np.arange(len(h1))
                hp = pair.reshape(-1, 3)[wt]
                inner = hp >= 0
                quiet = ~(inner & cut[hp]).any(1) if len(h1) else np.ones(len(wt), bool)
                wt, hp, inner = wt[quiet], hp[quiet], inner[quiet]
                c_uv = self.uv[sub[wt]].mean(1)
                c_xyz, off, c_normal = self._gap(subface[wt], c_uv, self.xyz[sub[wt]].mean(1))
                off = off > 1.5 * q.tol
                wt, hp, inner, c_uv, c_xyz, c_normal = wt[off], hp[off], inner[off], c_uv[off], c_xyz[off], c_normal[off]
                lens = np.where(inner, length[hp] if len(h1) else 0.0, -1.0)
                has = inner.any(1)
                cut[hp[has, lens[has].argmax(1)]] = True
                centre[wt[~has]] = True
                centre_uv, centre_xyz, centre_normal = c_uv[~has], c_xyz[~has], c_normal[~has]
            ci = np.flatnonzero(cut)
            if len(ci):  # one edge of each triangle at most, the worst first: the swaps after it thin out the rest
                cut = np.zeros(len(h1), bool)
                taken = busy.copy()
                for _ in range(6):
                    ci = ci[~taken[h1[ci] // 3] & ~taken[h2[ci] // 3]]
                    if not len(ci):
                        break
                    pick = ci[_apart(gap[ci], h1[ci] // 3, h2[ci] // 3, len(sub))]
                    cut[pick] = True
                    taken[h1[pick] // 3] = taken[h2[pick] // 3] = True
            n_cut, n_centre = int(cut.sum()), int(centre.sum())
            if not n_cut and not n_centre:
                if not busy.any():
                    return
                self.tri[sel] = sub
                active = np.zeros(len(self.surfaces), bool)
                active[subface[busy]] = True
                self._flip(np.flatnonzero(active[self.tface]))
                continue
            if len(self.tri) + 3 * (n_cut + n_centre) > self.max_triangles:
                raise MeshportError(f"This STEP file needs too many triangles (over {self.max_triangles:,}); "
                                    "it may be damaged, or try a coarser detail")
            nv = len(self.xyz)
            ids = np.full(len(h1), -1)
            ids[cut] = nv + np.arange(n_cut)
            centre_ids = nv + n_cut + np.arange(n_centre)
            corners = sub[centre]
            self.uv = np.concatenate([self.uv, mid_uv[cut]] + ([centre_uv] if n_centre else []))
            self.xyz = np.concatenate([self.xyz, mid[cut]] + ([centre_xyz] if n_centre else []))
            self.normals = np.concatenate([self.normals, mid_normal[cut]] + ([centre_normal] if n_centre else []))
            self.nuv = np.concatenate([self.nuv, (self.nuv[va[cut]] + self.nuv[vb[cut]]) / 2]
                                      + ([self.nuv[corners].mean(1)] if n_centre else []))
            self.vface = np.concatenate([self.vface, face[cut], subface[centre]])
            self.gid = np.concatenate([self.gid, self.new_points(n_cut + n_centre)])
            mids = np.full(len(sub) * 3, -1)
            mids[h1], mids[h2] = ids, ids
            hm = mids.reshape(-1, 3)
            marks = hm >= 0
            cnt = marks.sum(1)
            parts, part_faces = [sub[(cnt == 0) & ~centre]], [subface[(cnt == 0) & ~centre]]

            def add(rows, *triangles, parts=parts, part_faces=part_faces, subface=subface):
                for t in triangles:
                    parts.append(np.stack(t, axis=1))
                    part_faces.append(subface[rows])

            r = np.flatnonzero(cnt == 1)
            k = marks[r].argmax(1)
            v0, v1, v2, m = sub[r, k], sub[r, (k + 1) % 3], sub[r, (k + 2) % 3], hm[r, k]
            add(r, (v0, m, v2), (m, v1, v2))
            r = np.flatnonzero(cnt == 2)
            k = (~marks[r]).argmax(1)
            v0, v1, v2 = sub[r, (k + 1) % 3], sub[r, (k + 2) % 3], sub[r, k]
            m0, m1 = hm[r, (k + 1) % 3], hm[r, (k + 2) % 3]
            add(r, (m0, v1, m1), (v0, m0, m1), (v0, m1, v2))
            r = np.flatnonzero(cnt == 3)
            v0, v1, v2, m0, m1, m2 = sub[r, 0], sub[r, 1], sub[r, 2], hm[r, 0], hm[r, 1], hm[r, 2]
            add(r, (v0, m0, m2), (m0, v1, m1), (m2, m1, v2), (m0, m1, m2))
            r = np.flatnonzero(centre)
            v0, v1, v2 = sub[r, 0], sub[r, 1], sub[r, 2]
            add(r, (v0, v1, centre_ids), (v1, v2, centre_ids), (v2, v0, centre_ids))
            keep = np.ones(len(self.tri), bool)
            keep[sel] = False
            self.tri = np.concatenate([self.tri[keep], *parts])
            self.tface = np.concatenate([self.tface[keep], *part_faces])
            active = np.zeros(len(self.surfaces), bool)
            active[face[cut]] = True
            active[subface[centre]] = True
            active[subface[busy]] = True
            self._flip(np.flatnonzero(active[self.tface]))
        kinds = sorted({self.surfaces[f].kind for f in np.flatnonzero(active)})
        raise MeshportError(f"A face of this STEP file (a {kinds[0]}) couldn't be brought within the tolerance")
