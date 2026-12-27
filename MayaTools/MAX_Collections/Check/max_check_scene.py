# MAX Check - frames Object, Material and Scene. Python 2 and 3 (Maya 2018-2027).
# Object and Material look at the selection (nothing picked: the scene), except Unused; Scene and Unused at the whole scene.
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/Check")
    import max_check as _tool
    _tool.open_check()

import glob
import os
import re
import traceback

import maya.api.OpenMaya as om
import maya.cmds as cmds

from max_check_base import Found, dag_path, parent_of, parts_of, types_of

START_NAME = re.compile(r'^(pasted__.*|(p(Cube|Sphere|Cylinder|Cone|Plane|Torus|Prism|Pyramid|Pipe|Helix|Disc|Solid|Gear|'
                        r'SuperEllipse|SuperShape|SphericalHarmonics|Ultra)|polySurface|polyMsh|group|nurbs\w+|curve|loft\w*|'
                        r'typeMesh|svgMesh|transform|null)\d*)$')
SAME = 1e-5             # x the size of a mesh: 2 meshes closer than this lie on each other
MAX_ATTRS = ('MaxHandle', 'mrFBX')     # attributes with this in their name
TIME_CURVES = ('animCurveTL', 'animCurveTA', 'animCurveTU')
NOT_USERS = ('shadingEngine', 'defaultShaderList', 'nodeGraphEditorInfo', 'materialInfo', 'partition', 'objectSet',
             'displayLayer', 'hyperLayout', 'hyperView', 'dagPose')         # connected to a node, but do not need it


# ---------------------------------------------------------------- Object

def nodes_of(shape):
    """Everything the shape is made from."""
    return [n for n in cmds.listHistory(shape, pruneDagObjects=True) or [] if n != shape]


def history_of(shape):
    """The nodes that count as history. On a skinned / deformed shape only the modeling nodes: the rig is not junk."""
    plug = shape + ('.inMesh' if cmds.nodeType(shape) == 'mesh' else '.create')
    if not cmds.connectionInfo(plug, isDestination=True):
        return []
    nodes = nodes_of(shape)
    kinds = dict((n, types_of(n)) for n in nodes)
    if any('geometryFilter' in k for k in kinds.values()):
        return [n for n in nodes if 'polyBase' in kinds[n]]
    return nodes or [shape]         # made from another shape


def _history(scope):
    found = [s for s in scope.shapes('mesh', 'nurbsSurface', 'nurbsCurve') if history_of(s)]
    return _objects(parent_of(s) for s in found)


def _objects(names, note=''):
    names = sorted(set(names))
    return Found(len(names), 'object', names, note)


def _frozen(scope):
    start = (('.translate', 0.0), ('.rotate', 0.0), ('.scale', 1.0), ('.shear', 0.0))
    return _objects(t for t in scope.transforms()
                    if any(abs(v - want) > 1e-5 for attr, want in start for v in cmds.getAttr(t + attr)[0]))


def _negative(scope):
    return _objects(parent_of(s) for s in scope.shapes('mesh', 'nurbsSurface') if dag_path(s).inclusiveMatrix().det3x3() < 0)


def _samename(scope):
    objects = scope.transforms()
    short = cmds.ls(objects) if objects else []         # the shortest name that is still clear: with a | when it is not alone
    return _objects(cmds.ls([s for s in short if '|' in s], l=True) if any('|' in s for s in short) else [])


def _where(path):
    """Middle and spread of a mesh's points in the world: the same for 2 copies, whatever their point order."""
    pts = om.MFnMesh(dag_path(path)).getPoints(om.MSpace.kWorld)
    rows = list(zip(*[(p.x, p.y, p.z) for p in pts]))
    middle = [sum(r) / len(r) for r in rows]
    spread = [(sum((x - m) ** 2 for x in r) / len(r)) ** 0.5 for r, m in zip(rows, middle)]
    return middle + spread, max(max(r) - min(r) for r in rows)


