# MAX Unbevel - width: the bevels under the selected edges, their width live or in one step, down to a sharp corner.
# Where the points go is never worked out here: the button's own code runs on a copy of the mesh and the points it
# moved are read back. The slider moves each point on the line between its place and that corner. Python 2 and 3
# (Maya 2018-2027).
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/Unbevel")
    import max_unbevel as _tool
    _tool.open_unbevel_tool()

import math

import maya.cmds as cmds
import maya.api.OpenMaya as om

ROOM = 0.98         # a border stops at this share of the way to the next point of its side edge
FREE = 2.0          # limit of a border with no edge ahead to stop at
STRAIGHT = 0.05     # radians: an edge this close to the line from the corner goes on along it
FLAT = 0.01         # radians: points this close to one line with their corner are no bevel (edges picked along it)
MERGE = 0.001       # cm: points on one corner are merged


class BevelError(Exception):
    """Cannot be done: shown as a warning, nothing is changed."""


def to_ui(cm):
    return om.MDistance.internalToUI(cm)


def picked_edges():
    """{mesh shape path: [edge ids]} of the selected edges."""
    edges = {}
    for item in cmds.filterExpand(selectionMask=32, fullPath=True, expand=False) or []:
        sel = om.MSelectionList()
        sel.add(item)
        dag, comp = sel.getComponent(0)
        if dag.apiType() != om.MFn.kMesh:
            dag.extendToShape()
        edges.setdefault(dag.fullPathName(), set()).update(om.MFnSingleIndexedComponent(comp).getElements())
    return edges


def picked_count():
    return sum(len(v) for v in picked_edges().values())


def _corners_on_copy(path, ids, move):
    """{vertex: world position the button gives it}: move, the button's code, run on a copy of the mesh. Leaves no
    node, no undo step, the selection and the scene's saved state as they were."""
    transform = cmds.listRelatives(path, parent=True, fullPath=True)[0]
    shapes = cmds.listRelatives(transform, shapes=True, noIntermediate=True, type='mesh', fullPath=True)
    picked, saved = cmds.ls(sl=True, long=True), cmds.file(q=True, modified=True)
    undo, copy = cmds.undoInfo(q=True, state=True), None
    if undo:
        cmds.undoInfo(stateWithoutFlush=False)
    try:
        copy = cmds.ls(cmds.duplicate(transform, returnRootsOnly=True)[0], long=True)[0]
        below = cmds.listRelatives(copy, children=True, type='transform', fullPath=True)
        if below:
            cmds.delete(below)
        shape = cmds.listRelatives(copy, shapes=True, noIntermediate=True, type='mesh', fullPath=True)[shapes.index(path)]
        cmds.select(['%s.e[%d]' % (shape, e) for e in ids], replace=True)
        moved = move(cmds.ls(cmds.filterExpand(sm=32), long=True, flatten=True))
        sel = om.MSelectionList()
        sel.add(shape)
        points = om.MFnMesh(sel.getDagPath(0)).getPoints(om.MSpace.kWorld)
        return dict((v, om.MPoint(points[v])) for v in (int(name[name.rindex('[') + 1:-1]) for name in moved))
    finally:
        if copy and cmds.objExists(copy):
            cmds.delete(copy)
        if picked:
            cmds.select(picked, replace=True)
        else:
            cmds.select(clear=True)
        if undo:
            cmds.undoInfo(stateWithoutFlush=True)
        cmds.file(modified=saved)


class _Run(object):
    """The points that go to one corner. ends: [(border vertex, the next vertex away from the corner)]."""

    def __init__(self, corner, points):
        self.corner, self.points, self.ends = corner, points, []


