# MAX View Flatten: press the selected points flat as seen in the view, like squashing a lattice.
# Python 2 and 3 (Maya 2018-2027), maya.cmds + maya.api.OpenMaya only.
# MAX Collections button (Model > Tools): MAX_RunPythonModuleCMD imports this module and calls
# open_view_flatten(). Pasted alone in the Script Editor's Python tab and run: the window opens too.
#
# Squash: onto the line between the 2 ends (the 2 points furthest apart on the screen, they stay).
#   Horizontal / Vertical: points only move left-right / up-down, so heights 10, 8, 2 stay 10, 8, 2.
#   Perpendicular: the shortest way, square to the line.
#   Only edges picked (Each edge piece on): each piece of edges joined by a point gets its own line, so
#   many are squashed at once; a piece that cannot be (1 edge) stays. Points / faces / a mix: one line.
# Point: one point in the view. Multi Point: the same for each group of points near each other on the
#   screen (groups found from the gaps, or Group distance); a point near nobody stays. Nothing is merged.
# 3D Point: all points to one place in space, the middle of their bounding box. The view and the settings
#   play no part. Nothing is merged.
# Except for 3D Point the depth (distance from the camera) never changes, so a patch of faces becomes a flat surface.
# Straight in 3D (the view plays no part): Straight Edges, each edge piece onto the line between its 2 ends; Set Base +
#   Move to Base, onto the line of 2 points / 1 edge or the plane of 3 points / faces picked before.
# Slide along: Edge / Surface reach the same line along the mesh instead; heights and depth can change.
#   Point has no edge that leads to it: Edge works as Surface there.
# The view gives a direction only, perspective is left out (else the surface would come out slanted).
#
# Files (all in MAX_Collections/ViewFlatten):
#   max_view_flatten.py          this file: run (one undo), the window
#   max_view_flatten_slide.py    along the edges / the surface
#   max_view_flatten_groups.py   Multi Point: which points are near each other
#   max_view_flatten_straight.py Straight in 3D: the lines, the base
#   max_view_flatten_target.py   the 2 ends, the line or point to reach
#   max_view_flatten_base.py     vector maths, the view, the selection, reading a mesh
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: find the other parts where Install put them.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/ViewFlatten")

import maya.cmds as cmds
import maya.mel as mel
import maya.api.OpenMaya as om
import maya.OpenMayaUI as omui

try:
    from PySide6 import QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    try:
        from PySide2 import QtWidgets
        from shiboken2 import wrapInstance
    except ImportError:         # no Qt: the window keeps the height Maya gives it
        QtWidgets = None

import max_view_flatten_base
import max_view_flatten_target
import max_view_flatten_groups
import max_view_flatten_slide
import max_view_flatten_straight

# The button reloads only this file: reload the parts too, so an edited part works without a restart
try:
    from importlib import reload as _reload     # Python 3
except ImportError:
    _reload = reload                            # Python 2
for _part in (max_view_flatten_base, max_view_flatten_target, max_view_flatten_groups, max_view_flatten_slide,
              max_view_flatten_straight):
    _reload(_part)

from max_view_flatten_base import SAY, FlattenError, camera, dot, length, picked, place, selected, shape_of, sub, view
from max_view_flatten_target import free, target
from max_view_flatten_groups import edge_pieces, groups
from max_view_flatten_slide import along_edges, along_surface
from max_view_flatten_straight import BASE, base_target, line_moves, select_base, set_base, straight_moves

WINDOW = 'MAXViewFlattenWindow'
OV_SLIDE, OV_SNAP, OV_DIST, OV_EACH = 'MAXVF_slide', 'MAXVF_snapAxis', 'MAXVF_groupDist', 'MAXVF_eachPiece'  # optionVars
EACH_ANN = ('Squash onto Line with only edges picked: each piece of edges joined by a point goes onto its own line, '
            'so many are squashed at once (a single edge cannot be, it stays). Points, faces or a mix: one line. '
            'Off: all edges onto one line')
HINT = '9a9a9a'     # the grey of notes (as UV Max Power's)
BIG = 50000        # count line: more picked than this, no pieces / points counted (keeps clicking fast)
SLIDES = (('Off', 'Straight move, the depth stays'),
          ('Edge', 'Points slide along their edges, an open end is made longer. Heights can change'),
          ('Surface', 'Points stay on the surface. Heights can change'))
