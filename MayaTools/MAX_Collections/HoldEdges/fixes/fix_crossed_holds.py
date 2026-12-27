# Hold Edges fix: hold lines that cross each other.
# The case: a held edge shorter than the width (or a thin face between 2 held edges). The bevel slides the
# hold lines past each other: a face folds over (its edges cross) or turns its back to the others.
# Sample: colt_blockout21 (low) -> 22 (bevel) -> 23 (wanted), wpn_colt_python357_UV_2.ma, 19/12/2026.
# The fix: each new point of a folded / turned face goes where the hold lines of its flat area meet
# (each line a width away from its held edge, so the hold keeps its width); a point pushed past a held edge
# joins the nearest good point on that edge. Points at one place are merged. The low's own points stay.
# Called by max_hold_edges_ops.run_fixes(cases, done) after each bevel of a Hold; fix(case) returns
# (places fixed, points still bad as 'mesh.vtx[i]').
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/HoldEdges")
    import max_hold_edges as _tool
    _tool.open_hold_edges()

import math

NAME = 'crossed hold lines'
FLAT_DEG = 0.5      # faces this close in angle (and joined by an edge that is not held) make one flat area
REACH = 3.0         # a point moves at most this many widths


# ------------------------------------------------------------------ small vector maths (tuples of 3)
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _len(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _len(a)
    return _mul(a, 1.0 / n) if n > 1e-12 else (0.0, 0.0, 0.0)


def _newell(pts):
    n = [0.0, 0.0, 0.0]
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return tuple(n)


def _seg_dist(p, a, b):
    ab = _sub(b, a)
    t = _dot(_sub(p, a), ab) / (_dot(ab, ab) or 1e-30)
    t = max(0.0, min(1.0, t))
    return _len(_sub(p, _add(a, _mul(ab, t))))


def _cross2(a, b, c, d):
    """2D segments ab and cd cross (not just touch)."""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    d1, d2, d3, d4 = side(c, d, a), side(c, d, b), side(a, b, c), side(a, b, d)
    return d1 * d2 < 0 and d3 * d4 < 0


# ------------------------------------------------------------------ flat areas of the mesh before the Hold
class Area(object):
    """Faces in one plane joined by edges that are not held: where hold lines run straight."""

    def __init__(self, pts, faces, held):
        self.faces = faces
        n = (0.0, 0.0, 0.0)
        for f in faces:
            n = _add(n, _newell([pts[v] for v in f]))
        self.n = _unit(n)
        self.o = pts[faces[0][0]]
        u = _cross(self.n, (1.0, 0.0, 0.0))
        if _len(u) < 0.5:
            u = _cross(self.n, (0.0, 1.0, 0.0))
        self.u = _unit(u)
        self.v = _cross(self.n, self.u)
        self.polys = [[self.flat(pts[v]) for v in f] for f in faces]
        self.edges = {}             # (a, b) -> number of the area's faces on it
        for f in faces:
            for i in range(len(f)):
                k = tuple(sorted((f[i], f[(i + 1) % len(f)])))
                self.edges[k] = self.edges.get(k, 0) + 1
        self.segs = [(pts[a], pts[b]) for a, b in self.edges]
        used = [pts[v] for f in faces for v in f]
        self.lo = tuple(min(p[k] for p in used) for k in range(3))
        self.hi = tuple(max(p[k] for p in used) for k in range(3))
        self.held = []              # (a point, b point, the side into the area, a id, b id) per held edge and side
        for f in faces:
            c = _mul(_add_all([pts[v] for v in f]), 1.0 / len(f))
            for i in range(len(f)):
                a, b = f[i], f[(i + 1) % len(f)]
                if tuple(sorted((a, b))) not in held:
                    continue
                d = _unit(_sub(pts[b], pts[a]))
                side = _unit(_cross(self.n, d))
                if _dot(_sub(c, pts[a]), side) < 0:
                    side = _mul(side, -1.0)
                self.held.append((pts[a], pts[b], side, a, b))

    def flat(self, p):
        q = _sub(p, self.o)
        return (_dot(q, self.u), _dot(q, self.v))

    def off(self, p):
        """Distance off the plane."""
        return abs(_dot(_sub(p, self.o), self.n))

    def inside(self, p, eps):
        q = self.flat(p)
        for poly in self.polys:
            if _in_poly(q, poly, eps):
                return True
        return False

    def meets(self, d, eps):
        """Where the hold lines (d away from their held edges) meet each other, inside the area and at least
        d from every held edge; beside both held edges, not past their far ends (a held edge too short
        drops out; 2 held edges of one corner may meet past it). The right places for the inner points."""
        lines = [(_add(h[0], _mul(h[2], d)), _unit(_sub(h[1], h[0]))) for h in self.held]
        out = []
        for i in range(len(lines)):
            for j in range(i + 1, len(lines)):
                p = _meet(lines[i], lines[j], self.n)
                if p is None or not self.inside(p, eps):
                    continue
                corner = set(self.held[i][3:]) & set(self.held[j][3:])
                if not all(_beside(p, self.held[k], corner, eps) for k in (i, j)):
                    continue
                if all(_seg_dist(p, h[0], h[1]) >= d - eps for h in self.held):
                    out.append(p)
        return out


def _beside(p, h, corner, eps):
    """p is beside held edge h: between its ends, or past the end at corner."""
    a, b = h[0], h[1]
    ab = _sub(b, a)
    n = _len(ab)
    t = _dot(_sub(p, a), ab) / (n * n or 1e-30)
    tol = eps / (n or 1e-30)
    if -tol <= t <= 1 + tol:
        return True
    return (t < 0 and h[3] in corner) or (t > 1 and h[4] in corner)


def _add_all(pts):
    s = (0.0, 0.0, 0.0)
    for p in pts:
        s = _add(s, p)
    return s


def _meet(l1, l2, n):
    """Where 2 lines of one plane meet (None if parallel)."""
    (p1, d1), (p2, d2) = l1, l2
    c = _cross(d1, d2)
    den = _dot(c, n)
    if abs(den) < 1e-9:
        return None
    t = _dot(_cross(_sub(p2, p1), d2), n) / den
    return _add(p1, _mul(d1, t))


def _in_poly(q, poly, eps):
    inside = False
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        ab = (b[0] - a[0], b[1] - a[1])
        t = ((q[0] - a[0]) * ab[0] + (q[1] - a[1]) * ab[1]) / ((ab[0] ** 2 + ab[1] ** 2) or 1e-30)
        t = max(0.0, min(1.0, t))
        if math.hypot(q[0] - a[0] - ab[0] * t, q[1] - a[1] - ab[1] * t) <= eps:
            return True
        if (a[1] > q[1]) != (b[1] > q[1]):
            x = a[0] + (q[1] - a[1]) * ab[0] / ab[1]
            if x > q[0]:
                inside = not inside
    return inside


def areas(pts, faces, held):
    """[Area] of the mesh before the Hold that have a held edge: spread from those edges only."""
    by_edge = {}
    for i, f in enumerate(faces):
        for k in range(len(f)):
            a, b = f[k - 1], f[k]
            by_edge.setdefault((a, b) if a < b else (b, a), []).append(i)
    normals = {}

    def normal(i):
        if i not in normals:
            normals[i] = _unit(_newell([pts[v] for v in faces[i]]))
        return normals[i]
    flat = math.cos(math.radians(FLAT_DEG))
    seen, out = set(), []
    for start in sorted(set(i for e in held for i in by_edge.get(e, ()))):
        if start in seen:
            continue
        seen.add(start)
        group, todo = [], [start]
        while todo:
            i = todo.pop()
            group.append(i)
            f = faces[i]
            for k in range(len(f)):
                e = tuple(sorted((f[k - 1], f[k])))
                fs = by_edge[e]
                if e in held or len(fs) != 2:
                    continue
                other = fs[0] if fs[1] == i else fs[1]
                if other not in seen and _dot(normal(i), normal(other)) >= flat:
                    seen.add(other)
                    todo.append(other)
        out.append(Area(pts, [faces[i] for i in sorted(group)], held))
    return out


# ------------------------------------------------------------------ the fix
def _home(vs, found, eps):
    """The flat area a face lies in (all its points on the plane; inside it if there are 2)."""
    lo = tuple(min(p[k] for p in vs) for k in range(3))
    hi = tuple(max(p[k] for p in vs) for k in range(3))
    on = [a for a in found if all(a.lo[k] - a.pad <= hi[k] and lo[k] <= a.hi[k] + a.pad for k in range(3))
          and all(a.off(p) <= eps for p in vs)]
    if len(on) > 1:
        c = _mul(_add_all(vs), 1.0 / len(vs))
        inside = [a for a in on if a.inside(c, eps)]
        on = inside or on
    return on[0] if on else None


def face_bad(vs, ref, eps):
    """A face (its points) is bad: it turns its back to ref (the plane normal it should face), has no area,
    or its edges cross."""
    k = len(vs)
    if k < 3:
        return False
    n = _newell(vs)
    if _len(n) <= eps * eps:
        return True
    if ref is not None and _dot(n, ref) < 0:
        return True
    if k > 3:
        nn = _unit(n)
        u = _unit(_sub(vs[1], vs[0]))
        if _len(u) < 1e-12:
            return True
        w = _cross(nn, u)
        q = [(_dot(p, u), _dot(p, w)) for p in vs]
        for a in range(k):
            for b in range(a + 2, k):
                if not (a == 0 and b == k - 1) and _cross2(q[a], q[(a + 1) % k], q[b], q[(b + 1) % k]):
                    return True
    return False


def _grid(pts, size):
    g = {}
    for i, p in enumerate(pts):
        g.setdefault(tuple(int(math.floor(x / size)) for x in p), []).append(i)
    return g


def _near(g, size, p, r):
    """Ids in grid g within (about) r of p."""
    lo = [int(math.floor((x - r) / size)) for x in p]
    hi = [int(math.floor((x + r) / size)) for x in p]
    out = []
    for i in range(lo[0], hi[0] + 1):
        for j in range(lo[1], hi[1] + 1):
            for k in range(lo[2], hi[2] + 1):
                out += g.get((i, j, k), [])
    return out


class Look(object):
    """The mesh after the Hold, read for the fix: which points are the low's own, the faces near the hold,
    the flat area of each."""

    def __init__(self, before_pts, before_faces, held, pts, faces, widths):
        self.pts, self.faces, self.widths = pts, faces, widths
        self.d = max(widths)
        self.eps = self.d * 1e-3
        self.found = [a for a in areas(before_pts, before_faces, held) if a.held]
        for a in self.found:
            a.pad = REACH * self.d
        # the areas by grid cell, so a face looks only at the areas around it
        sizes = sorted(max(a.hi[k] - a.lo[k] for k in range(3)) for a in self.found) or [self.d]
        self.cell = max(REACH * self.d, sizes[len(sizes) // 2], 1e-9)
        self.cells = {}
        for a in self.found:
            lo = [int(math.floor((a.lo[k] - a.pad) / self.cell)) for k in range(3)]
            hi = [int(math.floor((a.hi[k] + a.pad) / self.cell)) for k in range(3)]
            for i in range(lo[0], hi[0] + 1):
                for j in range(lo[1], hi[1] + 1):
                    for k in range(lo[2], hi[2] + 1):
                        self.cells.setdefault((i, j, k), []).append(a)
        old, same = _grid(before_pts, self.d), set(before_pts)
        self.keep = set(i for i, p in enumerate(pts)
                        if p in same or any(_len(_sub(p, before_pts[j])) <= self.eps * 0.01 for j in _near(old, self.d, p, self.eps)))
        self.near = [i for i, f in enumerate(faces) if any(v not in self.keep for v in f)]   # faces with new points
        self.ref = {}
        for i in self.near:
            vs = [pts[v] for v in faces[i]]
            a = _home(vs, self.around(vs[0]), self.eps)
            self.ref[i] = a.n if a is not None else None

    def around(self, p):
        """The flat areas whose box (padded) holds p."""
        out = self.cells.get(tuple(int(math.floor(x / self.cell)) for x in p), [])
        return [a for a in out if all(a.lo[k] - a.pad <= p[k] <= a.hi[k] + a.pad for k in range(3))]

    def bad(self, where=None):
        """Faces near the hold that are bad, with the points at where (a dict id -> point) if given."""
        return [i for i in self.near if self.is_bad(i, where)]

    def is_bad(self, i, where=None):
        vs = [where.get(v, self.pts[v]) if where else self.pts[v] for v in self.faces[i]]
        if where:                   # points brought together: one point of the face
            kept = []
            for p in vs:
                if not kept or _len(_sub(p, kept[-1])) > self.eps:
                    kept.append(p)
            if len(kept) > 1 and _len(_sub(kept[0], kept[-1])) <= self.eps:
                kept.pop()
            vs = kept
        return face_bad(vs, self.ref[i], self.eps)


def plan(look):
    """{point id: where it goes}: for each group of bad points (joined by bad faces), every way to send
    them to a hold-line meeting place of their flat area, to a good point close by, or to leave them; the
    way with fewest bad faces left, then the shortest moves."""
    pts, faces, eps, d = look.pts, look.faces, look.eps, look.d
    bad_f = look.bad()
    bad = set(v for i in bad_f for v in faces[i] if v not in look.keep)
    if not bad:
        return {}
    top = dict((v, v) for v in bad)

    def find(v):
        while top[v] != v:
            top[v] = top[top[v]]
            v = top[v]
        return v
    for i in bad_f:
        vs = [v for v in faces[i] if v in bad]
        for v in vs[1:]:
            top[find(v)] = find(vs[0])
    clusters = {}
    for v in bad:
        clusters.setdefault(find(v), []).append(v)
    cache = {}

    def meets(a):
        if id(a) not in cache:
            cache[id(a)] = [m for w in look.widths for m in a.meets(w, eps)]
        return cache[id(a)]
    grid = _grid(pts, d)
    by_point = {}
    for i in look.near:
        for v in faces[i]:
            by_point.setdefault(v, []).append(i)
    def lost(v):
        """A new point that belongs nowhere: in a flat area, not on one of its edges, not where hold lines
        meet (a point of a hold line that dropped out)."""
        p = pts[v]
        mine = [a for a in look.around(p) if a.off(p) <= eps and a.inside(p, eps)]
        if not mine:
            return False
        for a in mine:
            if any(_seg_dist(p, s[0], s[1]) <= eps for s in a.segs):
                return False
            if any(_len(_sub(p, m)) <= eps for m in meets(a)):
                return False
        return True

    moves = {}
    for group in clusters.values():
        around = set(u for v in group for i in by_point.get(v, []) for u in faces[i])
        extra = sorted(u for u in around if u not in bad and u not in look.keep and lost(u))
        group = sorted(group) + extra
        if len(group) > MAX_GROUP:          # too tangled to try every way: left for the user
            continue
        stray = [v for v in group if v in extra or lost(v)]      # must not stay where it is
        options = []
        for v in group:
            p = pts[v]
            mine = [a for a in look.around(p) if a.off(p) <= eps]
            spots = sorted((_len(_sub(q, p)), q) for a in mine for q in meets(a) if eps < _len(_sub(q, p)) <= REACH * d)
            good = [pts[i] for i in _near(grid, d, p, REACH * d) if i not in bad and i not in extra
                    and any(a.off(pts[i]) <= eps for a in mine)]
            good = sorted((_len(_sub(q, p)), q) for q in good if eps < _len(_sub(q, p)) <= REACH * d)
            room = max(1, min(CHOICES, int(TRIES ** (1.0 / len(group))) - 1))
            cand = spots[:MEETS]
            for dd, q in good:
                if len(cand) >= MEETS + room:
                    break
                if not any(_len(_sub(q, x)) <= eps for _, x in cand):
                    cand.append((dd, q))
            options.append([(0.0, None)] + cand)
        check = sorted(set(i for v in group for i in by_point.get(v, [])))
        before = len([i for i in check if i in bad_f]) + len(stray)
        # each face is worked out once per place of its own points: most ways share those
        ks = dict((v, k) for k, v in enumerate(group))
        mine = [(i, [ks[v] for v in faces[i] if v in ks]) for i in check]
        stays = [ks[v] for v in stray]
        known, best = {}, None
        for pick in _product([list(range(len(o))) for o in options]):
            left = sum(1 for k in stays if options[k][pick[k]][1] is None)
            for i, at in mine:
                key = (i,) + tuple(pick[k] for k in at)
                if key not in known:
                    known[key] = look.is_bad(i, dict((group[k], options[k][pick[k]][1]) for k in at if options[k][pick[k]][1] is not None))
                left += known[key]
            score = (left, sum(options[k][n][0] for k, n in enumerate(pick)))
            if best is None or score < best[0]:
                best = (score, dict((group[k], options[k][n][1]) for k, n in enumerate(pick) if options[k][n][1] is not None))
        if best is not None and best[0][0] < before:
            moves.update(best[1])
    return moves


MAX_GROUP = 8       # bad points tried together at most
TRIES = 3000        # ways tried per group at most
CHOICES = 6         # good points tried per bad point at most
MEETS = 4           # hold-line meeting places tried per bad point (always, nearest first)


def _product(options):
    if not options:
        yield ()
        return
    for first in options[0]:
        for rest in _product(options[1:]):
            yield (first,) + rest


def groups(moves, pts, eps):
    """[[point ids]] to merge: the points sent to one place, plus a point already there."""
    places = []
    for v, p in sorted(moves.items()):
        for g in places:
            if _len(_sub(g[0], p)) <= eps:
                g[1].append(v)
                break
        else:
            places.append((p, [v]))
    out = []
    for p, ids in places:
        ids += [i for i, q in enumerate(pts) if i not in moves and _len(_sub(q, p)) <= eps]
        out.append(sorted(ids))
    return out


def fix(case):
    """Run on one mesh after its Hold. case: max_hold_edges_ops.Case. Returns (the places points were
    sent to, ids of the points of faces still bad)."""
    pts, faces = case.read()
    look = Look(case.before_points, case.before_faces, case.held, pts, faces, case.widths)
    moves = plan(look)
    if not moves:
        return [], sorted(set(v for i in look.bad() for v in faces[i]))
    merge = [g for g in groups(moves, pts, look.eps) if len(g) > 1]
    for v, p in moves.items():
        case.move(v, p)
    if merge:
        case.merge(merge, look.eps)
    places = []
    for p in moves.values():
        if not any(_len(_sub(p, q)) <= look.eps for q in places):
            places.append(p)
    pts, faces = case.read()
    after = Look(case.before_points, case.before_faces, case.held, pts, faces, case.widths)
    return places, sorted(set(v for i in after.bad() for v in faces[i]))
