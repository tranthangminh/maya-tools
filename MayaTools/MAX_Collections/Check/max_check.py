# MAX Check: what is wrong with a model before it goes out. One row per check: a light (red: to fix, yellow: worth a look,
# green: clean, grey: not checked), a count, Select and, where it can, Fix. Python 2 and 3 (Maya 2018-2027).
#
# 2 ways in, the same rows, lights and code:
#   build_check()   the tab Check of MAX Collections (MAX_Collections_CheckUI.mel)
#   open_check()    its own window, without MAX Collections: run MAX_Check.mel, or paste this file in the Python tab
# This folder also works alone. Then the frame UV (UVMaxPower) and the Fix of Locked normal (FCC) are left out.
#
# Files (all in MAX_Collections/Check):
#   max_check.py        this file: the list of checks, the buttons, the tab, the window
#   max_check_mesh.py   frame Mesh            max_check_uv.py    frame UV
#   max_check_scene.py  frames Object, Material, Scene
#   max_check_fix.py    the Fix buttons, View and Tools
#   max_check_base.py   the selection, small helpers
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: find the other parts where Install put them.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/Check")

import os
import time
import traceback

import maya.api.OpenMaya as om
import maya.cmds as cmds
import maya.mel as mel
import maya.OpenMayaUI as omui

try:
    from PySide6 import QtGui, QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    try:
        from PySide2 import QtGui, QtWidgets
        from shiboken2 import wrapInstance
    except ImportError:         # no Qt: the window keeps one height
        QtWidgets = None

import max_check_base
import max_check_mesh
import max_check_scene
import max_check_uv
import max_check_fix

# The button reloads only this file: reload the parts too, so an edited part works without a restart
try:
    from importlib import reload as _reload     # Python 3
except ImportError:
    _reload = reload                            # Python 2
for _part in (max_check_base, max_check_mesh, max_check_scene, max_check_uv, max_check_fix):
    _reload(_part)

from max_check_base import Scope, plural

WINDOW = 'MAXCheckWindow'
TAB, OWN = 'MAXCHK_tab_', 'MAXCHK_win_'         # the control names of the tab and of the window start with these
RED, YELLOW, LINE = 'red', 'yellow', None
PRODUCTS = 'tranthangminh.github.io/products'
COLORS = {'cRed': (0.914, 0.349, 0.361), 'cYellow': (0.749, 0.698, 0.227), 'cGreen': (0.373, 0.678, 0.533),
          'cCyan': (0.282, 0.667, 0.710), 'cActive': (0.322, 0.522, 0.651), 'bgControl': (0.365, 0.365, 0.365),
          'headerCheck': (0.276, 0.353, 0.362)}         # the theme of MAX Collections, for when it is not there
BIG = 300000            # faces: from here on a progress window, Esc stops