PRODUCTS = 'tranthangminh.github.io/products'
ORANGE, PLAIN = (0.859, 0.580, 0.337), (0.365, 0.365, 0.365)
# (its key, header, [(kind, button, icon in this folder, tip)])
ROWS = (
    ('line', 'Squash onto Line', (
        ('line_h', 'Horizontal', 'squash-horizontal.png', 'Points move left-right onto the line between the 2 ends, heights stay'),
        ('line_p', 'Perpendicular', 'squash-perpendicular.png', 'Points move the shortest way onto the line between the 2 ends, square to it'),
        ('line_v', 'Vertical', 'squash-vertical.png', 'Points move up-down onto the line between the 2 ends, left-right places stay'))),
    ('points', 'Squash into Points', (
        ('point', 'Point', 'point.png', 'All points to one point in the view, depth stays. Nothing is merged'),
        ('multi', 'Multi Point', 'multi-point.png', 'Each group of points near each other to its own point. Nothing is merged'),
        ('point3d', '3D Point', 'point-3d.png', 'All points to one point in space, from every direction: the middle of their '
                                                'bounding box. The view and the settings play no part. Nothing is merged'))))
STRAIGHT = ('straight', 'Straight Edges', 'straight-edges.png', 'Each piece of picked edges onto the straight line between '
            'its 2 ends, which stay. The view plays no part. Points or faces: one line between the 2 points furthest apart')
TO_BASE = ('base', 'Move to Base', 'move-to-base.png', 'What is picked goes onto the base, the shortest way: onto its line, or '
           'flat onto its plane along the normal (Slide along works for a plane). The view plays no part')
BASE_ANN = 'The base of Move to Base. 2 points or 1 edge: a line. 3 points or faces: a plane. Kept until another scene is opened'


def _each_group(points, axes, dist):
    """Multi Point: a Target per point, None for a point that stays."""
    found = groups([(dot(p, axes[0]), dot(p, axes[1])) for p in points], dist)
    many = [g for g in found if len(g) > 1]
    if not many:
        raise FlattenError('no 2 points are closer than the Group distance.')
    goals = [None] * len(points)
    for g in many:
        goal = target('point', [points[i] for i in g], axes)
        for i in g:
            goals[i] = goal
    alone = len(found) - len(many)
    text = '%d points -> %d group%s' % (len(points), len(many), '' if len(many) == 1 else 's')
    text += ', %d left alone' % alone if alone else ''
    print(SAY + text)
    if not cmds.about(batch=True):
        cmds.inViewMessage(assistMessage=text.replace('->', '='), position='topCenter', fade=True)
    return goals


def _edge_pieces(meshes):
    """Only edges picked: [(mesh, its vertices)] per piece of edges joined by a point, else None (points,
    faces or a mix: one squash for all, as before)."""
    counts, edges, _faces = picked()
    if set(counts) != set(['edges']):
        return None
    out = []
    for m in meshes:
        for ids in edge_pieces(m.fn, edges.get(m.fn.fullPathName(), [])):
            out.append((m, ids))
    return out if len(out) > 1 else None


def _say(text):
    print(SAY + text)
    if not cmds.about(batch=True):
        cmds.inViewMessage(assistMessage=text, position='topCenter', fade=True)


def _by_target(goals):
    """{vertex: Target} -> [(Target, [vertices])], one per line (edge piece)."""
    out = {}
    for v, t in goals.items():
        out.setdefault(t, []).append(v)
    return [(t, sorted(vs)) for t, vs in out.items()]


def _move(moves):
    """[(Mesh, {vertex: its new place})]"""
    for m, new in moves:
        for v, p in new.items():
            if length(sub(p, m.pts[v])) > 1e-7:
                place(m.node, v, p)