def _duplicate(scope):
    alike, extra = {}, []
    for path in scope.shapes('mesh'):
        size = cmds.polyEvaluate(path, vertex=True), cmds.polyEvaluate(path, face=True), cmds.polyEvaluate(path, edge=True)
        if size[1] and isinstance(size[1], int):
            alike.setdefault(size, []).append(path)
    for paths in alike.values():
        if len(paths) < 2:
            continue
        kept = []
        for (where, size), path in sorted((_where(p), p) for p in paths):
            near = max(size * SAME, 1e-9)
            twin = False
            for other in reversed(kept):        # sorted by X: only the last ones can be near enough
                if where[0] - other[0] > near:
                    break
                if all(abs(a - b) <= near for a, b in zip(where, other)):
                    twin = True
                    break
            if twin:
                extra.append(parent_of(path))
            else:
                kept.append(where)
    return _objects(extra, 'on top of another one; one of each is left out')


def _instance(scope):
    found = []
    for path in scope.shapes('mesh', 'nurbsSurface', 'nurbsCurve'):
        paths = cmds.ls(path, allPaths=True, l=True)
        if len(paths) > 1:
            found += [parent_of(p) for p in paths]
    return _objects(found)


def _used(node):
    """Something of the scene (a constraint, an expression...) needs this node."""
    others = set(cmds.listConnections(node, s=False, d=True) or []) - set([node])
    return any(cmds.nodeType(o) not in NOT_USERS for o in others)


def _empty(scope):
    found = set()
    for t in sorted(scope.transforms(), key=lambda t: -t.count('|')):       # from the bottom up: a group of empty groups too
        if set(cmds.listRelatives(t, c=True, f=True) or []) <= found and not _used(t):
            found.add(t)
    return Found(len(found), 'group', sorted(found))


def _startname(scope):
    return _objects(t for t in scope.transforms() if START_NAME.match(t.rpartition('|')[2].rpartition(':')[2]))


def _hidden(scope):
    known = {}

    def off(node):
        """The node itself, or something above it, is hidden (also by its layer)."""
        if not node:
            return False
        if node not in known:
            layers = cmds.listConnections(node + '.drawOverride', s=True, d=False, type='displayLayer') or []
            known[node] = (not cmds.getAttr(node + '.visibility') or off(parent_of(node))
                           or any(not cmds.getAttr(l + '.visibility') for l in layers))
        return known[node]
    return _objects(parent_of(s) for s in scope.shapes('mesh', 'nurbsSurface') if off(s))


# ---------------------------------------------------------------- Material

def _shading(path, fn):
    """(names of the shading groups on a mesh, for each face the number of its group or -1)"""
    groups, faces = fn.getConnectedShaders(fn.dagPath().instanceNumber())
    return [om.MFnDependencyNode(g).name() for g in groups], faces


def _defaultmat(scope):
    items, count = [], 0
    for path, fn in scope.meshes():
        groups, faces = _shading(path, fn)
        plain = set(i for i, g in enumerate(groups) if g == 'initialShadingGroup') | set([-1])
        bad = [f for f, g in enumerate(faces) if g in plain]
        if bad:
            count += 1
            items += [parent_of(path)] if len(bad) == len(faces) else parts_of(path, 'f', bad)
    return Found(count, 'mesh', items, 'with lambert1 or no material')


def _texture_nodes(scope):
    kinds = [k for k in ('file', 'aiImage') if k in cmds.allNodeTypes()]
    if scope.whole:
        return cmds.ls(type=kinds) or []
    groups = set(g for path, fn in scope.meshes() for g in _shading(path, fn)[0])
    mats = [n for g in groups for n in cmds.listConnections(g, s=True, d=False) or [] if not cmds.objectType(n, isAType='dagNode')]
    return cmds.ls(cmds.listHistory(mats) or [], type=kinds) if mats else []


def _there(path):
    path = os.path.expandvars(cmds.workspace(expandName=path) or path)
    if '<' in path:         # <UDIM>, <f>...: one of its files is enough
        return bool(glob.glob(re.sub(r'<[^<>]+>', '*', path)))
    return os.path.isfile(path)


def _missing(scope):
    nodes, known, lost = [], {}, set()
    for n in _texture_nodes(scope):
        image = cmds.getAttr(n + ('.fileTextureName' if 'file' in types_of(n) else '.filename'))
        if cmds.attributeQuery('computedFileTextureNamePattern', node=n, exists=True):
            pattern = cmds.getAttr(n + '.computedFileTextureNamePattern') or ''
            image = pattern if '<' in pattern else image
        if not image:
            continue
        if image not in known:
            known[image] = _there(image)
        if not known[image]:
            nodes.append(n)
            lost.add(image)
    return Found(len(lost), 'file', sorted(set(nodes)), ', '.join(sorted(lost)[:3]) + ('...' if len(lost) > 3 else ''))


