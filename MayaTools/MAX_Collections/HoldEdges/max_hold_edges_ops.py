# MAX Hold Edges - the work: Hold (support edges by a bevel with chamfer off), Set Length (ring edges to
# one length, one side kept) and Set Center (the same from their middle). Python 2 and 3 (Maya 2018-2027), maya.cmds + maya.api.OpenMaya only.
# Lengths: world, read in cm (Maya's internal unit) and shown / typed in the scene unit.
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/HoldEdges")
    import max_hold_edges as _tool
    _tool.open_hold_edges()

import glob
import math
import os
import sys

import maya.cmds as cmds
import maya.api.OpenMaya as om

SAY = 'Hold Edges: '
CLOSE = 3.0         # a side edge shorter than this many widths: the face left beside the hold is thin
SAME_DEG = 2.0      # Set Length, auto side: corners this close in angle cannot tell the sides apart
WIDTHS_MAX = 6      # Hold: pieces with less room get widths of their own, this many at most (a bevel each)
TRY_MAX = 5000      # Hold 4 on more edges than this: not tried in 2 ways first
COUNT_MAX = 20000   # count line, meshes picked: more hard edges than this, no max width (it reads every point)


class HoldError(Exception):
    """Cannot be done: shown as a warning, nothing is changed."""


def to_ui(cm):
    return om.MDistance.internalToUI(cm)


def to_cm(ui):
    return om.MDistance.uiToInternal(ui)


# ------------------------------------------------------------------ the selection
def picked_edges():
    """{mesh shape path: [edge ids]} of the selected edges, and whether anything else is picked.
    Item by item: Maya keeps edges + points of one mesh as ONE item of its active list."""
    edges, other = {}, False
    for item in cmds.ls(sl=True, long=True) or []:
        if '.' not in item:
            other = True
            continue
        try:
            sel = om.MSelectionList()
            sel.add(item)
            dag, comp = sel.getComponent(0)
        except RuntimeError:
            other = True
            continue
        if comp.isNull() or comp.apiType() != om.MFn.kMeshEdgeComponent:
            other = True
            continue
        if dag.apiType() != om.MFn.kMesh:
            dag.extendToShape()
        edges.setdefault(dag.fullPathName(), []).extend(om.MFnSingleIndexedComponent(comp).getElements())
    return dict((k, sorted(set(v))) for k, v in edges.items()), other


class Mesh(object):
    """A mesh with selected edges: world points, edge ends, edges around each vertex (read once)."""

    def __init__(self, path, ids):
        sel = om.MSelectionList()
        sel.add(path)
        self.dag = sel.getDagPath(0)
        self.fn = om.MFnMesh(self.dag)
        self.path, self.ids = path, ids
        self.pts = self.fn.getPoints(om.MSpace.kWorld)
        self._around = {}

    def ends(self, e):
        return self.fn.getEdgeVertices(e)

    def length(self, e):
        a, b = self.ends(e)
        return (self.pts[a] - self.pts[b]).length()

    def around(self, v):
        """Edges that touch vertex v."""
        if v not in self._around:
            it = om.MItMeshVertex(self.dag)
            it.setIndex(v)
            self._around[v] = list(it.getConnectedEdges())
        return self._around[v]

    def angle(self, e):
        """Degrees between the faces of edge e (90 on a border: an open edge is kept like a corner)."""
        it = om.MItMeshEdge(self.dag)
        it.setIndex(e)
        faces = list(it.getConnectedFaces())
        if len(faces) < 2:
            return 90.0
        a, b = [self.fn.getPolygonNormal(f, om.MSpace.kWorld) for f in faces[:2]]
        return math.degrees(a.angle(b))


def picked_meshes():
    """Mesh shape paths of the selected objects (a group: the meshes in it); [] if a component is picked."""
    items = cmds.ls(sl=True, long=True) or []
    if not items or any('.' in i for i in items):
        return []
    found = []
    for o in items:
        if cmds.objectType(o, isAType='mesh'):
            shapes = [o] if not cmds.getAttr(o + '.intermediateObject') else []
        else:
            shapes = cmds.listRelatives(o, allDescendents=True, type='mesh', fullPath=True) or []
            shapes = [s for s in shapes if not cmds.getAttr(s + '.intermediateObject')]
        found += [s for s in shapes if s not in found]
    return found


