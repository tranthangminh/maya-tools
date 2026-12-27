# MAX Normal to Hard / Soft: locked normals (often after an import) become plain hard and soft edges.
# Python 2 and 3 (Maya 2018-2027).
# MAX Collections button (Model > Tools) and the shelf call run(). No window: it works on the selection.
# Pasted alone in the Script Editor's Python tab and run: it converts the selection too.
#
# An edge is hard when the normals on its two sides look different, else soft. The work is reset_normals of FCC
# (MAX_Collections/FCC), which MAX Check uses too. History and skin stay. One undo step.
# Not readable: a hard edge that touches no other one, its normals are the same on both sides (it looks soft too).
from __future__ import division, print_function

import sys

import maya.api.OpenMaya as om
import maya.cmds as cmds

_fcc = cmds.internalVar(userAppDir=True) + 'scripts/MayaTools/MAX_Collections/FCC'
if _fcc not in sys.path:
    sys.path.append(_fcc)
sys.modules.pop('max_fcc', None)        # an older one may still be loaded after an update
import max_fcc as fcc

TITLE = 'Normal to Hard / Soft'
TURNED_COS = 0.99619        # a normal that turns more than 5 degrees: custom or weighted normals, or a posed skin
NAMES = 5                   # in the message


def _look(shape):
    """-> (the normals, which one each corner of each face uses)"""
    fn = fcc.mesh_fn(shape)
    return [om.MVector(n).normal() for n in fn.getNormals()], list(fn.getNormalIds()[1])


def _turned(before, after):
    """True: the shading is not the same any more."""
    (old, old_ids), (new, new_ids) = before, after
    for a, b in set(zip(old_ids, new_ids)):
        if old[a].length() and new[b].length() and old[a] * new[b] < TURNED_COS:        # length 0: a face without area
            return True
    return False


def _name(shape):
    return cmds.ls(fcc.owners_of(shape)[0])[0]


def _list(names):
    return ', '.join(names[:NAMES]) + (' and %d more' % (len(names) - NAMES) if len(names) > NAMES else '')


def _say(text, warn):
    text = TITLE + ': ' + text
    if warn:
        cmds.warning(text)
    else:
        om.MGlobal.displayInfo(text)
    if not cmds.about(batch=True):
        cmds.inViewMessage(assistMessage=text, position='topCenter', fade=True)
    return text


def run():
    """Convert the selected meshes: objects, groups, or any part of a mesh (the whole mesh is done)."""
    shapes = fcc.shapes_of(cmds.ls(sl=True, o=True, l=True) or [])
    if not shapes:
        return _say(fcc.NOTHING, True)
    picked = cmds.ls(sl=True, l=True)
    done = edges = free = 0
    turned, skipped = [], []
    cmds.undoInfo(openChunk=True, chunkName='NormalToHardSoft')
    cmds.waitCursor(state=True)
    try:
        for shape in shapes:
            try:
                fcc.check(shape, rigs=False)
                before = _look(shape)
                hard = fcc.reset_normals(shape)
                if hard is None:
                    free += 1
                    continue
                done, edges = done + 1, edges + hard
                if _turned(before, _look(shape)):
                    turned.append(_name(shape))
            except (fcc.Skip, RuntimeError, ValueError) as error:
                skipped.append('%s (%s)' % (_name(shape), str(error).strip().split('\n')[-1]))
        cmds.select(picked, r=True)
    finally:
        cmds.waitCursor(state=False)
        cmds.undoInfo(closeChunk=True)
    text = '%d mesh%s done, %d hard edge%s' % (done, '' if done == 1 else 'es', edges, '' if edges == 1 else 's')
    if free:
        text += '. No locked normals: %d' % free
    if turned:
        text += '. Shading changed (custom normals, or a posed skin): ' + _list(turned)
    if skipped:
        text += '. Skipped: ' + _list(skipped)
    return _say(text, bool(turned or skipped))


if __name__ == '__main__':
    run()