# frame: (its module, its rows). Row: key, name, light when it finds something, tooltip, tooltip of Fix
FRAMES = (
    ('Mesh', max_check_mesh, (
        ('nonmanifold', 'Non-manifold', RED, 'Edges with 3 or more faces, faces that point against their neighbour, faces on top of each other, parts that hang together at one point', ''),
        ('unwelded', 'Unwelded', RED, 'Points at the same place that are not merged', 'Merge the ones on open edges. Closed parts that touch are not grown together'),
        ('zeroarea', 'Zero area', RED, 'Faces without an area', ''),
        ('zeroedge', 'Zero edge', RED, 'Edges without a length', 'Merge their 2 ends'),
        ('loose', 'Loose vertex', RED, 'Points without a face, and points in the middle of a straight edge that no other edge needs', 'Delete them, the shape stays'),
        ('insideout', 'Inside out', RED, 'Closed parts whose faces look inwards. Open parts are not checked: they can be meant that way', 'Reverse the faces of these parts'),
        LINE,
        ('ngon', 'N-gon', YELLOW, 'Faces with more than 4 sides', ''),
        ('concave', 'Concave', YELLOW, 'Faces with a corner that goes in: they can be cut into triangles in a wrong way', ''),
        ('open', 'Open edge', YELLOW, 'Edges with only one face: holes and borders', ''),
        ('locked', 'Locked normal', YELLOW, 'Meshes with locked normals (often after an import)', 'Unlock them. Edges that look hard stay hard'))),
    ('Object', max_check_scene, (
        ('history', 'History', RED, 'Objects with construction history. On a skinned or deformed mesh only its modeling history counts', 'Delete it. Skin and other deformers stay'),
        ('frozen', 'Not frozen', RED, 'Objects and groups whose move, rotate, scale is not zero (scale 1)', 'Freeze Transformations. The pivot stays. Instances are left out'),
        ('negative', 'Negative scale', RED, 'Mirrored with a minus scale, their own or of a group above: faces turn inside out in a game engine', 'Freeze that scale, the faces keep looking outwards'),
        ('samename', 'Same name', RED, 'Objects that share their name with another one: exports and scripts mix them up', ''),
        ('duplicate', 'Duplicate', RED, 'Meshes exactly on top of the same mesh. Select leaves one of each out, so Delete is safe', ''),
        LINE,
        ('instance', 'Instance', YELLOW, 'Objects that share one mesh with another object', 'Make each one an object of its own'),
        ('empty', 'Empty group', YELLOW, 'Groups with nothing in them that nothing else uses', 'Delete them'),
        ('startname', 'Default name', YELLOW, 'Names nobody typed: pCube1, polySurface12, group3, pasted__...', ''),
        ('hidden', 'Hidden', YELLOW, 'Hidden meshes, also by their group or layer: an export of everything takes them along', ''))),
    ('UV', max_check_uv, (
        ('zero', 'Zero UV', RED, 'Faces without UVs, or with all their UVs on one point or line', ''),
        LINE,
        ('tiny', 'Tiny UV', YELLOW, 'UV shells too small to show on the map (map size and limit: UV Max Power, tab Check)', ''),
        ('uvset', 'UV set', YELLOW, 'Meshes with more than one UV set, or not on map1', ''))),
    ('Material', max_check_scene, (
        ('missing', 'Missing texture', RED, 'Texture nodes whose file is not there', ''),
        LINE,
        ('unused', 'Unused', YELLOW, 'Materials on no mesh, in the whole scene', "Maya's Delete Unused Nodes: also textures and utility nodes nothing uses"),
        ('defaultmat', 'Default material', YELLOW, 'Meshes or faces with lambert1, or without a material', ''))),
    ('Scene', max_check_scene, (
        ('unknown', 'Unknown node', RED, 'Nodes of a plug-in that is not loaded: the scene can not be saved as another file type', 'Delete them and forget the plug-in. It asks first'),
        LINE,
        ('cameras', 'Extra camera', YELLOW, 'Cameras other than persp, top, front, side', 'Delete them. It asks first'),
        ('namespace', 'Namespace', YELLOW, 'Names in front of a name, as file:object. Those of references are left out', 'Remove them, the objects stay'),
        ('colorset', 'Color set', YELLOW, 'Meshes with vertex colours', 'Delete their colour sets'),
        ('maxattr', '3ds Max attribute', YELLOW, 'Attributes left by 3ds Max (MaxHandle, mrFBX...)', 'Delete these attributes'),
        ('keys', 'Keys', YELLOW, 'Animated objects', 'Delete their animation, they stay where they are. It asks first'))))
LEVELS = dict((row[0], row[2]) for frame in FRAMES for row in frame[2] if row)
# key: (light, count, text) of the last run. Kept when the module is reloaded
RESULTS = globals().get('RESULTS', {})


def _color(name):
    """A MAX Collections theme colour, or the same colour without MAX Collections."""
    theme = max_check_uv.ROOT + '/MAX_Collections_Theme.mel'
    if not os.path.isfile(theme):
        return COLORS[name]
    try:
        mel.eval('if (!`exists MAX_ThemeInitCMD`) source "%s";' % theme)
        mel.eval('MAX_ThemeInitCMD();')
        v = mel.eval('global float $gMAX_%s[]; $tmp_maxcheck = $gMAX_%s;' % (name, name))
        if v and len(v) == 3:
            return tuple(v)
    except RuntimeError:
        pass
    return COLORS[name]


