# MAX Hold Edges: support edges for a highpoly (subdivision) model, at a width you pick.
# Python 2 and 3 (Maya 2018-2027), maya.cmds + maya.api.OpenMaya only.
# MAX Collections button (Model > Tools): MAX_RunPythonModuleCMD imports this module and calls
# open_hold_edges(). Pasted alone in the Script Editor's Python tab and run: the window opens too.
#
# Base Width (typed, or Get: the average length of the selected edges), under it 5 rows at a percent of it
#   (picked from a menu; their Width is only shown), then a free row with a width of its own (typed, or its Get). Each row:
#   Hold 2: an edge on both sides of the selected edges, Width away (the edge itself stays),
#   Hold 4: and 2 support edges, 2 x Width away, so the mesh does not melt when smoothed,
#   Set Length: the selected ring edges (across a hold) to Width long; one side stays (Keep side),
#   Set Center: the same from their middle: both ends move.
# Meshes picked instead of edges: Hold holds their hard edges (borders skipped); the count line says so.
# After each Hold the files of fixes/ (fix_*.py, one case each) clean up what the bevel got wrong, e.g.
# hold lines that cross at an edge shorter than the width; the points they fix are selected.
# Adjust, live, one undo step per drag; the sliders stand in the middle (100% of the width now; the
# widest line's) and go back to it when let go. Select 2, Select 4: a line at its max stays there, the others go on:
#   Last Hold: the width of the last Hold (its bevel nodes),
#   Select 2: the line on each side of the selected edges, whatever made it; the lines further out stay,
#   Select 4: these and the next line out, 2 x Width away; a picture shows which lines move.
# A width bigger than half the shortest side edge is cut down to that; thin faces, non-quads: said.
# Files (all in MAX_Collections/HoldEdges):
#   max_hold_edges.py       this file: the window, buttons (one undo each, G repeats)
#   max_hold_edges_ops.py   Hold, Set Length, Set Center, the selection, Smooth preview, running the fixes
#   max_hold_edges_slide.py    Adjust > Select 2, Select 4: finding the lines, sliding them
#   max_hold_edges_picture.py  Adjust > Select 2, Select 4: the picture
#   fixes/fix_*.py          one case of cleanup after a Hold each (fix(case))
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: find the other part where Install put it.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/HoldEdges")

import maya.cmds as cmds
import maya.mel as mel

import max_hold_edges_ops
import max_hold_edges_picture
import max_hold_edges_slide

# The button reloads only this file: reload the parts too, so an edited part works without a restart
try:
    from importlib import reload as _reload     # Python 3
except ImportError:
    _reload = reload                            # Python 2
_reload(max_hold_edges_ops)
_reload(max_hold_edges_picture)
_reload(max_hold_edges_slide)

from max_hold_edges_ops import SAY, HoldError, average_length, hold, room, set_center, set_length, set_offset, smooth_preview, to_ui, offset_of
from max_hold_edges_picture import MOVES, PICKED, SIZE, STAYS, fit, paint
from max_hold_edges_slide import Selected, picked_count

