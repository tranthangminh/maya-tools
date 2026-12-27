# UV Max Power - shared helpers. Mesh / UV topology reading, the selection as meshes / faces / UVs, writing UVs of one mesh (used by the Unwrap tab's modules).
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

import contextlib
import maya.cmds as cmds
import maya.api.OpenMaya as om
from UVMaxPower.UVMaxPower_Shells import uv_shells


def _dag(node):
    sel = om.MSelectionList()
    sel.add(node)
    return sel.getDagPath(0)


def _step(it):
    """it.next() of an OpenMaya 2.0 mesh iterator. Maya 2019 and older want one (unused) argument
    there: next() alone raises TypeError."""
    try:
        it.next()
    except TypeError:
        it.next(None)


def _faces(fn, uv_set):
    """[(vertex ids, uv ids)] per face, uv ids None for a face without UVs. Read as two whole
    arrays (getVertices, getAssignedUVs): a face iterator asking getUVIndex per corner took
    seconds per step on a dense mesh."""
    v_count, v_list = fn.getVertices()
    u_count, u_list = fn.getAssignedUVs(uv_set)
    v_list, u_list = list(v_list), list(u_list)
    out = []
    a = b = 0
    for n, m in zip(v_count, u_count):
        out.append((v_list[a:a + n], u_list[b:b + m] if m and m == n else None))
        a += n
        b += m
    return out


class _Union(object):
    def __init__(self):
        self.parent = {}

    def find(self, a):
        self.parent.setdefault(a, a)
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        if a == b:
            return False
        self.parent[b] = a
        return True


def _uv_topology(path, uv_set):
    """{(face, vertex): uv id}, [vertex ids per face]."""
    face_uv, faces = {}, []
    for f, (verts, uvs) in enumerate(_faces(om.MFnMesh(path), uv_set)):
        faces.append(verts)
        for k, v in enumerate(verts):
            face_uv[(f, v)] = uvs[k] if uvs else -1
    return face_uv, faces


def _edges(path):
    """{(v1, v2) sorted: edge id}, {edge: (v1, v2, [faces])}."""
    by_pair, info = {}, {}
    it = om.MItMeshEdge(path)
    while not it.isDone():
        e = it.index()
        a, b = it.vertexId(0), it.vertexId(1)
        by_pair[(min(a, b), max(a, b))] = e
        info[e] = (a, b, list(it.getConnectedFaces()))
        _step(it)
    return by_pair, info


def _is_seam(face_uv, a, b, faces):
    if len(faces) != 2:
        return True
    f1, f2 = faces
    return face_uv.get((f1, a)) != face_uv.get((f2, a)) or face_uv.get((f1, b)) != face_uv.get((f2, b))


def edges_by_uv(fn, smooth, seams, shells=None):
    """Edge ids with soft (smooth) or hard normals that are UV seams (the two faces use different UVs
    there) or, seams False, lie inside a UV shell. The mesh's open border and faces without UVs do
    not count. shells: only edges that touch these shells (numbers of uv_shells); None: all."""
    pairs = {}                          # (vertex, vertex) sorted -> edge id
    for e in range(fn.numEdges):
        if bool(fn.isEdgeSmooth(e)) == smooth:
            a, b = fn.getEdgeVertices(e)
            pairs[(min(a, b), max(a, b))] = e
    if not pairs:
        return []
    uv_set = fn.currentUVSetName()
    sides = {}                          # edge id -> [(uv at the lower vertex, uv at the other)] per face
    for verts, uvs in _faces(fn, uv_set):
        if not uvs:
            continue
        for k, a in enumerate(verts):
            j = (k + 1) % len(verts)
            b = verts[j]
            e = pairs.get((min(a, b), max(a, b)))
            if e is not None:
                sides.setdefault(e, []).append((uvs[k], uvs[j]) if a < b else (uvs[j], uvs[k]))
    found = [(e, s) for e, s in sides.items() if len(s) == 2 and (s[0] != s[1]) == seams]
    if shells is not None and found:
        _n, shell_of = uv_shells(fn, uv_set)
        found = [(e, s) for e, s in found if shell_of[s[0][0]] in shells or shell_of[s[1][0]] in shells]
    return [e for e, _s in found]


