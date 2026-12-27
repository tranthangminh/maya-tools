# MAX Check - frame Mesh: what is wrong with the geometry. Each mesh is read once for all the checks that run.
# Python 2 and 3 (Maya 2018-2027), no numpy.
#   nonmanifold  edges with 3+ faces, faces that point against their neighbour, faces on top of each other, meshes that
#                hang together at one point
#   unwelded     points at the same place that are not merged
#   zeroarea     faces without an area
#   zeroedge     edges without a length
#   loose        points without a face, and points in the middle of a straight edge
#   insideout    closed parts whose faces look inwards (an open part can be meant that way: not checked)
#   ngon         faces with more than 4 sides
#   concave      faces with a corner that goes in
#   open         edges with one face
#   locked       meshes with locked normals
# Lengths are compared with the size of the mesh, so the working unit and the scale play no part.
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/Check")
    import max_check as _tool
    _tool.open_check()

import traceback
from collections import Counter
from math import acos, floor

import maya.api.OpenMaya as om
import maya.cmds as cmds

from max_check_base import Found, parent_of, parts_of

SAME = 1e-6             # x the size of the mesh: closer than this is the same place
STRAIGHT = 0.99999      # cosine: a point on an edge that bends less than 1/4 degree is not needed


def _next(it):
    """The iterator's next(): Maya 2018 / 2019 want an argument."""
    try:
        it.next()
        return it.next
    except TypeError:
        it.next(None)
        return lambda: it.next(None)


def _each(it, count):
    """Walks an iterator over all its parts, gives their number."""
    step = None
    for i in range(count):
        yield i
        if step:
            step()
        else:
            step = _next(it)


class Mesh(object):
    """One mesh. What several checks need is worked out once, when the first one asks."""

    def __init__(self, path, fn):
        self.path, self.fn = path, fn
        self._kept = {}

    def _once(self, name, work):
        if name not in self._kept:
            self._kept[name] = work()
        return self._kept[name]

    def verts(self):
        """(corners per face, the vertices of all faces in one row)"""
        return self._once('verts', self.fn.getVertices)

    def points(self):
        return self._once('points', lambda: [(p.x, p.y, p.z) for p in self.fn.getPoints()])

    def near(self):
        """Closer than this is the same place."""
        def work():
            sides = [max(axis) - min(axis) for axis in zip(*self.points())]
            return max(SAME * max(sides), 1e-12)
        return self._once('near', work)

    def edges(self):
        """(edges with one face, edges without a length, the longest length)"""
        def work():
            it, near = om.MItMeshEdge(self.fn.dagPath()), self.near()
            on_border, length = it.onBoundary, it.length
            border, short, longest = [], [], 0.0
            for i in _each(it, self.fn.numEdges):
                if on_border():
                    border.append(i)
                size = length()
                if size > longest:
                    longest = size
                if size < near:
                    short.append(i)
            return border, short, longest
        return self._once('edges', work)

    def border(self):
        """The vertices of the open edges."""
        return self._once('border', lambda: set(v for e in self.edges()[0] for v in self.fn.getEdgeVertices(e)))

    def faces(self):
        """(concave faces, faces without an area)"""
        def work():
            it, near, longest = om.MItMeshPolygon(self.fn.dagPath()), self.near(), self.edges()[2]
            convex, area, counts = it.isConvex, it.getArea, self.verts()[0]
            concave, flat = [], []
            for i in _each(it, self.fn.numPolygons):
                size = area()
                if size <= near * counts[i] * longest and size <= near * self._around(i):
                    flat.append(i)
                elif counts[i] > 3 and not convex():
                    concave.append(i)
            return concave, flat
        return self._once('faces', work)

    def _around(self, face):
        pts, ids = self.points(), self.fn.getPolygonVertices(face)
        return sum(_apart(pts[a], pts[b]) for a, b in zip(ids, list(ids[1:]) + [ids[0]]))

    def bad_edges(self):
        return self._once('bad', lambda: self.info(nonManifoldEdges=True))

    def info(self, **what):
        """polyInfo, as names with the full path."""
        return [self.path + name[name.rindex('.'):] for name in cmds.polyInfo(self.path, **what) or []]