WINDOW = 'MAXHoldEdgesWindow'
PERCENTS = (100, 120, 140, 180, 200)        # the rows under Base Width, % of it, until others are picked
CHOICES = tuple(range(20, 301, 20))         # what a row's % menu offers
OV_BASE, OV_FREE = 'MAXHE_base', 'MAXHE_free'                   # optionVars: the 2 widths (scene unit)
OV_PCT = 'MAXHE_percent%d'                  # the % of each row
OV_FLIP, OV_UVS = 'MAXHE_flip', 'MAXHE_keepUVs'
OV_OLD = 'MAXHE_width%d'                    # up to 25/12: 5 typed widths, the first one is the free width now
PRODUCTS = 'tranthangminh.github.io/products'
ORANGE, PLAIN = (0.859, 0.580, 0.337), (0.365, 0.365, 0.365)
HINT = '9a9a9a'     # the grey of notes
# table columns, (left, right) % of the width, the same in every row, a little space on both sides of the
# middle: Hold 2, Hold 4,  % (free row: Get), Width,  Set Length, Set Center
COLS = ((0, 14), (14, 28), (30, 47), (47, 61), (63, 81), (81, 100))      # % menu: Maya needs about 72 px
HEADS = (('Hold 2', 'An edge on both sides of the selected edges, Width away; the edge stays. Meshes selected: '
                    'their hard edges (not borders) (G repeats it)'),
         ('Hold 4', 'Hold 2 plus 2 support edges 2 x Width away, so the mesh does not melt when smoothed. Meshes '
                    'selected: their hard edges (not borders) (G repeats it)'),
         ('%', 'Percent of Base Width, 20% to 300%'),
         ('Width', 'Width of the hold (scene unit); Set Length uses it too'),
         ('Set Length', 'The selected ring edges (across a hold) to Width long; Keep side says which end stays. '
                        'Pick an edge of the side to keep too, if the guess is wrong (G repeats it)'),
         ('Set Center', 'The selected edges to Width long from their middle: both ends move. Edges joined in a line all '
                        'get this length, the middle of the line stays (G repeats it)'))
KINDS = (('hold2', 0), ('hold4', 1), ('length', 4), ('center', 5))     # the buttons of a row and their column
LAST = {'nodes': {}, 'support': False, 'width': 0.0, 'fixed': 0, 'moved': []}      # the last Hold, for Adjust > Last Hold
SLIDERS = {False: 'MAXHE_sel2', True: 'MAXHE_sel4'}      # Adjust > Select 2, Select 4 (key: four)
DRAG = {'lines': None, 'start': None}       # while a slider is dragged: Selected lines / the width Last Hold had
LEAST, MOST = 0.05, 2.0     # the left and right end of a slider, share of the width now
STILL = 0.03                # so near the middle a slider changes nothing
MANY = 300                  # more selected edges than this: their lines are read when a slider is used, not before
MANY_4 = 60                 # the same for Select 4, about 4 x slower to read: until then its row shows the width of Select 2
OV_SHUT = 'MAXHE_adjustShut'                # the Adjust frame is closed


def _ov(name, default):
    return cmds.optionVar(q=name) if cmds.optionVar(exists=name) else default


def base():
    return float(_ov(OV_BASE, 1.0))


def free():
    return float(_ov(OV_FREE, 0.1))


def row_width(i):
    """Width of row i under Base Width."""
    return base() * _ov(OV_PCT % i, PERCENTS[i]) / 100.0


def _keep_old():
    """The widths typed in the old table: the first one becomes the free width, once."""
    olds = [OV_OLD % i for i in range(5) if cmds.optionVar(exists=OV_OLD % i)]
    if olds and not cmds.optionVar(exists=OV_FREE):
        cmds.optionVar(fv=(OV_FREE, float(cmds.optionVar(q=olds[0]))))
    for name in olds:
        cmds.optionVar(remove=name)


def _token(name, fallback):
    """A MAX Collections theme colour, or the same colour without MAX Collections."""
    try:
        mel.eval('if (!`exists MAX_ThemeInitCMD`) source "%sscripts/MayaTools/MAX_Collections/MAX_Collections_Theme.mel";'
                 % cmds.internalVar(userAppDir=True))
        mel.eval('MAX_ThemeInitCMD();')
        v = mel.eval('global float $gMAX_%s[]; $tmp_maxhe = $gMAX_%s;' % (name, name))
        if v and len(v) == 3:
            return tuple(v)
    except Exception:
        pass
    return fallback


def _hex(c):
    return '%02x%02x%02x' % tuple(int(x * 255 + 0.5) for x in c)


def _say(text, warn=False):
    if warn:
        cmds.warning(SAY + text)
    else:
        print(SAY + text)
    if not cmds.about(batch=True):
        cmds.inViewMessage(assistMessage=text, position='topCenter', fade=True)


