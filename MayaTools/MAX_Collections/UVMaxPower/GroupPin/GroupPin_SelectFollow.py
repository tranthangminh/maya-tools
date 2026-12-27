# UV Max Power - Group & Pin tab, Groups / Pins. The list counts and the selection follower (whole group / pin / stack, Lock pins).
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
from UVMaxPower.UVMaxPower_MeshData import _face_ranges, _uv_ranges
from UVMaxPower.UVMaxPower_Shells import _dag, _mesh_transforms
from UVMaxPower.GroupPin.GroupPin_PickIndex import Reader, layout
from UVMaxPower.GroupPin.GroupPin_Sets import _set_shells


# what the panel knows of the sets, for on_selection: rebuilt by refresh()
_SEL = {"set_faces": {}, "face_sets": {}, "kind": {},
        # the selection after the last call: shells picked whole / picked at all, the tables they are
        # counted in, and the items as the panel itself left them (None when it changed nothing)
        "last": set(), "touched": set(), "tables": {}, "mine": None}


def refresh(group_sets, pin_sets):
    """Counts for the lists and the face index for on_selection.
    Lines 'kind<TAB>name<TAB>shells<TAB>shared<TAB>other sets sharing shells (comma)'."""
    tables = Reader()
    lines = []
    set_faces, face_sets, kinds = {}, {}, {}
    for kind, names in (("group", group_sets or []), ("pin", pin_sets or [])):
        names = [n for n in names if cmds.objExists(n)]
        owned = _set_shells(names, tables)
        for name in names:
            mine = owned[name]
            others = [o for o in names if o != name and owned[o] & mine]
            shared = set()
            for o in others:
                shared |= owned[o] & mine
            lines.append("%s\t%s\t%d\t%d\t%s" % (kind, name, len(mine), len(shared), ",".join(others)))
            faces = set()
            for key in mine:
                faces.update(tables.faces(key))
            set_faces[name] = faces
            kinds[name] = kind
            for f in faces:
                face_sets.setdefault(f, []).append(name)
    _SEL["set_faces"], _SEL["face_sets"], _SEL["kind"] = set_faces, face_sets, kinds
    return "\n".join(lines)


# ---------------------------------------------------------------- reading the selection
def _items():
    """The selected components, as strings."""
    items = [x for x in (cmds.ls(selection=True, long=True) or []) if "." in x]
    if items:
        return items
    # ls can come back empty in Maya's UV Shell mode while the API has the components
    sel = om.MGlobal.getActiveSelectionList()
    return [x for x in sel.getSelectionStrings() if "." in x] if sel.length() else []


def _ids(items):
    """({mesh: {"map" / "f": ids}}, kinds found, the first one first), or ({}, []) when anything else is
    selected too (edges, vertices...): such a selection is never followed."""
    out, paths, found = {}, {}, []
    for item in items:
        node, comp = item.rsplit(".", 1)
        kind, _, rest = comp.partition("[")
        if kind not in ("map", "f"):
            return {}, []
        if kind not in found:
            found.append(kind)
        if node not in paths:
            try:
                dag = _dag(node)
            except RuntimeError:
                paths[node] = None
            else:
                if dag.apiType() == om.MFn.kMesh:
                    dag.pop()
                paths[node] = out.setdefault(dag.fullPathName(), {"map": [], "f": []})
        if paths[node] is None:
            continue
        a, _, b = rest.rstrip("]").partition(":")
        if a == "*":
            fn = om.MFnMesh(_dag(node))
            a, b = 0, (fn.numUVs(fn.currentUVSetName()) if kind == "map" else fn.numPolygons) - 1
        paths[node][kind].extend(range(int(a), int(b or a) + 1))
    return out, found


def _whole_and_part(ids, tables, shell_mode):
    """Shells picked whole (all their UVs, or all their faces), and shells only partly picked.
    shell_mode: Maya picks UV shells now, every face selected stands for its shell: not counted."""
    whole, part = set(), set()
    for mesh, kinds in ids.items():
        t = tables.get(mesh)
        if not t:
            continue
        for kind, shell_of, members in (("map", t.shell_of, t.uv_ids), ("f", t.face_shell, t.faces)):
            got = {}
            for i in kinds[kind]:
                if i < len(shell_of):
                    s = shell_of[i]
                    got[s] = got.get(s, 0) + 1
            for s, n in got.items():
                if s is None or not t.faces[s]:
                    continue
                (whole if n == len(members[s]) or (shell_mode and kind == "f") else part).add((mesh, s))
    return whole, part - whole


def _carry(keys, tables, every):
    """Shell keys of the last call in the tables of now: a mesh whose UVs were cut / sewn since has
    other shell ids, found again by their faces (every: a shell needs all its faces in the old ones)."""
    out = set()
    by_mesh = {}
    for mesh, s in keys:
        by_mesh.setdefault(mesh, []).append(s)
    for mesh, shells in by_mesh.items():
        old, now = _SEL["tables"].get(mesh), tables.get(mesh)
        if not now or not old:
            continue
        if old is now:
            out.update((mesh, s) for s in shells)
            continue
        faces = set(f for s in shells for f in old.faces[s])
        for s, own in enumerate(now.faces):
            if own and (faces.issuperset(own) if every else faces.intersection(own)):
                out.add((mesh, s))
    return out


def _select(keys, tables, kind, **how):
    """Add / take whole shells to / from the selection, as UVs ("map") or as faces (UV shells too)."""
    by_mesh = {}
    for mesh, s in keys:
        by_mesh.setdefault(mesh, []).append(s)
    comps = []
    for mesh in sorted(by_mesh):
        t = tables.get(mesh)
        members, ranges = (t.uv_ids, _uv_ranges) if kind == "map" else (t.faces, _face_ranges)
        comps += ranges(mesh, sorted(i for s in by_mesh[mesh] for i in members[s]))
    if comps:
        cmds.select(comps, **how)


