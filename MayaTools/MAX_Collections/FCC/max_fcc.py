# MAX FCC: clean a mesh by rebuilding it. Maya makes the geometry again from scratch, the object stays the same one.
# Python 2 and 3 (Maya 2018-2027).
# MAX Collections button (Model > Modify Object): MAX_RunPythonModuleCMD imports this module and calls open_fcc().
# Pasted alone in the Script Editor's Python tab and run: the window opens too.
#
# Goes away: history, junk shapes left under the object, point tweaks (baked in), loose points.
# Stays: name, transform, pivot, parent, children, layers, sets, attributes, materials, UV sets, normals, colours, instances.
# Skipped and named in the message: skinned / blend shape meshes, references, locked and empty meshes.
#
# How: a polyUnite node with this mesh as its only input gives the new geometry on a temporary mesh. It is compared with
# the old one before the object is touched, then goes into the object's own shape. Nothing is moved, renamed or parented.
# Flatten by UV (MAX_Collections/FlattenUV) uses shapes_of, check, members_of, parts_of, owners_of, swap_geometry,
# picked_ids, token from here.
# MAX Check (MAX_Collections/Check) uses reset_normals. Normal to Hard / Soft (MAX_Collections/NormalToEdges) uses
# shapes_of, check, mesh_fn, owners_of, reset_normals.
from __future__ import division, print_function

import maya.api.OpenMaya as om
import maya.cmds as cmds
import maya.mel as mel
import maya.OpenMayaUI as omui

try:
    from PySide6 import QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    try:
        from PySide2 import QtWidgets
        from shiboken2 import wrapInstance
    except ImportError:         # no Qt: the window keeps the height Maya gives it
        QtWidgets = None

WINDOW = 'MAXFCCWindow'
# (optionVar, on by default, label, tooltip) of the settings
KEEP, LOOSE, NORMALS = 'MAXFCC_keep', 'MAXFCC_loose', 'MAXFCC_normals'
OPTIONS = ((KEEP, 1, 'Keep transform and pivot', 'Off: also freezes the object and puts its pivot at the origin'),
           (LOOSE, 1, 'Remove loose points', 'Points that belong to no face'),
           (NORMALS, 0, 'Reset normals (soft / hard kept)', 'Unlocks locked normals. Edges that look hard stay hard'))
PRODUCTS = 'tranthangminh.github.io/products'
ORANGE, YELLOW, PLAIN = (0.859, 0.580, 0.337), (0.749, 0.698, 0.227), (0.365, 0.365, 0.365)
HEADER, DARK = (0.391, 0.336, 0.287), (0.216, 0.216, 0.216)
ROW = 16                    # height of a line of text
NOTHING = 'select one or more mesh objects, or a group.'
LETTERS = 44                # that fit on one line of the window
# the Info button: (heading, its lines). Short lines, so nothing is cut off
INFO = (('', ('Rebuilds a mesh from scratch, inside the', 'same object. For a mesh that acts strange:', 'errors, heavy history, a bad import.')),
        ('Removed', ('History, junk shapes, leftover point moves,', 'loose points')),
        ('Kept', ('Name, transform, pivot, parent, children,', 'layers, sets, materials, UVs, normals,', 'vertex colours')),
        ('Skipped, with the reason', ('Skinned or blend shape meshes, references,', 'locked or empty meshes')),
        ('', ('One Ctrl+Z brings everything back.',)))
RIGS = ('skinCluster', 'blendShape')
IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
PROGRESS_FROM = 50          # meshes: from here on a progress window, Esc stops
SAME_COS = 0.99985          # normals within 1 degree look the same


class Skip(Exception):
    """This mesh is left as it was, the text says why."""


def _on(name):
    default = [o[1] for o in OPTIONS if o[0] == name][0]
    return bool(cmds.optionVar(q=name) if cmds.optionVar(exists=name) else default)


def mesh_fn(shape):
    names = om.MSelectionList()
    names.add(shape)
    return om.MFnMesh(names.getDagPath(0))


