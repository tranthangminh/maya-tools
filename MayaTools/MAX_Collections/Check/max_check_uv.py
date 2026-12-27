# MAX Check - frame UV: runs the checks of UV Max Power (UVMaxPower/Check/Check_Run.py), so there is one copy of them.
# Without the UVMaxPower folder the frame is not shown. Python 2 and 3 (Maya 2018-2027).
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
import traceback

import maya.cmds as cmds
import maya.mel as mel

from max_check_base import Found

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace('\\', '/')      # MAX_Collections
THERE = os.path.isfile(ROOT + '/UVMaxPower/Check/Check_Run.py')
WORDS = {'zero': 'face', 'tiny': 'shell', 'uvset': 'mesh'}


def _option(name, default):
    return cmds.optionVar(q=name) if cmds.optionVar(exists=name) else default


def run(keys, scope, step=None):
    """{key: Found, or None when it failed}. The map size and the size of a tiny shell are the ones set in UV Max Power.
    Several checks: one read of the UVs and only the counts. One check (Select): also what to select."""
    if ROOT not in sys.path:
        sys.path.append(ROOT)
    from UVMaxPower.Check import Check_Run
    sizes = {'map_size': _option('MAX_MapSize', 2048), 'tiny_px': _option('UVMP_CheckTiny', 2)}
    names = []
    try:
        if len(keys) == 1:
            rows = Check_Run.check_select(keys[0], **sizes).split('\n')
            names, rows = rows[3].split(), rows[:1]
        else:
            rows = Check_Run.check_rows(keys, **sizes).split('\n')
    except Exception:
        traceback.print_exc()
        return dict((k, None) for k in keys)
    out = {}
    for row in rows:
        key, count, text = row.split('\t')
        if text == 'no UV shells':          # no UVs at all
            bare = [p.rpartition('|')[0] for p, _ in scope.meshes()] if key == 'zero' else []
            out[key] = Found(len(bare), 'mesh', bare, 'without UVs')
        else:
            out[key] = None if int(count) < 0 else Found(int(count), WORDS[key], names if int(count) else [])
    if step:
        step(1, 1)
    return out


def open_all():
    """UV Max Power on its Check tab."""
    cmds.optionVar(sv=('UVMP_TabName', 'Check'))
    mel.eval('source "%s/UVMaxPower/UVMaxPower.mel"' % ROOT)
    cmds.evalDeferred(lambda: mel.eval('if (`exists UVMP_ShowTab`) UVMP_ShowTab("Check")'), lowestPriority=True)