def _shell_data(mesh, with_ids=False):
    """[(uv ids, [(face verts, face uvs)])] per UV shell, with us, vs and object-space points.
    with_ids: each shell also gets its face ids, in the order of its faces (uv ids, faces, ids)."""
    path = _dag(mesh)
    fn = om.MFnMesh(path)
    uv_set = fn.currentUVSetName()
    _n, shell_of_uv = uv_shells(fn, uv_set)
    us, vs = fn.getUVs(uv_set)
    pts = fn.getPoints(om.MSpace.kObject)
    shells = {}
    for f, (verts, uvs) in enumerate(_faces(fn, uv_set)):
        if not uvs:
            continue
        s = shells.setdefault(shell_of_uv[uvs[0]], ([], [], []))
        s[1].append((verts, uvs))
        s[2].append(f)
    for s in shells.values():
        s[0].extend(sorted(set(u for _v, uvs in s[1] for u in uvs)))
    return [s if with_ids else s[:2] for s in shells.values()], us, vs, pts


def _uv_ranges(mesh, ids):
    ids = sorted(ids)
    out, start, prev = [], ids[0], ids[0]
    for u in ids[1:] + [None]:
        if u is not None and u == prev + 1:
            prev = u
            continue
        out.append("%s.map[%d:%d]" % (mesh, start, prev))
        if u is not None:
            start = prev = u
    return out


def _write(mesh, table):
    """Write {uv: (u, v)} of one mesh (only the UVs that move). Returns how many."""
    fn = om.MFnMesh(_dag(mesh))
    us, vs = fn.getUVs(fn.currentUVSetName())
    new = dict((u, p) for u, p in table.items() if abs(p[0] - us[u]) > 1e-12 or abs(p[1] - vs[u]) > 1e-12)
    if new:
        from UVMaxPower.UVMaxPower_WriteUV import apply_uvs
        apply_uvs({mesh: new})
    return len(new)


@contextlib.contextmanager
def scratch_copy(mesh, held=()):
    """with scratch_copy(mesh) as (copy, number): a copy of the mesh without history, deleted at the
    end, not in the undo list. For Maya's own unfold commands between the steps of a button: on the
    mesh itself each leaves a node in the history, and Maya runs them all again at every Redo. The
    UVs of the copy are read at the end and written to the mesh once.
    held: UVs pinned on the copy (the user's pins always are). They get the lowest numbers there, so
    they are one range: pinning thousands of single UVs takes gigabytes. number: the uv id on the
    copy of each uv id of the mesh (the same without `held`)."""
    undo, selected = cmds.undoInfo(query=True, state=True), cmds.ls(selection=True, long=True)
    if undo:
        cmds.undoInfo(stateWithoutFlush=False)
    copy = None
    try:
        path = _dag(mesh)
        path.extendToShape()
        uv_set = om.MFnMesh(path).currentUVSetName()
        fn = om.MFnMesh()
        copy = om.MFnDagNode(fn.copy(path.node())).fullPathName()
        cmds.polyUVSet(copy, currentUVSet=True, uvSet=uv_set)
        cmds.xform(copy, worldSpace=True, matrix=cmds.xform(mesh, query=True, worldSpace=True, matrix=True))
        count = om.MFnMesh(path).numUVs(uv_set)
        values = cmds.polyPinUV(mesh + ".map[*]", query=True, value=True) or [] if count else []
        pinned = [i for i, p in enumerate(values) if p > 0.5]
        number = list(range(count))
        if held:
            first = set(held).union(pinned)
            order = sorted(first) + [i for i in range(count) if i not in first]
            for new, old in enumerate(order):
                number[old] = new
            fn = om.MFnMesh(_dag(copy))
            us, vs = fn.getUVs(uv_set)
            counts, ids = fn.getAssignedUVs(uv_set)
            fn.setUVs([us[i] for i in order], [vs[i] for i in order], uv_set)
            fn.assignUVs(counts, [number[i] for i in ids], uv_set)
            pinned = list(range(len(first)))
        if pinned:
            cmds.polyPinUV(_uv_ranges(copy, pinned), value=1)
        yield copy, number
    finally:
        if copy and cmds.objExists(copy):
            cmds.delete(copy)
        if selected:
            cmds.select(selected, replace=True)
        else:
            cmds.select(clear=True)
        if undo:
            cmds.undoInfo(stateWithoutFlush=True)


