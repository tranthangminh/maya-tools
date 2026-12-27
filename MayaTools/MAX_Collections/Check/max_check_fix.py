# MAX Check - the Fix buttons and the frame View and Tools. Python 2 and 3 (Maya 2018-2027).
# A Fix works on what its check finds in the same scope. What Maya refuses (a reference, a locked or driven channel) stays
# as it is: the check runs again after the Fix and shows what is left. max_check.py puts each Fix in one undo step.
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/Check")
    import max_check as _tool
    _tool.open_check()

import os
import sys

import maya.api.OpenMaya as om
import maya.cmds as cmds
import maya.mel as mel

import max_check_mesh
import max_check_scene
from max_check_base import Scope, dag_path, parent_of, parts_of, types_of

FCC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'FCC')     # its Reset normals is used here
HAS_FCC = os.path.isfile(os.path.join(FCC, 'max_fcc.py'))
SCANNER = ('MayaScanner.py', 'MayaScannerCB.py')        # Autodesk's Maya Security Tools
# model panel: how it looked before Show Flipped Faces. Kept when the module is reloaded
FLIPPED = globals().get('FLIPPED', {})


def _try(work, *args, **more):
    """One object Maya refuses must not stop the others."""
    try:
        return work(*args, **more)
    except RuntimeError:
        return None


# ---------------------------------------------------------------- Mesh

def _edit(path, work):
    """Change a mesh; a mesh without history stays without history."""
    had = max_check_scene.history_of(path) or cmds.connectionInfo(path + '.inMesh', isDestination=True)
    _try(work)
    if not had:
        cmds.delete(path, constructionHistory=True)


def _meshes(scope):
    for path, fn in list(scope.meshes()):
        yield max_check_mesh.Mesh(path, fn)


def _merge(mesh, verts):
    if verts:
        far = om.MDistance.internalToUI(mesh.near() * 2)
        _edit(mesh.path, lambda: cmds.polyMergeVertex(parts_of(mesh.path, 'vtx', verts), distance=far,
                                                      alwaysMergeTwoVertices=True, worldSpace=False))


def _fix_unwelded(scope):
    """Only points on open edges: closed parts that touch are not grown together."""
    for mesh in _meshes(scope):
        _merge(mesh, max_check_mesh.same_place(mesh) & mesh.border())


def _fix_zeroedge(scope):
    for mesh in _meshes(scope):
        _merge(mesh, set(v for e in mesh.edges()[1] for v in mesh.fn.getEdgeVertices(e)))


def _fix_loose(scope):
    for mesh in _meshes(scope):
        names = max_check_mesh.RUN['loose'][0](mesh)[1]
        if names:
            _edit(mesh.path, lambda: cmds.delete(names))


def _fix_insideout(scope):
    for mesh in _meshes(scope):
        names = max_check_mesh.RUN['insideout'][0](mesh)[1]
        if names:
            _edit(mesh.path, lambda: cmds.polyNormal(names, normalMode=0, userNormalMode=1))


def _fix_locked(scope):
    """The edges that look hard stay hard, the others are soft."""
    if FCC not in sys.path:
        sys.path.append(FCC)
    sys.modules.pop('max_fcc', None)            # an older one may still be loaded after an update
    import max_fcc
    for mesh in _meshes(scope):
        _try(max_fcc.reset_normals, mesh.path)


# ---------------------------------------------------------------- Object

def _fix_history(scope):
    for shape in scope.shapes('mesh', 'nurbsSurface', 'nurbsCurve'):
        if not max_check_scene.history_of(shape):
            continue
        if any('geometryFilter' in types_of(n) for n in max_check_scene.nodes_of(shape)):
            _try(cmds.bakePartialHistory, shape, prePostDeformers=True)     # the skin and the other deformers stay
        else:
            _try(cmds.delete, shape, constructionHistory=True)


def _single(path):
    return len(cmds.ls(path, allPaths=True)) == 1


def _fix_frozen(scope):
    for obj in max_check_scene.RUN['frozen'](scope).items:      # sorted: a group before what is in it
        if _single(obj):
            _try(cmds.makeIdentity, obj, apply=True, translate=True, rotate=True, scale=True, normal=False, preserveNormals=True)


def _fix_negative(scope):
    """The minus can be on a group above."""
    chain = set()
    for obj in max_check_scene.RUN['negative'](scope).items:
        while obj:
            if om.MFnTransform(dag_path(obj)).transformation().asMatrix().det3x3() < 0:
                chain.add(obj)
            obj = parent_of(obj)
    for obj in sorted(chain):
        if _single(obj):
            _try(cmds.makeIdentity, obj, apply=True, translate=False, rotate=False, scale=True, normal=False, preserveNormals=True)


def _shared(path):
    """The highest node on this path that has more than one parent, or None."""
    names = path.split('|')
    for n in range(2, len(names) + 1):
        node = '|'.join(names[:n])
        if len(cmds.listRelatives(node, allParents=True, f=True) or []) > 1:
            return node
    return None


