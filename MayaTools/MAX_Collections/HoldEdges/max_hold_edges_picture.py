# MAX Hold Edges - Adjust > Select 2 and Select 4: the small picture of a corner that shows which lines move and which
# stay. The same corner every time, not the mesh. Painted with Qt into a Maya text control (a QLabel);
# without PySide there is no picture, the sliders work. Python 2 and 3 (Maya 2018-2027).
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/HoldEdges")
    import max_hold_edges as _tool
    _tool.open_hold_edges()

import maya.OpenMayaUI as omui

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    try:
        from PySide2 import QtCore, QtGui, QtWidgets
        from shiboken2 import wrapInstance
    except ImportError:
        QtGui = None

SIZE = (200, 124)       # of the picture, and of its text control
PICKED, MOVES, STAYS = 'ef9f27', '4aa3f0', '262626'
GROUND, LEFT, RIGHT, WORDS = '383838', '6b6b6b', '858585', 'dddddd'
HALF, TOP, DROP, TALL = 88.0, 22.0, 26.0, 64.0      # the corner: half its width, its top, how far the sides drop, height
FAR = 80.0              # where the widest line is, from the corner
HELD = 16.0             # the other hold line, when one line is adjusted


def fit(window):
    """The window as tall as what it shows now (Maya does not always follow a frame that opens or closes)."""
    found = omui.MQtUtil.findWindow(window) if QtGui else None
    if found:
        box = wrapInstance(int(found), QtWidgets.QWidget)
        box.resize(box.width(), box.sizeHint().height())


def _lines(kind, share, outer):
    """[(distance from the corner, colour)]; the picked line last, on top."""
    x = share * FAR
    if kind == 'line':
        return [(-HELD, STAYS), (0.0, STAYS), (x, PICKED)]
    if kind == 'support':
        return [(-x, MOVES), (-x / 2, MOVES), (x / 2, MOVES), (x, MOVES), (0.0, PICKED)]
    far = min(outer * FAR, HALF - 2.0)
    return ([(-far, STAYS), (far, STAYS)] if outer else []) + [(-x, MOVES), (x, MOVES), (0.0, PICKED)]


def paint(control, kind, share=0.0, words='', outer=0.0):
    """kind 'corner' (Select 2: the picked edge stays), 'support' (Select 4), 'line' (the picked line moves),
    None: nothing to adjust, a pale corner. share: 0 to 1, the width of the widest one it can be; outer:
    where the lines further out stay, in the same measure (0: none)."""
    if QtGui is None:
        return
    found = omui.MQtUtil.findControl(control)
    if not found:
        return
    if not wrapInstance(int(found), QtWidgets.QWidget).inherits('QLabel'):
        return
    label = wrapInstance(int(found), QtWidgets.QLabel)
    scale = omui.MQtUtil.dpiScale(100.0) / 100.0            # Maya's interface scaling
    sharp = label.devicePixelRatioF() if hasattr(label, 'devicePixelRatioF') else 1.0
    image = QtGui.QPixmap(int(SIZE[0] * scale * sharp), int(SIZE[1] * scale * sharp))
    image.fill(QtGui.QColor('#' + GROUND))
    p = QtGui.QPainter(image)
    try:
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.scale(scale * sharp, scale * sharp)
        p.translate(SIZE[0] / 2.0, 0.0)
        if kind is None:
            p.setOpacity(0.4)
        p.setPen(QtCore.Qt.NoPen)
        for way, colour in ((-1, LEFT), (1, RIGHT)):
            p.setBrush(QtGui.QColor('#' + colour))
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x * way, y) for x, y in (
                (0.0, TOP), (HALF, TOP + DROP), (HALF, TOP + DROP + TALL), (0.0, TOP + TALL))]))
        lines = _lines(kind, max(0.0, min(1.0, share)), outer) if kind else [(0.0, STAYS)]
        for x, colour in lines:
            y = TOP + abs(x) * DROP / HALF
            p.setPen(QtGui.QPen(QtGui.QColor('#' + colour), 1.5 if colour == STAYS else 2.5))
            p.drawLine(QtCore.QPointF(x, y), QtCore.QPointF(x, y + TALL))
        if kind:
            font = QtGui.QFont(label.font())
            font.setPixelSize(11)
            p.setFont(font)
            p.setPen(QtGui.QColor('#' + WORDS))
            p.drawText(QtCore.QRectF(-SIZE[0] / 2.0, 2, SIZE[0], 16), QtCore.Qt.AlignCenter, words)
    finally:
        p.end()
    image.setDevicePixelRatio(sharp)
    label.setPixmap(image)