def hard_edges(path):
    """Hard edges of a mesh, borders left out (Maya keeps every border hard)."""
    sel = om.MSelectionList()
    sel.add(path)
    dag = sel.getDagPath(0)
    fn = om.MFnMesh(dag)
    out = []
    it = om.MItMeshEdge(dag)
    while not it.isDone():
        if not it.onBoundary() and not fn.isEdgeSmooth(it.index()):
            out.append(it.index())
        it.next()
    return out


def hard_meshes():
    """{mesh shape path: [hard edge ids]} of the selected objects (meshes without hard edges: [])."""
    return dict((p, hard_edges(p)) for p in picked_meshes())


def meshes(need='edges', hard=False, bare=None):
    """[Mesh] of the selected edges; anything else picked: an error.
    hard: selected objects instead of edges give the hard edges of their meshes; the meshes without
    any go into the list bare."""
    edges, other = picked_edges()
    if hard and not edges:
        found = hard_meshes()
        if found:
            edges = dict((p, ids) for p, ids in found.items() if ids)
            if not edges:
                raise HoldError('no hard edges on the selected mesh%s (borders are skipped).' % ('' if len(found) == 1 else 'es'))
            if bare is not None:
                bare.extend(sorted(p for p, ids in found.items() if not ids))
            return [Mesh(p, ids) for p, ids in sorted(edges.items())]
    if not edges or other:
        raise HoldError('select edges only (%s).' % need)
    return [Mesh(p, ids) for p, ids in sorted(edges.items())]


def pieces(mesh):
    """Selected edges joined by a point: [[edge ids]] per piece."""
    top = dict((e, e) for e in mesh.ids)

    def find(i):
        while top[i] != i:
            top[i] = top[top[i]]
            i = top[i]
        return i
    by_vertex = {}
    for e in mesh.ids:
        for v in mesh.ends(e):
            if v in by_vertex:
                top[find(e)] = find(by_vertex[v])
            else:
                by_vertex[v] = e
    out = {}
    for e in mesh.ids:
        out.setdefault(find(e), []).append(e)
    return list(out.values())


def _sides(mesh, ids):
    """{edge that leaves these selected ones: its length (cm)}: the room a hold has on each side.
    None leave them (every edge of a box): these edges, a little less, so 2 hold lines never meet."""
    chosen = set(mesh.ids)
    out = {}
    for e in ids:
        for v in mesh.ends(e):
            for s in mesh.around(v):
                if s not in chosen and s not in out:
                    out[s] = mesh.length(s)
    return out or dict((e, 0.95 * mesh.length(e)) for e in ids)


def room():
    """For the count line: ('edges', pieces, edges, half the shortest side edge in cm or None) of the
    selected edges, ('meshes', meshes, hard edges, half...) of the selected objects, or None."""
    edges, other = picked_edges()
    kind = 'edges'
    if not edges:
        edges, kind = hard_meshes(), 'meshes'
        if not edges:
            return None
    elif other:
        return None
    count, total, sides = 0, 0, []
    many = kind == 'meshes' and sum(len(ids) for ids in edges.values()) > COUNT_MAX
    for path, ids in edges.items():
        total += len(ids)
        if not ids or many:
            continue
        m = Mesh(path, ids)
        count += len(pieces(m)) if kind == 'edges' else 0
        sides += _sides(m, ids).values()
    if kind == 'meshes':
        count = len(edges)
    return kind, count, total, (min(sides) / 2.0 if sides else None)


def _odd_faces(path):
    """Faces that are not quads."""
    sel = om.MSelectionList()
    sel.add(path)
    fn = om.MFnMesh(sel.getDagPath(0))
    counts = fn.getVertices()[0]
    return sum(1 for n in counts if n != 4)