def flatten(kind, slide=0, snap=False, cam=None, dist=0.0, each=True):
    """Press the selected points. slide: 0 off, 1 edge, 2 surface. dist: Multi Point's Group distance, cm.
    each: Squash onto Line with only edges picked: each piece of joined edges onto its own line.
    Returns how many points there are."""
    meshes = selected()
    points = [m.pts[v] for m in meshes for v in m.ids]
    if len(points) < (1 if kind == 'base' else 2):
        raise FlattenError('select vertices, edges or faces.')
    if kind == 'point3d':
        spot = tuple((min(p[i] for p in points) + max(p[i] for p in points)) / 2.0 for i in range(3))
        _move([(m, dict((v, spot) for v in m.ids)) for m in meshes])
        return len(points)
    if kind == 'straight':
        moves, lines, left = straight_moves(meshes)
        _move(moves)
        if left or lines > 1:
            _say('%d line%s made straight' % (lines, '' if lines == 1 else 's')
                 + (', %d left as they were (%s)' % (len(left), left[0]) if left else ''))
        return len(points)
    plane = base_target() if kind == 'base' else None
    if kind == 'base' and not plane:
        _move(line_moves(meshes))
        return len(points)
    axes = view(cam or camera(), snap)      # a plane base does not use it
    goals = [{} for _m in meshes]           # per mesh {vertex: Target}
    pieces = _edge_pieces(meshes) if each and kind.startswith('line') else None
    if pieces:
        index = dict((id(m), i) for i, m in enumerate(meshes))
        done, skipped = 0, []
        for m, ids in pieces:
            try:
                t = target(kind, [m.pts[v] for v in ids], axes)
            except FlattenError as exc:
                skipped.append(str(exc).rstrip('.'))
                continue
            goals[index[id(m)]].update((v, t) for v in ids)
            done += 1
        if not done:
            raise FlattenError('no edge piece can be squashed (%s).' % skipped[0])
        text = '%d edge pieces squashed' % done
        if skipped:
            text += ', %d left as they were (%s)' % (len(skipped), skipped[0])
        _say(text)
    else:
        every = iter(_each_group(points, axes, dist) if kind == 'multi' else [plane or target(kind, points, axes)] * len(points))
        for i, m in enumerate(meshes):
            goals[i] = dict((v, t) for v, t in [(v, next(every)) for v in m.ids] if t)
    moves, plain, past = [], 0, 0
    for m, g in zip(meshes, goals):
        if not g:
            continue
        if slide == 1 and (plane or kind.startswith('line')):
            new, n = {}, 0
            for t, ids in _by_target(g):
                part, more, over = along_edges(m, t, ids)
                new.update(part)
                n += more
                past += over
        elif slide:
            new, n = along_surface(m, g, axes)
        else:
            new, n = dict((v, free(t, m.pts[v], axes[2])) for v, t in g.items()), 0
        plain += n
        moves.append((m, new))
    _move(moves)
    notes = []
    if plain:
        notes.append('%d points had nothing to slide along and moved straight' % plain)
    if past:
        notes.append('%d points went past the next point on their edge, look for overlaps' % past)
    if notes:
        cmds.warning(SAY + '; '.join(notes) + '.')
    return len(points)


def _ov(name):
    """A saved setting. Never set: 0, Snap to axis and Each edge piece on."""
    return cmds.optionVar(q=name) if cmds.optionVar(exists=name) else int(name in (OV_SNAP, OV_EACH))


NAMES = {'edges': 'edge', 'points': 'point', 'faces': 'face', 'other': 'other item'}
DOT = u' \u00b7 '      # the count line's separator (a middle dot)


def _many(n, word, plural='s'):
    return '%d %s%s' % (n, word, plural if n != 1 else '')


def _orange(text, bold=False):
    """Text of the count line in the theme's orange (rich text), bold for the number of squashes."""
    css = 'color:#%02x%02x%02x' % tuple(int(c * 255 + 0.5) for c in _token('cOrange', ORANGE))
    return '<span style="%s%s">%s</span>' % (css, '; font-weight:bold' if bold else '', text)


def count_text(each=True):
    """The count line: how many squashes Squash onto Line makes (bold orange) and what is picked, e.g.
    '3 squashes - 24 edges (27 points)'; a piece too small for a line is named in orange."""
    counts, edges, faces = picked()
    if not counts:
        return 'Nothing picked: select edges, points or faces'
    what = ', '.join(_many(counts[k], NAMES[k]) for k in ('edges', 'points', 'faces', 'other') if k in counts)
    if sum(counts.values()) > BIG:
        return what + ' (big selection)'
    if set(counts) == set(['edges']):
        pieces = []
        for path, ids in edges.items():
            pieces += edge_pieces(shape_of(path), ids)
        many = len(pieces) if each else 1
        text = _orange(_many(many, 'squash', 'es'), bold=True) + DOT + what + ' (%s)' % _many(sum(len(p) for p in pieces), 'point')
        small = sum(len(p) < 3 for p in pieces) if many > 1 else 0
        if small:
            text += DOT + _orange('%d too small' % small)
        return text
    if set(counts) == set(['faces']):
        verts = set()
        for path, ids in faces.items():
            fn = shape_of(path)
            verts |= set((path, v) for f in ids for v in fn.getPolygonVertices(f))
        what += ' (%s)' % _many(len(verts), 'point')
    return what + DOT + _orange('1 squash', bold=True)