def _runs(ids):
    """[1, 2, 3, 7] -> [(1, 3), (7, 7)]"""
    out = []
    for i in sorted(ids):
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def parts_of(shape, kind, ids):
    return ['%s.%s[%d:%d]' % (shape, kind, a, b) for a, b in _runs(ids)]


def owners_of(shape):
    """The objects that show this shape: one, or every instance."""
    return [path.rpartition('|')[0] for path in cmds.ls(shape, allPaths=True, l=True)]


# ---------------------------------------------------------------- which meshes

def shapes_of(nodes):
    """The meshes of these objects, each once (instances share one). A group gives every mesh inside."""
    found, seen = [], set()
    for node in nodes:
        if cmds.objectType(node, isAType='mesh'):
            shapes = [node]
        elif cmds.objectType(node, isAType='transform'):
            shapes = (cmds.listRelatives(node, s=True, f=True, ni=True, type='mesh')
                      or cmds.listRelatives(node, ad=True, f=True, ni=True, type='mesh') or [])
        else:
            continue
        for shape in shapes:
            key = cmds.ls(shape, uuid=True)[0]
            if key not in seen and not cmds.getAttr(shape + '.intermediateObject'):
                seen.add(key)
                found.append(shape)
    return found


def picked_ids():
    """The picked meshes as a set of ids, for a count on every click: two questions to Maya, not some per mesh."""
    shapes = cmds.ls(sl=True, o=True, dag=True, ni=True, type='mesh', l=True)       # with uuid=True here Maya still gives names
    return set(cmds.ls(shapes, uuid=True)) if shapes else set()


def check(shape, rigs=True):
    """rigs=False: a skinned / blend shape mesh is fine too."""
    if cmds.referenceQuery(shape, isNodeReferenced=True):
        raise Skip('reference')
    if cmds.lockNode(shape, q=True, lock=True)[0]:
        raise Skip('locked')
    if rigs and any(cmds.nodeType(n) in RIGS for n in cmds.listHistory(shape, pdo=True) or []):
        raise Skip('skinned / blend shape')
    if cmds.polyEvaluate(shape, face=True) in (0, None) or not cmds.polyEvaluate(shape, vertex=True):
        raise Skip('empty')


# ---------------------------------------------------------------- the rebuild

def _state(shape):
    """Everything that must be the same after the rebuild."""
    fn = mesh_fn(shape)
    yield cmds.polyEvaluate(shape, triangle=True)       # a filled hole shows here
    yield [(p.x, p.y, p.z) for p in fn.getPoints()]
    yield [list(a) for a in fn.getVertices()]
    yield [(n.x, n.y, n.z) for n in fn.getNormals()]
    names = fn.getUVSetNames()
    yield list(names)
    for name in names:
        us, vs = fn.getUVs(name)
        counts, ids = fn.getAssignedUVs(name)
        yield list(counts), [(us[i], vs[i]) for i in ids]
    yield list(fn.getColorSetNames())


def _same_edges(a, b):
    """Same edges, same soft / hard. Not on an open border: the flag means nothing there and Maya changes it."""
    a, b = mesh_fn(a), mesh_fn(b)
    if a.numEdges != b.numEdges:
        return False
    border = om.MItMeshEdge(a.dagPath())
    for e in range(a.numEdges):
        if tuple(a.getEdgeVertices(e)) != tuple(b.getEdgeVertices(e)):
            return False
        if a.isEdgeSmooth(e) != b.isEdgeSmooth(e):
            border.setIndex(e)
            if not border.onBoundary():
                return False
    return True


def _same(a, b):
    state = _state(b)
    return all(x == next(state) for x in _state(a)) and _same_edges(a, b)


def _evaluate(shape):
    cmds.polyEvaluate(shape, vertex=True)
    cmds.getAttr(shape + '.boundingBoxMin')