# ------------------------------------------------------------------ Hold
def hold(width_ui, support=False):
    """Support edges on both sides of the selected edges, width_ui (scene unit) away; support: 2 more,
    2 widths away. A bevel with chamfer off: the edge itself stays where it is. Selected edges that touch are one
    piece; a piece with a side edge shorter than 2 widths stops at half of it, the others get the full width.
    Meshes picked instead of edges: their hard edges (not borders).
    Returns ({bevel node: the widest it may be, scene unit}, width used in the scene unit, notes, places fixed)."""
    if width_ui <= 0:
        raise HoldError('the width must be more than 0.')
    bare = []
    found = meshes('the edges to hold, or meshes to hold their hard edges', hard=True, bare=bare)
    reach = 2.0 if support else 1.0
    want = to_cm(width_ui) * reach
    rows = [(m, ids, _sides(m, ids)) for m in found for ids in pieces(m)]
    offsets = _offsets(rows, want)
    notes = []
    if bare:
        notes.append('%d mesh%s with no hard edges left as %s: %s' % (
            len(bare), '' if len(bare) == 1 else 'es', 'it was' if len(bare) == 1 else 'they were',
            ', '.join(p.split('|')[-2] if p.count('|') > 1 else p.split('|')[-1] for p in bare[:3]) + (' ...' if len(bare) > 3 else '')))
    cut = [o for o in offsets if o < want - 1e-9]
    if cut:
        name = 'Support' if support else 'Width'
        spans = sorted(set('%.4g' % to_ui(o / reach) for o in (min(cut), max(cut))), key=float)
        if len(cut) == len(rows) and len(spans) == 1:
            short = len(set((m.path, e) for m, ids, sides in rows for e, s in sides.items() if s / 2.0 < want))
            notes.append('%s too wide for %d side edge%s: cut down to %s (half the shortest side edge)' % (
                name, short, '' if short == 1 else 's', spans[0]))
        else:
            notes.append('%s too wide for %d of %d pieces: these stop at %s (half their shortest side edge)' % (
                name, len(cut), len(rows), ' - '.join(spans)))
    close = len(set((m.path, e) for (m, ids, sides), o in zip(rows, offsets) for e, s in sides.items() if 2 * o <= s < CLOSE * o))
    if close:
        notes.append('%d side edge%s leave a thin face next to the hold (an edge loop close by)' % (close, '' if close == 1 else 's'))
    odd = dict((m.path, _odd_faces(m.path)) for m in found)
    lines = dict((id(row), [(m.pts[a], m.pts[b]) for a, b in (m.ends(e) for e in ids)]) for row in rows for m, ids, _ in [row])
    nodes, done, touched = {}, Done(), set()
    for o in sorted(set(offsets), reverse=True):        # one bevel per width
        mine = [row for row, x in zip(rows, offsets) if x == o]
        now = []
        for path in sorted(set(row[0].path for row in mine)):
            here = [row for row in mine if row[0].path == path]
            if path in touched:
                now.append(_find(path, [ab for row in here for ab in lines[id(row)]], o))
            else:
                now.append(Mesh(path, sorted(e for row in here for e in row[1])))
            touched.add(path)
        twice = set(m.path for m in now if support and _better_twice(m, o))
        most = o if o < want - 1e-9 else min([want * 1e6] + [s / 2.0 for row in mine for s in row[2].values()])
        for two in (False, True):
            group = [m for m in now if (m.path in twice) == two]
            if group:
                nodes.update((n, to_ui(most / reach)) for n in _bevel(group, o, support, two, done))
    more = sum(_odd_faces(p) - n for p, n in odd.items())
    if more > 0:
        notes.append('%d new face%s not quads (open ends, corners): look there' % (more, '' if more == 1 else 's'))
    done.select()
    return nodes, to_ui(max(offsets) / reach), notes + done.notes(), done.fixed


def _offsets(rows, want):
    """The bevel offset (cm) of each piece [(mesh, edges, side edges)]: want, or half its shortest side edge.
    At most WIDTHS_MAX different ones: the closest go together, at the smaller."""
    out = [min([want] + [s / 2.0 for s in sides.values()]) for m, ids, sides in rows]
    out = [want if o > want - 1e-9 else o for o in out]
    for m in set(row[0] for row in rows):       # after a bevel the edges are found again by their place
        mine = [i for i, row in enumerate(rows) if row[0] is m]
        if len(set(out[i] for i in mine)) > 1 and _doubled(m):
            least = min(out[i] for i in mine)
            for i in mine:
                out[i] = least
    while True:
        all_ = sorted(set(out))
        near = [(b / a, a, b) for a, b in zip(all_, all_[1:])]
        if not near or (len(all_) <= WIDTHS_MAX and min(near)[0] > 1.01):
            return out
        _, a, b = min(near)
        out = [a if o == b else o for o in out]


