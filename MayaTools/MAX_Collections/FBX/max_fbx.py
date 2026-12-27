# MAX FBX: export and import meshes that come back the way they left. Python 2 and 3 (Maya 2018-2027).
# Shelf Max_Model: Export FBX, Import FBX. MAX_Fbx.mel imports this module and calls one function of it.
# Pasted alone in the Script Editor's Python tab and run: asks for a file and exports the selection.
#
# Kept: display 1 / 2 / 3 and its smooth level, quads and n-gons, soft / hard edges, custom normals, instances, the pose
# of skinned / blend shape meshes, place and size in any working unit. Nothing is triangulated.
# Maya's FBX options of the user are put back after every export and import.
#
# Custom normals: the FBX plug-in either locks every normal and spoils the soft / hard edges, or unlocks all of them. So
# the file is read twice: locked, only to note its normals (and removed again), then unlocked, the one that stays. Only
# the normals that differ between the two are custom, and only those are locked again.
from __future__ import division, print_function

import contextlib
import os

import maya.api.OpenMaya as om
import maya.cmds as cmds
import maya.mel as mel

FILE, KEEP = 'MAXFBX_file', 'MAXFBX_keep'       # optionVars: last file of Export to file, Keep custom normals
SAME, EXACT = .02, .001                         # unit normals closer than this are the same: for locking, for hard edges
FILTER = 'FBX (*.fbx)'
QUIET = ('FBXProperty "%s|AdvOptGrp|UI|ShowWarningsManager" -v 0', 'FBXProperty "%s|AdvOptGrp|UI|GenerateLogData" -v 0')
EXPORT = ('FBXExportFileVersion -v FBX201400', 'FBXExportSmoothMesh -v 1', 'FBXExportTriangulate -v 0',
          'FBXExportSmoothingGroups -v 1', 'FBXExportHardEdges -v 0', 'FBXExportInstances -v 1', 'FBXExportSkins -v 1',
          'FBXExportShapes -v 1', 'FBXExportInputConnections -v 0', 'FBXExportReferencedAssetsContent -v 1')
IMPORT = ('FBXImportMode -v add', 'FBXImportSetMayaFrameRate -v 0')


def temp_file():
    """One file for every Maya version: <Documents>/maya/scripts/TempFBX/MayaMAXTemp.fbx"""
    return cmds.internalVar(userAppDir=True) + 'scripts/TempFBX/MayaMAXTemp.fbx'


def _say(text, warn=False):
    if warn:
        cmds.warning('MAX FBX: ' + text)
    else:
        print('MAX FBX: ' + text)
    if not cmds.about(batch=True):
        cmds.inViewMessage(statusMessage=text, position='botCenter', fade=True)


@contextlib.contextmanager
def _settings(way, lines):
    """FBX options of this tool for one export / import, then the user's own again."""
    cmds.loadPlugin('fbxmaya', quiet=True)
    mel.eval('FBXPushSettings')
    try:
        for line in ('FBXReset' + way,) + tuple(q % way for q in QUIET) + tuple(lines):
            mel.eval(line)
        yield
    finally:
        mel.eval('FBXPopSettings')


# ---- export

def _picked():
    """Selected objects, long names; of a picked shape or component: its object."""
    found = []
    for node in cmds.ls(selection=True, objectsOnly=True, long=True, dagObjects=False) or []:
        if cmds.objectType(node, isAType='shape'):
            node = (cmds.listRelatives(node, parent=True, fullPath=True) or [None])[0]
        elif not cmds.objectType(node, isAType='transform'):
            continue
        if node and node not in found:
            found.append(node)
    return found


def _export(path):
    """Selection to path. True when the file is there."""
    objects = _picked()
    if not objects:
        _say('Select what to export first', warn=True)
        return False
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    before = os.path.getmtime(path) if os.path.isfile(path) else None
    selection = om.MGlobal.getActiveSelectionList()
    objects_only = om.MSelectionList()
    for node in objects:
        objects_only.add(node)
    try:
        om.MGlobal.setActiveSelectionList(objects_only)
        with _settings('Export', EXPORT + ('FBXExportUpAxis ' + cmds.upAxis(query=True, axis=True),)):
            mel.eval('FBXExport -f "%s" -s' % path)
    except RuntimeError as error:
        print(error)
    finally:
        om.MGlobal.setActiveSelectionList(selection)
    if not os.path.isfile(path) or os.path.getmtime(path) == before:
        _say('Nothing was written to %s. Is the file open somewhere, or the folder read-only?' % path, warn=True)
        return False
    _say('Exported %d object%s to %s' % (len(objects), 's' * (len(objects) > 1), path))
    return True


