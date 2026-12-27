# MAX Loop Rebuild - uvs: Preserve UVs. When a vertex moves, its UVs go to where the texture is at the new
# place, read from the mesh as it was: the texture stays, the vertices slide under it. Every UV set.
# Each UV of a vertex follows the faces that use it (across their edges, never across a UV seam), so both
# sides of a seam keep their own texture; past the last face the UVs go on straight.
# When an edge on a UV seam is deleted (a removed vertex was on the seam), the 2 faces become one: Maya leaves
# it with UVs of both sides, stretched across the texture. It gets the UVs of one side (the other half laid
# on along the old seam), the seam goes round it.
from __future__ import division, print_function

import heapq

import maya.cmds as cmds

from max_loop_rebuild_base import _add, _cross, _dot, _len, _mul, _sub
from max_loop_rebuild_loops import _Topo, _pkey

FACES_MAX = 400     # faces looked at for one UV


def _segment(p, a, b):
    """The point of a-b nearest to p."""
    d = _sub(b, a)
    size = _dot(d, d)
    t = max(0.0, min(1.0, _dot(_sub(p, a), d) / size)) if size > 0.0 else 0.0
    return _add(a, _mul(d, t))


class _Uvs(object):
    """One UV set of a mesh before its vertices move."""

    def __init__(self, topo, uv_set):
        self.topo, self.set = topo, uv_set
        self.us, self.vs = topo.fn.getUVs(uv_set)
        self._face, self._near = {}, {}

    def point(self, v):
        return tuple(self.topo.fn.getPoint(v))[:3]

    def face(self, f):
        """(vertices, their UV ids, triangles as places in them), None: a face without UVs."""
        if f not in self._face:
            vs = self.topo.fverts(f)
            try:
                ids = [self.topo.fn.getPolygonUVid(f, i, self.set) for i in range(len(vs))]
                tris = [[vs.index(v) for v in self.topo.fn.getPolygonTriangleVertices(f, i)] for i in range(len(vs) - 2)]
                self._face[f] = (vs, ids, tris)
            except RuntimeError:
                self._face[f] = None
        return self._face[f]

    def beside(self, f):
        """The faces joined to f in UV: a shared edge with the same UVs."""
        if f not in self._near:
            vs, ids, tris = self.face(f)
            out = []
            for i in range(len(vs)):
                a, b = vs[i - 1], vs[i]
                for g in self.topo.faces_with((a, b)):
                    other = self.face(g) if g != f else None
                    if other and self.topo.edge_in_face(a, b, g) and \
                            other[1][other[0].index(a)] == ids[i - 1] and other[1][other[0].index(b)] == ids[i]:
                        out.append(g)
            self._near[f] = out
        return self._near[f]

    def reach(self, f, p):
        """(how far p is from face f, how far from its plane, the UV there) by its nearest triangle."""
        vs, ids, tris = self.face(f)
        best = None
        for tri in tris:
            a, b, c = [self.point(vs[i]) for i in tri]
            n = _cross(_sub(b, a), _sub(c, a))
            size = _dot(n, n)
            if size <= 1e-12 * max(_dot(_sub(b, a), _sub(b, a)), _dot(_sub(c, a), _sub(c, a))) ** 2:
                continue                    # no area
            d = _sub(p, a)
            wb, wc = _dot(_cross(d, _sub(c, a)), n) / size, _dot(_cross(_sub(b, a), d), n) / size
            w = (1.0 - wb - wc, wb, wc)     # p over the triangle: how much of a, b, c (less than 0: outside)
            off = abs(_dot(d, n)) / size ** 0.5
            far = off if min(w) >= 0.0 else min(_len(_sub(p, _segment(p, s, t))) for s, t in ((a, b), (b, c), (c, a)))
            if best is None or (far, off) < best[:2]:
                best = (far, off, tuple(sum(k * uv[ids[i]] for k, i in zip(w, tri)) for uv in (self.us, self.vs)))
        return best

    def at(self, v, uv, p):
        """Where this UV of vertex v goes when v moves to p."""
        first = [f for f in self.topo.vfaces(v) if self.face(f) and self.face(f)[1][self.face(f)[0].index(v)] == uv]
        slack = 1e-4 * _len(_sub(p, self.point(v)))
        seen, todo, found = set(first), [], []
        fresh = first
        while True:
            for f in fresh:
                r = self.reach(f, p)
                if r:
                    found.append(r)
                    heapq.heappush(todo, (r[0], f))
            if not todo or len(seen) > FACES_MAX:
                break
            far, f = heapq.heappop(todo)
            if far > min(r[0] for r in found) + slack:
                break                       # every face left is further away
            fresh = [g for g in self.beside(f) if g not in seen]
            seen.update(fresh)
        if not found:
            return None
        near = min(r[0] for r in found) + slack
        return min((r for r in found if r[0] <= near), key=lambda r: r[1])[2]


