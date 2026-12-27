# MAX Flatten by UV: lay a mesh out flat as its UVs, at its real size, with a slider from 3D to flat.
# Python 2 and 3 (Maya 2018-2027).
# MAX Collections button (UV > Tools): MAX_RunPythonModuleCMD imports this module and calls open_flatten_uv().
# Pasted alone in the Script Editor's Python tab and run: the window opens too.
#
# Works on the picked mesh itself, no copy is made and it stays where it is. The object gets a Flatten channel in the
# Channel Box: 0 = the 3D shape, 1 = flat. It works without this tool, can be keyed, and stays in the saved scene.
#
# Flat = the UV Editor seen from the top camera: all the picked meshes lie on one plane, square to the up axis, with one
# scale and one UV origin. The plane is under the picked meshes. Size: their total 3D area = their total flat area.
#
# How: to lie flat a mesh is cut along the borders of its UV shells, so every point has one UV. A blend shape moves each
# point to its UV. Faces without UVs shrink to a point of the plane. Smooth preview (3) is off until Weld: it rounds corners.
# Back to 3D and Weld closes the cuts again: the points of the cuts are kept in a set (<name>_seams), so points that were
# apart before stay apart. Modelling done on the flat mesh folds back with it.
from __future__ import division, print_function

import math
import os
import re
import sys

import maya.api.OpenMaya as om
import maya.cmds as cmds

_FCC = os.path.join(cmds.internalVar(userAppDir=True), 'scripts/MayaTools/MAX_Collections/FCC')
if _FCC not in sys.path:
    sys.path.insert(0, _FCC)
sys.modules.pop('max_fcc', None)          # an older one may still be loaded after an update
import max_fcc as fcc           # which meshes, their sets, putting new geometry into a mesh, theme colours

WINDOW = 'MAXFlattenUVWindow'
ATTR = 'flatten'                                            # the channel on the object
SEAMS = 'maxFlattenSeams'                                   # marks the set with the points of the cuts
SMOOTH = 'maxSmoothPreview'                                 # on the blend shape: the smooth preview of the mesh before
OV_KEYS = 'MAXFU_keys'                                      # optionVar, 0 by default
KEYS = ((1, 0.0), (25, 1.0))                                # frame, Flatten
PRODUCTS = 'tranthangminh.github.io/products'
GREEN, HEADER = (0.373, 0.678, 0.533), (0.294, 0.355, 0.326)       # the UV colour of the theme
NONE = 'no flattened mesh yet, press Flatten first.'
START = {}          # object: its value before the drag


class FlattenError(Exception):
    """Shown to the user as a warning."""


def _ov(name):
    return cmds.optionVar(q=name) if cmds.optionVar(exists=name) else 0


# ---------------------------------------------------------------- which meshes

def _picked():
    """The meshes picked (or a part of them), each once. A group gives every mesh inside."""
    return fcc.shapes_of(cmds.ls(sl=True, o=True, l=True) or [])


def _blends(obj):
    return cmds.listConnections(obj + '.' + ATTR, s=False, type='blendShape') or [] if cmds.attributeQuery(ATTR, node=obj, exists=True) else []


def _flat_owner(shape):
    """The object with the Flatten channel of this mesh, None for a mesh that is not flattened."""
    return next((obj for obj in fcc.owners_of(shape) if _blends(obj)), None)


def _flats():
    """The flattened objects the slider moves: the picked ones, none picked = all of the scene. -> (objects, are they picked)"""
    flats = {}
    for blend in cmds.ls(type='blendShape') or []:
        for obj in cmds.ls(cmds.listConnections(blend + '.weight[0]', d=False, type='transform') or [], l=True):
            if cmds.attributeQuery(ATTR, node=obj, exists=True):
                flats[obj] = set(cmds.ls(cmds.listRelatives(obj, s=True, f=True, ni=True, type='mesh') or [], uuid=True) or [])
    ids = fcc.picked_ids() if flats else set()
    picked = [obj for obj in flats if flats[obj] & ids]
    return sorted(picked or flats), bool(picked)


# ---------------------------------------------------------------- the calculation

def _corners(fn):
    """Per face its [(vertex, UV)], in order. None for a face without UVs."""
    name = fn.currentUVSetName()
    counts, verts = fn.getVertices()
    uv_counts, uvs = fn.getAssignedUVs(name)
    out, v, u = [], 0, 0
    for n, m in zip(counts, uv_counts):
        out.append(list(zip(verts[v:v + n], uvs[u:u + m])) if m == n else None)
        v, u = v + n, u + m
    return out