# ------------------------------------------------------------------ the buttons
def run(kind, value):
    """kind 'hold2' / 'hold4' / 'length' / 'center' with this width (scene unit). One undo step."""
    cmds.undoInfo(openChunk=True, chunkName='Hold Edges')
    try:
        if kind == 'length':
            n, notes = set_length(value, flip=bool(_ov(OV_FLIP, 0)), keep_uvs=bool(_ov(OV_UVS, 1)))
            text = '%d edge%s set to %.4g' % (n, '' if n == 1 else 's', value)
        elif kind == 'center':
            n, notes = set_center(value, keep_uvs=bool(_ov(OV_UVS, 1)))
            text = '%d edge%s set to %.4g from the middle' % (n, '' if n == 1 else 's', value)
        else:
            support = kind == 'hold4'
            nodes, used, notes, fixed = hold(value, support)
            LAST.update(nodes=nodes, support=support, width=used, fixed=fixed, moved=[])
            _show_last()
            text = '%s, width %.4g' % ('Hold 4' if support else 'Hold 2', used)
        _say(text + ('. ' + '; '.join(notes) + '.' if notes else ''), warn=bool(notes))
        return True
    except HoldError as exc:
        cmds.warning(SAY + str(exc))
    finally:
        cmds.undoInfo(closeChunk=True)


def _press(kind, width, label):
    """Run it with the width width() gives now and make it Maya's last command, so G does it again."""
    def go(*args):
        value = width()
        run(kind, value)
        code = ("import sys, maya.cmds as _mhe; _mhe = _mhe.internalVar(userAppDir=True) + "
                "'scripts/MayaTools/MAX_Collections/HoldEdges'; _mhe in sys.path or sys.path.insert(0, _mhe); "
                "import max_hold_edges as _mhe; _mhe.run('%s', %r)" % (kind, value))
        cmds.repeatLast(addCommand='python("%s")' % code, addCommandLabel='Hold Edges %s %.4g' % (label, value))
    return go


def _set_width(name, v):
    """Base Width (OV_BASE) or the free width (OV_FREE): saved; the rows under Base Width follow it."""
    cmds.optionVar(fv=(name, float(v)))
    if name == OV_BASE:
        _show_widths()


def _set_percent(i):
    def go(text):
        cmds.optionVar(iv=(OV_PCT % i, int(text.rstrip('%'))))
        _show_widths()
    return go


def _show_widths():
    for i in range(len(PERCENTS)):
        if cmds.text('MAXHE_w%d' % i, exists=True):
            cmds.text('MAXHE_w%d' % i, e=True, l='%.4g' % row_width(i))


def _get(name):
    def go(*args):
        try:
            v = round(average_length(), 4)
        except HoldError as exc:
            cmds.warning(SAY + str(exc))
            return
        _set_width(name, v)
        cmds.floatField(name, e=True, v=v)
    return go


# ------------------------------------------------------------------ Adjust: sliders that go back to the middle
def pull(x):
    """Slider place (-1 to 1) -> share of the width now: slow near the middle, faster further out."""
    return 1.0 if abs(x) < STILL else (MOST if x > 0 else LEAST) ** (x * x)


def _adjust_row(name, label, ann, change):
    """Label, width (typed), slider. change(share of the width now, undo) while dragged and when let go,
    change(width, True, typed=True)."""
    def let_go(x):
        try:
            change(pull(x), True)
        finally:
            cmds.floatSlider(name, e=True, v=0.0)
    ann += '. Left: down to 5% of the width now, right: up to 200%; let go: back to the middle, drag again to go on'
    cmds.rowLayout(nc=3, adj=3, cw=[(1, 62), (2, 60), (3, 100)], cat=[(1, 'right', 4), (2, 'both', 0), (3, 'both', 2)])
    cmds.text(l=label, al='right', ann=ann)
    cmds.floatField(name + '_w', pre=4, min=0.0, v=0.0, ann=ann, cc=lambda v: change(v, True, typed=True))
    cmds.floatSlider(name, min=-1.0, max=1.0, v=0.0, ann=ann, dc=lambda x: change(pull(x), False), cc=let_go)
    cmds.setParent('..')