def _rebuilt(shape, holder):
    """A new mesh under holder with the geometry of shape as it looks now."""
    new = cmds.ls(cmds.createNode('mesh', parent=holder, skipSelect=True), l=True)[0]
    for i, name in enumerate(mesh_fn(shape).getUVSetNames()):       # else Redo adds an empty map1
        cmds.setAttr('%s.uvSet[%d].uvSetName' % (new, i), name, type='string')
    unite = cmds.createNode('polyUnite', skipSelect=True)
    try:
        cmds.setAttr(unite + '.inputMat[0]', IDENTITY, type='matrix')       # without it the result is empty
        cmds.connectAttr(shape + '.outMesh', unite + '.inputPoly[0]')
        cmds.connectAttr(unite + '.output', new + '.inMesh')
        _evaluate(new)
        if not _same(shape, new):           # polyUnite changed something: a plain copy still drops the history
            cmds.connectAttr(shape + '.outMesh', new + '.inMesh', force=True)
            _evaluate(new)
            if not _same(shape, new):
                raise Skip('could not be rebuilt')
        cmds.delete(new, constructionHistory=True)
    finally:
        if cmds.objExists(unite):
            cmds.delete(unite)
    return new


def members_of(shape):
    """{set: the faces, edges, points of this shape in it}, materials included."""
    names = set(cmds.ls(shape, allPaths=True, l=True) + owners_of(shape))
    out = {}
    for s in set(cmds.listConnections(shape, s=False, d=True, type='objectSet') or []):
        parts = [m for m in cmds.ls(cmds.sets(s, q=True) or [], l=True) if '.' in m and m.split('.')[0] in names]
        if parts:
            out[s] = parts
    return out


def _clear_tweaks(shape):
    """Moved points that Maya keeps apart from the geometry. Some can be left from points the mesh no longer has: there
    setAttr on pnts[i] writes to the last vertex instead, so those are cleared axis by axis."""
    count = mesh_fn(shape).numVertices
    ids = cmds.getAttr(shape + '.pnts', multiIndices=True) or []
    for a, b in _runs(i for i in ids if i < count):
        cmds.setAttr('%s.pnts[%d:%d]' % (shape, a, b), *[0.0] * (3 * (b - a + 1)))
    for i in ids:
        if i >= count:
            for axis in 'xyz':
                cmds.setAttr('%s.pnts[%d].pnt%s' % (shape, i, axis), 0.0)


def swap_geometry(shape, new, before, after):
    """Put the geometry of the mesh new into shape, history gone. before: members_of(shape), after: the same sets with
    the parts of the new geometry. One undo step is the caller's."""
    cmds.delete(shape, constructionHistory=True)
    _clear_tweaks(shape)
    members = before
    try:
        for s, parts in before.items():         # else the new geometry loses them, or keeps the old groupId nodes
            cmds.sets(parts, remove=s)
        cmds.connectAttr(new + '.outMesh', shape + '.inMesh', force=True)
        members = after
        _evaluate(shape)
    finally:                                    # also when a step fails: the mesh keeps its materials and sets
        cmds.delete(shape, constructionHistory=True)
        for s, parts in members.items():
            cmds.sets(parts, e=True, **{'forceElement' if cmds.nodeType(s) == 'shadingEngine' else 'addElement': s})


def _hidden(shape):
    """The hidden mesh shapes under the same object."""
    found = {}
    for obj in owners_of(shape):
        for s in cmds.listRelatives(obj, s=True, f=True, type='mesh') or []:
            if cmds.getAttr(s + '.intermediateObject'):
                found[cmds.ls(s, uuid=True)[0]] = s
    return list(found.values())


def _in_use(shape):
    return any(cmds.nodeType(n) != 'shadingEngine' for n in cmds.listConnections(shape, s=False, d=True) or [])


def _remove_loose(shape):
    fn = mesh_fn(shape)
    loose = set(range(fn.numVertices)) - set(fn.getVertices()[1])
    if loose:
        cmds.delete(parts_of(shape, 'vtx', loose))
        cmds.delete(shape, constructionHistory=True)
    return len(loose)