def _area(points):
    """Of a face with any number of corners, 3D."""
    x = y = z = 0.0
    ox, oy, oz = points[0]
    for (ax, ay, az), (bx, by, bz) in zip(points[1:], points[2:]):
        ax, ay, az, bx, by, bz = ax - ox, ay - oy, az - oz, bx - ox, by - oy, bz - oz
        x, y, z = x + ay * bz - az * by, y + az * bx - ax * bz, z + ax * by - ay * bx
    return math.sqrt(x * x + y * y + z * z) / 2.0


def _lay_out(cuts, z_up):
    """One layout for all these meshes: gives every cut its goal, where each of its points goes (world space, cm)."""
    points = [p for cut in cuts for p in cut.points]
    uvs = [uv for cut in cuts for uv in cut.uv.values()]
    low, high = [[pick(p[i] for p in points) for i in range(3)] for pick in (min, max)]
    mid_u, mid_v = [(min(uv[i] for uv in uvs) + max(uv[i] for uv in uvs)) / 2.0 for i in range(2)]
    size = math.sqrt(sum(cut.solid for cut in cuts) / sum(cut.plane for cut in cuts))
    side, up, sign = (1, 2, 1.0) if z_up else (2, 1, -1.0)         # seen from above V goes up
    for cut in cuts:
        cut.goal = []
        for v in range(len(cut.points)):
            u_, v_ = cut.uv.get(v, (mid_u, mid_v))
            p = [(low[0] + high[0]) / 2.0 + size * (u_ - mid_u), 0.0, 0.0]
            p[side] = (low[side] + high[side]) / 2.0 + sign * size * (v_ - mid_v)
            p[up] = low[up]
            cut.goal.append(p)


# ---------------------------------------------------------------- the cut mesh