def kept_uvs(topo, places):
    """{UV set: {UV id: how far it goes}} when the vertices go to places {vertex: position (cm, object)}."""
    out = {}
    for name in topo.fn.getUVSetNames():
        if not topo.fn.numUVs(name):
            continue
        uvs, table = _Uvs(topo, name), {}
        for v, p in places.items():
            if _len(_sub(p, uvs.point(v))) < 1e-7:
                continue
            for i in set(uvs.face(f)[1][uvs.face(f)[0].index(v)] for f in topo.vfaces(v) if uvs.face(f)):
                new = uvs.at(v, i, tuple(p)[:3])
                if new and abs(new[0] - uvs.us[i]) + abs(new[1] - uvs.vs[i]) > 1e-7:
                    table[i] = (new[0] - uvs.us[i], new[1] - uvs.vs[i])
        if table:
            out[name] = table
    return out


def _side_uvs(uvs, faces, edges):
    """{vertex: UV} of faces that become one, all in the UVs of the first; None: they fit already.
    edges: the deleted edges, (vertex, vertex)."""
    raw = dict((f, dict(zip(uvs.face(f)[0], (complex(uvs.us[i], uvs.vs[i]) for i in uvs.face(f)[1])))) for f in faces)

    def turns(f):
        vs, ids, tris = uvs.face(f)
        return sum(uvs.us[ids[i - 1]] * uvs.vs[ids[i]] - uvs.us[ids[i]] * uvs.vs[ids[i - 1]] for i in range(len(ids))) > 0.0
    out, done, seam = dict(raw[faces[0]]), [faces[0]], False
    while True:
        step = next(((f, g, a, b) for f in done for g in faces if g not in done for a, b in edges
                     if a in raw[f] and b in raw[f] and a in raw[g] and b in raw[g]), None)
        if step is None:
            break
        f, g, a, b = step
        done.append(g)
        if max(abs(raw[g][a] - out[a]), abs(raw[g][b] - out[b])) > 1e-6:
            seam = True
            if abs(raw[g][b] - raw[g][a]) < 1e-9:
                return None
        flip = turns(f) != turns(g)
        for v, z in raw[g].items():
            if v not in out:
                if max(abs(raw[g][a] - out[a]), abs(raw[g][b] - out[b])) > 1e-6:    # a-b on a-b of the first side
                    t = (z - raw[g][a]) / (raw[g][b] - raw[g][a])
                    z = out[a] + (t.conjugate() if flip else t) * (out[b] - out[a])
                out[v] = z
    return out if seam and len(done) == len(faces) else None


def _seam_plan(topo, ids):
    """What delete_edges puts right after it: [(UV set, {place: UV}, faces there before, seam edges before)]."""
    key = lambda v: _pkey(topo.fn.getPoint(v))
    sets = []                       # [(faces that become one, the edges deleted between them)]
    for e in ids:
        a, b = topo.ev(e)
        fs = [f for f in topo.faces_with((a, b)) if topo.edge_in_face(a, b, f)]
        near = [s for s in sets if s[0] & set(fs)]
        sets = [s for s in sets if not s[0] & set(fs)] + [(set(fs).union(*[s[0] for s in near]), sum([s[1] for s in near], [(a, b)]))]
    out = []
    for name in topo.fn.getUVSetNames():
        if not topo.fn.numUVs(name):
            continue
        uvs = _Uvs(topo, name)
        for faces, edges in sets:
            faces = sorted(faces)
            goal = _side_uvs(uvs, faces, edges) if len(faces) > 1 and all(uvs.face(f) for f in faces) else None
            if not goal:
                continue
            around = sorted(set(g for v in goal for g in topo.vfaces(v)))
            seams = set()
            for f in around:
                vs = topo.fverts(f)
                for i in range(len(vs)):
                    pair = [g for g in topo.faces_with((vs[i - 1], vs[i])) if g != f and topo.edge_in_face(vs[i - 1], vs[i], g)]
                    if uvs.face(f) and not set(pair) & set(uvs.beside(f)):
                        seams.add(frozenset((key(vs[i - 1]), key(vs[i]))))
            out.append((name, dict((key(v), z) for v, z in goal.items()),
                        set(frozenset(key(v) for v in topo.fverts(f)) for f in around if f not in faces), seams))
    return out