def _show_count(*args):
    if cmds.text('MAXVF_count', exists=True):
        try:
            text = count_text(bool(_ov(OV_EACH)))
        except Exception as exc:        # never break selecting for a count
            text = 'Count failed: %s' % exc
        cmds.text('MAXVF_count', e=True, l=text)


def run(kind):
    """A button, with the window's settings (closed: the last ones). One undo step."""
    cmds.undoInfo(openChunk=True, chunkName='View Flatten')
    try:
        return flatten(kind, _ov(OV_SLIDE), bool(_ov(OV_SNAP)), dist=om.MDistance.uiToInternal(_ov(OV_DIST)),
                       each=bool(_ov(OV_EACH)))
    except FlattenError as exc:
        cmds.warning(SAY + str(exc))
    finally:
        cmds.undoInfo(closeChunk=True)


def _press(kind, label):
    """Run it and make it Maya's last command, so G does it again (also as a shortcut of Shortcut Master)."""
    def go(*args):
        run(kind)
        code = ("import sys, maya.cmds as _mvf; _mvf = _mvf.internalVar(userAppDir=True) + "
                "'scripts/MayaTools/MAX_Collections/ViewFlatten'; _mvf in sys.path or sys.path.insert(0, _mvf); "
                "import max_view_flatten as _mvf; _mvf.run('%s')" % kind)
        cmds.repeatLast(addCommand='python("%s")' % code, addCommandLabel='View Flatten ' + label)
    return go


def _token(name, fallback):
    """A MAX Collections theme colour, or the same colour without MAX Collections."""
    try:
        mel.eval('if (!`exists MAX_ThemeInitCMD`) source "%sscripts/MayaTools/MAX_Collections/MAX_Collections_Theme.mel";'
                 % cmds.internalVar(userAppDir=True))
        mel.eval('MAX_ThemeInitCMD();')
        v = mel.eval('global float $gMAX_%s[]; $tmp_maxvf = $gMAX_%s;' % (name, name))
        if v and len(v) == 3:
            return tuple(v)
    except Exception:
        pass
    return fallback