class _Cut(object):
    """The mesh as it looks now, every UV shell a piece of its own (a point per UV), as plain numbers.
    Maya's own cut (polySplitEdge) leaves closed seams joined, as around a cylinder or torus."""

    def __init__(self, shape):
        fcc.check(shape)
        names = om.MSelectionList()
        names.add(shape)
        path = names.getDagPath(0)
        self.shape, self.fn, self.world = shape, om.MFnMesh(path), path.inclusiveMatrix()
        fn = self.fn
        if abs(self.world.det4x4()) < 1e-12:
            raise FlattenError('its scale is 0')
        if len(fn.getHoles()):
            raise FlattenError('it has faces with holes, triangulate it first')
        faces = _corners(fn)
        self.bare = len([1 for face in faces if not face])
        if self.bare == len(faces):
            raise FlattenError('it has no UVs')
        self.counts, verts = [list(a) for a in fn.getVertices()]
        index, start = {}, 0
        self.verts, self.corners, self.source = [], [], []      # source: new point -> old point
        for count, face in zip(self.counts, faces):
            face = face or [(v, None) for v in verts[start:start + count]]
            start += count
            new = []
            for corner in face:
                if corner not in index:
                    index[corner] = len(self.source)
                    self.source.append(corner[0])
                new.append(index[corner])
            self.verts += new
            self.corners.append(list(zip(new, [u for _v, u in face])) if face[0][1] is not None else None)
        self.new_points = {}                                    # old point -> its new points
        for new, old in enumerate(self.source):
            self.new_points.setdefault(old, []).append(new)
        self.cut_points = [old for old, many in sorted(self.new_points.items()) if len(many) > 1]

        old_points = fn.getPoints(om.MSpace.kWorld)
        self.points = [(old_points[v].x, old_points[v].y, old_points[v].z) for v in self.source]
        us, vs = fn.getUVs(fn.currentUVSetName())
        self.uv = {}                                            # new point -> its UV
        self.solid = self.plane = 0.0                           # area in 3D (world space), in the UVs
        for face in self.corners:
            if face:
                for v, u in face:
                    self.uv[v] = (us[u], vs[u])
                self.solid += _area([self.points[v] for v, _u in face])
                self.plane += _area([self.uv[v] + (0.0,) for v, _u in face])
        if self.plane < 1e-12:
            raise FlattenError('its UVs have no area')

    def write(self):
        """A new plane with this geometry in object space, at the top of the scene. Undo and Redo work: Maya only has to
        take the plane away and bring it back."""
        fn = self.fn
        old_points = fn.getPoints()
        holder = om.MFnMeshData()               # kept until the end: the data goes away with it
        data = holder.create()
        om.MFnMesh().create([old_points[v] for v in self.source], self.counts, self.verts, parent=data)
        plane = cmds.ls(cmds.polyPlane(name='MAXFU_tmp', sx=1, sy=1, constructionHistory=False)[0], l=True)[0]
        shape = cmds.listRelatives(plane, s=True, f=True)[0]
        out = fcc.mesh_fn(shape)
        out.copyInPlace(data)

        old_edges = dict((tuple(sorted(fn.getEdgeVertices(e))), e) for e in range(fn.numEdges))
        self.new_edges = {}                     # old edge -> its new edges
        for e in range(out.numEdges):
            a, b = out.getEdgeVertices(e)
            self.new_edges.setdefault(old_edges[tuple(sorted((self.source[a], self.source[b])))], []).append(e)
        self._extras(out)
        pairs = [(new, fn.isEdgeSmooth(old)) for old, many in self.new_edges.items() for new in many]      # after the locked normals, they make edges hard
        out.setEdgeSmoothings([p[0] for p in pairs], [p[1] for p in pairs])
        out.cleanupEdgeSmoothing()
        names = fn.getUVSetNames()
        first = out.getUVSetNames()[0]
        for i, name in enumerate(names):
            if i:
                out.createUVSet(name)
            us, vs = fn.getUVs(name)
            out.clearUVs(name if i else first)
            if len(us):
                out.setUVs(us, vs, name if i else first)
                counts, ids = fn.getAssignedUVs(name)
                out.assignUVs(counts, ids, name if i else first)
        out.updateSurface()
        if names[0] != first:
            cmds.polyUVSet(shape, rename=True, uvSet=first, newUVSet=names[0])
            cmds.delete(shape, constructionHistory=True)
        return plane, shape

    def _extras(self, out):
        """Vertex colours, creases, locked normals, invisible faces."""
        fn = self.fn
        for name in fn.getColorSetNames():
            rep = fn.getColorRepresentation(name)
            out.createColorSet(name, fn.isColorClamped(name), rep)
            colors = fn.getColors(name)
            if len(colors):
                out.setColors(colors, name, rep)
                out.assignColors([fn.getColorIndex(f, k, name) for f, n in enumerate(self.counts) for k in range(n)], name)
        for get, put, new in ((fn.getCreaseEdges, out.setCreaseEdges, self.new_edges), (fn.getCreaseVertices, out.setCreaseVertices, self.new_points)):
            try:
                ids, values = get()
            except RuntimeError:                # none
                continue
            pairs = [(n, value) for i, value in zip(ids, values) for n in new.get(i, [])]
            if pairs:
                put([p[0] for p in pairs], [p[1] for p in pairs])
        hidden = fn.getInvisibleFaces()
        if len(hidden):
            out.setInvisibleFaces(hidden)
        locked = [fn.isNormalLocked(i) for i in range(fn.numNormals)]
        if any(locked):
            normals, ids = fn.getNormals(), fn.getNormalIds()[1]
            faces = [f for f, n in enumerate(self.counts) for _k in range(n)]
            keep = [k for k, i in enumerate(ids) if locked[i]]
            out.setFaceVertexNormals([om.MVector(normals[ids[k]]) for k in keep], [faces[k] for k in keep], [self.verts[k] for k in keep])

    def seams(self, shape):
        """[the parts of a set]: the points of the cuts and the soft edges among them. Two points that were in the same
        place before the cut go into different sets, so Weld does not join them."""
        points, rounds, seen = self.fn.getPoints(), [], {}
        for old in self.cut_points:
            place = tuple(round(x, 4) for x in (points[old].x, points[old].y, points[old].z))
            n = seen[place] = seen.get(place, -1) + 1
            if n == len(rounds):
                rounds.append([])
            rounds[n] += self.new_points[old]
        soft = [e for old, many in self.new_edges.items() if len(many) > 1 and self.fn.isEdgeSmooth(old) for e in many]
        out = [fcc.parts_of(shape, 'vtx', ids) for ids in rounds]
        if soft:
            out[0] += fcc.parts_of(shape, 'e', soft)
        return out

    def members(self, before):
        """The same sets with the parts of the cut mesh: faces and UVs keep their numbers, points and edges get new ones."""
        after = {}
        for s, parts in before.items():
            out = []
            for part in cmds.ls(parts, fl=True, l=True):
                node, kind, i = re.match(r'(.+)\.(\w+)\[(\d+)\]', part).groups()
                new = {'vtx': self.new_points, 'e': self.new_edges}.get(kind)
                out += ['%s.%s[%d]' % (node, kind, n) for n in (new.get(int(i), []) if new else [int(i)])]
            if out:
                after[s] = out
        return after


