# UV Max Power - Guide: the moving pictures of the steps, drawn with Qt (no image or video files: sharp at any
# interface scale, in the tool's colours). One function per picture in PICTURES, it gets a painter in a space of
# WIDE x HIGH units and the time in seconds. Every picture moves for a moment, then rests, and starts again (CYCLE).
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

import maya.mel as mel

try:
    from PySide6 import QtCore, QtGui
except ImportError:
    try:
        from PySide2 import QtCore, QtGui
    except ImportError:         # no Qt: Guide_Window says so
        QtCore = QtGui = None

WIDE, HIGH = 190.0, 130.0
CYCLE = 4.5
DARK, PALE, GREY, LINE = "#111111", "#dddddd", "#666666", "#888888"


def token(name, fallback):
    """A MAX Collections theme colour as '#rrggbb', the same colour when the theme is not there."""
    try:
        v = mel.eval("global float $gMAX_%s[]; $tmp_uvmp_guide = $gMAX_%s;" % (name, name))
        if v and len(v) == 3:
            return "#%02x%02x%02x" % tuple(int(c * 255 + 0.5) for c in v)
    except RuntimeError:
        pass
    return fallback


GREEN, BLUE, ORANGE = token("cGreen", "#5fad88"), token("cActive", "#5285a6"), token("cOrange", "#db9456")
CYAN, YELLOW, RED = token("cCyan", "#48aab5"), token("cYellow", "#bfb23a"), token("cRed", "#e9595c")


# ---------------------------------------------------------------- helpers

def _go(t, start=0.12, end=0.5):
    """0 -> 1 between these parts of the cycle, soft at both ends."""
    k = max(0.0, min(1.0, ((t / CYCLE) % 1.0 - start) / (end - start)))
    return k * k * (3 - 2 * k)


def _blink(t):
    """1 -> 0.3 -> 1 every 1.5 seconds."""
    return 0.3 + 0.7 * abs((t / 1.5) % 1.0 * 2 - 1)


def _box(p, x, y, w, h, colour, alpha=1.0, edge=DARK, dash=False):
    p.setOpacity(alpha)
    pen = QtGui.QPen(QtGui.QColor(edge), 1.0)
    if dash:
        pen.setStyle(QtCore.Qt.DashLine)
    p.setPen(pen)
    p.setBrush(QtGui.QColor(colour) if colour else QtCore.Qt.NoBrush)
    p.drawRect(QtCore.QRectF(x, y, w, h))
    p.setOpacity(1.0)


def _fly(p, k, box, colour, way=(0, 0), turn=0.0, size=1.0):
    """box = (x, y, w, h), the place it lands on. k 0: moved by way, turned, scaled; 1: there."""
    x, y, w, h = box
    far = 1.0 - k
    p.save()
    p.translate(x + w / 2.0 + way[0] * far, y + h / 2.0 + way[1] * far)
    p.rotate(turn * far)
    s = 1.0 + (size - 1.0) * far
    p.scale(s, s)
    _box(p, -w / 2.0, -h / 2.0, w, h, colour)
    p.restore()


def _words(p, x, y, text, colour=PALE, size=11):
    font = QtGui.QFont(p.font())
    font.setPixelSize(size)
    p.setFont(font)
    p.setPen(QtGui.QColor(colour))
    p.drawText(QtCore.QPointF(x, y), text)


def _tile(p):
    _box(p, 40, 10, 110, 110, None, edge=LINE, dash=True)


def _cube(p, colour, alpha=1.0, edge=DARK, wide=1.0):
    faces = (((95, 18), (138, 40), (95, 62), (52, 40)), ((52, 40), (95, 62), (95, 112), (52, 90)),
             ((138, 40), (95, 62), (95, 112), (138, 90)))
    p.setOpacity(alpha)
    p.setPen(QtGui.QPen(QtGui.QColor(edge), wide))
    for shade, points in zip((100, 125, 160), faces):
        p.setBrush(QtGui.QColor(colour).darker(shade))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in points]))
    p.setOpacity(1.0)


def _checker(p, x, y, w, cells, colour=GREEN):
    step = w / float(cells)
    p.setPen(QtCore.Qt.NoPen)
    for i in range(cells):
        for j in range(cells):
            p.setBrush(QtGui.QColor(colour if (i + j) % 2 else PALE))
            p.drawRect(QtCore.QRectF(x + i * step, y + j * step, step, step))
    _box(p, x, y, w, w, None)


# ---------------------------------------------------------------- the pictures

def _clean(p, t):
    p.translate(95, 65)
    p.rotate(-28 * (1 - _go(t)))
    p.translate(-95, -65)
    _cube(p, BLUE)


def _select(p, t):
    k = _blink(t)
    _cube(p, BLUE)
    _cube(p, GREEN, 1.0 - k, GREEN, 2.0)


def _flow(p, t):
    for i, colour in enumerate((GREEN, YELLOW, ORANGE, BLUE, CYAN)):
        k = _go(t, 0.05 + i * 0.1, 0.2 + i * 0.1)
        _fly(p, k, (13 + i * 34, 50, 28, 28), colour, (0, 28), size=0.5)
        if i < 4:
            _words(p, 42 + i * 34, 68, u"\u203a", LINE)


def _pack(p, t):
    k = _go(t)
    _tile(p)
    for box, colour, way, turn in (((42, 12, 58, 48), GREEN, (-40, 56), 40), ((103, 12, 45, 48), BLUE, (42, 30), -30),
                                   ((42, 63, 32, 55), ORANGE, (-38, -30), 60), ((77, 63, 71, 26), CYAN, (30, 34), 20),
                                   ((77, 92, 71, 26), YELLOW, (36, -72), -50)):
        _fly(p, k, box, colour, way, turn, 0.8)


