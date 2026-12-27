# UV Max Power - Group tab, Groups / Pins. What the selection follower keeps between two clicks: the
# UV shells of each mesh, and the search for the stack around one shell.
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

import math

import maya.api.OpenMaya as om
from UVMaxPower.UVMaxPower_Shells import INSIDE_TOL, Pairs, Shell, _Tables, _dag, may_join, uv_shells

KEEP = 200          # meshes remembered at most


# ---------------------------------------------------------------- shells of a mesh
class Table(object):
    """UV shells of one mesh (current UV set). Never changed: cut / sew UVs give a new Table."""

    def __init__(self, mesh, fn, key):
        self.mesh, self.key = mesh, key
        uv_set, _n, counts, uvs = key
        count, self.shell_of = uv_shells(fn, uv_set)
        self.uv_ids = [[] for _ in range(count)]
        for u, s in enumerate(self.shell_of):
            self.uv_ids[s].append(u)
        self.faces = [[] for _ in range(count)]
        self.face_shell, self.first = [], []        # per face: its shell (None without UVs), its first corner
        k = 0
        for f, n in enumerate(counts):
            s = self.shell_of[uvs[k]] if n else None
            self.face_shell.append(s)
            self.first.append(k)
            if n:
                self.faces[s].append(f)
            k += n
        self.us, self.vs, self.boxes = None, None, []
        self.moves, self.moved = 0, ()              # how often UVs moved, the shells of the last time

    def shell(self, s):
        counts, uvs = self.key[2:]
        out = Shell(self.mesh, s)
        out.uvs = self.uv_ids[s]
        out.faces = [(f, uvs[self.first[f]:self.first[f] + counts[f]]) for f in self.faces[s]]
        out.bbox = self.boxes[s]
        return out

    def read_uvs(self):
        """Read where the UVs are now; `moves` counts up when some moved, `moved` = their shells."""
        fn = om.MFnMesh(_dag(self.mesh))
        us, vs = fn.getUVs(self.key[0])
        us, vs = list(us), list(vs)
        if self.us is None:
            self.us, self.vs, self.boxes = us, vs, [None] * len(self.uv_ids)
            self.moved = range(len(self.uv_ids))
        elif us == self.us and vs == self.vs:
            return
        else:
            ids = [i for i, (a, b) in enumerate(zip(us, self.us)) if a != b]
            ids += [i for i, (a, b) in enumerate(zip(vs, self.vs)) if a != b]
            self.moved = sorted(set(self.shell_of[i] for i in ids))
            self.us[:], self.vs[:] = us, vs         # the same lists: Layout and Pairs hold them
        self.moves += 1
        for s in self.moved:
            x = [us[i] for i in self.uv_ids[s]]
            y = [vs[i] for i in self.uv_ids[s]]
            self.boxes[s] = (min(x), min(y), max(x), max(y))


_KEPT = {}


def table(mesh):
    """The Table of a mesh, read again only when its UVs were cut / sewn / added (or its faces changed).
    None when the mesh is gone or has no UVs."""
    try:
        fn = om.MFnMesh(_dag(mesh))
        uv_set = fn.currentUVSetName()
        counts, uvs = fn.getAssignedUVs(uv_set)
        key = (uv_set, fn.numUVs(uv_set), list(counts), list(uvs))
    except RuntimeError:
        _KEPT.pop(mesh, None)
        return None
    t = _KEPT.get(mesh)
    if t is None or t.key != key:
        if len(_KEPT) >= KEEP:
            _KEPT.clear()
        t = _KEPT[mesh] = Table(mesh, fn, key)
    return t


class Reader(_Tables):
    """Tables of one call: every mesh is checked once. Also a _Tables (shell keys (mesh, shell id),
    faces without UVs (mesh, -1 - face)) for the counts of the lists."""

    def get(self, mesh):
        if mesh not in self.data:
            self.data[mesh] = table(mesh)
        return self.data[mesh]

    def shell(self, mesh, face):
        t = self.get(mesh)
        s = t.face_shell[face] if t and face < len(t.face_shell) else None
        return (mesh, s if s is not None else -1 - face)

    def faces(self, key):
        mesh, s = key
        if s < 0:
            return [(mesh, -1 - s)]
        return [(mesh, f) for f in self.get(mesh).faces[s]]