def _make(cut, keys):
    """Flatten the mesh of this cut to its goal."""
    shape = cut.shape
    obj = shape.rpartition('|')[0]
    name = obj.rpartition('|')[2].rpartition(':')[2]
    current = cut.fn.currentUVSetName()
    back = cut.world.inverse()
    channel = obj + '.' + ATTR
    before = fcc.members_of(shape)
    plane, new = cut.write()
    temps = [plane]
    try:
        after = cut.members(before)
        seams = cut.seams(shape)
        temps.append(cmds.ls(cmds.duplicate(plane)[0], l=True)[0])
        fcc.mesh_fn(cmds.listRelatives(temps[1], s=True, f=True)[0]).setPoints([om.MPoint(*p) * back for p in cut.goal])
        if not cmds.listConnections(shape + '.inMesh', s=True, d=False):       # moves nothing: Undo needs the old geometry in a history
            cmds.polyMoveVertex(shape + '.vtx[0]', constructionHistory=True)
        fcc.swap_geometry(shape, new, before, after)
        cmds.polyUVSet(shape, currentUVSet=True, uvSet=current)
        blend = cmds.blendShape(temps[1], shape, origin='local', name=name + '_flatten')[0]
    finally:
        cmds.delete(temps)
    for parts in seams:
        group = cmds.sets(parts, name=name + '_seams')
        cmds.addAttr(group, longName=SEAMS, attributeType='bool', defaultValue=True)
    smooth = cmds.getAttr(shape + '.displaySmoothMesh')
    if smooth and cmds.getAttr(shape + '.displaySmoothMesh', settable=True):
        cmds.addAttr(blend, longName=SMOOTH, attributeType='long', defaultValue=smooth)
        cmds.setAttr(shape + '.displaySmoothMesh', 0)
    if not cmds.attributeQuery(ATTR, node=obj, exists=True):
        cmds.addAttr(obj, longName=ATTR, niceName='Flatten', attributeType='double', min=0, max=1, defaultValue=1, keyable=True)
    if not cmds.listConnections(channel, s=True, d=False):
        cmds.setAttr(channel, 1)
        if keys:
            for frame, value in KEYS:
                cmds.setKeyframe(obj, attribute=ATTR, time=frame, value=value)
    cmds.connectAttr(channel, blend + '.weight[0]')


def flatten(shapes, keys=False):
    """Flatten these meshes together, as one layout. A flat one is laid out again, with the UVs it has now.
    -> (message, is it a warning)"""
    if not shapes:
        raise FlattenError('select one or more meshes with UVs.')
    for obj in set(obj for obj in map(_flat_owner, shapes) if obj):
        _fold(obj)
    cuts, bad = [], []

    def skip(shape, error):
        obj = shape.rpartition('|')[0]
        bad.append('%s (%s)' % (cmds.ls(obj)[0], str(error).strip().split('\n')[-1]))
        if cmds.attributeQuery(ATTR, node=obj, exists=True) and not _blends(obj):
            _remove_channel(obj)
    for shape in shapes:
        try:
            cuts.append(_Cut(shape))
        except (FlattenError, fcc.Skip, RuntimeError) as error:
            skip(shape, error)
    done = 0
    if cuts:
        _lay_out(cuts, cmds.upAxis(q=True, axis=True) == 'z')
    for cut in cuts:
        try:
            _make(cut, keys)
            done += 1
        except (FlattenError, RuntimeError) as error:
            skip(cut.shape, error)
    text = '%d mesh%s flat' % (done, '' if done == 1 else 'es')
    bare = sum(cut.bare for cut in cuts)
    if bare:
        text += '. Faces without UVs, not shown while flat: %d' % bare
    if bad:
        text += '. Skipped: ' + ', '.join(bad[:5]) + (', %d more' % (len(bad) - 5) if len(bad) > 5 else '')
    return text, bool(bare or bad)


def _face_edges(fn):
    """The edge number of every side of every face, in order."""
    edges = dict((tuple(sorted(fn.getEdgeVertices(e))), e) for e in range(fn.numEdges))
    counts, verts = fn.getVertices()
    out, start = [], 0
    for n in counts:
        face = verts[start:start + n]
        out += [edges.get(tuple(sorted((face[k], face[(k + 1) % n])))) for k in range(n)]
        start += n
    return out