def _place(copy, table):
    """Write {uv: (u, v)} straight into a scratch_copy."""
    fn = om.MFnMesh(_dag(copy))
    uv_set = fn.currentUVSetName()
    us, vs = fn.getUVs(uv_set)
    for i, (u, v) in table.items():
        us[i], vs[i] = u, v
    fn.setUVs(us, vs, uv_set)


def _picked_uvs():
    """(meshes, picked) of the selection: selected objects -> whole meshes (picked None for them);
    selected components (faces, edges, vertices, UVs) -> {mesh: set of uv ids}, their shells only."""
    meshes, picked, whole = [], {}, set()
    for item in cmds.ls(sl=True, long=True) or []:
        node = item.split(".")[0]
        shapes = cmds.ls(node, type="mesh", long=True) or cmds.listRelatives(
            node, allDescendents=True, type="mesh", fullPath=True, noIntermediate=True) or []
        for shape in shapes:
            if cmds.getAttr(shape + ".intermediateObject"):
                continue
            mesh = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
            if mesh not in meshes:
                meshes.append(mesh)
            if "." not in item:
                whole.add(mesh)
            elif mesh not in whole:
                ids = picked.setdefault(mesh, set())
                for r in cmds.polyListComponentConversion(item, toUV=True) or []:
                    part = r.rsplit("[", 1)[-1].rstrip("]")
                    if part == "*":
                        ids.update(range(om.MFnMesh(_dag(mesh)).numUVs()))
                        continue
                    a, _s, b = part.partition(":")
                    ids.update(range(int(a), int(b or a) + 1))
    for mesh in whole:
        picked.pop(mesh, None)
    return meshes, picked


def _uv_pieces(faces):
    """[(face id, uv ids)] -> lists of face ids joined by a shared UV edge (so inside one UV shell,
    never across a seam), biggest first."""
    by_edge = {}
    for f, uvs in faces:
        for k in range(len(uvs)):
            by_edge.setdefault(frozenset((uvs[k], uvs[(k + 1) % len(uvs)])), []).append(f)
    links = _Union()
    for f, _u in faces:
        links.find(f)
    for fs in by_edge.values():
        for f in fs[1:]:
            links.join(fs[0], f)
    groups = {}
    for f, _u in faces:
        groups.setdefault(links.find(f), []).append(f)
    return sorted(groups.values(), key=len, reverse=True)


def _face_items(items):
    """{mesh transform: set of face ids} of face components (any naming, ranges)."""
    out = {}
    sel = om.MSelectionList()
    for item in items or []:
        try:
            sel.add(item)
        except RuntimeError:
            pass
    for i in range(sel.length()):
        try:
            path, comp = sel.getComponent(i)
        except RuntimeError:
            continue
        if comp.isNull() or comp.apiType() != om.MFn.kMeshPolygonComponent:
            continue
        path = om.MDagPath(path)
        if path.apiType() == om.MFn.kMesh:
            path.pop()
        out.setdefault(path.fullPathName(), set()).update(om.MFnSingleIndexedComponent(comp).getElements())
    return out


def _edge_ranges(mesh, ids):
    """['mesh.e[a:b]', ...] for these edge ids."""
    ids = sorted(ids)
    out, start, prev = [], ids[0], ids[0]
    for e in ids[1:] + [None]:
        if e is not None and e == prev + 1:
            prev = e
            continue
        out.append("%s.e[%d:%d]" % (mesh, start, prev))
        if e is not None:
            start = prev = e
    return out


def _uv_list(mesh, ids):
    return _uv_ranges(mesh, ids) if ids else []


def _selected_faces():
    """{mesh: sorted face ids} of the selection: objects -> all faces, components -> their faces."""
    out = {}
    for item in cmds.ls(sl=True, long=True) or []:
        node = item.split(".")[0]
        shapes = cmds.ls(node, type="mesh", long=True) or cmds.listRelatives(
            node, allDescendents=True, type="mesh", fullPath=True, noIntermediate=True) or []
        for shape in shapes:
            if cmds.getAttr(shape + ".intermediateObject"):
                continue
            mesh = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
            ids = out.setdefault(mesh, set())
            n = om.MFnMesh(_dag(mesh)).numPolygons
            if "." not in item:
                ids.update(range(n))
                continue
            for r in cmds.polyListComponentConversion(item, toFace=True) or []:
                part = r.rsplit("[", 1)[-1].rstrip("]")
                if part == "*":
                    ids.update(range(n))
                    continue
                a, _s, b = part.partition(":")
                ids.update(range(int(a), int(b or a) + 1))
    return dict((m, sorted(f)) for m, f in out.items() if f)