def reset_normals(shape):
    """Unlock the normals. Hard edges are read from how the mesh looks: an imported mesh often has them only in its normals.
    A mesh with history or a skin keeps it. -> how many edges are hard, None: no locked normals, left alone."""
    fn = mesh_fn(shape)
    if not any(fn.isNormalLocked(i) for i in range(fn.numNormals)):
        return None
    normals = [om.MVector(n).normal() for n in fn.getNormals()]
    counts, verts = fn.getVertices()
    ids = fn.getNormalIds()[1]
    edges = dict((tuple(sorted(fn.getEdgeVertices(e))), e) for e in range(fn.numEdges))
    first, hard, start = {}, set(), 0
    for count in counts:
        for k in range(count):
            a, b = start + k, start + (k + 1) % count
            if verts[a] > verts[b]:
                a, b = b, a
            edge = edges.get((verts[a], verts[b]))
            here = normals[ids[a]], normals[ids[b]]
            if edge is None:                # the seam of a hole
                continue
            there = first.setdefault(edge, here)
            if here[0] * there[0] < SAME_COS or here[1] * there[1] < SAME_COS:
                hard.add(edge)
        start += count
    history = cmds.connectionInfo(shape + '.inMesh', isDestination=True)
    cmds.polyNormalPerVertex(shape, unFreezeNormal=True)
    cmds.polySoftEdge(shape, angle=180, constructionHistory=True)
    if hard:
        cmds.polySoftEdge(parts_of(shape, 'e', hard), angle=0, constructionHistory=True)
    if not history:
        cmds.delete(shape, constructionHistory=True)
    return len(hard)


def _freeze(shape):
    """False: Maya does not freeze it (an instance, locked or animated channels)."""
    obj = owners_of(shape)[0]
    try:
        cmds.makeIdentity(obj, apply=True, t=True, r=True, s=True, n=False, pn=True)
    except RuntimeError:
        return False
    if any(abs(a - b) > 1e-6 for a, b in zip(cmds.xform(obj, q=True, os=True, m=True), IDENTITY)):
        return False
    cmds.xform(obj, ws=True, pivots=(0, 0, 0))
    return True


def _clean(shape):
    """-> (junk shapes removed, loose points removed, objects not frozen)"""
    check(shape)
    hidden, members = len(_hidden(shape)), members_of(shape)
    holder = cmds.ls(cmds.createNode('transform', name='MAXFCC_tmp', skipSelect=True), l=True)[0]
    try:
        swap_geometry(shape, _rebuilt(shape, holder), members, members)
    finally:
        if cmds.objExists(holder):
            cmds.delete(holder)
    junk = [s for s in _hidden(shape) if not _in_use(s)]
    if junk:
        cmds.delete(junk)
    loose = _remove_loose(shape) if _on(LOOSE) else 0
    if _on(NORMALS):
        reset_normals(shape)
    frozen = _on(KEEP) or _freeze(shape)
    return hidden - len(_hidden(shape)), loose, int(not frozen)


# ---------------------------------------------------------------- the Clean buttons

def _say(done, junk, loose, unfrozen, skipped, stopped):
    result, names = ['%d mesh%s cleaned' % (done, '' if done == 1 else 'es')], []
    if junk:
        result.append('junk shapes removed: %d' % junk)
    if loose:
        result.append('loose points removed: %d' % loose)
    if unfrozen:
        result.append('not frozen (instance, locked or animated): %d' % unfrozen)
    text = 'FCC: ' + ', '.join(result)
    if stopped:
        text += '. Stopped, %d left' % stopped
        result.append('stopped, %d left' % stopped)
    if skipped:
        names = ['%s (%s)' % s for s in skipped[:5]] + (['%d more' % (len(skipped) - 5)] if len(skipped) > 5 else [])
        text += '. Skipped: ' + ', '.join(names)
        cmds.warning(text)
    else:
        om.MGlobal.displayInfo(text)
    if not cmds.about(batch=True):
        cmds.inViewMessage(assistMessage=text, position='topCenter', fade=True)
    _show_result(result, names)
    return text