def _unwrap(p, t):
    k = _go(t, 0.1, 0.55)
    _cube(p, GREEN, 1.0 - k)
    for i, j in ((1, 0), (0, 1), (1, 1), (2, 1), (1, 2)):
        p.save()
        p.translate(95, 65)
        p.scale(0.4 + 0.6 * k, 0.4 + 0.6 * k)
        _box(p, -51 + i * 34, -51 + j * 34, 34, 34, GREEN, k)
        p.restore()
    if k > 0.9:
        _box(p, 40, 10, 110, 110, None, (k - 0.9) * 10, LINE, True)


def _texel_get(p, t):
    _checker(p, 22, 28, 74, 4)
    _checker(p, 118, 40, 50, 2)
    _box(p, 19, 25, 80, 80, None, _blink(t), GREEN)


def _texel_scale(p, t):
    k = _go(t)
    _checker(p, 20, 32, 66, 4)
    side = 34 + 32 * k
    _checker(p, 137 - side / 2.0, 65 - side / 2.0, side, 4)


def _texel_heat(p, t):
    k = _go(t, 0.35, 0.6)
    _box(p, 28, 34, 62, 62, GREEN)
    _box(p, 100, 34, 62, 62, RED)
    _box(p, 100, 34, 62, 62, GREEN, k)
    _words(p, 44, 112, "100%")
    _words(p, 116, 112, "100%" if k > 0.5 else "120%")


def _group_pick(p, t):
    k = _blink(t)
    for box, picked in (((32, 30, 42, 42), 1), ((80, 30, 32, 58), 1), ((124, 58, 42, 30), 0)):
        _box(p, *(box + (BLUE if picked else GREY,)))
        if picked:
            _box(p, *(box + (GREEN, 1.0 - k)))


def _group_new(p, t):
    k = _go(t)
    p.save()
    p.translate(-28 * (1 - k), 22 * (1 - k))
    _box(p, 60, 24, 42, 42, BLUE)
    _box(p, 106, 24, 32, 58, BLUE)
    _box(p, 55, 19, 88, 68, None, edge=ORANGE, dash=True)
    p.restore()


def _group_pin(p, t):
    k = _go(t)
    _tile(p)
    _box(p, 42, 12, 50, 44, YELLOW)
    _words(p, 58, 38, "pin", "#222222")
    _fly(p, k, (95, 12, 53, 44), BLUE, (28, 50), 25)
    _fly(p, k, (42, 59, 50, 59), GREEN, (-34, 14), -20)
    _fly(p, k, (95, 59, 53, 59), CYAN, (34, 30), 40)


def _packer(p, t):
    for i, name in enumerate(("MAX (exact)", "MAX (size tiers)", "Smart (Maya + search)", "Maya")):
        _box(p, 24, 12 + i * 27, 142, 23, GREEN if not i else "#4a4a4a", edge="#2b2b2b")
        _words(p, 33, 28 + i * 27, name, "#0c2419" if not i else PALE)


def _results(p, t):
    now = int(t / 1.2) % 3
    for i in range(3):
        x = 11 + i * 58
        _box(p, x, 30, 52, 52, "#333333", edge=GREEN if i == now else "#555555")
        for (a, b, w, h), colour in zip((((3, 3, 26, 22), (31, 3, 18, 30), (3, 27, 26, 22), (31, 35, 18, 14)),
                                         ((3, 3, 46, 14), (3, 19, 20, 30), (25, 19, 24, 14), (25, 35, 24, 14)),
                                         ((3, 3, 20, 30), (25, 3, 24, 20), (25, 25, 24, 24), (3, 35, 20, 14)))[i],
                                        (GREEN, BLUE, ORANGE, CYAN)):
            _box(p, x + a, 30 + b, w, h, colour)
        _words(p, x + 14, 98, ("84%", "83%", "81%")[i], PALE if i == now else LINE)


def _lights(p, t, colours):
    for i, (name, colour) in enumerate(zip(("Self-overlap", "Padding", "Flipped", "Zero UV"), colours)):
        on = (t / CYCLE) % 1.0 > 0.1 + i * 0.12
        _box(p, 40, 17 + i * 26, 10, 12, colour if on else GREY, edge="#2b2b2b")
        _words(p, 60, 27 + i * 26, name)


def _check_all(p, t):
    _lights(p, t, (RED, YELLOW, GREEN, GREEN))


def _check_select(p, t):
    _tile(p)
    _box(p, 48, 20, 46, 46, BLUE)
    _box(p, 104, 20, 36, 60, BLUE)
    _box(p, 74, 50, 46, 46, RED, _blink(t))


def _check_fix(p, t):
    k = _go(t)
    _tile(p)
    _box(p, 48, 20, 46, 46, BLUE)
    _box(p, 104, 20, 36, 46, BLUE)
    _fly(p, k, (48, 72, 46, 42), RED if k < 0.6 else GREEN, (28, -20))


PICTURES = {"clean": _clean, "select": _select, "flow": _flow, "pack": _pack, "unwrap": _unwrap,
            "texel_get": _texel_get, "texel_scale": _texel_scale, "texel_heat": _texel_heat,
            "group_pick": _group_pick, "group_new": _group_new, "group_pin": _group_pin,
            "packer": _packer, "results": _results,
            "check_all": _check_all, "check_select": _check_select, "check_fix": _check_fix}