def _set_row(name, width):
    """The width a row shows; None: nothing to adjust."""
    cmds.floatField(name + '_w', e=True, en=width is not None, v=width or 0.0)
    cmds.floatSlider(name, e=True, en=width is not None)


# ------------------------------------------------------------------ Adjust > Last Hold
def _show_last(*args):
    if cmds.floatSlider('MAXHE_last', exists=True):
        _set_row('MAXHE_last', offset_of(LAST['nodes'], LAST['support']) or LAST['width'] or base())


def _moved_since():
    """Selected moved points of the last Hold and they are still there (not undone)."""
    for path, v, place in LAST['moved']:
        name = '%s.vtx[%d]' % (path, v)
        if cmds.objExists(name) and max(abs(a - b) for a, b in zip(cmds.pointPosition(name, world=True), place)) < 1e-4:
            return True
    return False


def _last(v, undo, typed=False):
    """The Last Hold row (change of _adjust_row)."""
    now = offset_of(LAST['nodes'], LAST['support'])
    why = ('Select 2 / Select 4 moved lines of the last Hold: go on with those, or Undo that first.' if _moved_since() else
           'points were fixed after the last Hold, so its width cannot change: Undo, then Hold again with the new width.'
           if LAST.get('fixed') else
           'Hold first (with construction history on): Last Hold changes the last Hold.' if now is None else '')
    if why:
        if undo:
            cmds.warning(SAY + why)
            _show_last()
        return
    if DRAG['start'] is None:
        DRAG['start'] = now
    start = DRAG['start']
    width = v if typed else start * v
    if undo:        # the drag ran without undo: back to where it began, then one undo step to here
        DRAG['start'] = None
        set_offset(LAST['nodes'], start, LAST['support'], undo=False)
        if width != start:
            cmds.undoInfo(openChunk=True, chunkName='Hold Edges width')
            try:
                set_offset(LAST['nodes'], width, LAST['support'])
            finally:
                cmds.undoInfo(closeChunk=True)
        LAST['width'] = width = offset_of(LAST['nodes'], LAST['support'])      # each piece stops at its own limit
    else:
        set_offset(LAST['nodes'], width, LAST['support'], undo=False)
    _show_last()


# ------------------------------------------------------------------ Adjust > Select 2, Select 4
def _selected_info(first, second=''):
    cmds.text('MAXHE_found', e=True, l=first)
    cmds.text('MAXHE_room', e=True, l='<span style="color:#%s">%s</span>' % (HINT, second))


def _read_lines(four, near=None):
    return Selected(bool(_ov(OV_FLIP, 0)), four, near)


def _paint_lines(lines, width, words=''):
    kind = 'line' if not lines.corner else 'support' if lines.support else 'corner'
    paint('MAXHE_picture', kind, width / lines.hi, '%.4g%s' % (width, words), lines.outer / lines.hi)


def _show_selected(*args):
    _show(False)


def _show(four):
    """Both rows for what is selected now; the picture and the text: for Select 4 (four) or Select 2."""
    if not cmds.floatSlider(SLIDERS[four], exists=True) or cmds.frameLayout('MAXHE_adjust', q=True, collapse=True):
        return
    found, why = {}, {}
    try:
        many = picked_count()
        if many > MANY:
            for name in SLIDERS.values():
                _set_row(name, 0.0)
            _selected_info('%d edges' % many, 'read when you drag')
            paint('MAXHE_picture', None)
            return
        for f in (False, True):
            try:
                late = f and many > MANY_4 and False in found and found[False].outer
                found[f] = found[False] if late else _read_lines(f, found.get(False))
            except HoldError as exc:
                why[f] = str(exc)
    except Exception as exc:        # never break selecting for these rows
        found, why = {}, {False: 'Not read: %s' % exc}
    for f, name in SLIDERS.items():
        _set_row(name, found[f].widest if f in found else None)
    if not found:
        _selected_info(why[False], 'to adjust its lines' if why[False] == 'Select an edge' else '')
        paint('MAXHE_picture', None)
        return
    lines = found.get(four) or found.get(not four)
    _lines_info(lines, lines.widest, '' if True in found else '<br>Select 4: ' + why[True])
    _paint_lines(lines, lines.widest)