def _unused(scope):
    own = set(cmds.ls(defaultNodes=True) or []) | set(['lambert1', 'standardSurface1', 'openPBRSurface1', 'particleCloud1'])
    found = []
    for mat in cmds.ls(mat=True) or []:
        if mat in own:
            continue
        users = set(cmds.listConnections(mat, s=False, d=True) or []) - set([mat])
        if not any(cmds.sets(u, q=True) if cmds.nodeType(u) == 'shadingEngine' else cmds.nodeType(u) not in NOT_USERS
                   for u in users):
            found.append(mat)
    return Found(len(found), 'material', found)


# ---------------------------------------------------------------- Scene (always the whole one)

def unknown_plugins():
    return cmds.unknownPlugin(q=True, list=True) or []


def _unknown(scope):
    nodes = cmds.ls(type=('unknown', 'unknownDag', 'unknownTransform')) or []
    plugins = unknown_plugins()
    if not nodes and plugins:
        return Found(len(plugins), 'plug-in', [], ', '.join(plugins[:3]))
    return Found(len(nodes), 'node', nodes, 'needs ' + ', '.join(plugins[:3]) if plugins else '')


def _cameras(scope):
    found = [c for c in cmds.ls(type='camera', l=True) or [] if not cmds.camera(parent_of(c), q=True, startupCamera=True)]
    return Found(len(found), 'camera', sorted(set(parent_of(c) for c in found)))


def namespaces():
    """The scene's own namespaces, the deepest first. Those of references stay out."""
    refs = set()
    for ref in cmds.ls(type='reference') or []:
        try:
            refs.add(cmds.referenceQuery(ref, namespace=True).strip(':'))
        except RuntimeError:        # sharedReferenceNode...
            pass
    names = cmds.namespaceInfo(':', listOnlyNamespaces=True, recurse=True) or []
    mine = [n for n in names if n not in ('UI', 'shared') and not any((n + ':').startswith(r + ':') for r in refs if r)]
    return sorted(mine, key=lambda n: -n.count(':'))


def _namespace(scope):
    found = namespaces()
    nodes = [n for s in found for n in cmds.namespaceInfo(s, listOnlyDependencyNodes=True, dagPath=True) or []]
    return Found(len(found), 'name', nodes, ', '.join(found[:3]))


def _colorset(scope):
    shapes = cmds.ls(type='mesh', ni=True, l=True) or []
    return _objects(parent_of(s) for s in shapes if cmds.polyColorSet(s, q=True, allColorSets=True))


def max_attrs():
    return ['%s.%s' % (node, a) for node in cmds.ls(dag=True, l=True) or [] for a in cmds.listAttr(node, userDefined=True) or []
            if any(m in a for m in MAX_ATTRS)]


def _maxattr(scope):
    return _objects(a.rpartition('.')[0] for a in max_attrs())


def time_curves():
    """{animation curve: the objects it moves}"""
    out = {}
    for curve in cmds.ls(type=TIME_CURVES) or []:
        moved = cmds.listConnections(curve + '.output', s=False, d=True, skipConversionNodes=True, type='transform')
        if moved:
            out[curve] = cmds.ls(moved, l=True)
    return out


def _keys(scope):
    return _objects(o for moved in time_curves().values() for o in moved)


RUN = {'history': _history, 'frozen': _frozen, 'negative': _negative, 'samename': _samename, 'duplicate': _duplicate,
       'instance': _instance, 'empty': _empty, 'startname': _startname, 'hidden': _hidden,
       'missing': _missing, 'unused': _unused, 'defaultmat': _defaultmat,
       'unknown': _unknown, 'cameras': _cameras, 'namespace': _namespace, 'colorset': _colorset, 'maxattr': _maxattr,
       'keys': _keys}


def run(keys, scope, step=None):
    """{key: Found, or None when it failed}. step(done, all) after every check; it answers True to stop: then {}."""
    out = {}
    for n, k in enumerate(keys):
        try:
            out[k] = RUN[k](scope)
        except Exception:
            traceback.print_exc()
            out[k] = None
        if step and step(n + 1, len(keys)):
            return {}
    return out
