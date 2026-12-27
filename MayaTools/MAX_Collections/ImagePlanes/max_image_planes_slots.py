# MAX Image Planes - the 6 slots of the window: a small picture of each side, painted with Qt into Maya text
# controls (QLabel); an image file dropped on one, or a click, is passed on. Python 2 and 3 (Maya 2018-2027).
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/ImagePlanes")
    import max_image_planes as _tool
    _tool.open_image_planes()

import os

import maya.OpenMayaUI as omui

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
    from shiboken2 import wrapInstance

GROUND, BAR, EMPTY, USED, WORDS, PALE = '#383838', '#262626', '#777777', '#db9456', '#dddddd', '#9a9a9a'
BAR_H, KEEP = 18, 256       # the name's strip; pictures are kept this big
_pictures = {}              # (path, file time): QImage


def _picture(path):
    """The picture, small. Null when Qt cannot read the format (Maya may still show it)."""
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return QtGui.QImage()
    if key not in _pictures:
        reader = QtGui.QImageReader(path)
        size = reader.size()
        if size.isValid() and max(size.width(), size.height()) > KEEP:
            size.scale(KEEP, KEEP, QtCore.Qt.KeepAspectRatio)
            reader.setScaledSize(size)
        _pictures[key] = reader.read()
    return _pictures[key]


class Slot(QtCore.QObject):
    """One side. drop(path) and click() are called after Qt is done with the mouse, not inside its event."""

    def __init__(self, control, label, drop, click):
        found = omui.MQtUtil.findControl(control)
        box = wrapInstance(int(found), QtWidgets.QLabel)
        super(Slot, self).__init__(box)             # lives as long as the control
        self.box, self.label, self.drop, self.click = box, label, drop, click
        self.state, self.over = None, False         # state: (path, turn, flip, hidden) or None
        box.setAcceptDrops(True)
        box.setCursor(QtCore.Qt.PointingHandCursor)
        box.installEventFilter(self)

    def show(self, state):
        if state != self.state:
            self.state = state
            self.paint()

    @staticmethod
    def _file(event):
        for url in event.mimeData().urls():
            if url.isLocalFile() and os.path.isfile(url.toLocalFile()):
                return url.toLocalFile()
        return None

    def eventFilter(self, _box, event):
        kind = event.type()
        if kind == QtCore.QEvent.Resize:
            self.paint()
        elif kind in (QtCore.QEvent.DragEnter, QtCore.QEvent.DragMove):
            if not self._file(event):
                return False
            event.setDropAction(QtCore.Qt.CopyAction)
            event.accept()
            self._light(True)
            return True
        elif kind == QtCore.QEvent.DragLeave:
            self._light(False)
        elif kind == QtCore.QEvent.Drop:
            path = self._file(event)
            self._light(False)
            if not path:
                return False
            event.setDropAction(QtCore.Qt.CopyAction)
            event.accept()
            QtCore.QTimer.singleShot(0, lambda: self.drop(path))
            return True
        elif kind == QtCore.QEvent.MouseButtonRelease and event.button() == QtCore.Qt.LeftButton:
            QtCore.QTimer.singleShot(0, self.click)
        return False

    def _light(self, on):
        """A thick frame while a file is over the slot."""
        if on != self.over:
            self.over = on
            self.paint()

    def paint(self):
        w, h = self.box.width(), self.box.height()
        if w < 8 or h < 8:
            return
        ratio = self.box.devicePixelRatioF()
        canvas = QtGui.QPixmap(int(w * ratio), int(h * ratio))
        canvas.setDevicePixelRatio(ratio)
        canvas.fill(QtGui.QColor(GROUND))
        p = QtGui.QPainter(canvas)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        room = QtCore.QRect(2, 2, w - 4, h - BAR_H - 3)
        if self.state:
            path, turn, flip, hidden = self.state
            picture = _picture(path)
            if picture.isNull():
                p.setPen(QtGui.QColor(PALE))
                p.drawText(room, int(QtCore.Qt.AlignCenter) | int(QtCore.Qt.TextWrapAnywhere), os.path.basename(path) or 'no file')
            else:
                look = QtGui.QTransform()
                look.rotate(90 * turn)
                look.scale(-1 if flip else 1, 1)
                picture = picture.transformed(look)
                size = picture.size()
                size.scale(room.size(), QtCore.Qt.KeepAspectRatio)
                place = QtCore.QRect(QtCore.QPoint(0, 0), size)
                place.moveCenter(room.center())
                p.setOpacity(0.25 if hidden else 1.0)
                p.drawImage(place, picture)
                p.setOpacity(1.0)
        else:
            p.setPen(QtGui.QPen(QtGui.QColor(PALE), 2))
            c = room.center()
            p.drawLine(c.x() - 6, c.y(), c.x() + 6, c.y())
            p.drawLine(c.x(), c.y() - 6, c.x(), c.y() + 6)
        strip = QtCore.QRect(0, h - BAR_H, w, BAR_H)
        p.fillRect(strip, QtGui.QColor(BAR))
        p.setPen(QtGui.QColor(WORDS))
        p.drawText(strip, int(QtCore.Qt.AlignCenter), self.label + (' (hidden)' if self.state and self.state[3] else ''))
        pen = QtGui.QPen(QtGui.QColor(USED if self.state or self.over else EMPTY), 2 if self.over else 1)
        if not self.state and not self.over:
            pen.setStyle(QtCore.Qt.DashLine)
        p.setPen(pen)
        p.drawRect(0, 0, w - 1, h - 1)
        p.end()
        self.box.setPixmap(canvas)