def _hex(color):
    return '#%02x%02x%02x' % tuple(int(c * 255 + 0.5) for c in color)


def _shown():
    """The frames there are: UV needs UV Max Power."""
    return [f for f in FRAMES if f[1] is not max_check_uv or max_check_uv.THERE]


def _frame_of(key):
    return [f for f in FRAMES if any(row and row[0] == key for row in f[2])][0]


def _name(key):
    return [row[1] for row in _frame_of(key)[2] if row and row[0] == key][0]


def _say(text, warn=False):
    (om.MGlobal.displayWarning if warn else om.MGlobal.displayInfo)('MAX Check: ' + text)


# ---------------------------------------------------------------- run

class _Progress(object):
    """step(done, all) -> True when Esc was pressed. The window only shows for heavy meshes."""

    def __init__(self, title, scope):
        faces = sum(fn.numPolygons for _, fn in scope.meshes())
        self.on = faces > BIG and not cmds.about(batch=True)
        self.stopped = False
        if self.on:
            cmds.progressWindow(title='MAX Check', status=title + ': Esc stops', progress=0, maxValue=100, isInterruptable=True)

    def __call__(self, done, total):
        if self.on:
            cmds.progressWindow(e=True, progress=int(100 * done / max(total, 1)))
            self.stopped = cmds.progressWindow(q=True, isCancelled=True)
        return self.stopped

    def close(self):
        if self.on:
            cmds.progressWindow(endProgress=True)


def _check(keys):
    """Run checks of one frame, show them. -> {key: Found or None}, {} when it was stopped"""
    frame = _frame_of(keys[0])
    scope = Scope()
    cmds.waitCursor(state=True)
    try:
        step = _Progress(frame[0], scope)
        try:
            found = frame[1].run(keys, scope, step)
        finally:
            step.close()
    finally:
        cmds.waitCursor(state=False)
    for key, f in found.items():
        RESULTS[key] = ('off', 0, 'failed, see Script Editor') if f is None else (LEVELS[key] if f.count else 'green', f.count, f.text())
    _paint()
    return found


def check_all(name):
    """Check All of a header: every row of that frame. The selection stays."""
    start = time.time()
    keys = [row[0] for f in _shown() if f[0] == name for row in f[2] if row]
    found = _check(keys)
    if not found:
        _say('stopped, the lights are from before.', True)
        return
    red, yellow = (sum(1 for k, f in found.items() if f and f.count and LEVELS[k] == level) for level in (RED, YELLOW))
    text = '%d to fix (red), %d to look at (yellow)' % (red, yellow) if red or yellow else 'all clean'
    _say('%s: %s (%.1f s). Select on a row selects it.' % (name, text, time.time() - start))


def _message(key, found):
    return '%s: %s%s' % (_name(key), found.text(), ' (%s)' % found.note if found.count and found.note else '')


def select(key):
    """Select of a row: checks again, selects what it found. Nothing found: the selection stays."""
    found = _check([key]).get(key)
    if not found:
        return
    if found.items:
        cmds.select(found.items, noExpand=True)
        kinds = set(i.rpartition('.')[2].split('[')[0] if '.' in i else '' for i in found.items)
        words = {'f': 'Faces', 'e': 'Edges', 'vtx': 'Vertices'}
        if len(kinds) == 1 and kinds <= set(words) and not cmds.about(batch=True):
            mel.eval('ConvertSelectionTo' + words[kinds.pop()])         # the same parts, and Maya shows them
    _say(_message(key, found), bool(found.count))