def _clean_all(shapes):
    if not shapes:
        cmds.warning('FCC: ' + NOTHING)
        _show_result([], [NOTHING.capitalize()])
        return
    picked = cmds.ls(sl=True, l=True)
    owners = cmds.ls(sl=True, o=True, l=True)
    done = junk = loose = unfrozen = stopped = 0
    skipped = []
    bar = len(shapes) >= PROGRESS_FROM and not cmds.about(batch=True)
    cmds.undoInfo(openChunk=True, chunkName='FCC')
    try:
        if bar:
            cmds.progressWindow(title='FCC', status='Cleaning meshes, Esc stops', maxValue=len(shapes), isInterruptable=True)
        for i, shape in enumerate(shapes):
            if bar:
                if cmds.progressWindow(q=True, isCancelled=True):
                    stopped = len(shapes) - i
                    break
                cmds.progressWindow(e=True, progress=i)
            try:
                j, p, f = _clean(shape)
                done, junk, loose, unfrozen = done + 1, junk + j, loose + p, unfrozen + f
            except (Skip, RuntimeError, ValueError) as error:
                skipped.append((cmds.ls(owners_of(shape)[0])[0], str(error).strip().split('\n')[-1]))
        if picked:
            cmds.select(owners if loose else picked, r=True)        # point numbers change when loose points go
        else:
            cmds.select(cl=True)
    finally:
        if bar:
            cmds.progressWindow(endProgress=True)
        cmds.undoInfo(closeChunk=True)
    return _say(done, junk, loose, unfrozen, skipped, stopped)


def run():
    """Clean the selected meshes (objects, groups, or any part of a mesh)."""
    return _clean_all(shapes_of(cmds.ls(sl=True, o=True, l=True) or []))


def run_scene():
    shapes = shapes_of(cmds.ls(type='mesh', l=True, ni=True) or [])
    if shapes and cmds.confirmDialog(title='FCC', message='Clean every mesh in the scene? (%d)' % len(shapes),
                                     button=['Clean', 'Cancel'], defaultButton='Clean', cancelButton='Cancel',
                                     dismissString='Cancel') != 'Clean':
        return
    return _clean_all(shapes)


# ---------------------------------------------------------------- the window

def token(name, fallback):
    """A MAX Collections theme colour, or the same colour without MAX Collections."""
    try:
        mel.eval('if (!`exists MAX_ThemeInitCMD`) source "%sscripts/MayaTools/MAX_Collections/MAX_Collections_Theme.mel";'
                 % cmds.internalVar(userAppDir=True))
        mel.eval('MAX_ThemeInitCMD();')
        v = mel.eval('global float $gMAX_%s[]; $tmp_maxfcc = $gMAX_%s;' % (name, name))
        if v and len(v) == 3:
            return tuple(v)
    except Exception:
        pass
    return fallback


def _hex(color):
    return '#%02x%02x%02x' % tuple(int(c * 255 + 0.5) for c in color)


