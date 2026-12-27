# UV Max Power - Unwrap tab, Align: the selected shells lined up on the box of the selection: left,
# right, top, bottom, middle across, middle up, both middles. Moved only, like Maya's Align Shells.
# Only the selected shells, each on its own: groups, pins and stacks play no part (25/12).
# UV vertices that are only a part of their shell: Maya's own alignUV (the MEL side runs it).
# Python 2 and 3.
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

import maya.api.OpenMaya as om

from UVMaxPower.UVMaxPower_Shells import _dag, _plural, uv_shells
from UVMaxPower.UVMaxPower_Blocks import move_blocks, picked_blocks

WHERE = {"minU": "left", "maxU": "right", "minV": "bottom", "maxV": "top", "avgU": "middle of U",
         "avgV": "middle of V", "center": "centre",
         # corners (13/12): 2 edges at once, one key = both moves in one step
         "minU maxV": "top left", "maxU maxV": "top right", "minU minV": "bottom left", "maxU minV": "bottom right"}


def _loose_uvs():
    """True when edges / vertices are selected, or UVs that are only a part of their shell (a whole
    shell picked as UV vertices is a shell)."""
    sel = om.MGlobal.getActiveSelectionList()
    for i in range(sel.length()):
        try:
            dag, comp = sel.getComponent(i)
        except (RuntimeError, TypeError):
            continue
        if comp.isNull():
            continue
        if comp.apiType() in (om.MFn.kMeshEdgeComponent, om.MFn.kMeshVertComponent):
            return True
        if comp.apiType() != om.MFn.kMeshMapComponent:
            continue
        ids = set(om.MFnSingleIndexedComponent(comp).getElements())
        fn = om.MFnMesh(_dag(dag.fullPathName()))
        _n, shell_of = uv_shells(fn, fn.currentUVSetName())
        want = set(shell_of[u] for u in ids)
        if any(s in want and u not in ids for u, s in enumerate(shell_of)):
            return True
    return False


def align_blocks(action, shell_mode=False):
    """Align the selected shells (action: a key of WHERE; a corner is 2 edges, "minU maxV"...). shell_mode: the UV Shell component mode is
    on (whole shells for sure). Returns a message, or 'UVS' when single UVs are selected."""
    if not shell_mode and _loose_uvs():
        return "UVS"
    data, blocks, _held = picked_blocks(stacks=False)
    if len(blocks) < 2:
        return "Select 2 or more UV shells (or meshes) to align."
    boxes = [s.bbox for (s,) in blocks]
    u0, v0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    u1, v1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    moves = []
    edges = action.split()
    for block, (a0, b0, a1, b1) in zip(blocks, boxes):
        du = dv = 0.0
        if "minU" in edges:
            du = u0 - a0
        elif "maxU" in edges:
            du = u1 - a1
        if "minV" in edges:
            dv = v0 - b0
        elif "maxV" in edges:
            dv = v1 - b1
        if action in ("avgU", "center"):
            du = (u0 + u1 - a0 - a1) / 2.0
        if action in ("avgV", "center"):
            dv = (v0 + v1 - b0 - b1) / 2.0
        moves.append((block, du, dv))
    move_blocks(moves, data)
    return "Align: %s, %s." % (_plural(len(blocks), "shell"), WHERE[action])