def _apart(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _ids(names):
    """['x.e[0:2]', 'x.e[7]'] -> [0, 1, 2, 7]"""
    out = []
    for name in names:
        a, _, b = name[name.rindex('[') + 1:-1].partition(':')
        out += range(int(a), int(b or a) + 1)
    return out


# ---------------------------------------------------------------- the checks: mesh -> (count, names)

def _nonmanifold(mesh):
    edges, doubles = mesh.bad_edges(), mesh.info(laminaFaces=True)
    points = [] if edges else mesh.info(nonManifoldVertices=True)       # with bad edges: only their ends
    names = edges + doubles + points
    return len(_ids(names)), names


def same_place(mesh):
    """Vertices that share their place with another one. The space is cut into cells; a point near the wall of its cell
    is in the next one too, so 2 points that belong together always meet in a cell."""
    near = mesh.near()
    size = near * 32
    pts, cells = mesh.points(), {}
    for i, p in enumerate(pts):
        spans = [(int(floor((x - near) / size)), int(floor((x + near) / size))) for x in p]
        for a in set(spans[0]):
            for b in set(spans[1]):
                for c in set(spans[2]):
                    cells.setdefault((a, b, c), []).append(i)
    found = set()
    for cell in cells.values():
        if len(cell) > 1:
            firsts = []
            for i in cell:
                twin = next((j for j in firsts if _apart(pts[i], pts[j]) <= near), None)
                if twin is None:
                    firsts.append(i)
                else:
                    found.update((i, twin))
    return found


def _unwelded(mesh):
    found = same_place(mesh)
    return len(found), parts_of(mesh.path, 'vtx', found)


def _zeroarea(mesh):
    found = mesh.faces()[1]
    return len(found), parts_of(mesh.path, 'f', found)


def _zeroedge(mesh):
    found = mesh.edges()[1]
    return len(found), parts_of(mesh.path, 'e', found)


def _loose(mesh):
    used, border, pts = Counter(mesh.verts()[1]), mesh.border(), mesh.points()
    found = [i for i in range(mesh.fn.numVertices) if i not in used]
    it = om.MItMeshVertex(mesh.fn.dagPath())
    for i, faces in used.items():
        if faces != (1 if i in border else 2):      # more than 2 edges meet here
            continue
        it.setIndex(i)
        ends = it.getConnectedVertices()
        if len(ends) == 2:
            a, b = (om.MVector(*pts[e]) - om.MVector(*pts[i]) for e in ends)
            if a.length() * b.length() and a.normal() * b.normal() < -STRAIGHT:
                found.append(i)
    return len(found), parts_of(mesh.path, 'vtx', found)


def _part_of_vertex(mesh):
    """A list: vertex -> a number that is the same for the whole connected part."""
    top = list(range(mesh.fn.numVertices))

    def root(i):
        while top[i] != i:
            top[i] = top[top[i]]
            i = top[i]
        return i
    counts, ids = mesh.verts()
    ids, at = list(ids), 0
    for n in counts:
        first = root(ids[at])
        for k in range(at + 1, at + n):
            other = top[ids[k]]
            if other != first:
                top[root(other)] = first
        at += n
    return [root(i) for i in range(len(top))]


def _looks_in(mesh, it, vertex):
    """The point furthest in +X: the faces around it, weighted by their corner there, look to +X on a part that is right."""
    pts, total = mesh.points(), 0.0
    here = om.MVector(*pts[vertex])
    it.setIndex(vertex)
    for face in it.getConnectedFaces():
        ids = list(mesh.fn.getPolygonVertices(face))
        k = ids.index(vertex)
        a, b = (om.MVector(*pts[ids[j % len(ids)]]) - here for j in (k + 1, k - 1))
        if a.length() * b.length():
            angle = acos(max(-1.0, min(1.0, a.normal() * b.normal())))
            total += mesh.fn.getPolygonNormal(face).x * angle
    return total < -1e-4


def _insideout(mesh):
    counts, ids = mesh.verts()
    if len(mesh.edges()[0]) == mesh.fn.numEdges:        # only single faces
        return 0, []
    single = cmds.polyEvaluate(mesh.path, shell=True) == 1
    part = [0] * mesh.fn.numVertices if single else _part_of_vertex(mesh)
    odd = (v for e in _ids(mesh.bad_edges()) for v in mesh.fn.getEdgeVertices(e))
    skipped = set(part[v] for v in mesh.border()) | set(part[v] for v in odd)
    pts, far = mesh.points(), {}
    for i in set(ids):
        p = part[i]
        if p not in skipped and (p not in far or pts[i][0] > pts[far[p]][0]):
            far[p] = i
    it = om.MItMeshVertex(mesh.fn.dagPath())
    bad = set(p for p, i in far.items() if _looks_in(mesh, it, i))
    if not bad:
        return 0, []
    faces, at = [], 0
    for f, n in enumerate(counts):
        if part[ids[at]] in bad:
            faces.append(f)
        at += n
    return len(bad), parts_of(mesh.path, 'f', faces)


def _ngon(mesh):
    found = [i for i, n in enumerate(mesh.verts()[0]) if n > 4]
    return len(found), parts_of(mesh.path, 'f', found)


def _concave(mesh):
    found = mesh.faces()[0]
    return len(found), parts_of(mesh.path, 'f', found)


def _open(mesh):
    found = mesh.edges()[0]
    return len(found), parts_of(mesh.path, 'e', found)


def _locked(mesh):
    locked = mesh.fn.isNormalLocked
    return (1, [parent_of(mesh.path)]) if any(locked(i) for i in range(mesh.fn.numNormals)) else (0, [])


# key: (the check, the word for its count)
RUN = {'nonmanifold': (_nonmanifold, 'spot'), 'unwelded': (_unwelded, 'vertex'), 'zeroarea': (_zeroarea, 'face'),
       'zeroedge': (_zeroedge, 'edge'), 'loose': (_loose, 'vertex'), 'insideout': (_insideout, 'part'),
       'ngon': (_ngon, 'face'), 'concave': (_concave, 'face'), 'open': (_open, 'edge'), 'locked': (_locked, 'mesh')}


def run(keys, scope, step=None):
    """{key: Found, or None when it failed}. step(done, all) after every mesh; it answers True to stop: then {}."""
    totals = dict((k, [0, []]) for k in keys)
    meshes = list(scope.meshes())
    for n, (path, fn) in enumerate(meshes):
        mesh = Mesh(path, fn)
        for k in keys:
            if totals[k] is None:
                continue
            try:
                count, names = RUN[k][0](mesh)
                totals[k][0] += count
                totals[k][1] += names
            except Exception:
                traceback.print_exc()
                totals[k] = None
        if step and step(n + 1, len(meshes)):
            return {}
    return dict((k, t and Found(t[0], RUN[k][1], t[1])) for k, t in totals.items())