def _span(a, b):
    return '%.4g' % b if b - a < 0.005 * b else '%.4g - %.4g' % (a, b)


def _lines_info(lines, width, more=''):
    """The text beside the picture, with the slider at this width."""
    n = lines.at_max(width)
    notes = (['%d of %d at max' % (n, lines.lines)] if n else []) + (['%d cannot move' % lines.stay] if lines.stay else [])
    _selected_info('%d line%s' % (lines.lines, '' if lines.lines == 1 else 's')
                   + (' + %d support' % lines.support if lines.support else '' if not lines.corner else ' beside')
                   + (', %d point%s stay' % (lines.stuck, '' if lines.stuck == 1 else 's') if lines.stuck else ''),
                   'now %s<br>max %s' % (_span(*lines.now), _span(lines.ends[0], lines.hi))
                   + ('<br>' + ', '.join(notes) if notes else '') + more)


def _slide(four):
    """change of _adjust_row for Select 2 / Select 4 (four)."""
    name = 'Select 4' if four else 'Select 2'

    def go(v, undo, typed=False):
        lines = DRAG['lines']
        try:
            if lines is None:
                lines = _read_lines(four)       # again: the mesh may have changed since it was selected
            start = lines.widest                # 100%
            want = v if typed else start * v
            used = lines.clamp(want)
            end = '' if typed or used == want else ' max' if used < want else ' min'
            if not undo:
                DRAG['lines'] = lines
                if v == 1.0:
                    lines.restore()
                else:
                    lines.live(used)
                _set_row(SLIDERS[four], used)
                _lines_info(lines, used)
                _paint_lines(lines, used, ' (%d%%)%s' % (round(100.0 * used / start), end))
                return
            DRAG['lines'] = None
            if v == 1.0 and not typed:          # back in the middle: nothing changed
                lines.restore()
                _show(four)
                return
            cmds.undoInfo(openChunk=True, chunkName='Hold Edges ' + name)
            try:
                lines.apply(used, keep_uvs=bool(_ov(OV_UVS, 1)))
            finally:
                cmds.undoInfo(closeChunk=True)
            _remember(lines)
            n = lines.at_max(used)
            text = '%s: width %.4g' % (name, used) + (' (%s)' % end.strip() if end else
                                                      ' (%d of %d lines at max)' % (n, lines.lines) if n else '')
            short = typed and abs(used - v) > 1e-4 * max(used, v)
            if short:
                text += ' (from %.4g to %.4g is free here)' % (lines.lo, lines.hi)
            if lines.stuck:
                text += '. %d point%s stay: no clear way to slide' % (lines.stuck, '' if lines.stuck == 1 else 's')
            _say(text, warn=bool(lines.stuck or short))
            _show(four)
        except Exception as exc:
            DRAG['lines'] = None
            if lines is not None:
                lines.restore()
            if undo or not isinstance(exc, HoldError):
                cmds.warning(SAY + ('%s: %s' if isinstance(exc, HoldError) else '%s stopped: %s') % (name, exc))
            _show(four)
    return go


def _remember(lines):
    """Lines of the last Hold moved: its own slider would move them on from its old width."""
    alive = set(n for n in LAST['nodes'] if cmds.objExists(n))
    for p in lines.parts if alive else []:
        if alive & set(cmds.ls(cmds.listHistory(p.m.path) or [], type='polyBevel3') or []):
            v = p.points[0]
            LAST['moved'].append((p.m.path, v, cmds.pointPosition('%s.vtx[%d]' % (p.m.path, v), world=True)))


def _shut(on):
    def go(*args):
        cmds.optionVar(iv=(OV_SHUT, on))
        _show_selected()
        cmds.evalDeferred(lambda: fit(WINDOW), lowestPriority=True)     # after Maya closed / opened the frame
    return go