def undo_safe(meshes):
    """Before the first cut / sew / projection of a button. On a mesh without history whose faces lie in
    sets (a material per face, a group), Undo of the first UV node does not bring the UVs back, after a
    sew it even leaves a broken mesh: Maya 2018 always (2027 is right), every Maya when the current UV
    set is empty. With a node that changes nothing before it, that Undo is right."""
    old = cmds.about(apiVersion=True) < 20270000
    for mesh in meshes:
        path = _dag(mesh)
        path.extendToShape()
        shape = path.fullPathName()
        if (cmds.connectionInfo(shape + ".inMesh", isDestination=True)
                or not cmds.listConnections(shape, source=True, destination=False, type="groupId")):
            continue
        fn = om.MFnMesh(path)
        if not fn.numUVs(fn.currentUVSetName()):
            cmds.polyMoveVertex(shape + ".vtx[0]", translateX=0.0, constructionHistory=True)
        elif old:
            cmds.polyEditUV(shape + ".map[0]", uValue=0.0, vValue=0.0)


def project_planar(mesh, faces, direction):
    """Planar projection of these faces of a mesh, along `direction` (x, y, z, b = best plane): a
    piece of their own, cut from the faces around.
    - polyPlanarProjection, not polyProjection: same node and UVs, but the Redo of polyProjection
      throws away the steps after it (the UVs moved next came back in the wrong place).
    - Pins are taken off first: Maya keeps them by UV number, for the old number of UVs, and
      crashes at the next edit when the projection leaves fewer UVs. Even UVs pinned and unpinned
      long ago count. Taken off again after it: with UVs in a set, Maya still keeps the old number
      and reads past its end. The pins of the other faces are put back."""
    undo_safe([mesh])
    path = _dag(mesh)
    fn = om.MFnMesh(path)
    uv_set = fn.currentUVSetName()
    every = mesh + ".map[*]"
    corners = []
    if fn.numUVs(uv_set):                       # polyPinUV crashes Maya on an empty UV set
        pinned = set(i for i, p in enumerate(cmds.polyPinUV(every, query=True, value=True) or []) if p > 0.5)
        if pinned:
            gone = set(faces)
            corners = [key for key, u in _uv_topology(path, uv_set)[0].items() if u in pinned and key[0] not in gone]
        cmds.polyPinUV(every, operation=2)
    cmds.polyPlanarProjection(_face_ranges(mesh, sorted(faces)), mapDirection=direction, constructionHistory=True)
    cmds.polyPinUV(every, operation=2)
    if corners:
        face_uv = _uv_topology(path, uv_set)[0]
        cmds.polyPinUV(_uv_ranges(mesh, set(face_uv[key] for key in corners)), value=1)


def _uv_area(fn, uv_set, faces, us, vs):
    """(area, (min u, max u, min v, max v)) of these faces in UV, faces without UVs left out."""
    area, box = 0.0, None
    corners = _faces(fn, uv_set)
    for f in faces:
        ids = corners[f][1]
        if not ids:
            continue
        pts = [(us[i], vs[i]) for i in ids]
        for i in range(1, len(pts) - 1):
            area += abs((pts[i][0] - pts[0][0]) * (pts[i + 1][1] - pts[0][1])
                        - (pts[i + 1][0] - pts[0][0]) * (pts[i][1] - pts[0][1])) / 2.0
        uu, vv = [p[0] for p in pts], [p[1] for p in pts]
        b = (min(uu), max(uu), min(vv), max(vv))
        box = b if box is None else (min(box[0], b[0]), max(box[1], b[1]), min(box[2], b[2]), max(box[3], b[3]))
    return area, box


def _face_ranges(mesh, ids):
    out, start, prev = [], ids[0], ids[0]
    for f in ids[1:] + [None]:
        if f is not None and f == prev + 1:
            prev = f
            continue
        out.append("%s.f[%d:%d]" % (mesh, start, prev))
        if f is not None:
            start = prev = f
    return out