def _mend_seams(node, plan):
    """The faces that were joined over a UV seam get the UVs of _seam_plan."""
    current = cmds.polyUVSet(node, q=True, currentUVSet=True)[0]
    topo = _Topo(node)
    where = {}
    for i, p in enumerate(topo.fn.getPoints()):
        where.setdefault(_pkey(p), i)
    faces = []                      # (UV set, face, {vertex: UV}, seams before)
    for name, goal, before, seams in plan:
        at = dict((where[k], z) for k, z in goal.items() if k in where)
        place = dict((v, k) for k, v in where.items() if v in at)
        found = [f for f in set(f for v in at for f in topo.vfaces(v)) if set(topo.fverts(f)) <= set(at)
                 and frozenset(place[v] for v in topo.fverts(f)) not in before]
        if found:
            faces.append((name, max(found, key=lambda f: len(topo.fverts(f))), at, seams))
    for name in sorted(set(x[0] for x in faces)):
        mine = [x[1:] for x in faces if x[0] == name]
        if name != current:
            cmds.polyUVSet(node, currentUVSet=True, uvSet=name)

        def edges(test):
            """Edges of these faces, with the face on the other side, that test says yes to."""
            topo = _Topo(node)
            uvs, out = _Uvs(topo, name), set()
            for f, at, seams in mine:
                vs, ids, tris = uvs.face(f)
                for i in range(len(vs)):
                    a, b = vs[i - 1], vs[i]
                    for g in topo.faces_with((a, b)):
                        if g != f and topo.edge_in_face(a, b, g) and uvs.face(g):
                            other = dict(zip(*uvs.face(g)[:2]))
                            if test(uvs, at, seams, [(v, u, other[v]) for v, u in ((a, ids[i - 1]), (b, ids[i]))]):
                                out.add(topo.edge(a, b))
            return ['%s.e[%d]' % (node, e) for e in sorted(out)]

        def wrong(uvs, at, v, u):
            return abs(complex(uvs.us[u], uvs.vs[u]) - at[v]) > 1e-6
        cut = edges(lambda uvs, at, seams, pair: any(u == w and wrong(uvs, at, v, u) for v, u, w in pair))
        if cut:
            cmds.polyMapCut(cut)
        uvs, table = _Uvs(_Topo(node), name), {}
        for f, at, seams in mine:
            for v, u in zip(*uvs.face(f)[:2]):
                if wrong(uvs, at, v, u):
                    table[u] = (at[v].real - uvs.us[u], at[v].imag - uvs.vs[u])
        if table:
            move_uvs(node, {name: table})
        place = dict((v, k) for k, v in where.items())
        sew = edges(lambda uvs, at, seams, pair: frozenset(place[v] for v, u, w in pair) not in seams
                    and any(u != w for v, u, w in pair)
                    and all(abs(uvs.us[u] - uvs.us[w]) + abs(uvs.vs[u] - uvs.vs[w]) < 1e-5 for v, u, w in pair))
        if sew:
            cmds.polyMapSew(sew)
        if name != current:
            cmds.polyUVSet(node, currentUVSet=True, uvSet=current)


def delete_edges(node, ids, clean, keep_uvs):
    """polyDelEdge (clean: the vertices left with 2 edges too)."""
    plan = _seam_plan(_Topo(node), ids) if keep_uvs else []
    cmds.polyDelEdge(['%s.e[%d]' % (node, e) for e in ids], cv=clean)
    if plan:
        _mend_seams(node, plan)


def move_uvs(node, tables):
    """The UVs of kept_uvs, undoable. With history the first one makes the polyTweakUV node (or finds it on
    top), the others go straight into it: one command per UV reads the whole mesh again each time."""
    now = (cmds.polyUVSet(node, q=True, currentUVSet=True) or [None])[0] if tables else None
    for name, table in sorted(tables.items()):
        tweak = None
        if name != now:             # polyEditUV writes into the current set, whatever its uvSetName says
            cmds.polyUVSet(node, currentUVSet=True, uvSet=name)
        for i, (u, v) in sorted(table.items()):
            if tweak:
                was = cmds.getAttr('%s.uvTweak[%d]' % (tweak, i))[0]
                cmds.setAttr('%s.uvTweak[%d]' % (tweak, i), was[0] + u, was[1] + v)
                continue
            cmds.polyEditUV('%s.map[%d]' % (node, i), relative=True, uValue=u, vValue=v)
            shape = cmds.listRelatives(node, shapes=True, type='mesh', noIntermediate=True, fullPath=True)[0]
            top = cmds.listConnections(shape + '.inMesh', source=True, destination=False) or []
            if top and cmds.nodeType(top[0]) == 'polyTweakUV' and cmds.getAttr(top[0] + '.uvSetName') == name:
                tweak = top[0]
        if name != now:
            cmds.polyUVSet(node, currentUVSet=True, uvSet=now)