# ------------------------------------------------------------------ the count line
def count_text():
    """'<b>2 pieces</b> - 24 edges - max width 0.175' (max width: half the shortest side edge);
    meshes picked: '<b>2 meshes</b> - 36 hard edges - max width 0.175'."""
    r = room()
    if r is None:
        return 'Select edges or meshes to hold, or ring edges for Set Length'
    kind, count, edges, half = r
    orange = _hex(_token('cOrange', ORANGE))
    if kind == 'meshes':
        if not edges:
            return u'%d mesh%s \u00b7 no hard edges (borders are skipped)' % (count, '' if count == 1 else 'es')
        text = u'<span style="color:#%s; font-weight:bold">%d mesh%s</span> \u00b7 %d hard edge%s' % (
            orange, count, '' if count == 1 else 'es', edges, '' if edges == 1 else 's')
    else:
        text = u'<span style="color:#%s; font-weight:bold">%d piece%s</span> \u00b7 %d edge%s' % (
            orange, count, '' if count == 1 else 's', edges, '' if edges == 1 else 's')
    if half is not None:
        text += u' \u00b7 max width %.4g' % to_ui(half)
    return text


def _show_count(*args):
    if cmds.text('MAXHE_count', exists=True):
        try:
            text = count_text()
        except Exception as exc:        # never break selecting for a count
            text = 'Count failed: %s' % exc
        cmds.text('MAXHE_count', e=True, l=text)


# ------------------------------------------------------------------ the window
def _paint_flip():
    for i in (0, 1):
        if cmds.button('MAXHE_flip%d' % i, exists=True):
            on = i == _ov(OV_FLIP, 0)
            cmds.button('MAXHE_flip%d' % i, e=True, bgc=_token('cOrange', ORANGE) if on else _token('bgControl', PLAIN))


def _set_flip(i):
    def go(*args):
        cmds.optionVar(iv=(OV_FLIP, i))
        _paint_flip()
        _show_selected()
    return go


def _smooth(*args):
    try:
        on, n = smooth_preview()
        print(SAY + 'Smooth preview %s: %d mesh%s.' % ('on (3)' if on else 'off (1)', n, '' if n == 1 else 'es'))
    except HoldError as exc:
        cmds.warning(SAY + str(exc))


def _columns(form, controls):
    """Place one table row: each control in its column (COLS)."""
    for c, (a, b) in zip(controls, COLS):
        cmds.formLayout(form, e=True, attachForm=[(c, 'top', 0)],
                        attachPosition=[(c, 'left', 1 if a else 0, a), (c, 'right', 0 if b == 100 else 1, b)])


def _table_row(first, second, width):
    """A row: Hold 2, Hold 4, the 2 controls first() and second() make, Set Length, Set Center; its buttons use width().
    Returns the buttons."""
    form = cmds.formLayout()
    made = [cmds.iconTextButton(l=HEADS[col][0], st='textOnly', h=26, bgc=_token('repeatLast', (0.314, 0.314, 0.314)),
                                c=_press(kind, width, HEADS[col][0]), ann=HEADS[col][1]) for kind, col in KINDS]
    _columns(form, made[:2] + [first(), second()] + made[2:])
    cmds.setParent('..')
    return made


def _percent_menu(i):
    menu = cmds.optionMenu('MAXHE_p%d' % i, h=26, ann=HEADS[2][1], cc=_set_percent(i))
    for pct in CHOICES:
        cmds.menuItem(l='%d%%' % pct)
    cmds.optionMenu(menu, e=True, v='%d%%' % _ov(OV_PCT % i, PERCENTS[i]))
    return menu


def _width_field(name, v, ann):
    return cmds.floatField(name, v=v, min=0, pre=4, h=26, ann=ann, cc=lambda x: _set_width(name, x))


def _setting(label, ann=''):
    """A Settings row: the label left (as wide in every row), the controls after it."""
    cmds.rowLayout(nc=3, adj=3, h=24, cw=[(1, 96), (2, 70)], cat=[(1, 'left', 2), (2, 'both', 0), (3, 'both', 2)])
    cmds.text(l=label, al='left', ann=ann)


