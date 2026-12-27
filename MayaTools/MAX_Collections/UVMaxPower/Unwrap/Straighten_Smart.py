# UV Max Power - Unwrap tab, Straighten. Smart Straighten: which Straighten button fits what is selected.
# Python 2 (Maya 2018) and 3. Part of the UVMaxPower package (MAX_Collections/UVMaxPower).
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
from UVMaxPower.UVMaxPower_MeshData import _dag, _picked_uvs, _uv_list
from UVMaxPower.Unwrap.KeepStraight_Straighten import _comps, _full_shells, _read_shells
from UVMaxPower.Unwrap.Straighten_Border import off_border

HOW = "Select whole shells, the 4 corner UVs of each shell, or edges."


# ---------------------------------------------------------------- what is selected
# Each shell touched by itself. "shells": selected whole (all its UVs, or all its faces: Maya's UV Shell
# selection gives the faces), or a mesh; "border": exactly 4 of its UVs, all on its outer border. A shell
# that is neither is skipped. "edges": edges only.
def smart_jobs():
    """What Smart Straighten runs, one line each: "kind" (the selection as it is) or "kind>UVs" (of
    the shells it is for) with kind "shells", "border" or "edges"; then "skip>why" for shells left out.
    Nothing fits: "!" + why. (">": Maya's full names hold "|".)"""
    items = cmds.ls(sl=True, long=True) or []
    if not items:
        return "!Nothing is selected. " + HOW
    if any("." not in i for i in items):
        if any("." in i for i in items):
            return "!Objects and components are selected together. " + HOW
        if any(om.MFnMesh(_dag(m)).numUVs() for m in _picked_uvs()[0]):
            return "shells"
        return "!No mesh with UVs is selected. " + HOW
    comps = _comps(items)
    kinds = set(k for c in comps.values() for k in c if c[k])
    if not kinds:
        return "!That selection is not on a mesh. " + HOW
    if kinds & set(("v", "vf")):
        return "!Vertices are selected: pick UVs instead. " + HOW
    if kinds == set("e"):
        return "edges"
    if "e" in kinds:
        return "!Edges and other parts are selected together: pick one kind. " + HOW
    jobs = {"shells": [], "border": []}                 # UVs of the shells selected whole, the 4 corners
    fit, ways, why = 0, set(), {}                       # shells that fit, selected by; {why not: shells}
    for mesh, c in comps.items():
        shell_of, face_shell = _read_shells(mesh)
        by_uvs = _full_shells(shell_of, c["uv"])
        by_faces = _full_shells(face_shell, c["f"]) - by_uvs
        uvs, faces = {}, {}                             # {shell: its selected UVs / faces}
        for u in c["uv"]:
            uvs.setdefault(shell_of[u], set()).add(u)
        for f in c["f"]:
            faces.setdefault(face_shell[f], set()).add(f)
        faces.pop(None, None)
        four = dict((s, ids) for s, ids in uvs.items() if len(ids) == 4 and s not in by_uvs | by_faces and s not in faces)
        off = off_border(mesh, four) if four else {}
        for s in set(uvs) | set(faces):
            if s in by_uvs or s in by_faces:
                jobs["shells"] += _uv_list(mesh, [u for u, sh in enumerate(shell_of) if sh == s])
                ways.add("uv" if s in by_uvs else "f")
            elif s in four and s not in off:
                jobs["border"] += _uv_list(mesh, four[s])
                ways.add("border")
            else:
                reason = off.get(s) or ("only some faces selected" if s in faces else
                                        "%d UV%s selected, 4 needed" % (len(uvs[s]), "" if len(uvs[s]) == 1 else "s"))
                why[reason] = why.get(reason, 0) + 1
                continue
            fit += 1
    left = sum(why.values())
    reasons = "; ".join(r if len(why) == 1 else "%s (%d)" % (r, n) for r, n in sorted(why.items()))
    if not fit:
        return "!%s. %s" % (reasons[:1].upper() + reasons[1:] if why else "No UVs are selected", HOW)
    if len(ways) == 1 and not left:
        return "border" if jobs["border"] else "shells"
    out = ["%s>%s" % (kind, " ".join(jobs[kind])) for kind in ("shells", "border") if jobs[kind]]
    if left:
        out.append("skip>%d of %d shells skipped: %s" % (left, left + fit, reasons))
    return "\n".join(out)