def _show_result(result, skipped):
    """The last result stays in the window, one thing per line: what was done, then the skipped meshes."""
    if not cmds.window(WINDOW, exists=True):
        return
    yellow = _hex(token('cYellow', YELLOW))
    lines = [s[0].upper() + s[1:] for s in result]
    skipped = (['Skipped:'] if result and skipped else []) + skipped
    rows = sum(1 + len(s) // LETTERS for s in lines + skipped)          # a long name takes two
    lines += ['<span style="color:%s">%s</span>' % (yellow, s) for s in skipped]
    cmds.text('MAXFCC_result', e=True, l='<br>'.join(lines), h=8 + ROW * rows, manage=True)
    _fit()


def _fit():
    """The window as tall as what it shows now: Maya does not always follow a part that opens or closes."""
    def go():
        found = omui.MQtUtil.findWindow(WINDOW) if QtWidgets and cmds.window(WINDOW, exists=True) else None
        if found:
            box = wrapInstance(int(found), QtWidgets.QWidget)
            box.resize(box.width(), box.sizeHint().height())
    cmds.evalDeferred(go, lowestPriority=True)


def _info(*args):
    """The Info button: open or close the explanation."""
    show = not cmds.frameLayout('MAXFCC_about', q=True, manage=True)
    cmds.frameLayout('MAXFCC_about', e=True, manage=show)
    cmds.button('MAXFCC_infoButton', e=True, bgc=token('cOrange', ORANGE) if show else token('bgControl', PLAIN))
    _fit()


def _info_text(orange):
    """-> (text, its rows)"""
    parts = [(['<b style="color:%s">%s</b>' % (_hex(orange), head)] if head else []) + list(lines) for head, lines in INFO]
    return '<br><br>'.join('<br>'.join(p) for p in parts), sum(len(p) for p in parts) + len(parts) - 1


def _refresh(*args):
    if cmds.window(WINDOW, exists=True):
        n = len(picked_ids())
        cmds.text('MAXFCC_info', e=True, l='%d mesh%s picked' % (n, '' if n == 1 else 'es') if n else 'Select meshes or a group')


def _set(name):
    return lambda value: cmds.optionVar(iv=(name, int(bool(value))))


def open_fcc(*args):
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW, window=True)
    if cmds.windowPref(WINDOW, exists=True):
        cmds.windowPref(WINDOW, remove=True)
    header, orange = token('headerModel', HEADER), token('cOrange', ORANGE)
    cmds.window(WINDOW, title='Force Clean Up by Combine', rtf=True, mnb=False, mxb=False, w=280)
    cmds.columnLayout(adj=True, rs=2)
    form = cmds.formLayout()
    count = cmds.text('MAXFCC_info', l='', al='center', h=22)
    info = cmds.button('MAXFCC_infoButton', l='Info', w=44, h=22, bgc=token('bgControl', PLAIN), c=_info, ann='What this tool does')
    cmds.formLayout(form, e=True, attachForm=[(count, 'left', 48), (count, 'top', 2), (info, 'right', 2), (info, 'top', 2)],
                    attachControl=[(count, 'right', 4, info)])
    cmds.setParent('..')
    cmds.frameLayout('MAXFCC_about', lv=False, bv=False, bgc=DARK, mw=8, mh=6, manage=False)
    text, rows = _info_text(orange)
    cmds.text(l=text, al='left', h=4 + ROW * rows)
    cmds.setParent('..')
    cmds.button('MAXFCC_run', l='Clean', h=36, bgc=orange, c=lambda *a: run(),
                ann='Rebuild the picked meshes, without history and junk. Name, transform, pivot, materials and UVs stay')
    cmds.text('MAXFCC_result', l='', al='center', ww=True, manage=False)

    cmds.frameLayout(l='Settings', bgc=header, mw=6, mh=6)
    cmds.columnLayout(adj=True, rs=2)
    for name, _, label, tip in OPTIONS:
        cmds.checkBox(name + 'Box', l=label, ann=tip, v=_on(name), h=22, cc=_set(name))
    cmds.setParent('..')
    cmds.setParent('..')

    cmds.frameLayout(l='Whole scene', bgc=header, mw=6, mh=6)
    cmds.columnLayout(adj=True)
    cmds.button('MAXFCC_scene', l='Clean every mesh in the scene', h=26, c=lambda *a: run_scene(),
                ann='Hidden ones too. It asks first')
    cmds.setParent('..')
    cmds.setParent('..')

    cmds.text(l='More products: <a href="https://%s" style="color:%s">%s</a>' % (PRODUCTS, _hex(orange), PRODUCTS),
              hl=True, al='center', h=22, ann='Open the website')
    for event in ('SelectionChanged', 'SceneOpened', 'NewSceneOpened', 'Undo', 'Redo'):
        cmds.scriptJob(event=[event, _refresh], parent=WINDOW)
    _refresh()
    cmds.showWindow(WINDOW)


# Pasted in the Script Editor (Python tab) and run: open the window. Imported: nothing runs.
if __name__ == "__main__":
    open_fcc()