def _row(buttons):
    """Close a formLayout: its buttons share the width."""
    form = cmds.setParent(q=True)
    n = len(buttons)
    for i, b in enumerate(buttons):
        cmds.formLayout(form, e=True, attachForm=[(b, 'top', 0)],
                        attachPosition=[(b, 'left', 1 if i else 0, i * 100 // n), (b, 'right', 0, (i + 1) * 100 // n)])
    cmds.setParent('..')


def _squash_rows(flat, big, tall):
    """Close the formLayout of the squash buttons, their shapes say the direction: Horizontal low and
    wide, Vertical narrow and as high as both rows, Perpendicular the big one."""
    form = cmds.setParent(q=True)
    cmds.formLayout(form, e=True, h=120,
                    attachForm=[(flat, 'left', 0), (flat, 'top', 0), (big, 'left', 0), (big, 'bottom', 0),
                                (tall, 'top', 0), (tall, 'right', 0), (tall, 'bottom', 0)],
                    attachControl=[(big, 'top', 1, flat)],
                    attachPosition=[(flat, 'right', 0, 78), (big, 'right', 0, 78), (tall, 'left', 1, 78)])
    cmds.setParent('..')


def _point_rows(point, multi, all3):
    """Close the formLayout of the point buttons: Point | Multi Point, 3D Point as wide as both under them."""
    form = cmds.setParent(q=True)
    cmds.formLayout(form, e=True,
                    attachForm=[(point, 'top', 0), (point, 'left', 0), (multi, 'top', 0), (multi, 'right', 0),
                                (all3, 'left', 0), (all3, 'right', 0)],
                    attachControl=[(all3, 'top', 1, point)],
                    attachPosition=[(point, 'right', 0, 50), (multi, 'left', 1, 50)])
    cmds.setParent('..')


def _setting(label, ann=''):
    """A Settings row: the label left (as wide in every row), the control after it."""
    cmds.rowLayout(nc=2, adj=2, h=24, cw=[(1, 92)], cat=[(1, 'left', 2), (2, 'both', 0)])
    cmds.text(l=label, al='left', ann=ann)


def _paint():
    for i in range(len(SLIDES)):
        cmds.button('MAXVF_slide%d' % i, e=True, bgc=_token('cOrange', ORANGE) if i == _ov(OV_SLIDE) else _token('bgControl', PLAIN))


def _set_each(on):
    cmds.optionVar(iv=(OV_EACH, int(bool(on))))
    _show_count()


def _show_base(*args):
    if cmds.text('MAXVF_baseName', exists=True):
        cmds.text('MAXVF_baseName', e=True, l=_orange(BASE['text']) if BASE else '<span style="color:#%s">No base</span>' % HINT,
                  ann=(BASE['text'] + '. ' if BASE else '') + BASE_ANN)


def _base_button(do):
    def go(*args):
        try:
            do()
        except FlattenError as exc:
            cmds.warning(SAY + str(exc))
        _show_base()
    return go


def _straight_rows(edges, line, take, pick, name, move):
    """Close the formLayout of Straight in 3D: Straight Edges is the left third; right of it, after a line, Set Base |
    Select, the base, Move to Base. A long name never widens the window."""
    form = cmds.setParent(q=True)
    cmds.formLayout(form, e=True, h=116,
                    attachForm=[(edges, 'left', 0), (edges, 'top', 0), (edges, 'bottom', 0),
                                (line, 'top', 0), (line, 'bottom', 0), (take, 'top', 0), (pick, 'top', 0),
                                (pick, 'right', 0), (name, 'right', 0), (move, 'right', 0), (move, 'bottom', 0)],
                    attachControl=[(line, 'left', 2, edges), (name, 'top', 4, take), (move, 'top', 4, name)],
                    attachPosition=[(edges, 'right', 4, 33), (take, 'left', 6, 33), (take, 'right', 0, 66), (pick, 'left', 1, 66),
                                    (name, 'left', 6, 33), (move, 'left', 6, 33)])
    cmds.setParent('..')


def _fit():
    """The window as tall as what it shows now: Maya does not always follow a frame that opens or closes."""
    def go():
        found = omui.MQtUtil.findWindow(WINDOW) if QtWidgets and cmds.window(WINDOW, exists=True) else None
        if found:
            box = wrapInstance(int(found), QtWidgets.QWidget)
            box.resize(box.width(), box.sizeHint().height())
    cmds.evalDeferred(go, lowestPriority=True)


def _frame(key, label, colour):
    """A frame whose header opens and closes it; which ones are closed is remembered."""
    def shut(on):
        def go(*args):
            cmds.optionVar(iv=('MAXVF_shut_' + key, on))
            _fit()
        return go
    return cmds.frameLayout('MAXVF_frame_' + key, l=label, bgc=colour, mw=6, mh=6, cll=True,
                            cl=bool(_ov('MAXVF_shut_' + key)), cc=shut(1), ec=shut(0))


def _set_slide(i):
    def go(*args):
        cmds.optionVar(iv=(OV_SLIDE, i))
        _paint()
    return go


def open_view_flatten(*args):
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW, window=True)
    if cmds.windowPref(WINDOW, exists=True):
        cmds.windowPref(WINDOW, remove=True)
    again = _token('repeatLast', (0.314, 0.314, 0.314))      # buttons G can repeat (+ the corner icon)
    cmds.window(WINDOW, title='View Flatten', rtf=True, mnb=False, mxb=False, w=290)
    cmds.columnLayout(adj=True)
    # count line + how to squash many at once; in a formLayout, so a long count never widens the window
    cmds.formLayout(h=40)
    count = cmds.text('MAXVF_count', l='', al='center', h=20,
                      ann='What Squash onto Line does with the selection: how many squashes (one per piece of '
                          'joined edges) and what is picked')
    hint = cmds.text(l='<span style="color:#%s">Batch squash: select edges, one squash per piece</span>' % HINT,
                     al='center', h=18, ann=EACH_ANN)
    cmds.formLayout(cmds.setParent(q=True), e=True, attachForm=[(count, 'top', 2), (count, 'left', 4), (count, 'right', 4),
                                                                 (hint, 'left', 4), (hint, 'right', 4)],
                    attachControl=[(hint, 'top', 0, count)])
    cmds.setParent('..')
    header = _token('headerModel', (0.391, 0.336, 0.287))
    marks = []
    icons = cmds.internalVar(userAppDir=True) + 'scripts/MayaTools/MAX_Collections/ViewFlatten/'

    def button(kind, text, icon, tip):
        low = kind == 'line_h'      # icon beside the text
        high = 34 if low else 64 if kind in ('straight', 'base') else 50    # these 2 icons are 32 high, the point ones 24
        return cmds.iconTextButton('MAXVF_' + kind, l=text, i=icons + icon, bgc=again, h=high,
                                   st='iconAndText' + ('Horizontal' if low else 'Vertical'),
                                   c=_press(kind, text), ann=tip + ' (G repeats it)')
    for key, label, buttons in ROWS:
        _frame(key, label, header)
        cmds.formLayout()
        made = [button(*b) for b in buttons]
        (_squash_rows if key == 'line' else _point_rows)(*made)
        cmds.setParent('..')
        marks += made
    _frame('straight', 'Straight in 3D', header)
    cmds.formLayout()
    edges = button(*STRAIGHT)
    line = cmds.separator(horizontal=False, style='in', w=4)
    take = cmds.button('MAXVF_setBase', l='Set Base', h=24, c=_base_button(set_base), ann=BASE_ANN)
    pick = cmds.button('MAXVF_selectBase', l='Select', h=24, c=_base_button(select_base), ann='Select what the base was taken from')
    name = cmds.text('MAXVF_baseName', l='', al='center', h=20)
    move = button(*TO_BASE)
    _straight_rows(edges, line, take, pick, name, move)
    cmds.setParent('..')
    marks += [edges, move]
    _frame('settings', 'Settings', header)
    cmds.columnLayout(adj=True, rs=3)
    ann = 'Use the front / side / top direction nearest to the view. Off: exactly as the camera looks'
    _setting('Snap to axis', ann)
    cmds.checkBox('MAXVF_snapBox', l='', v=bool(_ov(OV_SNAP)), h=22, ann=ann, cc=lambda v: cmds.optionVar(iv=(OV_SNAP, int(bool(v)))))
    cmds.setParent('..')
    _setting('Each edge piece', EACH_ANN)
    cmds.checkBox('MAXVF_eachBox', l='', v=bool(_ov(OV_EACH)), h=22, ann=EACH_ANN, cc=_set_each)
    cmds.setParent('..')
    _setting('Slide along')
    cmds.formLayout()
    _row([cmds.button('MAXVF_slide%d' % i, l=text, h=24, c=_set_slide(i), ann=tip) for i, (text, tip) in enumerate(SLIDES)])
    cmds.setParent('..')
    ann = 'Multi Point: points closer than this on the screen are one group (scene unit). 0 = found from the gaps'
    _setting('Group distance', ann)
    cmds.rowLayout(nc=2, cw2=(60, 60), cat=[(1, 'both', 0), (2, 'left', 4)])
    cmds.floatField('MAXVF_distField', v=_ov(OV_DIST), min=0, pre=3, w=60, ann=ann, cc=lambda v: cmds.optionVar(fv=(OV_DIST, float(v))))
    cmds.text(l='0 = auto', al='left')
    cmds.setParent('..')
    cmds.setParent('..')
    cmds.setParent('..')
    cmds.setParent('..')
    cmds.text(l='More products: <a href="https://%s" style="color:#%02x%02x%02x">%s</a>'
                % ((PRODUCTS,) + tuple(int(c * 255 + 0.5) for c in _token('cOrange', ORANGE)) + (PRODUCTS,)),
              hl=True, al='center', h=22, ann='Open the website')
    _paint()
    try:        # the repeat icon of MAX Collections (missing: no icon)
        mel.eval('if (!`exists maxIconTextButton`) source "%sscripts/MayaTools/MAX_Collections/MAX_Collections_Widgets.mel";'
                 % cmds.internalVar(userAppDir=True))
        for b in marks:
            mel.eval('maxIconTextButton("%s", "-repeatCorner 1 -cornerIcon MAX_Collections/ViewFlatten/repeat-last.png");' % b)
    except Exception:
        pass
    _show_count()
    _show_base()
    cmds.scriptJob(event=['SelectionChanged', _show_count], parent=WINDOW)
    for event in ('NewSceneOpened', 'SceneOpened'):
        cmds.scriptJob(event=[event, _show_base], parent=WINDOW)
    cmds.showWindow(WINDOW)
    _fit()


if __name__ == "__main__":
    open_view_flatten()