def _weld_shape(shape):
    """Close the cuts. Points only join inside their own set, faces keep their order, so soft edges are found again."""
    groups = [s for s in fcc.members_of(shape) if cmds.attributeQuery(SEAMS, node=s, exists=True)]
    box = cmds.exactWorldBoundingBox(shape)
    near = max(b - a for a, b in zip(box[:3], box[3:])) * 1e-5
    soft = set()
    for s in groups:
        for part in cmds.ls(fcc.members_of(shape)[s], fl=True):
            if '.e[' in part:
                soft.add(int(part.rpartition('[')[2][:-1]))
    sides = [k for k, e in enumerate(_face_edges(fcc.mesh_fn(shape))) if e in soft]
    for s in groups:
        points = [part for part in fcc.members_of(shape).get(s, []) if '.vtx[' in part]
        if points:
            cmds.polyMergeVertex(points, distance=near, alwaysMergeTwoVertices=False, constructionHistory=True)
    if sides:
        now = _face_edges(fcc.mesh_fn(shape))
        cmds.polySoftEdge(fcc.parts_of(shape, 'e', set(now[k] for k in sides)), angle=180, constructionHistory=True)
    if not groups:
        cmds.polyMoveVertex(shape + '.vtx[0]', constructionHistory=True)        # moves nothing: Redo needs a step here
    cmds.delete(shape, constructionHistory=True)
    if groups:
        cmds.delete(groups)


def _fold(obj):
    """Back to one whole 3D mesh: the cuts closed, history gone. The Flatten channel stays, with its keys."""
    for blend in _blends(obj):
        cmds.disconnectAttr(obj + '.' + ATTR, blend + '.weight[0]')
        cmds.setAttr(blend + '.weight[0]', 0)
        if cmds.attributeQuery(SMOOTH, node=blend, exists=True):
            cmds.setAttr(cmds.blendShape(blend, q=True, geometry=True)[0] + '.displaySmoothMesh', cmds.getAttr(blend + '.' + SMOOTH))
    for shape in cmds.listRelatives(obj, s=True, f=True, ni=True, type='mesh'):
        _weld_shape(shape)


def _remove_channel(obj):
    keys = cmds.listConnections(obj + '.' + ATTR, s=True, d=False, type='animCurve')
    if keys:
        cmds.delete(keys)
    cmds.deleteAttr(obj, attribute=ATTR)


# ---------------------------------------------------------------- the window

def _say(text, warn=False):
    text = 'Flatten by UV: ' + text
    if warn:
        cmds.warning(text)
    else:
        om.MGlobal.displayInfo(text)
    if not cmds.about(batch=True):
        cmds.inViewMessage(assistMessage=text, position='topCenter', fade=True)


def _step(name, work):
    """One undo step, the selection stays, a FlattenError is shown."""
    before = cmds.ls(sl=True, l=True)
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        text, warn = work()
        if before:
            cmds.select(before, r=True)
        else:
            cmds.select(cl=True)
        _say(text, warn)
        return text
    except FlattenError as error:
        _say(str(error), True)
    finally:
        cmds.undoInfo(closeChunk=True)
        refresh()


def run(*args):
    """The Flatten button, with the window's settings."""
    return _step('Flatten by UV', lambda: flatten(_picked(), bool(_ov(OV_KEYS))))


def weld(*args):
    """Back to 3D and Weld: the picked flattened meshes, or all of the scene when none is picked."""
    def work():
        objs, _ = _flats()
        if not objs:
            raise FlattenError(NONE)
        for obj in objs:
            _fold(obj)
            _remove_channel(obj)
        return '%d mesh%s back to 3D, cuts welded' % (len(objs), '' if len(objs) == 1 else 'es'), False
    return _step('Flatten by UV weld', work)


def _write(values):
    for obj, value in values.items():
        if cmds.objExists(obj):
            cmds.setAttr(obj + '.' + ATTR, value)


def _without_undo(values):
    state = cmds.undoInfo(q=True, state=True)
    if state:
        cmds.undoInfo(stateWithoutFlush=False)
    try:
        _write(values)
    finally:
        if state:
            cmds.undoInfo(stateWithoutFlush=True)


def drag(value):
    if not START:
        START.update((obj, cmds.getAttr(obj + '.' + ATTR)) for obj in _flats()[0])
    _without_undo(dict.fromkeys(START, float(value)))


