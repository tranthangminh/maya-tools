# MAX Check - what the other parts share: what is checked (Scope), what a check found (Found), component names.
# Python 2 and 3 (Maya 2018-2027).
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/Check")
    import max_check as _tool
    _tool.open_check()

import maya.api.OpenMaya as om
import maya.cmds as cmds

NOT_MODELS = ('camera', 'light', 'imagePlane')      # objects that only hold one of these are not checked


class Found(object):
    """What one check found. items: names to select. note: a few more words for the message."""

    def __init__(self, count, word, items, note=''):
        self.count, self.word, self.items, self.note = count, word, items, note

    def text(self):
        return plural(self.count, self.word) if self.count else 'clean'


def plural(n, word):
    if n == 1:
        return '1 ' + word
    many = {'vertex': 'vertices', 'mesh': 'meshes'}
    return '%d %s' % (n, many.get(word) or (word[:-1] + 'ies' if word.endswith('y') else word + 's'))


def parts_of(path, kind, ids):
    """[1, 2, 3, 7] -> ['path.f[1:3]', 'path.f[7:7]']"""
    runs = []
    for i in sorted(ids):
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return ['%s.%s[%d:%d]' % (path, kind, a, b) for a, b in runs]


def parent_of(path):
    return path.rpartition('|')[0]


def dag_path(name):
    names = om.MSelectionList()
    names.add(name)
    return names.getDagPath(0)


def types_of(node):
    """The node's type and every type it is made from."""
    return cmds.nodeType(node, inherited=True) or []


class Scope(object):
    """The picked objects with everything under them (components: their mesh); nothing picked: the whole scene."""

    def __init__(self):
        picked = cmds.ls(sl=True, o=True, l=True, type='dagNode') or []
        self.whole = not picked
        self.roots = [parent_of(p) if cmds.objectType(p, isAType='shape') else p for p in picked]

    def shapes(self, *types):
        """Shapes of these types with every path to them (an instance has more than one)."""
        found = (cmds.ls(type=types, ni=True, l=True, allPaths=True) if self.whole
                 else cmds.ls(self.roots, dag=True, type=types, ni=True, l=True)) or []
        return sorted(set(found))

    def meshes(self):
        """(path, MFnMesh) of every mesh that has faces, an instanced one once."""
        seen = set()
        for path in self.shapes('mesh'):
            dag = dag_path(path)
            key = om.MObjectHandle(dag.node()).hashCode()
            if key in seen:
                continue
            seen.add(key)
            try:
                fn = om.MFnMesh(dag)
                if fn.numPolygons:
                    yield path, fn
            except (RuntimeError, ValueError):      # an empty mesh
                pass

    def transforms(self):
        """Plain objects and groups: no joints, no constraints, not the cameras and the lights."""
        found = (cmds.ls(exactType='transform', l=True) if self.whole
                 else cmds.ls(self.roots, dag=True, exactType='transform', l=True)) or []
        others = cmds.ls(type=NOT_MODELS, l=True, allPaths=True) or []
        others = set(parent_of(o) for o in others)
        return sorted(set(found) - others)