def fix(key):
    """Fix of a row: one undo step, then the row is checked again. The selection stays."""
    before = _check([key]).get(key)
    if not before or not before.count:
        if before:
            _say(_name(key) + ': nothing to fix.')
        return
    if key in max_check_fix.ASK and not cmds.about(batch=True):
        names = [i.rpartition('|')[2] for i in before.items]
        shown = '\n'.join(names[:12]) + ('\n...' if len(names) > 12 else '')
        if cmds.confirmDialog(title='MAX Check', message='%s (%s)\n\n%s' % (max_check_fix.ASK[key], before.text(), shown),
                              button=['Yes', 'Cancel'], defaultButton='Yes', cancelButton='Cancel', dismissString='Cancel') != 'Yes':
            return
    scope = Scope()
    picked = cmds.ls(sl=True, uuid=True) or []
    parts = [p for p in cmds.ls(sl=True, l=True) or [] if '.' in p]
    failed = False
    cmds.undoInfo(openChunk=True, chunkName='MAX Check Fix')
    try:
        max_check_fix.RUN[key](scope)
        if parts:           # their numbers may mean other parts now: the meshes instead
            left = [p for p in scope.roots if cmds.objExists(p)]
        else:
            left = cmds.ls(picked, l=True) if picked else []
        if left:
            cmds.select(left, noExpand=True)
        else:
            cmds.select(clear=True)
    except Exception:
        traceback.print_exc()
        failed = True
    finally:
        cmds.undoInfo(closeChunk=True)
    if failed:
        _say(_name(key) + ': the Fix failed, see Script Editor. Ctrl+Z takes it back.', True)
        return
    after = _check([key]).get(key)
    left = after.count if after else 0
    _say('%s: %s fixed%s. One Ctrl+Z brings it back.' % (_name(key), plural(max(before.count - left, 0), before.word),
                                                         ', %d left' % left if left else ''), bool(left))


# ---------------------------------------------------------------- View and Tools

def _flipped(*args):
    max_check_fix.flipped()
    _paint()


def _single_sided(*args):
    cmds.undoInfo(openChunk=True, chunkName='MAX Check Double Sided')
    try:
        n = max_check_fix.single_sided()
    finally:
        cmds.undoInfo(closeChunk=True)
    _say('Double Sided is off on %s more.' % plural(n, 'mesh') if n else 'Double Sided was off already.')


def _scan(*args):
    if not max_check_fix.scan():
        _say('the virus scan needs Maya Security Tools (free, Autodesk App Store).', True)


# ---------------------------------------------------------------- the rows, in the tab and in the window

def _shut_name(frame):
    return 'MAXCHK_shut_' + frame


def _is_shut(frame):
    return bool(cmds.optionVar(q=_shut_name(frame))) if cmds.optionVar(exists=_shut_name(frame)) else False


def _toggle(at, frame):
    def go(*args):
        shut = cmds.columnLayout(at + 'body_' + frame, q=True, manage=True)
        cmds.optionVar(iv=(_shut_name(frame), int(shut)))
        cmds.columnLayout(at + 'body_' + frame, e=True, manage=not shut)
        cmds.iconTextButton(at + 'head_' + frame, e=True, i='arrowRight.png' if shut else 'arrowDown.png')
        if at == OWN:
            _fit()
    return go


def _header(at, frame, label, ann, checks):
    """Its own header: the one of Maya's frameLayout has no room for a button."""
    color = _color('headerCheck')
    form = cmds.formLayout(h=26, bgc=color)
    head = cmds.iconTextButton(at + 'head_' + frame, l=label, st='iconAndTextHorizontal', h=26, bgc=color, ann=ann,
                               i='arrowRight.png' if _is_shut(frame) else 'arrowDown.png', c=_toggle(at, frame))
    cmds.formLayout(form, e=True, attachForm=[(head, 'left', 0), (head, 'top', 0)])
    if checks:
        run_all = cmds.button(l='Check All', w=64, h=20, bgc=_color('cGreen'), c=lambda *a: check_all(frame),
                              ann='Run every check of ' + label + '. The selection stays')
        total = cmds.text(at + 'sum_' + frame, l='', al='right', w=60, h=20)
        cmds.formLayout(form, e=True, attachForm=[(run_all, 'right', 3), (run_all, 'top', 3), (total, 'top', 3)],
                        attachControl=[(total, 'right', 6, run_all), (head, 'right', 2, total)])
    else:
        cmds.formLayout(form, e=True, attachForm=[(head, 'right', 0)])
    cmds.setParent('..')
    cmds.columnLayout(at + 'body_' + frame, adj=True, rs=1, cat=('both', 4), manage=not _is_shut(frame))
    cmds.separator(h=3, style='none')