# ---------------------------------------------------------------- following the selection
def on_selection(expand=True, stacks=False, lock_pins=False, light=True, follow=True, shell_mode=False,
                 removing=True):
    """Called by the panel when the selection changes. Only shells picked WHOLE count: in Maya's UV
    Shell mode, or all the UVs / all the faces of the shell (a double click, a marquee...). A few UVs or
    faces, vertices, edges and objects stay exactly as picked.
    expand: such a shell of a group / pin is picked -> the whole set is picked too; a shell of a fully
            picked set is unpicked (none of it left) -> the whole set is unpicked. Groups chain with
            stacks (the blocks Layout keeps together); pins only for the shells picked by hand.
    stacks: the same for stacks of overlapping shells (Auto group).
    lock_pins: UVs / faces of pins cannot be picked here, not even a few (only what was picked before,
            e.g. from the panel's list, stays picked).
    light: also name the sets of the shells picked whole, for the lists.
    follow False: only remembers the selection as it is (after the panel's own picks, or when an
            option was just turned on), nothing is picked or unpicked.
    removing: Ctrl / Shift is held. Only shells left of what was picked before is either shells taken
            away (Ctrl+click) or a plain click on one of them: that one picks its block again.
    The shells are added / taken away as what is selected (UVs, or faces = UV shells), the rest of the
    selection and Maya's mode stay. Returns 'G:group,names' / 'P:pin,names' (with light) and
    'S:shells added,shells taken away'."""
    items = _items()
    mine, _SEL["mine"] = _SEL["mine"], None
    if follow and mine is not None and items == mine:
        return ""                       # Maya's answer to the pick made here a moment ago
    face_sets, kinds = _SEL["face_sets"], _SEL["kind"]
    lock_pins = lock_pins and follow
    tables = Reader()
    ids, found = _ids(items) if stacks or face_sets else ({}, [])
    if not ids:                         # nothing that is followed: nothing is read
        _SEL["last"], _SEL["touched"], _SEL["tables"] = set(), set(), {}
        return "G:\nP:\nS:0,0" if light else "S:0,0"
    whole, part = _whole_and_part(ids, tables, shell_mode)
    prev = _carry(_SEL["last"], tables, True)
    before = _carry(_SEL["touched"], tables, False)

    def names(key, with_pins=True):
        """Sets a shell is in (one of its faces is enough)."""
        if not face_sets:
            return set()
        mesh, s = key
        return set(n for f in tables.get(mesh).faces[s] for n in face_sets.get((mesh, f), ())
                   if with_pins or kinds.get(n) != "pin")

    def pinned(key):
        return any(kinds.get(n) == "pin" for n in names(key))

    def block(key, with_pins):
        """[(what, function giving its shells)] the shell belongs to."""
        out = []
        if expand:
            for n in names(key, with_pins):
                out.append((n, lambda n=n: set(k for k in (tables.shell(m, f) for m, f in _SEL["set_faces"][n]) if k[1] >= 0)))
        if stacks:
            shells = lay.stack(key)
            if len(shells) > 1:
                out.append((("stack", min(shells)), lambda: shells))
        return out

    def chain(start, pick):
        """All shells reached from `start`: pick(shells of a block) gives the ones to go on with."""
        front, first, seen = start, True, set()
        while front:
            new = set()
            for key in front:
                for what, shells in block(key, first):
                    if what not in seen:
                        seen.add(what)
                        new |= pick(shells())
            front, first = new, False

    taken = set()
    if lock_pins and kinds:
        taken = set(k for k in (whole | part) - before if pinned(k))
        whole, part = whole - taken, part - taken
    final = set(whole)
    if follow and (expand or stacks):
        added = whole - prev
        gone = prev - whole - part
        if added or gone and whole:
            lay = None
            if stacks:
                lay = layout(set(m for m, _s in whole | prev)
                             | _mesh_transforms(cmds.ls(hilite=True, long=True) or []), tables)
                stacks = len(whole) < len(lay.keys)         # every shell picked: no stack to complete

            def add(shells):
                new = shells - final
                if lock_pins:
                    new = set(k for k in new if k in before or not pinned(k))   # pins a group pulls in stay out
                final.update(new)
                return new

            def drop(shells):
                out = shells & final
                final.difference_update(out)
                return out
            # groups and stacks chain like the blocks Layout keeps together (a group shell lying on
            # another shell pulls that stack in); pins only act on the shells picked by hand
            if added:
                chain(added, add)
            elif removing or len(gone) == 1 and len(whole) > 1:     # (the key may be up already)
                chain(gone, drop)
            else:
                chain(set(whole), add)
    more, less = final - whole, (whole - final) | taken
    if more or less:
        # not an undo step: Ctrl+Z steps back over the user's click, not into a new automatic pick
        undo = cmds.undoInfo(query=True, state=True)
        if undo:
            cmds.undoInfo(stateWithoutFlush=False)
        try:
            for kind in found:
                _select(less, tables, kind, deselect=True)
            _select(more, tables, found[0], add=True)
        finally:
            if undo:
                cmds.undoInfo(stateWithoutFlush=True)
        _SEL["mine"] = _items()
    _SEL["last"], _SEL["touched"] = final, final | part
    _SEL["tables"] = dict((m, tables.get(m)) for m, _s in _SEL["touched"])
    out = "S:%d,%d" % (len(more), len(less))
    if not light:
        return out
    lit = set(n for k in final for n in names(k))
    return "G:%s\nP:%s\n%s" % (",".join(sorted(n for n in lit if kinds.get(n) == "group")),
                               ",".join(sorted(n for n in lit if kinds.get(n) == "pin")), out)