def _last_file():
    return cmds.optionVar(query=FILE) if cmds.optionVar(exists=FILE) else ''


def export_temp():
    return _export(temp_file())


def export_file():
    objects = _picked()
    if not objects:
        return _export('')
    folder = os.path.dirname(_last_file())
    if not os.path.isdir(folder):
        folder = cmds.workspace(query=True, rootDirectory=True)
    name = objects[0].split('|')[-1].replace(':', '_') + '.fbx'
    path = cmds.fileDialog2(fileMode=0, fileFilter=FILTER, caption='Export FBX', startingDirectory=folder + '/' + name)
    if path and _export(path[0]):
        cmds.optionVar(stringValue=(FILE, path[0]))


def export_again():
    """To the last file of Export to file, without asking."""
    return _export(_last_file()) if _last_file() else export_file()


def open_folder():
    folder = os.path.dirname(_last_file() or temp_file())
    if os.path.isdir(folder):
        os.startfile(os.path.normpath(folder))
    else:
        _say('The folder is not there yet: %s' % folder, warn=True)


# ---- import

def keeps_normals():
    return not cmds.optionVar(exists=KEEP) or bool(cmds.optionVar(query=KEEP))


def switch_normals():
    cmds.optionVar(intValue=(KEEP, not keeps_normals()))
    _say('Keep custom normals: %s' % ('ON' if keeps_normals() else 'OFF, imported normals are all unlocked'))


def _read(path, unlock):
    """Import the file into a new namespace: next to a group of the same name the plug-in leaves out what is in the group.
    Returns (namespace, UUIDs of the new nodes)."""
    before = set(cmds.ls(uuid=True))
    current = cmds.namespaceInfo(currentNamespace=True, absoluteName=True)
    space = ':' + cmds.namespace(add='MAXFBX#', parent=':').strip(':')
    cmds.namespace(set=space)
    try:
        with _settings('Import', IMPORT + ('FBXImportUnlockNormals -v %d' % unlock,)):
            mel.eval('FBXImport -f "%s"' % path)
    except RuntimeError:
        _drop(space, [])
        raise
    finally:
        cmds.namespace(set=current)
    return space, [i for i in cmds.ls(uuid=True) if i not in before]


def _drop(space, ids):
    """Take a read file out of the scene again."""
    for node in cmds.ls(ids, long=True) if ids else []:
        if cmds.objExists(node):
            try:
                cmds.delete(node)
            except (RuntimeError, ValueError):
                pass                                    # went together with another one
    cmds.namespace(removeNamespace=space, deleteNamespaceContent=True)


def _merge(space):
    """Out of the namespace, those of the file itself (a:b) kept."""
    inside = cmds.namespaceInfo(space, listOnlyNamespaces=True, recurse=True, absoluteName=True) or []
    for name in sorted(inside, key=len):
        if not cmds.namespace(exists=name[len(space):]):
            cmds.namespace(add=name[len(space):])
    for name in sorted(inside, key=len, reverse=True):
        cmds.namespace(moveNamespace=(name, name[len(space):]), force=True)
        cmds.namespace(removeNamespace=name)
    cmds.namespace(removeNamespace=space, mergeNamespaceWithRoot=True)


def _plain_meshes(space, ids):
    """{name in the file: mesh function set} of the new meshes without deformers. On a skinned / blend shape mesh the file
    has no usable custom normals."""
    found = {}
    for shape in cmds.ls(cmds.ls(ids, long=True), type='mesh', noIntermediate=True, long=True) if ids else []:
        if not cmds.listConnections(shape + '.inMesh', source=True, destination=False):
            found[shape.replace(space[1:] + ':', '')] = om.MFnMesh(om.MSelectionList().add(shape).getDagPath(0))
    return found

def _normals(mesh):
    """(points per face, point ids, normal of every face corner)"""
    normals = [tuple(n) for n in mesh.getNormals()]
    counts, corners = mesh.getVertices()
    return list(counts), list(corners), [normals[i] for i in mesh.getNormalIds()[1]]


def _apart(a, b, limit):
    return abs(a[0] - b[0]) > limit or abs(a[1] - b[1]) > limit or abs(a[2] - b[2]) > limit