def _split(node, parent):
    """Give this parent a copy of its own of a child it shares. The parent itself stays, so its name and place do too.
    (Maya's ConvertInstanceToObject loses an object when the instance is a group.)"""
    short = node.rpartition('|')[2]
    here = parent + '|' + short
    if cmds.objectType(node, isAType='transform'):
        copy = cmds.ls(cmds.duplicate(here)[0], l=True)[0]
        cmds.parent(here, removeObject=True)
    else:
        holder = cmds.ls(cmds.duplicate(parent)[0], l=True)[0]
        shape = cmds.listRelatives(holder, s=True, ni=True, f=True)[0]
        copy = cmds.ls(shape, uuid=True)[0]
        cmds.parent(shape, parent, shape=True, relative=True)
        cmds.delete(holder)
        cmds.parent(here, removeObject=True, shape=True)
        copy = cmds.ls(copy, l=True)[0]
    cmds.rename(copy, short)


def _fix_instance(scope):
    for path in scope.shapes('mesh', 'nurbsSurface', 'nurbsCurve'):
        node = _shared(path) if cmds.objExists(path) else None
        while node:
            for parent in cmds.listRelatives(node, allParents=True, f=True)[1:]:
                _split(node, parent)
            node = _shared(path)


def _delete(names):
    for name in names:
        if cmds.objExists(name):
            _try(cmds.delete, name)


def _fix_empty(scope):
    _delete(max_check_scene.RUN['empty'](scope).items)


# ---------------------------------------------------------------- Material, Scene

def _fix_unused(scope):
    mel.eval('MLdeleteUnused')


def _fix_unknown(scope):
    for node in max_check_scene.RUN['unknown'](scope).items :
        if cmds.objExists(node):
            _try(cmds.lockNode, node, lock=False)
            _try(cmds.delete, node)
    for plugin in max_check_scene.unknown_plugins():
        _try(cmds.unknownPlugin, plugin, remove=True)


def _fix_cameras(scope):
    _delete(max_check_scene.RUN['cameras'](scope).items)


def _fix_namespace(scope):
    cmds.namespace(set=':')
    for name in max_check_scene.namespaces():
        _try(cmds.namespace, removeNamespace=':' + name, mergeNamespaceWithRoot=True)


def _fix_colorset(scope):
    for obj in max_check_scene.RUN['colorset'](scope).items:
        for shape in cmds.listRelatives(obj, s=True, ni=True, f=True, type='mesh') or []:
            for name in cmds.polyColorSet(shape, q=True, allColorSets=True) or []:
                _edit(shape, lambda: cmds.polyColorSet(shape, delete=True, colorSet=name))


def _fix_maxattr(scope):
    for attr in max_check_scene.max_attrs():
        if cmds.objExists(attr):
            _try(cmds.setAttr, attr, lock=False)
            _try(cmds.deleteAttr, attr)


def _fix_keys(scope):
    _delete(max_check_scene.time_curves())


RUN = {'unwelded': _fix_unwelded, 'zeroedge': _fix_zeroedge, 'loose': _fix_loose, 'insideout': _fix_insideout,
       'history': _fix_history, 'frozen': _fix_frozen, 'negative': _fix_negative, 'instance': _fix_instance, 'empty': _fix_empty,
       'unused': _fix_unused, 'unknown': _fix_unknown, 'cameras': _fix_cameras, 'namespace': _fix_namespace,
       'colorset': _fix_colorset, 'maxattr': _fix_maxattr, 'keys': _fix_keys}
if HAS_FCC:
    RUN['locked'] = _fix_locked
# asked before the Fix: these throw away work that may be wanted
ASK = {'cameras': 'Delete these cameras?', 'keys': 'Delete the animation of these objects? They stay where they are now.',
       'unknown': 'Delete these nodes? If you still need them, load their plug-in instead.'}


# ---------------------------------------------------------------- View and Tools

def flipped():
    """Show Flipped Faces on / off, in every view: plain grey, and black where a face is seen from behind. Only the views
    change, nothing in the scene. Returns True while it is on."""
    if FLIPPED:
        for panel, before in FLIPPED.items():
            if cmds.modelEditor(panel, exists=True):
                cmds.modelEditor(panel, e=True, **before)
        FLIPPED.clear()
        return False
    look = {'twoSidedLighting': False, 'useDefaultMaterial': True, 'displayAppearance': 'smoothShaded', 'displayLights': 'default'}
    for panel in cmds.getPanel(type='modelPanel') or []:
        FLIPPED[panel] = dict((flag, cmds.modelEditor(panel, q=True, **{flag: True})) for flag in look)
        cmds.modelEditor(panel, e=True, **look)
    return bool(FLIPPED)


def single_sided():
    """Double Sided off on the picked meshes (nothing picked: all). Returns how many changed."""
    done = 0
    for path, _ in Scope().meshes():
        if cmds.getAttr(path + '.doubleSided') and _try(cmds.setAttr, path + '.doubleSided', False) is None:
            done += not cmds.getAttr(path + '.doubleSided')
    return done


def scan():
    """Autodesk's virus scan of the open scene. False: Maya Security Tools are not installed."""
    if not mel.eval('exists ScanSceneNow'):
        for plugin in SCANNER:
            _try(cmds.loadPlugin, plugin, quiet=True)
    if not mel.eval('exists ScanSceneNow'):
        return False
    mel.eval('ScanSceneNow')
    return True