def _row(at, key, name, level, tip, fix_tip):
    form = cmds.formLayout(h=24)
    light = cmds.text(at + 'light_' + key, l='', w=10, h=12, bgc=_color('bgControl'), ann=tip)
    title = cmds.text(l=name, al='left', w=100, h=22, fn='boldLabelFont', ann=tip)
    count = cmds.text(at + 'count_' + key, l='-', al='left', w=30, h=22, ann=tip)
    pick = cmds.button(l='Select', w=48, h=22, c=lambda *a: select(key), ann=tip + '. Select checks again and selects them')
    sides = [(light, 'left', 2), (light, 'top', 6), (title, 'left', 18), (title, 'top', 1), (count, 'top', 1), (pick, 'top', 1), (pick, 'right', 40)]
    if key in max_check_fix.RUN:
        repair = cmds.button(l='Fix', w=38, h=22, c=lambda *a: fix(key), ann=fix_tip + '. One Ctrl+Z brings it back')
        sides += [(repair, 'top', 1), (repair, 'right', 0)]
    cmds.formLayout(form, e=True, attachForm=sides, attachControl=[(count, 'left', 2, title), (count, 'right', 4, pick)])
    cmds.setParent('..')


def _pair(left, right, gap=1):
    """2 buttons side by side in the current formLayout, then close it."""
    form = cmds.setParent(q=True)
    cmds.formLayout(form, e=True, attachForm=[(left, 'left', 0), (left, 'top', 0), (right, 'right', 0), (right, 'top', 0)],
                    attachPosition=[(left, 'right', 0, 50), (right, 'left', gap, 50)])
    cmds.setParent('..')


def _build(at):
    """The rows, into the current layout."""
    cmds.columnLayout(at + 'all', adj=True, rs=4)
    form = cmds.formLayout(h=24)
    where = cmds.text(l='Selection; nothing selected: scene', al='left', h=22,
                      ann='Checks look at the picked objects and everything under them, or at the whole scene when nothing is '
                          'picked. The frame Scene and the row Unused always look at the whole scene')
    cmds.formLayout(form, e=True, attachForm=[(where, 'left', 6), (where, 'top', 2)])
    if at == TAB:
        out = cmds.button(l='Window', w=58, h=22, c=lambda *a: open_check(), ann='The same checks in a window of their own')
        cmds.formLayout(form, e=True, attachForm=[(out, 'right', 3), (out, 'top', 2)], attachControl=[(where, 'right', 4, out)])
    else:
        cmds.formLayout(form, e=True, attachForm=[(where, 'right', 4)])
    cmds.setParent('..')
    for frame, module, rows in _shown():
        cmds.columnLayout(adj=True)
        _header(at, frame, frame, 'Open / close. The numbers: rows to fix (red), rows to look at (yellow)', True)
        for row in rows:
            if row:
                _row(at, *row)
            else:
                cmds.separator(h=6, style='in')
        if module is max_check_uv:
            cmds.button(l='All UV checks: open UV Max Power', h=24, c=lambda *a: max_check_uv.open_all(), ann='Overlap, padding, flipped...')
        elif frame == 'Scene':
            cmds.separator(h=6, style='in')
            cmds.text(at + 'units', l='', al='left', h=20)
        cmds.setParent('..')
        cmds.setParent('..')
    cmds.columnLayout(adj=True)
    _header(at, 'Tools', 'View and Tools', 'Open / close', False)
    cmds.formLayout()
    _pair(cmds.button(at + 'flipped', l='Show Flipped Faces', h=28, c=_flipped,
                      ann='On / off in every view: faces seen from behind are black. Only the views change, not the scene'),
          cmds.button(l='Double Sided Off', h=28, c=_single_sided,
                      ann='Faces seen from behind are not drawn: picked meshes, nothing picked: all'))
    cmds.button(l='Scan Scene (virus)', h=28, c=_scan, ann="Autodesk's scan of the open scene. Needs Maya Security Tools")
    cmds.setParent('..')
    cmds.setParent('..')
    cmds.setParent('..')
    for event in ('SceneOpened', 'NewSceneOpened'):
        cmds.scriptJob(event=[event, _forget], parent=at + 'all')
    cmds.scriptJob(event=['linearUnitChanged', _paint], parent=at + 'all')
    _paint()