def _doubled(mesh):
    """Points of the picked edges that share their place with another point: 2 shells, not merged."""
    held = set(v for e in mesh.ids for v in mesh.ends(e))
    cell = 1e-3
    keys = {}
    for v in held:
        keys.setdefault(tuple(int(round(x / cell)) for x in list(mesh.pts[v])[:3]), []).append(v)
    if any(len(vs) > 1 for vs in keys.values()):
        return True
    return any(v not in held and tuple(int(round(x / cell)) for x in (p.x, p.y, p.z)) in keys for v, p in enumerate(mesh.pts))


def _find(path, lines, offset):
    """Mesh with the edges that lie on these lines [(point, point)] now: a bevel gives them new numbers, and
    another hold line may have cut them in parts."""
    mesh, eps = Mesh(path, []), offset * 1e-3
    grid = {}
    for v, p in enumerate(mesh.pts):
        grid.setdefault((int(math.floor(p.x / eps)), int(math.floor(p.y / eps)), int(math.floor(p.z / eps))), []).append(v)
    found = set()
    for a, b in lines:
        x, y, z = [int(math.floor(c / eps)) for c in (a.x, a.y, a.z)]
        at = [v for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) for v in grid.get((x + i, y + j, z + k), ())
              if (mesh.pts[v] - a).length() <= eps]
        way, long_ = (b - a).normal(), (b - a).length()
        for v in at:
            line, gone = [], 0.0
            while gone < long_ - eps:
                on = []
                for e in mesh.around(v):
                    w = [x for x in mesh.ends(e) if x != v][0]
                    d = mesh.pts[w] - a
                    t = d * way
                    if gone + eps < t <= long_ + eps and (d - way * t).length() <= eps:
                        on.append((t, e, w))
                if not on:
                    break
                gone, e, v = min(on)
                line.append(e)
            if gone >= long_ - eps:
                found.update(line)
                break
        else:
            raise HoldError('an edge was lost after the first bevel: Undo, then hold these edges alone.')
    mesh.ids = sorted(found)
    return mesh


def _bevel(found, offset, support, twice, done):
    """The bevel and its fixes on these Mesh; twice: Hold 4 as 2 bevels, the lines further out first, so
    lines that cross are put right one pair at a time. Returns the bevel nodes."""
    if twice:
        lines = [(m.path, [(m.pts[a], m.pts[b]) for a, b in (m.ends(e) for e in m.ids)]) for m in found]
        nodes = _bevel(found, offset, False, False, done)
        done.bad = []           # looked at again after the second one
        done.fixed += 1         # 2 bevels that build on each other: Last Hold cannot change them
        return nodes + _bevel([_find(path, ab, offset) for path, ab in lines], offset / 2.0, False, False, done)
    cases = [Case(m, [offset / 2.0, offset] if support else [offset]) for m in found]
    edges = ['%s.e[%d]' % (m.path, e) for m in found for e in m.ids]
    nodes = cmds.polyBevel3(edges, offset=to_ui(offset), offsetAsFraction=False, segments=4 if support else 2,
                            chamfer=False, worldSpace=True, fillNgons=True, mergeVertices=True,
                            mergeVertexTolerance=0.0001, smoothingAngle=30, autoFit=True) or []
    run_fixes(cases, done)
    return [n for n in nodes if cmds.objExists(n) and cmds.nodeType(n) == 'polyBevel3']


def _better_twice(mesh, offset):
    """Hold 4 in 2 bevels leaves fewer folded points. Tried on copies, only where an edge is so short that lines
    may cross."""
    if len(mesh.ids) > TRY_MAX or min(mesh.length(e) for e in mesh.ids) >= 2.0 * offset or _doubled(mesh):
        return False
    state = cmds.undoInfo(q=True, state=True)
    if state:
        cmds.undoInfo(stateWithoutFlush=False)
    left, tops = [], []
    try:
        for two in (False, True):
            top = om.MFnTransform()
            tops.append(top.create())
            om.MFnMesh().copy(mesh.fn.object(), tops[-1])
            node = om.MFnDagNode(tops[-1])
            cmds.xform(node.fullPathName(), matrix=[x for x in om.MTransformationMatrix(mesh.dag.inclusiveMatrix()).asMatrix()])
            done = Done()
            _bevel([Mesh(om.MFnDagNode(node.child(0)).fullPathName(), mesh.ids)], offset, not two, two, done)
            left.append(len(done.bad))
            if not left[0]:
                return False
        return left[1] < left[0]
    except (HoldError, RuntimeError):
        return False
    finally:
        cmds.delete([om.MFnDagNode(t).fullPathName() for t in tops])
        if state:
            cmds.undoInfo(stateWithoutFlush=True)