def open_hold_edges(*args):
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW, window=True)
    if cmds.windowPref(WINDOW, exists=True):
        cmds.windowPref(WINDOW, remove=True)
    header = _token('headerModel', (0.391, 0.336, 0.287))
    _keep_old()
    cmds.window(WINDOW, title='Hold Edges', rtf=True, mnb=False, mxb=False, w=450)
    cmds.columnLayout(adj=True)
    # count line + what to select; in a formLayout, so a long line never widens the window
    form = cmds.formLayout(h=40)
    count = cmds.text('MAXHE_count', l='', al='center', h=20,
                      ann='The selected edges: pieces (joined by a point), edges, and the widest hold they have room for. '
                          'Meshes selected: meshes, their hard edges (Hold holds these)')
    hint = cmds.text(l='<span style="color:#%s">Hold: edges or meshes &middot; Set Length: ring edges</span>' % HINT,
                     al='center', h=18, ann=HEADS[4][1])
    cmds.formLayout(form, e=True, attachForm=[(count, 'top', 2), (count, 'left', 4), (count, 'right', 4),
                                              (hint, 'left', 4), (hint, 'right', 4)],
                    attachControl=[(hint, 'top', 0, count)])
    cmds.setParent('..')
    # Base Width, the table (a header row, the percent rows), the free row
    cmds.columnLayout(adj=True, rs=3, cat=('both', 6))
    ann = 'The width of 100% (scene unit): type it, or Get. The rows below follow it'
    cmds.rowLayout(nc=3, adj=2, cw=[(1, 72), (3, 96)], cat=[(1, 'left', 2), (2, 'both', 2), (3, 'both', 0)])
    cmds.text(l='Base Width', al='left', font='boldLabelFont', ann=ann)
    _width_field(OV_BASE, base(), ann)
    get = cmds.button(l='Get', h=26, w=96, bgc=_token('cOrange', ORANGE), c=_get(OV_BASE),
                      ann='The average length of the selected edges becomes the Base Width')
    cmds.setParent('..')
    cmds.separator(h=8, st='in')
    form = cmds.formLayout()
    _columns(form, [cmds.text(l=t, bgc=header, h=22, al='center', ann=a) for t, a in HEADS])
    cmds.setParent('..')
    marks = []
    for i in range(len(PERCENTS)):
        marks += _table_row(lambda: _percent_menu(i),
                            lambda: cmds.text('MAXHE_w%d' % i, l='%.4g' % row_width(i), h=26, al='center',
                                              ann=HEADS[3][1] + ': the percent of Base Width'),
                            lambda i=i: row_width(i))
    cmds.separator(h=8, st='in')
    marks += _table_row(lambda: cmds.button(l='Get', h=26, bgc=_token('bgControl', PLAIN), c=_get(OV_FREE),
                                            ann='The average length of the selected edges into this row'),
                        lambda: _width_field(OV_FREE, free(), 'A width of its own, Base Width does not change it: '
                                                              'type it, or Get'), free)
    cmds.text(l='<span style="color:#%s">Support = 2 x Width &middot; Set Length and Set Center use Width</span>' % HINT, al='left', h=18)
    cmds.setParent('..')
    # Adjust
    cmds.frameLayout('MAXHE_adjust', l='Adjust', bgc=header, mw=6, mh=6, cll=True, cl=bool(_ov(OV_SHUT, 0)),
                     cc=_shut(1), ec=_shut(0))
    cmds.columnLayout(adj=True, rs=3)
    _adjust_row('MAXHE_last', 'Last Hold', 'Drag: the width of the last Hold changes live; one undo step per drag', _last)
    ann = ('Drag: %s, live; one undo step per drag. Any mesh, history not needed. The whole line moves, the '
           'selected corner stays')
    _adjust_row(SLIDERS[False], 'Select 2', ann % 'only the line on each side of the selected edges to Width'
                + '. A hold line selected: only that line moves', _slide(False))
    _adjust_row(SLIDERS[True], 'Select 4', ann % 'the lines on each side of the selected edges to Width, the next ones '
                                                 'out to 2 x Width', _slide(True))
    form = cmds.formLayout()
    picture = cmds.text('MAXHE_picture', l='', w=SIZE[0], h=SIZE[1])
    side = cmds.columnLayout(adj=True, rs=2)
    cmds.text('MAXHE_found', l='', al='left')
    cmds.text('MAXHE_room', l='', al='left')
    cmds.separator(h=6, st='none')
    cmds.text(l=' &nbsp; '.join('<font color="#%s">&#9632;</font> <font color="#%s">%s</font>' % (colour, HINT, text) for colour, text in
                                ((PICKED, 'picked'), (MOVES, 'moves'), (STAYS, 'stays'))), al='left')
    cmds.formLayout(form, e=True, attachForm=[(picture, 'left', 0), (picture, 'top', 2), (side, 'top', 6), (side, 'right', 0)],
                    attachControl=[(side, 'left', 10, picture)])
    for _ in range(4):
        cmds.setParent('..')
    # Settings
    cmds.frameLayout(l='Settings', bgc=header, mw=6, mh=6)
    cmds.columnLayout(adj=True, rs=3)
    ann = ('Set Length: which end of each ring edge stays. Auto: the side on the sharper corner. Flip: the other side. '
           'Select 2: a clear corner always stays; without one, Flip swaps the line that moves')
    _setting('Keep side', ann)
    cmds.button('MAXHE_flip0', l='Auto', h=22, c=_set_flip(0), ann=ann)
    cmds.button('MAXHE_flip1', l='Flip', h=22, c=_set_flip(1), ann=ann)
    cmds.setParent('..')
    ann = 'Set Length, Set Center, Select 2 and Select 4 move points with their UVs'
    _setting('Preserve UVs', ann)
    cmds.checkBox('MAXHE_uvs', l='', v=bool(_ov(OV_UVS, 1)), h=22, ann=ann, cc=lambda v: cmds.optionVar(iv=(OV_UVS, int(bool(v)))))
    cmds.text(l='')
    cmds.setParent('..')
    ann = "Maya's 1 / 3 keys as one button, on the meshes of the selection: 1 becomes 3, 3 becomes 1"
    _setting('Smooth preview', ann)
    cmds.button(l='Toggle', h=22, c=_smooth, ann=ann)
    cmds.text(l='<span style="color:#%s">1 &harr; 3</span>' % HINT, al='left', ann=ann)
    cmds.setParent('..')
    cmds.text(l='<span style="color:#%s">Wrong side? Also pick one edge of the side to keep.</span>' % HINT, al='left', h=18)
    cmds.setParent('..')
    cmds.setParent('..')
    cmds.text(l='More products: <a href="https://%s" style="color:#%s">%s</a>' % (PRODUCTS, _hex(_token('cOrange', ORANGE)), PRODUCTS),
              hl=True, al='center', h=22, ann='Open the website')
    _paint_flip()
    _show_last()
    try:        # the repeat icon of MAX Collections (missing: no icon)
        mel.eval('if (!`exists maxIconTextButton`) source "%sscripts/MayaTools/MAX_Collections/MAX_Collections_Widgets.mel";'
                 % cmds.internalVar(userAppDir=True))
        for b in marks:
            mel.eval('maxIconTextButton("%s", "-repeatCorner 1 -cornerIcon MAX_Collections/HoldEdges/repeat-last.png");' % b)
    except Exception:
        pass
    _show_count()
    cmds.scriptJob(event=['SelectionChanged', _show_count], parent=WINDOW)
    for event in ('SelectionChanged', 'Undo', 'Redo'):
        cmds.scriptJob(event=[event, _show_selected], parent=WINDOW)
    for event in ('Undo', 'Redo'):
        cmds.scriptJob(event=[event, _show_last], parent=WINDOW)
    cmds.showWindow(WINDOW)
    _show_selected()
    cmds.setFocus(get)      # not the Base Width field: hotkeys would be typed into it


if __name__ == "__main__":
    open_hold_edges()