def drop(value):
    """End of a drag, or 3D / Flat: one undo step from the value before it."""
    goal = dict.fromkeys(START or _flats()[0], float(value))
    if START:
        _without_undo(START)
        START.clear()
    if not goal:
        _say(NONE, True)
        return
    cmds.undoInfo(openChunk=True, chunkName='Flatten by UV slider')
    try:
        _write(goal)
    finally:
        cmds.undoInfo(closeChunk=True)
    refresh()


def refresh(*args):
    if not cmds.window(WINDOW, exists=True):
        return
    picked = fcc.picked_ids()
    flats, chosen = _flats()
    cmds.text('MAXFU_info', e=True, l='%d mesh%s picked' % (len(picked), '' if len(picked) == 1 else 'es') if picked else 'Select meshes with UVs')
    cmds.text('MAXFU_moves', e=True, l=('Moves the picked ones: %d' if chosen else 'Moves all flattened meshes: %d') % len(flats))
    if flats:
        cmds.floatSlider('MAXFU_slider', e=True, v=cmds.getAttr(flats[0] + '.' + ATTR))


def _pair(a, b):
    """Close the formLayout: two buttons share its width."""
    form = cmds.setParent(q=True)
    cmds.formLayout(form, e=True, attachForm=[(a, 'left', 0), (a, 'top', 0), (b, 'right', 0), (b, 'top', 0)],
                    attachPosition=[(a, 'right', 0, 50), (b, 'left', 1, 50)])
    cmds.setParent('..')


def open_flatten_uv(*args):
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW, window=True)
    if cmds.windowPref(WINDOW, exists=True):
        cmds.windowPref(WINDOW, remove=True)
    START.clear()
    header = fcc.token('headerUV', HEADER)
    cmds.window(WINDOW, title='Flatten by UV', rtf=True, mnb=False, mxb=False, w=280)
    cmds.columnLayout(adj=True, rs=2)
    cmds.text('MAXFU_info', l='', al='center', h=22)
    cmds.button('MAXFU_run', l='Flatten', h=36, bgc=fcc.token('cGreen', GREEN), c=run,
                ann='Lay the picked meshes out on one plane as in the UV Editor, seen from the top. Press again after a UV change')

    cmds.frameLayout(l='3D to Flat', bgc=header, mw=6, mh=6)
    cmds.columnLayout(adj=True, rs=3)
    cmds.floatSlider('MAXFU_slider', min=0, max=1, v=1, h=22, dc=drag, cc=drop,
                     ann='Left: the 3D shape. Right: flat. The same as the Flatten channel of the object')
    cmds.formLayout()
    _pair(cmds.button(l='3D', h=24, c=lambda *a: drop(0), ann='Back to the 3D shape'),
          cmds.button(l='Flat', h=24, c=lambda *a: drop(1), ann='Fully flat'))
    cmds.button('MAXFU_weld', l='Back to 3D and Weld', h=26, c=weld,
                ann='Done: the 3D mesh again, the cuts closed, the history and the Flatten channel gone')
    cmds.text('MAXFU_moves', l='', al='center', h=18, ann='The picked flattened meshes, or all of the scene when none is picked')
    cmds.setParent('..')
    cmds.setParent('..')

    cmds.frameLayout(l='Settings', bgc=header, mw=6, mh=6)
    cmds.columnLayout(adj=True, rs=4)
    cmds.checkBox('MAXFU_keys', l='Key on the timeline (frame %d to %d)' % (KEYS[0][0], KEYS[1][0]), v=bool(_ov(OV_KEYS)), h=22,
                  ann='The meshes go from 3D to flat when the timeline plays',
                  cc=lambda v: cmds.optionVar(iv=(OV_KEYS, int(bool(v)))))
    cmds.setParent('..')
    cmds.setParent('..')

    cmds.text(l='More products: <a href="https://%s" style="color:#%02x%02x%02x">%s</a>'
                % ((PRODUCTS,) + tuple(int(c * 255 + 0.5) for c in fcc.token('cGreen', GREEN)) + (PRODUCTS,)),
              hl=True, al='center', h=22, ann='Open the website')
    for event in ('SelectionChanged', 'SceneOpened', 'NewSceneOpened', 'Undo', 'Redo'):
        cmds.scriptJob(event=[event, refresh], parent=WINDOW)
    refresh()
    cmds.showWindow(WINDOW)


# Pasted in the Script Editor (Python tab) and run: open the window. Imported: nothing runs.
if __name__ == "__main__":
    open_flatten_uv()