# ------------------------------------------------------------------ fixes after a Hold (the fixes folder)
class Case(object):
    """One mesh of a Hold, for the fixes: as it was before (world points in cm, faces, the held edges as
    point pairs), the widths of its hold lines (cm), and ways to read / move / merge it after."""

    def __init__(self, mesh, widths):
        self.path = mesh.path
        self.before_points = [(p.x, p.y, p.z) for p in mesh.pts]
        self.before_faces = _faces(mesh.fn)
        self.held = set(tuple(sorted(mesh.ends(e))) for e in mesh.ids)
        self.widths = widths

    def read(self):
        """(world points in cm, faces) now."""
        sel = om.MSelectionList()
        sel.add(self.path)
        fn = om.MFnMesh(sel.getDagPath(0))
        return [(p.x, p.y, p.z) for p in fn.getPoints(om.MSpace.kWorld)], _faces(fn)

    def move(self, v, p):
        cmds.move(to_ui(p[0]), to_ui(p[1]), to_ui(p[2]), '%s.vtx[%d]' % (self.path, v), absolute=True, worldSpace=True)

    def merge(self, groups, eps):
        """Merge each group of points (already at one place)."""
        cmds.polyMergeVertex(['%s.vtx[%d]' % (self.path, v) for g in groups for v in g], d=to_ui(eps), worldSpace=True)


def _at(path, places, eps):
    """'mesh.vtx[i]' of the points at these places (cm)."""
    return ['%s.vtx[%d]' % (path, i) for i, q in enumerate(Mesh(path, []).pts)
            if any((q.x - p[0]) ** 2 + (q.y - p[1]) ** 2 + (q.z - p[2]) ** 2 <= eps * eps for p in places)]


def _faces(fn):
    counts, verts = fn.getVertices()
    out, i = [], 0
    for n in counts:
        out.append(list(verts[i:i + n]))
        i += n
    return out


def _fix_dir():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
    except NameError:       # pasted in the Script Editor
        here = cmds.internalVar(userAppDir=True) + 'scripts/MayaTools/MAX_Collections/HoldEdges'
    return os.path.join(here, 'fixes')


