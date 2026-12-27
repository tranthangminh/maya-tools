# MAX Hold Edges - Adjust > Select 2 and Select 4: the lines beside the selected edges to one width, read
# from the mesh itself (no history needed: old holds, holds cut by hand). Python 2 and 3 (Maya 2018-2027).
# A selected edge is a corner (sharp, or no line beside it is sharper): it stays, the lines beside it move;
# or a hold line (a line beside it is sharper): it moves, the sharper one stays (Select 2 only). The whole
# line moves, not only the selected part. Points slide along the edges they are on, so the shape stays;
# where 2 hold lines cross, the point goes to where both widths are right.
# Select 2: the line on each side of a corner; the lines further out stay. Select 4: these and the next line
# out, wherever it is, to 2 x the width (like Hold 4).
# Every line has limits of its own (_limits): one that would fold a face stops there, the others go on.
# Never moved: lines that are corners themselves, points on a corner that runs another way.
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/HoldEdges")
    import max_hold_edges as _tool
    _tool.open_hold_edges()

import math

import maya.cmds as cmds
import maya.api.OpenMaya as om

from max_hold_edges_ops import HoldError, Mesh, SAME_DEG, move_points, picked_edges, to_cm, to_ui

KEEP_DEG = 20.0     # an edge this sharp shapes the mesh: it never moves
EDGES_MAX = 3000    # more selected edges than this: not read
ROOM = 0.95         # how far the slider goes: this much of the way to where a face would fold
ALIGNED = math.cos(math.radians(10.0))
ONWARD = math.cos(math.radians(45.0))       # an edge goes on in a line's direction if it bends less than this
STEPS = 24          # widths tried on the way to the widest one (fewer with many points: each reads them all)
BENT = 0.7          # a face may turn about 45 degrees (cosine) before it counts as folded


def _newell(ps):
    n = om.MVector()
    for i in range(1, len(ps) - 1):
        n += (ps[i] - ps[0]) ^ (ps[i + 1] - ps[0])
    return n


def _reach(path, k, want):
    """Where on the path (points) the distance from line k is want; None past its end."""
    origin, along = k

    def off(p):
        d = p - origin
        return d - along * (d * along)
    for a, b in zip(path, path[1:]):
        q, r = off(a), off(b)
        if q.length() <= want + 1e-9 and r.length() >= want - 1e-9:
            d = r - q                       # |q + t d| = want
            aa, bb, cc = d * d, 2.0 * (q * d), q * q - want * want
            if aa < 1e-18:
                return om.MPoint(b)
            t = (-bb + math.sqrt(max(0.0, bb * bb - 4.0 * aa * cc))) / (2.0 * aa)
            return a + (b - a) * max(0.0, min(1.0, t))
    return None