def _hard_edges(mesh, counts, corners, wanted):
    """Soft / hard as it left. Smoothing groups cannot hold every pattern, the plug-in then makes more edges hard. Such an
    edge has the same normals on both sides in the file although its faces are not flat to each other: soft again."""
    hard = set(i for i in range(mesh.numEdges) if not mesh.isEdgeSmooth(i))
    if not hard:
        return hard
    ends = dict((tuple(sorted(mesh.getEdgeVertices(i))), i) for i in hard)
    sides, start = {}, 0
    for face, count in enumerate(counts):
        for k in range(count):
            a, b = start + k, start + (k + 1) % count
            if corners[a] > corners[b]:
                a, b = b, a
            edge = ends.get((corners[a], corners[b]))
            if edge is not None:
                sides.setdefault(edge, []).append((face, wanted[a], wanted[b]))
        start += count
    extra = []
    for edge, two in sides.items():
        if len(two) == 2:
            (f, a, b), (g, c, d) = two
            if not _apart(a, c, EXACT) and not _apart(b, d, EXACT) \
                    and _apart(mesh.getPolygonNormal(f), mesh.getPolygonNormal(g), EXACT):
                extra.append(edge)
    if extra:
        _smooth(mesh, extra, True)
    return hard.difference(extra)


def _smooth(mesh, edges, soft):
    for edge in edges:
        mesh.setEdgeSmoothing(edge, soft)
    mesh.cleanupEdgeSmoothing()
    mesh.updateSurface()


def _as_in_file(meshes, wanted):
    """Hard edges and custom normals as they are in the file. Number of meshes with custom normals."""
    changed = 0
    for name, mesh in meshes.items():
        counts, corners = [list(x) for x in mesh.getVertices()]
        if name not in wanted or wanted[name][0] != counts or wanted[name][1] != corners:
            continue
        hard = _hard_edges(mesh, counts, corners, wanted[name][2])
        if not keeps_normals():
            continue
        faces = [face for face, count in enumerate(counts) for _ in range(count)]
        custom = [i for i, (a, b) in enumerate(zip(wanted[name][2], _normals(mesh)[2])) if _apart(a, b, SAME)]
        if custom:
            mesh.setFaceVertexNormals([om.MVector(wanted[name][2][i]) for i in custom], [faces[i] for i in custom],
                                      [corners[i] for i in custom])
            made = [i for i in range(mesh.numEdges) if i not in hard and not mesh.isEdgeSmooth(i)]
            if made:                                    # locking a normal makes the edges around it hard
                _smooth(mesh, made, True)
            changed += 1
    return changed

def _import(paths):
    """Add the files to the scene and select what came in."""
    time = dict((k, cmds.playbackOptions(query=True, **{k: True})) for k in ('min', 'max', 'ast', 'aet'))
    before, custom = set(cmds.ls(uuid=True)), 0
    cmds.waitCursor(state=True)
    try:
        for path in paths:
            space, new = _read(path, unlock=False)
            wanted = dict((name, _normals(mesh)) for name, mesh in _plain_meshes(space, new).items())
            _drop(space, new)
            space, new = _read(path, unlock=True)
            custom += _as_in_file(_plain_meshes(space, new), wanted)
            _merge(space)
    except RuntimeError as error:
        print(error)
        _say('Could not read %s' % path, warn=True)
    finally:
        cmds.waitCursor(state=False)
        cmds.playbackOptions(**time)
    ids = [i for i in cmds.ls(uuid=True) if i not in before]    # now: _merge gives the nodes other UUIDs
    nodes = cmds.ls(ids, long=True) if ids else []
    for node in nodes:                      # left on every mesh by the plug-in
        if 'currentUVSet' in (cmds.listAttr(node, userDefined=True) or []):
            cmds.deleteAttr(node, attribute='currentUVSet')
    objects = cmds.ls(nodes, type='transform', long=True) if nodes else []
    top = [o for o in objects if o.rpartition('|')[0] not in objects]
    if not top:
        _say('No object came in', warn=True)
        return []
    cmds.select(top)
    _say('Imported and selected %d object%s%s' % (len(top), 's' * (len(top) > 1),
                                                  ', custom normals kept on %d' % custom if custom else ''))
    return top


def import_temp():
    if os.path.isfile(temp_file()):
        return _import([temp_file()])
    _say('Nothing to import yet: use Export FBX first', warn=True)


def import_file():
    folder = os.path.dirname(_last_file())
    if not os.path.isdir(folder):
        folder = cmds.workspace(query=True, rootDirectory=True)
    paths = cmds.fileDialog2(fileMode=4, fileFilter=FILTER, caption='Import FBX', startingDirectory=folder)
    if paths:
        return _import(paths)


if __name__ == "__main__":
    export_file()