class _Part(object):
    """The bevels of one mesh."""

    def __init__(self, path, ids, move):
        sel = om.MSelectionList()
        sel.add(path)
        self.path, self.dag = path, sel.getDagPath(0)
        self.fn = om.MFnMesh(self.dag)
        self.pts = self.fn.getPoints(om.MSpace.kWorld)
        self.vit = om.MItMeshVertex(self.dag)
        self.corners = _corners_on_copy(path, ids, move)
        self.runs = self._runs()
        for run in self.runs:
            self._ends(run)
        self._limits()

    def _next(self, v):
        self.vit.setIndex(v)
        return list(self.vit.getConnectedVertices())

    def _runs(self):
        """The moved points joined by edges and going to one place that can be a corner."""
        out, left = [], set(self.corners)
        while left:
            points = [left.pop()]
            for v in points:
                for x in self._next(v):
                    if x in left and (self.corners[x] - self.corners[v]).length() < MERGE:
                        left.discard(x)
                        points.append(x)
            corner = self.corners[points[0]]
            ways = [w for w in (self.pts[v] - corner for v in points) if w.length() > 1e-9]
            if len(ways) < 2 or max(math.sin(ways[0].angle(w)) for w in ways) > FLAT:
                out.append(_Run(corner, points))
        return out

    def _ends(self, run):
        """The edges that run on straight from the corner through a point: a wider bevel slides along them."""
        for v in run.points:
            way = self.pts[v] - run.corner
            if way.length() < 1e-9:
                continue
            ahead = [(way.angle(self.pts[x] - self.pts[v]), x) for x in self._next(v)
                     if x not in run.points and (self.pts[x] - self.pts[v]).length() > 1e-9]
            if ahead and min(ahead)[0] < STRAIGHT:
                run.ends.append((v, min(ahead)[1]))

    def _limits(self):
        """Runs along one bevel (joined by edges) make a group with one limit: how many times its width it can get."""
        of = dict((v, i) for i, r in enumerate(self.runs) for v in r.points)
        top = list(range(len(self.runs)))

        def find(i):
            while top[i] != i:
                top[i] = top[top[i]]
                i = top[i]
            return i
        for v, i in of.items():
            for x in self._next(v):
                j = of.get(x, i)
                if j != i and (v, x) not in self.runs[i].ends and (x, v) not in self.runs[j].ends:
                    top[find(j)] = find(i)
        most, wide = {}, {}
        for i, r in enumerate(self.runs):
            g = find(i)
            wide[g] = max([wide.get(g, 0.0)] + [(self.pts[v] - r.corner).length() for v in r.points])
            for v, far in r.ends:
                now = (self.pts[v] - r.corner).length()
                other = self.runs[of[far]] if of.get(far, i) != i else None
                if other:                   # a bevel on both ends of this side edge
                    room = (other.corner - r.corner).length() / (now + (self.pts[far] - other.corner).length())
                else:
                    room = (self.pts[far] - r.corner).length() / now
                most[g] = min(most.get(g, 1e9), max(1.0, room * ROOM))
        for i, r in enumerate(self.runs):
            r.most, r.wide, r.group = most.get(find(i), FREE), wide[find(i)], find(i)

    def places(self, k):
        """{vertex: world position} with every bevel k times as wide (each up to its own limit)."""
        out = {}
        for r in self.runs:
            for v in r.points:
                out[v] = r.corner + (self.pts[v] - r.corner) * min(k, r.most)
        return out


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


class Bevels(object):
    """The bevels under the selected edges, as one button moves them. move: the button's code (edges in, the names of
    the points it moved to a corner out). Widths: from the corner to the border, scene unit; the widest bevel's."""

    def __init__(self, move):
        picked = picked_edges()
        if not picked:
            raise BevelError('select the edges across the bevel.')
        self.parts = [p for p in (_Part(path, sorted(ids), move) for path, ids in sorted(picked.items())) if p.runs]
        groups = dict(((p.path, r.group), r) for p in self.parts for r in p.runs)
        if not groups:
            raise BevelError('no corner found. Select the edges ACROSS the bevel (every segment).')
        self.count = len(groups)
        self.width = to_ui(max(r.wide for r in groups.values()))
        if self.width < 1e-6:
            raise BevelError('there is no bevel here: the corner is sharp already.')
        self.most = max(r.most for r in groups.values())
        self._groups, self._live = list(groups.values()), None

    def at_max(self, k):
        """How many bevels are at their limit."""
        return sum(1 for r in self._groups if k >= r.most)

    def live(self, k):
        """Show k times the width while dragging; restore takes it back."""
        if self._live is None:
            self._live = [_Live(p.path, p.dag, sorted(p.places(1.0))) for p in self.parts]
        for p, shown in zip(self.parts, self._live):
            inverse = p.dag.inclusiveMatrixInverse()
            shown.show(dict((v, (q - p.pts[v]) * inverse) for v, q in p.places(k).items()))

    def restore(self):
        for shown in self._live or []:
            shown.back()
        self._live = None

    def apply(self, k):
        """k times the width, undoable. 0 is not done here: the button is."""
        self.restore()
        for p in self.parts:
            for v, q in sorted(p.places(k).items()):
                cmds.xform('%s.vtx[%d]' % (p.path, v), worldSpace=True, translation=[to_ui(x) for x in (q.x, q.y, q.z)])