def _forget():
    """Another scene: what was found is not true any more."""
    RESULTS.clear()
    _paint()


def _paint(*args):
    """The lights, counts and sums, in the tab and in the window."""
    colors = {'red': _color('cRed'), 'yellow': _color('cYellow'), 'green': _color('cGreen'), 'off': _color('bgControl')}
    for at in (TAB, OWN):
        if not cmds.columnLayout(at + 'all', exists=True):
            continue
        for frame, _, rows in _shown():
            keys = [row[0] for row in rows if row]
            for key in keys:
                light, _n, text = RESULTS.get(key, ('off', 0, '-'))
                cmds.text(at + 'light_' + key, e=True, bgc=colors[light])
                cmds.text(at + 'count_' + key, e=True, l=text)
            lights = [RESULTS.get(key, ('off',))[0] for key in keys]
            parts = ['<b style="color:%s">%d</b>' % (_hex(colors[c]), lights.count(c)) for c in ('red', 'yellow') if c in lights]
            clean = '<span style="color:%s">clean</span>' % _hex(colors['green']) if lights.count('green') == len(keys) else ''
            cmds.text(at + 'sum_' + frame, e=True, l='&nbsp;&nbsp;&nbsp;'.join(parts) or clean)
        cmds.text(at + 'units', e=True, l='Unit: %s     Up axis: %s' % (cmds.currentUnit(q=True, linear=True), cmds.upAxis(q=True, axis=True).upper()))
        cmds.button(at + 'flipped', e=True, bgc=_color('cActive') if max_check_fix.FLIPPED else colors['off'])


def _fit():
    """The window as tall as its rows, but never taller than the screen: then it scrolls."""
    def go():
        window = omui.MQtUtil.findWindow(WINDOW) if QtWidgets and cmds.window(WINDOW, exists=True) else None
        rows = omui.MQtUtil.findLayout(OWN + 'page') if window else None
        if rows:
            box, page = (wrapInstance(int(p), QtWidgets.QWidget) for p in (window, rows))
            room = QtGui.QGuiApplication.primaryScreen().availableGeometry().height() - 60
            box.resize(box.width(), min(page.sizeHint().height() + 6, room))
    cmds.evalDeferred(go, lowestPriority=True)


def build_check(*args):
    """The tab Check of MAX Collections: the rows into the current layout."""
    _build(TAB)


def open_check(*args):
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW, window=True)
    if cmds.windowPref(WINDOW, exists=True):
        cmds.windowPref(WINDOW, remove=True)
    cmds.window(WINDOW, title='MAX Check', mnb=False, mxb=False, w=310, h=700)
    cmds.scrollLayout(childResizable=True)
    cmds.columnLayout(OWN + 'page', adj=True)
    _build(OWN)
    cmds.text(l='More products: <a href="https://%s" style="color:%s">%s</a>' % (PRODUCTS, _hex(_color('cCyan')), PRODUCTS),
              hl=True, al='center', h=22, ann='Open the website')
    cmds.showWindow(WINDOW)
    _fit()


# Pasted in the Script Editor (Python tab) and run: open the window. Imported: nothing runs.
if __name__ == "__main__":
    open_check()