def fix_modules():
    """The fixes, read fresh each time (a new file in the fixes folder works without a restart):
    [(file name, module or the error)]."""
    out = []
    for path in sorted(glob.glob(os.path.join(_fix_dir(), 'fix_*.py'))):
        name = os.path.splitext(os.path.basename(path))[0]
        try:
            if sys.version_info[0] < 3:
                import imp
                mod = imp.load_source('max_hold_edges_' + name, path)
            else:
                import importlib.util
                spec = importlib.util.spec_from_file_location('max_hold_edges_' + name, path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            out.append((name, mod))
        except Exception as exc:        # a broken fix never stops the Hold
            out.append((name, exc))
    return out


class Done(object):
    """What the fixes did in one Hold: places put right, points still folded [(mesh path, place in cm, eps)]."""

    def __init__(self):
        self.fixed, self.names, self.skipped, self.places, self.bad = 0, {}, [], [], []

    def notes(self):
        out = self.skipped + ['fixed %d place%s: %s (selected)' % (n, '' if n == 1 else 's', name) for name, n in sorted(self.names.items())]
        if self.bad:
            out.append('%d point%s still look folded (selected): look there' % (len(self.bad), '' if len(self.bad) == 1 else 's'))
        return out

    def select(self):
        """The points at these places now: the next bevel gives them new numbers."""
        show = {}
        for path, p, eps in self.places + self.bad:
            show.setdefault((path, eps), []).append(p)
        names = [x for (path, eps), ps in sorted(show.items()) for x in _at(path, ps, eps)]
        if names:
            cmds.select(names, replace=True)


def run_fixes(cases, done):
    """Each fix on each mesh of a bevel, written into done."""
    for name, mod in fix_modules():
        if isinstance(mod, Exception) or not hasattr(mod, 'fix'):
            done.skipped.append('fix %s skipped (%s)' % (name, mod if isinstance(mod, Exception) else 'no fix()'))
            continue
        for case in cases:
            try:
                places, bad = mod.fix(case)
            except Exception as exc:
                done.skipped.append('fix %s failed on %s (%s)' % (name, case.path.split('|')[-1], exc))
                continue
            eps = max(case.widths) * 1e-3
            if places:
                done.fixed += len(places)
                kind = getattr(mod, 'NAME', name)
                done.names[kind] = done.names.get(kind, 0) + len(places)
                done.places += [(case.path, p, eps) for p in places]
            if bad:
                pts = case.read()[0]
                done.bad += [(case.path, pts[v], eps) for v in bad]


def offset_of(nodes, support=False):
    """The width the last Hold has now (its widest bevel node; undo changes it too), None when they are gone."""
    found = [cmds.getAttr(n + '.offset') for n in nodes if cmds.objExists(n)]
    return max(found) / (2.0 if support else 1.0) if found else None


def set_offset(nodes, width_ui, support=False, undo=True):
    """The slider: the width of the last Hold, live on its bevel nodes {node: the widest it may be}."""
    state = cmds.undoInfo(q=True, state=True)
    if not undo and state:
        cmds.undoInfo(stateWithoutFlush=False)
    try:
        for n, most in nodes.items():
            if cmds.objExists(n):
                cmds.setAttr(n + '.offset', min(width_ui, most) * (2.0 if support else 1.0))
    finally:
        if not undo and state:
            cmds.undoInfo(stateWithoutFlush=True)


# ------------------------------------------------------------------ moving points
def move_points(mesh, places, keep_uvs):
    """The points of a mesh to {point: its place (world, cm)}, undoable. With history, Maya 2018 reads the whole
    mesh again for every move that keeps UVs: there the UVs come from a copy, written in one go."""
    mesh = Mesh(mesh.path, mesh.ids)        # as it is now: another instance of it may have been moved before
    moves = {}              # {(x, y, z) world, scene unit: [points that go that way]}: one move each (slow per call)
    for v, q in places.items():
        d = q - mesh.pts[v]
        if d.length() > 1e-7:
            moves.setdefault(tuple(round(to_ui(x), 7) for x in d), []).append(v)
    source = (cmds.listConnections(mesh.path + '.inMesh', source=True, destination=False) or [None])[0]
    uvs = _kept_uvs(mesh, moves) if keep_uvs and source and len(moves) > 3 else None
    for d, points in sorted(moves.items()):
        cmds.move(d[0], d[1], d[2], ['%s.vtx[%d]' % (mesh.path, v) for v in points], relative=True, worldSpace=True,
                  preserveUV=bool(keep_uvs) and uvs is None)
    todo = sorted((uvs or {}).items())
    if todo:
        i, (u, v) = todo[0]                 # this one makes the polyTweakUV node, or finds it on top
        cmds.polyEditUV('%s.map[%d]' % (mesh.path, i), relative=True, uValue=u, vValue=v)
        node = cmds.listConnections(mesh.path + '.inMesh', source=True, destination=False)[0]
        quick = cmds.nodeType(node) == 'polyTweakUV'
        for i, (u, v) in todo[1:]:
            if quick:
                was = cmds.getAttr('%s.uvTweak[%d]' % (node, i))[0]
                cmds.setAttr('%s.uvTweak[%d]' % (node, i), was[0] + u, was[1] + v)
            else:
                cmds.polyEditUV('%s.map[%d]' % (mesh.path, i), relative=True, uValue=u, vValue=v)


def _kept_uvs(mesh, moves):
    """{UV: how far it goes} when these moves keep the UVs: tried on a copy without history, then deleted."""
    state = cmds.undoInfo(q=True, state=True)
    if state:
        cmds.undoInfo(stateWithoutFlush=False)
    holder = om.MFnTransform()
    top = holder.create()
    try:
        fn = om.MFnMesh()
        fn.copy(mesh.fn.object(), top)
        fn.setCurrentUVSetName(mesh.fn.currentUVSetName())
        name = om.MFnDagNode(top).fullPathName()
        us, vs = fn.getUVs(fn.currentUVSetName())
        inverse = mesh.dag.inclusiveMatrixInverse()
        for d, points in sorted(moves.items()):
            d = om.MVector([to_cm(x) for x in d]) * inverse
            cmds.move(to_ui(d.x), to_ui(d.y), to_ui(d.z), ['%s.vtx[%d]' % (name, v) for v in points], relative=True,
                      objectSpace=True, preserveUV=True)
        new_us, new_vs = om.MFnMesh(om.MFnDagNode(top).child(0)).getUVs(mesh.fn.currentUVSetName())
        return dict((i, (new_us[i] - us[i], new_vs[i] - vs[i])) for i in range(len(us))
                    if abs(new_us[i] - us[i]) + abs(new_vs[i] - vs[i]) > 1e-7)
    finally:
        cmds.delete(om.MFnDagNode(top).fullPathName())
        if state:
            cmds.undoInfo(stateWithoutFlush=True)


# ------------------------------------------------------------------ Set Length
def _join(items, pairs):
    top = dict((i, i) for i in items)

    def find(i):
        while top[i] != i:
            top[i] = top[top[i]]
            i = top[i]
        return i
    for a, b in pairs:
        top[find(a)] = find(b)
    return find


def set_length(width_ui, flip=False, keep_uvs=True):
    """Each selected ring edge to width_ui long, along itself: one end stays, the other moves.
    The ends of the ring edges make 2 sides (rows of points joined by edges). Kept: the side with an
    edge of it picked too (to choose by hand), else the side on the sharper corner; flip: the other one.
    Returns (edges set, notes)."""
    if width_ui <= 0:
        raise HoldError('the length must be more than 0.')
    found = meshes('the ring edges to set, plus an edge of the side to keep if you like')
    want = to_cm(width_ui)
    done, unsure, skipped = 0, 0, 0
    todo = []
    for m in found:
        targets = {}
        todo.append((m, targets))
        degree = {}
        for e in m.ids:
            for v in m.ends(e):
                degree[v] = degree.get(v, 0) + 1
        # an edge both of whose ends touch other picked edges marks the side to keep; the rest are rings
        marks = [e for e in m.ids if all(degree[v] > 1 for v in m.ends(e))] if len(m.ids) > 1 else []
        rings = [e for e in m.ids if e not in marks]
        if not rings:
            rings, marks = marks, []
        ring_set = set(rings)
        ends = set(v for e in rings for v in m.ends(e))
        links = {}                  # edges joining 2 ends: the rows of the 2 sides
        for v in ends:
            for s in m.around(v):
                if s in ring_set:
                    continue
                a, b = m.ends(s)
                if a in ends and b in ends:
                    links[s] = (a, b)
        side = _join(ends, links.values())
        ladder = _join(set(side(v) for v in ends), [(side(a), side(b)) for a, b in (m.ends(e) for e in rings)])
        kept_by_hand = set(side(v) for e in marks for v in m.ends(e) if v in ends)

        def score(s):
            """How sharp the side's row is: the angle of its own edges (the corner edge of a hold: 90,
            the hold edge on a flat face: 0); a side of 1 point: the sharpest edge at it."""
            row = [m.angle(e) for e, (a, b) in links.items() if side(a) == s]
            if row:
                return sum(row) / len(row)
            vs = [v for v in ends if side(v) == s]
            return sum(max([m.angle(x) for x in m.around(v) if x not in ring_set] or [0.0]) for v in vs) / len(vs)
        keep = {}
        for lad in set(ladder(side(v)) for v in ends):
            sides = sorted(set(side(v) for v in ends if ladder(side(v)) == lad))
            hand = [s for s in sides if s in kept_by_hand]
            if hand:
                keep[lad] = hand[0]
                continue
            scores = sorted(((score(s), s) for s in sides), reverse=True)
            if len(scores) > 1 and scores[0][0] - scores[1][0] < SAME_DEG:
                unsure += 1
                scores = sorted(scores, key=lambda x: x[1])
            best, other = scores[0][1], scores[-1][1]
            keep[lad] = other if flip and len(scores) > 1 else best
        for e in rings:
            a, b = m.ends(e)
            if side(a) == side(b):
                skipped += 1
                continue
            stay, go = (a, b) if side(a) == keep[ladder(side(a))] else (b, a)
            d = m.pts[go] - m.pts[stay]
            if d.length() < 1e-9:
                skipped += 1
                continue
            targets.setdefault(go, []).append(m.pts[stay] + d.normal() * want)
            done += 1
    if done:
        for m, targets in todo:             # a point of 2+ ring edges: between
            move_points(m, dict((v, om.MPoint([sum(t[i] for t in ts) / len(ts) for i in range(3)])) for v, ts in targets.items()), keep_uvs)
    notes = []
    if unsure:
        notes.append('%d place%s with no sharper corner on either side: one side kept by guess, use Flip or '
                     'pick an edge of the side to keep' % (unsure, '' if unsure == 1 else 's'))
    if skipped:
        notes.append('%d edge%s left as they were (both ends on one side, or no length)' % (skipped, '' if skipped == 1 else 's'))
    if not done:
        raise HoldError('no ring edge could be set%s.' % (': ' + notes[-1] if notes else ''))
    return done, notes


def _chain(mesh, ids):
    """Points in order along edges that make one open line, or None (a loop, a fork)."""
    links = {}
    for e in ids:
        a, b = mesh.ends(e)
        links.setdefault(a, []).append(b)
        links.setdefault(b, []).append(a)
    tips = sorted(v for v in links if len(links[v]) == 1)
    if len(tips) != 2 or max(len(x) for x in links.values()) > 2:
        return None
    line = [tips[0]]
    while len(line) <= len(ids):
        line.append([v for v in links[line[-1]] if v not in line[-2:-1]][0])
    return line


def set_center(width_ui, keep_uvs=True):
    """Each selected edge to width_ui long, along itself, from its middle: both ends move. Edges joined in a
    line all get that length and the middle of the line stays (its middle point, or its middle edge's middle).
    Returns (edges set, notes)."""
    if width_ui <= 0:
        raise HoldError('the length must be more than 0.')
    found, want = meshes('the edges to set'), to_cm(width_ui)
    done, skipped, todo = 0, 0, []
    for m in found:
        places = {}
        for ids in pieces(m):
            line = _chain(m, ids)
            if line is None or min(m.length(e) for e in ids) < 1e-9:
                skipped += len(ids)
                continue
            ways = [(m.pts[b] - m.pts[a]).normal() for a, b in zip(line, line[1:])]
            half = len(ids) // 2
            if len(ids) % 2:
                mid = m.pts[line[half]] + (m.pts[line[half + 1]] - m.pts[line[half]]) * 0.5
                places[line[half]] = mid - ways[half] * (want / 2.0)
                places[line[half + 1]] = mid + ways[half] * (want / 2.0)
            else:
                places[line[half]] = om.MPoint(m.pts[line[half]])
            for i in range(half - 1, -1, -1):
                places[line[i]] = places[line[i + 1]] - ways[i] * want
            for i in range(half + len(ids) % 2, len(ids)):
                places[line[i + 1]] = places[line[i]] + ways[i] * want
            done += len(ids)
        todo.append((m, places))
    if not done:
        raise HoldError('no edge could be set: they make a loop or a fork, or have no length.')
    for m, places in todo:
        move_points(m, places, keep_uvs)
    return done, ['%d edge%s left as they were (a loop, a fork, or no length)' % (skipped, '' if skipped == 1 else 's')] if skipped else []


def average_length():
    """Average length of the selected edges, scene unit (the Get buttons)."""
    found = meshes('the edges to measure')
    lengths = [m.length(e) for m in found for e in m.ids]
    return to_ui(sum(lengths) / len(lengths))


def smooth_preview():
    """Maya's 1 / 3 keys as one switch on the meshes of the selection: all smooth (3, or 2) -> 1, else all
    to 3. Returns (smooth now, how many meshes)."""
    objs = cmds.ls(sl=True, objectsOnly=True, long=True) or []
    objs += cmds.ls(hilite=True, long=True) or []
    found = []
    for o in objs:
        shapes = [o] if cmds.objectType(o, isAType='mesh') else (cmds.listRelatives(o, shapes=True, type='mesh', fullPath=True, noIntermediate=True) or [])
        found += [s for s in shapes if s not in found]
    if not found:
        raise HoldError('select meshes (or their edges) for Smooth preview.')
    on = not all(cmds.getAttr(s + '.displaySmoothMesh') for s in found)
    cmds.displaySmoothness(found, polygonObject=3 if on else 1)
    return on, len(found)