# ---------------------------------------------------------------- the stack around one shell
class Layout(object):
    """The shells of some meshes as they lie. stack(key): the block Auto Group Overlapping makes around
    one shell, the same as build_clusters(auto=True) gives for it, looking only at its neighbours."""

    def __init__(self, tables):
        self.key = self.stamp(tables)
        self.keys, self.boxes = [], []
        for t in tables:                            # by mesh name, then shell id: as build_clusters counts
            for s, faces in enumerate(t.faces):
                if faces:
                    self.keys.append((t.mesh, s))
                    self.boxes.append(t.boxes[s])
        self.index = dict((k, i) for i, k in enumerate(self.keys))
        self.tables = dict((t.mesh, t) for t in tables)
        self.pairs = Pairs(self._shell)
        self.done = {}                              # shell -> its block
        self.made = {}
        sizes = sorted(max(b[2] - b[0], b[3] - b[1]) for b in self.boxes)
        self.cell = max(sizes[len(sizes) // 2], 1e-6) if sizes else 1.0
        self.grid, self.big = {}, []
        for i in range(len(self.boxes)):
            self._put(i)

    @staticmethod
    def stamp(tables):
        return [(t, t.moves) for t in tables]

    def _put(self, i):
        cells = self._cells(self.boxes[i])
        if cells is None:
            self.big.append(i)
        else:
            for c in cells:
                self.grid.setdefault(c, []).append(i)

    def follow(self, tables):
        """Take over what moved since. False: too much is new, make another Layout."""
        if [t for t, _n in self.key] != tables or any(t.moves - n > 1 for t, n in self.key):
            return False
        moved = [(t, s) for t, n in self.key if t.moves > n for s in t.moved if t.faces[s]]
        if len(moved) * 4 > len(self.keys):
            return False
        for t, s in moved:
            i = self.index[(t.mesh, s)]
            cells = self._cells(self.boxes[i])
            for kept in ([self.big] if cells is None else [self.grid[c] for c in cells]):
                kept.remove(i)
            self.boxes[i] = t.boxes[s]
            self._put(i)
            self.pairs.forget(i)
            self.made.pop(i, None)
        if moved:
            self.done = {}
        self.key = self.stamp(tables)
        return True

    def _shell(self, i):
        if i not in self.made:
            mesh, s = self.keys[i]
            t = self.tables[mesh]
            self.made[i] = (t.shell(s), t.us, t.vs)
        return self.made[i]

    def _cells(self, b):
        """Grid cells a box covers; None = too many (a big shell) or no place at all (broken UVs)."""
        if not (-1e6 < b[0] <= b[2] < 1e6 and -1e6 < b[1] <= b[3] < 1e6):
            return None
        x0, y0, x1, y1 = [int(math.floor(v / self.cell)) for v in (b[0] - INSIDE_TOL, b[1] - INSIDE_TOL, b[2] + INSIDE_TOL, b[3] + INSIDE_TOL)]
        if (x1 - x0 + 1) * (y1 - y0 + 1) > 64:
            return None
        return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]

    def _near(self, i):
        a = self.boxes[i]
        cells = self._cells(a)
        if cells is None:
            found = range(len(self.boxes))
        else:
            found = set(self.big)
            for c in cells:
                found.update(self.grid.get(c, ()))
        # first the test nearly all fail (neighbours that only touch), then the exact one
        return [j for j in found if j != i and self.boxes[j][0] <= a[2] + INSIDE_TOL and a[0] <= self.boxes[j][2] + INSIDE_TOL
                and may_join(a, self.boxes[j])]

    def stack(self, key):
        """Set of shell keys (the shell itself too)."""
        start = self.index.get(key)
        if start is None:
            return set([key])
        if start not in self.done:
            block, front = set([start]), [start]
            while front:
                i = front.pop()
                for j in self._near(i):
                    if j not in block:
                        # the pair in the order build_clusters takes it: from the left
                        a, b = sorted((i, j), key=lambda k: (self.boxes[k][0], k))
                        if self.pairs.joined(a, b):
                            block.add(j)
                            front.append(j)
            for i in block:
                self.done[i] = block
        return set(self.keys[i] for i in self.done[start])


_LAST = {"layout": None}


def layout(meshes, reader):
    """The Layout of these meshes, kept until a UV moves or other meshes are shown."""
    tables = [t for t in (reader.get(m) for m in sorted(meshes)) if t]
    for t in tables:
        t.read_uvs()
    if _LAST["layout"] is None or not _LAST["layout"].follow(tables):
        _LAST["layout"] = Layout(tables)
    return _LAST["layout"]