class Lines(object):
    """The lines to move on one mesh, four: with the next lines out. near: the same mesh read for 2 lines
    just before. rules: {point: [(its line's corner edge, width factor, chain of points from the corner
    to it, its own edge)]}. A line is named by one of its edges (group); a support line has the name of the
    line before it: they stop together."""

    def __init__(self, mesh, flip, four=False, near=None):
        self.m, self.flip, self.four = near.m if near else mesh, flip, four
        self._deg, self._faces, self._kind = (near._deg, near._faces, near._kind) if near else ({}, {}, {})
        self.outer = []                         # how far the next lines out are (cm), moved or not
        self.moved, self.support, self.corners = set(), set(), 0
        self.blocked, self.stuck = 0, set()     # lines that are corners themselves; points that cannot move
        self.rules, self.pairs = {}, []         # pairs: (edge of a line, edge of its support line)
        self.whole = near.whole if near else self._whole_lines()
        for e in self.whole:
            self._read(e)
        self._plan()

    # -------------------------------------------------------------- reading the mesh
    def angle(self, e):
        if e not in self._deg:
            self._deg[e] = self.m.angle(e)
        return self._deg[e]

    def faces(self, e):
        if e not in self._faces:
            it = om.MItMeshEdge(self.m.dag)
            it.setIndex(e)
            self._faces[e] = list(it.getConnectedFaces())
        return self._faces[e]

    def other(self, e, v):
        a, b = self.m.ends(e)
        return b if a == v else a

    def edge(self, a, b):
        return next(e for e in self.m.around(a) if self.other(e, a) == b)

    def across(self, e, f):
        """(the edge opposite e in the 4-sided face f, {end of e: the point across}) or None."""
        vs = list(self.m.fn.getPolygonVertices(f))
        if len(vs) != 4:
            return None
        a, b = self.m.ends(e)
        i = vs.index(a)
        pair = {a: vs[i - 1], b: vs[(i + 2) % 4]} if vs[(i + 1) % 4] == b else {a: vs[(i + 1) % 4], b: vs[i - 2]}
        return self.edge(pair[a], pair[b]), pair

    def sides(self, e):
        return [(f,) + s for f, s in ((f, self.across(e, f)) for f in self.faces(e)) if s]

    def on(self, e, f):
        """The line after e, seen from face f: (edge, {end: point across}) or None."""
        rest = [g for g in self.faces(e) if g != f]
        return self.across(e, rest[0]) if len(rest) == 1 else None

    def line(self, e):
        a, b = [self.m.pts[v] for v in self.m.ends(e)]
        return om.MPoint(a), (b - a).normal()

    def off(self, v, k):
        d = self.m.pts[v] - k[0]
        return (d - k[1] * (d * k[1])).length()

    def _twice(self, e, near, far, times=2.0):
        """far (a point per end of e) lies times as far from e as near."""
        k = self.line(e)
        return all(abs(self.off(far[v], k) - times * self.off(near[v], k)) <= 0.04 * self.off(far[v], k) for v in near)

    # -------------------------------------------------------------- what a selected edge is
    def kind(self, e):
        """None: a corner, it stays. Else a hold line: (corner edge, {end of e: chain from the corner to it})."""
        if e not in self._kind:
            self._kind[e] = self._look(e)
        return self._kind[e]

    def _look(self, e):
        mine = self.angle(e)
        if mine >= KEEP_DEG:
            return None
        found, near = [], []
        for f, o, pair in self.sides(e):
            size = max(self.off(pair[v], self.line(e)) for v in pair)
            near.append((size, o, dict((v, [pair[v], v]) for v in pair)))
            if self.angle(o) > mine + SAME_DEG:
                found.append((self.angle(o), -size, o, near[-1][2]))
                continue
            far = self.on(o, f)
            if far and self.angle(far[0]) >= KEEP_DEG:      # e is the support line of a Hold 4
                end = dict((pair[v], far[1][pair[v]]) for v in pair)
                if self._twice(far[0], dict((end[pair[v]], pair[v]) for v in pair), dict((end[pair[v]], v) for v in pair)):
                    found.append((self.angle(far[0]), -size, far[0], dict((v, [end[pair[v]], pair[v], v]) for v in pair)))
        if found:
            best = max(x[0] for x in found)
            best = max((x for x in found if x[0] >= best - SAME_DEG), key=lambda x: x[1])
            if best[0] >= KEEP_DEG or not self.flip:
                return best[2:]
        elif self.flip and near:
            return min(near, key=lambda x: x[0])[1:]
        return None

    def _next(self, e, v):
        """The edge that carries the line of e on past its end v, or None."""
        rest = [x for x in self.m.around(v) if x != e]
        if len(rest) == 3 and len(self.faces(e)) == 2:
            on = [x for x in rest if not set(self.faces(x)) & set(self.faces(e))]
            if len(on) == 1:
                return on[0]
        if self.angle(e) >= KEEP_DEG:           # a corner through a point with more or fewer edges
            way = (self.m.pts[v] - self.m.pts[self.other(e, v)]).normal()
            on = [x for x in rest if self.angle(x) >= KEEP_DEG
                  and (self.m.pts[self.other(x, v)] - self.m.pts[v]).normal() * way > ONWARD]
            if len(on) == 1:
                return on[0]
        return None

    def _whole_lines(self):
        """The selected edges and what their lines go on to, as long as it is the same kind."""
        seen, todo = set(self.m.ids), [(e, v) for e in self.m.ids for v in self.m.ends(e)]
        while todo:
            e, v = todo.pop()
            x = self._next(e, v)
            if x is None or x in seen or (self.kind(x) is None) != (self.kind(e) is None):
                continue
            if (self.angle(x) >= KEEP_DEG) != (self.angle(e) >= KEEP_DEG):
                continue
            seen.add(x)
            todo.append((x, self.other(x, v)))
        return sorted(seen)

    def _rule(self, k, factor, chain, edge):
        rules = self.rules.setdefault(chain[-1], [])
        if (k, factor, chain, edge) not in rules:
            rules.append((k, factor, chain, edge))

    def _read(self, e):
        """The rules edge e gives."""
        kind = self.kind(e)
        if kind and self.four:
            return
        if kind:
            self.moved.add(e)
            for chain in kind[1].values():
                self._rule(kind[0], 1.0, chain, e)
            return
        self.corners += 1
        for f, o, pair in self.sides(e):
            if self.angle(o) >= KEEP_DEG:
                self.blocked += 1
                continue
            self.moved.add(o)
            for v in pair:
                self._rule(e, 1.0, [v, pair[v]], o)
            x, end = self._next_out(e, f, o, pair)
            if x is None:
                continue
            self.outer += [self.off(p, self.line(e)) for p in end.values()]
            if self.four:
                self.support.add(x)
                self.pairs.append((o, x))
                for v in pair:
                    self._rule(e, 2.0, [v, pair[v], end[v]], x)

    def _next_out(self, e, f, o, pair):
        """(the line after o, seen from the corner e, {end of e: its point}), (None, None) when there is
        none, it is a corner itself, or it is the hold line of the corner on the other side."""
        far = self.on(o, f)
        if not far or self.angle(far[0]) >= KEEP_DEG:
            return None, None
        end = dict((v, far[1][pair[v]]) for v in pair)
        third = self.on(far[0], [x for x in self.faces(o) if x != f][0])
        if third and self.angle(third[0]) >= KEEP_DEG:
            here, there = self.line(e), self.line(third[0])
            if any(self.off(p, there) < 0.999 * self.off(p, here) for p in end.values()):
                past = dict((v, third[1][end[v]]) for v in pair)        # nearer to it, but a wide Hold 4 of e
                if not self._twice(e, pair, end) or self._twice(e, pair, past, 3.0):
                    return None, None
        return far[0], end

    # -------------------------------------------------------------- how each point moves
    def _plan(self):
        pts = self.m.pts
        # point: (path, [(line, factor, group)]) / [(line, factor, group, way, distance)]
        self.slides, self.crosses = {}, {}
        self._surface = None
        lines_moved = self.moved | self.support
        self.group = self._joined(lines_moved, self.pairs)
        for v, rules in self.rules.items():
            lines = [(self.line(k), factor, self.group[e]) for k, factor, chain, e in rules]
            ways = []
            for k, factor, g in lines:
                d = pts[v] - k[0]
                ways.append((d - k[1] * (d * k[1])).normal())
            sharp = [(pts[self.other(e, v)] - pts[v]).normal() for e in self.m.around(v) if self.angle(e) >= KEEP_DEG]
            if len(set(r[2][-2] for r in rules)) > 1:
                apart = max(range(len(ways)), key=lambda i: 1.0 - abs(ways[i] * ways[0]))
                if sharp or abs(ways[apart] * ways[0]) > 0.99:       # between 2 lines that both want it
                    self.stuck.add(v)
                else:
                    self.crosses[v] = [lines[i] + (ways[i], self.off(v, lines[i][0])) for i in (0, apart)]
                continue
            chain = max((r[2] for r in rules), key=len)
            path = [om.MPoint(pts[x]) for x in chain]
            back = (path[-2] - path[-1]).normal()
            at, before = v, chain[-2]
            while True:                         # on past the point: through its support line, to the next one
                way = (pts[at] - pts[before]).normal()
                on = [((pts[self.other(e, at)] - pts[at]).normal() * way, self.other(e, at))
                      for e in self.m.around(at) if e not in lines_moved and self.other(e, at) != before]
                on = max(on) if on else (0.0, None)
                if on[0] < ONWARD:
                    hit = self._ray(at, way)
                    if hit is not None:
                        path.append(hit)
                    break
                path.append(om.MPoint(pts[on[1]]))
                if chain[0] not in [r[2][0] for r in self.rules.get(on[1], [])]:
                    break
                before, at = at, on[1]
            fore = (path[len(chain)] - pts[v]).normal() if len(path) > len(chain) else -back
            if any(max(s * back, s * fore) < ALIGNED for s in sharp):
                self.stuck.add(v)
            else:
                self.slides[v] = (path, lines)
        self.points = sorted(list(self.slides) + list(self.crosses))
        self._limits()

    def _ray(self, v, way):
        """Where a line from point v along way leaves the face it runs into (no edge goes that way)."""
        best = None
        for f in self._faces_at(v):
            vs = list(self.m.fn.getPolygonVertices(f))
            ps = [self.m.pts[x] for x in vs]
            n = _newell(ps).normal()
            if abs(way * n) > 0.05:
                continue
            for i in range(len(vs)):
                a, b = vs[i - 1], vs[i]
                if v in (a, b):
                    continue
                pa, pb = self.m.pts[a], self.m.pts[b]
                side = n ^ way                  # across the ray, in the face
                da, db = (pa - self.m.pts[v]) * side, (pb - self.m.pts[v]) * side
                if da * db > 0 or abs(da - db) < 1e-12:
                    continue
                hit = pa + (pb - pa) * (da / (da - db))
                t = (hit - self.m.pts[v]) * way
                if t > 1e-9 and (best is None or t < best[0]):
                    best = (t, hit)
        return best[1] if best else None

    def _faces_at(self, v):
        return set(f for e in self.m.around(v) for f in self.faces(e))

    def places(self, width):
        """{point: its place (world, cm)} at this width (cm); each line no further than its own limits."""
        return self._put(self.points, self.widths_at(width))

    def widths_at(self, width):
        return dict((g, None if w is None else max(self.low[g], min(width, self.high[g]))) for g, w in self.now.items())

    def _put(self, points, widths):
        """{point: place} with every line at its width in widths {group: cm}; None: it stays as it is."""
        out = {}
        for v in points:
            if v in self.slides:
                path, lines = self.slides[v]
                s = om.MVector()
                for k, factor, g in lines:
                    p, w = self.m.pts[v], widths[g]
                    if w is not None:
                        p = _reach(path, k, w * factor) or path[-1 if w * factor > self.off(v, k) else 0]
                    s += om.MVector(p)
                out[v] = om.MPoint(s * (1.0 / len(lines)))
                continue
            (k1, f1, g1, way, d1), (k2, f2, g2, h, d2) = self.crosses[v]
            a, b = [0.0 if widths[g] is None else widths[g] * f - d for g, f, d in ((g1, f1, d1), (g2, f2, d2))]
            c = way * h                         # x way + y h: a along way, b along h
            x, y = (a - b * c) / (1.0 - c * c), (b - a * c) / (1.0 - c * c)
            out[v] = self._onto(v, self.m.pts[v] + way * x + h * y)
        return out

    def _onto(self, v, p):
        """p back on the mesh as it was, if the faces around v are not in one plane."""
        if v not in self._flat:
            ns = [self.m.fn.getPolygonNormal(f, om.MSpace.kWorld) for f in self._faces_at(v)]
            self._flat[v] = all(n * ns[0] > 0.99999 for n in ns)
        if self._flat[v]:
            return p
        if self._surface is None:               # a copy: the mesh itself moves during a drag
            data = om.MFnMeshData().create()
            fn = om.MFnMesh()
            fn.copy(self.m.fn.object(), data)
            self._surface = (data, fn)
        q = self._surface[1].getClosestPoint(p * self.m.dag.inclusiveMatrixInverse(), om.MSpace.kObject)[0]
        return q * self.m.dag.inclusiveMatrix()

    # -------------------------------------------------------------- how far
    def _limits(self):
        """now, low, high: {group: width (cm)} each line has (at its widest point) and may go between without a
        folded face (now None: it cannot move). Lines that share a folded face stop together. low / high also hold when the
        other lines are at any other width of the slider: the way there is tried in steps."""
        self._flat = {}
        near, half, ends, low = {}, {}, {}, {}
        entries = [(v, x[:3], path) for v, (path, lines) in self.slides.items() for x in lines]
        entries += [(v, x[:3], None) for v, pair in self.crosses.items() for x in pair]
        for v, (k, factor, g), path in entries:
            (near if factor == 1.0 else half).setdefault(g, []).append(self.off(v, k) / factor)
            if path:
                d = path[-1] - k[0]
                ends.setdefault(g, []).append((d - k[1] * (d * k[1])).length() / factor)
        self.inner = [w for ws in near.values() for w in ws]
        self.now, top = {}, {}
        for g in set(near) | set(half):
            ws = near.get(g) or half[g]
            self.now[g] = max(ws)
            low[g] = 0.01 * min(ws)
            top[g] = min(ends[g]) * ROOM if g in ends else self.now[g] * 10.0
            self.now[g] = min(self.now[g], top[g])
        for v, rules in self.rules.items():     # a support line selected alone stops at the hold line before it
            for k, factor, chain, e in rules:
                g = self.group[e]
                if len(chain) == 3 and chain[1] not in self.rules and g in low:
                    low[g] = max(low[g], self.off(chain[1], self.line(k)) / ROOM)
        self.low, self.high = low, top
        self._watch = self._read_faces()
        self._begin()
        go = [g for g, w in self.now.items() if w is not None]
        if go:
            steps = max(5, min(STEPS, 5000 // len(self.points)))
            first, widest, last = max(1e-9, min(self.now[g] for g in go)), max(self.now[g] for g in go), max(top[g] for g in go)
            ups = [first + (last - first) * i / (steps // 2 + 1.0) for i in range(1, steps // 2 + 1)] + [widest, last]
            ups += [first * (last / first) ** (i / float(steps)) for i in range(1, steps)]
            self._sweep(first, sorted(w for w in set(ups) if w > first), self.high, True)
            least, w, downs = min(low[g] for g in go), widest, []
            while w * 0.6 > least:
                w *= 0.6
                downs.append(w)
            self._sweep(widest, downs + [least], self.low, False)
        self.free = [g for g in go if self.high[g] > self.low[g] * (1.0 + 1e-6)]
        self.lo = min([self.low[g] for g in self.free] or [0.0])
        self.hi = max([self.high[g] for g in self.free] or [0.0])

    def _begin(self):
        """now of each line to a width where no face folds: its own, else the nearest that lines with the same
        folded faces can share, else None (it stays as it is)."""
        steps = max(5, min(STEPS, 5000 // max(1, len(self.points))))
        bad = self._bad(self._watch, self.now)
        while bad:
            sets = self._sets(bad, [g for g, w in self.now.items() if w is not None])
            if not sets:
                return
            for gs in sets:
                faces = self._beside(gs)
                now = max(self.now[g] for g in gs)
                a, b = min(self.low[g] for g in gs), max(self.high[g] for g in gs)
                for w in sorted([now] + [a + (b - a) * i / (steps + 1.0) for i in range(1, steps + 1)], key=lambda w: abs(w - now)):
                    trial = dict(self.now)
                    trial.update((g, max(self.low[g], min(w, self.high[g]))) for g in gs)
                    if not self._bad(faces, trial):
                        break
                else:
                    trial = dict(self.now)
                    trial.update((g, None) for g in gs)
                self.now = trial
            bad = self._bad(self._watch, self.now)

    def _sweep(self, good, widths, ends, up):
        """Along widths (from good on): the lines whose faces begin to fold stop, their width goes into ends."""
        def at(w):
            if up:          # lines wider than w wait where they are
                return dict((g, None if n is None else min(max(n, w), self.high[g])) for g, n in self.now.items())
            return self.widths_at(w)
        held = set(g for g, n in self.now.items() if n is None)
        for w in widths:
            here, there = at(good), at(w)
            bad = self._bad(self._beside([g for g in there if there[g] != here[g]]), there)
            while bad:
                sets = self._sets(bad, set(self.now) - held)
                for gs in sets:
                    faces, a, b = self._beside(gs), good, w
                    for i in range(8):
                        mid = (a + b) / 2.0
                        a, b = (a, mid) if self._bad(faces, at(mid)) else (mid, b)
                    stop = at(a)
                    for g in gs:                # up: a little room before the fold
                        ends[g] = max(self.now[g], stop[g] * ROOM) if up else stop[g]
                    if up and self._bad(faces, at(w)):
                        ends.update((g, stop[g]) for g in gs)
                    held.update(gs)
                if not sets:
                    break
                bad = self._bad(self._beside(set(g for gs in sets for g in gs)), at(w))
            good = w

    def _read_faces(self):
        """The faces around the points that move: [(points, normal, [the way each corner turns], its groups)]."""
        groups = dict((v, set(x[2] for x in self.slides[v][1])) for v in self.slides)
        groups.update((v, set(x[2] for x in self.crosses[v])) for v in self.crosses)
        out, self._of = [], {}                  # _of: {group: its faces}
        for f in set(f for v in self.points for f in self._faces_at(v)):
            vs = list(self.m.fn.getPolygonVertices(f))
            ps = [self.m.pts[v] for v in vs]
            n = _newell(ps)
            if n.length() > 1e-12:
                n = n.normal()
                mine = set(g for v in vs for g in groups.get(v, ()))
                for g in mine:
                    self._of.setdefault(g, []).append(len(out))
                out.append((vs, n, self._turns(ps, n), mine))
        return out

    def _beside(self, groups):
        """The watched faces these lines touch."""
        return [self._watch[i] for i in sorted(set(i for g in groups for i in self._of.get(g, ())))]

    def _sets(self, faces, groups):
        """The lines of groups that touch these faces, in sets that share a face."""
        groups, out = set(groups), []
        for f in faces:
            mine = f[3] & groups
            if mine:
                joined = [s for s in out if s & mine]
                out = [s for s in out if not s & mine] + [mine.union(*joined)]
        return out

    def _turns(self, ps, n):
        out = []
        for i in range(len(ps)):
            a, b = ps[i] - ps[i - 1], ps[(i + 1) % len(ps)] - ps[i]
            size = a.length() * b.length()
            out.append(((a ^ b) * n) / size if size > 1e-18 else 0.0)
        return out

    def _bad(self, faces, widths):
        """The faces that fold with every line at its width in widths."""
        new = self._put(set(v for f in faces for v in f[0] if v in self.slides or v in self.crosses), widths)
        out = []
        for face in faces:
            vs, n, turns, mine = face
            ps = [new.get(v, self.m.pts[v]) for v in vs]
            new_n = _newell(ps)
            if new_n * n <= BENT * new_n.length() or any(
                    (was > 0.02 and now <= 0.0) or (was < -0.02 and now >= 0.0) or now < min(was, 0.0) - 0.1
                    for was, now in zip(turns, self._turns(ps, new_n.normal()))):
                out.append(face)
        return out

    def count(self, edges):
        return len(set(self._joined(edges).values()))

    def _joined(self, edges, pairs=()):
        """{edge: the edge its line is named by}: 2 that meet at a point are one line; where lines cross, those
        that share no face; and the pairs."""
        top = dict((e, e) for e in edges)

        def find(i):
            while top[i] != i:
                top[i] = top[top[i]]
                i = top[i]
            return i
        for e in edges:
            for v in self.m.ends(e):
                here = [x for x in self.m.around(v) if x in top and x != e]
                for x in here:
                    if len(here) == 1 or not set(self.faces(x)) & set(self.faces(e)):
                        top[find(x)] = find(e)
        for a, b in pairs:
            top[find(a)] = find(b)
        return dict((e, find(e)) for e in edges)


def picked_count():
    """How many edges are selected (fast: before reading their lines)."""
    return sum(len(ids) for ids in picked_edges()[0].values())


class _Live(object):
    """Points of one mesh shown somewhere else while dragging, without undo; back() takes them back."""

    def __init__(self, path, dag, points):
        self.path, self.dag, self.points = path, dag, list(points)
        # without history Maya does not show offsets (pnts) written on the mesh: the points themselves then
        self.history = bool(cmds.listConnections(path + '.inMesh', source=True, destination=False))
        if self.history:
            self.before = [cmds.getAttr('%s.pnts[%d]' % (path, v))[0] for v in self.points]
        else:
            self.before = om.MFnMesh(dag).getPoints(om.MSpace.kObject)

    def show(self, moves):
        """moves: {point: how far it goes, object space, cm}."""
        if self.history:
            self._offsets([[was[i] + to_ui(moves[v][i]) for i in range(3)] for v, was in zip(self.points, self.before)])
        else:
            new = om.MPointArray(self.before)
            for v in self.points:
                new[v] = new[v] + om.MVector(moves[v])
            self._points(new)

    def back(self):
        if self.history:
            self._offsets(self.before)
        else:
            self._points(self.before)

    def _points(self, points):
        fn = om.MFnMesh(self.dag)
        fn.setPoints(points, om.MSpace.kObject)
        fn.updateSurface()

    def _offsets(self, rows):
        state = cmds.undoInfo(q=True, state=True)
        if state:
            cmds.undoInfo(stateWithoutFlush=False)
        try:
            for v, d in zip(self.points, rows):
                cmds.setAttr('%s.pnts[%d]' % (self.path, v), d[0], d[1], d[2])
        finally:
            if state:
                cmds.undoInfo(stateWithoutFlush=True)


class Selected(object):
    """What Select 2, or Select 4 (four), moves: read once per drag. near: the Selected of 2 lines, read just
    before for the same selection. Widths in the scene unit."""

    def __init__(self, flip=False, four=False, near=None):
        edges, other = picked_edges()
        if not edges or other:
            raise HoldError('Select an edge')
        if sum(len(ids) for ids in edges.values()) > EDGES_MAX:
            raise HoldError('Too many edges (over %d)' % EDGES_MAX)
        if near:
            self.read = [Lines(None, flip, four, x) for x in near.read]
        else:
            self.read = [Lines(Mesh(p, ids), flip, four) for p, ids in sorted(edges.items())]
        self.parts = self.read
        if four and not any(p.support for p in self.parts):
            raise HoldError('no line further out' if any(p.corners for p in self.parts) else 'select a corner')
        blocked = sum(p.blocked for p in self.parts)
        self.stuck = sum(len(p.stuck) for p in self.parts)
        self.parts = [p for p in self.parts if p.points]
        if not self.parts:
            raise HoldError('Beside it: corners' if blocked else 'Points cannot slide' if self.stuck else 'No line beside it')
        outer = [w for p in self.parts for w in p.outer]
        self.outer = to_ui(sum(outer) / len(outer)) if outer else 0.0       # the next lines out, moved or not
        self.stay = sum(1 for p in self.parts for g in p.now if g not in p.free)        # lines that cannot move
        free = [(p, g) for p in self.parts for g in p.free]
        if not free:
            raise HoldError('faces would fold' if four else 'No room to move')
        widths = [w for p in self.parts for w in p.inner] or [p.now[g] for p, g in free]
        self.now = (to_ui(min(widths)), to_ui(max(widths)))
        self.widest = to_ui(max(p.now[g] for p, g in free))         # of the lines that can move: 100% of the slider
        self.ends = sorted(to_ui(p.high[g]) for p, g in free)       # how far each line can go
        self.lo, self.hi = to_ui(min(p.lo for p, g in free)), self.ends[-1]
        self.lines = sum(p.count(p.moved) for p in self.parts)
        self.support = sum(p.count(p.support) for p in self.parts)
        self.corner = any(p.corners for p in self.parts)        # else only hold lines are selected
        self._live = None

    def at_max(self, width_ui):
        """How many lines are at their limit at this width."""
        return sum(1 for w in self.ends if w <= width_ui * (1.0 + 1e-6))

    def clamp(self, width_ui):
        return max(self.lo, min(self.hi, width_ui))

    def live(self, width_ui):
        """Show this width while dragging; restore takes it back."""
        if self._live is None:
            self._live = [_Live(p.m.path, p.m.dag, p.points) for p in self.parts]
        for p, shown in zip(self.parts, self._live):
            inverse, new = p.m.dag.inclusiveMatrixInverse(), p.places(to_cm(self.clamp(width_ui)))
            shown.show(dict((v, (new[v] - p.m.pts[v]) * inverse) for v in p.points))

    def restore(self):
        """The points back to where the drag began."""
        for shown in self._live or []:
            shown.back()
        self._live = None

    def apply(self, width_ui, keep_uvs=True):
        """The lines to this width, undoable. Returns the width used (scene unit)."""
        self.restore()
        used = self.clamp(width_ui)
        for p in self.parts:
            move_points(p.m, p.places(to_cm(used)), keep_uvs)
        return used
