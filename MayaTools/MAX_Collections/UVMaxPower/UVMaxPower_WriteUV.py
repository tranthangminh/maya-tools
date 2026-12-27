# UV Max Power - writing UVs as one undo step (polyTweakUV on meshes with history, the
# uvMaxPowerSetUVs plugin command on meshes without). Python 2 and 3.
from __future__ import division, print_function

if __name__ == "__main__":
    # Run on its own (pasted in the Script Editor's Python tab): put MAX_Collections on sys.path
    # (UVMaxPower is a package there), then load the whole tool and open it (UVMaxPowerLib.mel).
    # Imported as a module: skipped.
    import sys as _sys
    import maya.mel as _mel
    _root = _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections"
    if _root not in _sys.path:
        _sys.path.append(_root)
    _mel.eval('source "' + _root + '/UVMaxPower/UVMaxPowerLib.mel"')


import maya.cmds as cmds
import maya.api.OpenMaya as om

from UVMaxPower.UVMaxPower_Shells import _dag


def _write(newpos):
    """Write {(mesh, uv): (u, v)} as one undo step."""
    new_uvs = {}   # {mesh: {uv: (u, v)}}
    for (mesh, uv), p in newpos.items():
        new_uvs.setdefault(mesh, {})[uv] = p
    apply_uvs(new_uvs)


# ---------------------------------------------------------------- writing UVs (one undo step)
_PENDING = {}   # token -> data for the uvMaxPowerSetUVs plugin command


def _has_history(mesh):
    shape = om.MFnDagNode(_dag(mesh)).fullPathName()
    return bool(cmds.listConnections(shape + ".inMesh", source=True, destination=False))


def _load_command_plugin():
    if cmds.pluginInfo("UVMaxPower_SetUVsPlugin.py", query=True, loaded=True):
        return
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "UVMaxPower_SetUVsPlugin.py")
    cmds.loadPlugin(path, quiet=True)


RUN_MAX = 20000     # UVs per setAttr call


def _tweaks(node):
    """{uv: (u, v)} offsets already in a polyTweakUV (read through the API: one getAttr per UV
    took most of the time on dense meshes; reading does not need undo)."""
    sel = om.MSelectionList()
    sel.add(node)
    plug = om.MFnDependencyNode(sel.getDependNode(0)).findPlug("uvTweak", False)
    out = {}
    for i in plug.getExistingArrayAttributeIndices():
        e = plug.elementByLogicalIndex(i)
        out[i] = (e.child(0).asFloat(), e.child(1).asFloat())
    return out


def _runs(ids):
    """[(first, last)] of runs of consecutive ids (sorted), at most RUN_MAX long: one setAttr
    with a range (uvTweak[a:b]) per run instead of one per UV, still one undo step."""
    out = []
    for i in ids:
        if out and i == out[-1][1] + 1 and i - out[-1][0] < RUN_MAX:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [tuple(r) for r in out]


def _source(plug):
    return (cmds.listConnections(plug, source=True, destination=False, plugs=True) or [""])[0]


def _tweak_node(shape, uv_set):
    """The polyTweakUV whose offsets reach the shape: right above it, or further up below nodes that
    leave the UVs alone (pins, Soften Edge, materials per face, deformers). Maya puts a UV edit in
    that one instead of making a new node on top. "" = not found on the way up."""
    plug = _source(shape + ".inMesh")
    for _step in range(500):
        if not plug:
            break
        node, _dot, attr = plug.partition(".")
        kind = cmds.nodeType(node)
        if kind == "polyTweakUV":
            if (cmds.getAttr(node + ".uvSetName") or uv_set) == uv_set:
                return node
        if kind == "mesh":
            plug = _source(node + ".inMesh")
            continue
        if cmds.objectType(node, isAType="geometryFilter"):          # a deformer: outputGeometry[n]
            name = "input[%s].inputGeometry" % (attr[attr.rfind("[") + 1:-1] if attr.endswith("]") else "0")
        else:
            name = "inputPolymesh" if cmds.attributeQuery("inputPolymesh", node=node, exists=True) else "inputGeometry"
            if not cmds.attributeQuery(name, node=node, exists=True):
                break
        plug = _source("%s.%s" % (node, name))
    return ""


def _own_tweak_node(shape, uv_set):
    """A new polyTweakUV between the shape and what feeds it."""
    feed = _source(shape + ".inMesh")
    node = cmds.createNode("polyTweakUV", skipSelect=True)
    cmds.setAttr(node + ".uvSetName", uv_set, type="string")
    cmds.connectAttr(feed, node + ".inputPolymesh")
    cmds.connectAttr(node + ".output", shape + ".inMesh", force=True)
    return node


def _set_tweaks(node, table, now):
    """Add (wanted place - place now) of each UV to the offsets of the node."""
    have = _tweaks(node)
    for a, b in _runs(sorted(table)):
        vals = []
        for uv in range(a, b + 1):
            tu, tv = have.get(uv, (0.0, 0.0))
            vals += [tu + table[uv][0] - now[0][uv], tv + table[uv][1] - now[1][uv]]
        cmds.setAttr("%s.uvTweak[%d:%d]" % (node, a, b), *vals)
    return have


def _landed(mesh, uv_set, table):
    """True when the UVs of the mesh, worked out from its history, are where the table says."""
    us, vs = om.MFnMesh(_dag(mesh)).getUVs(uv_set)
    return all(abs(us[i] - u) < 1e-4 * max(1.0, abs(u)) and abs(vs[i] - v) < 1e-4 * max(1.0, abs(v))
               for i, (u, v) in table.items())


def _write_history(mesh, table):
    """UVs of a mesh with history, as offsets in a polyTweakUV: they are part of the history, so they
    stay when it is worked out again or the file is reopened (UVs set on the shape are lost)."""
    fn = om.MFnMesh(_dag(mesh))
    shape, uv_set = fn.fullPathName(), fn.currentUVSetName()
    now = fn.getUVs(uv_set)
    # A zero move makes Maya add a polyTweakUV, or reuse the one it already has
    cmds.polyEditUV("%s.map[%d]" % (mesh, next(iter(table))), u=0, v=0, relative=True)
    node = _tweak_node(shape, uv_set)
    if node:
        have = _set_tweaks(node, table, now)
        if _landed(mesh, uv_set, table):
            return
        for uv in table:                      # a node on the way changed the UVs: take it back
            cmds.setAttr("%s.uvTweak[%d]" % (node, uv), *have.get(uv, (0.0, 0.0)))
    _set_tweaks(_own_tweak_node(shape, uv_set), table, om.MFnMesh(_dag(mesh)).getUVs(uv_set))
    if not _landed(mesh, uv_set, table):
        cmds.warning("UV Max Power: some UVs of %s could not be written." % mesh)


def apply_uvs(new_uvs, name="UV Max Power layout"):
    """Write {mesh: {uv: (u, v)}} as ONE undo step (named name), without growing the history per
    cluster:
    - mesh with history: offsets in one polyTweakUV node (_write_history).
    - mesh without history: the uvMaxPowerSetUVs plugin command (MFnMesh.setUVs + undo)."""
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        for mesh, table in new_uvs.items():
            if not table:
                continue
            if _has_history(mesh):
                _write_history(mesh, table)
                continue
            _load_command_plugin()
            token = "t%d" % len(_PENDING)
            _PENDING[token] = (om.MFnDagNode(_dag(mesh)).fullPathName(), table)
            cmds.uvMaxPowerSetUVs(token)
    finally:
        cmds.undoInfo(closeChunk=True)
