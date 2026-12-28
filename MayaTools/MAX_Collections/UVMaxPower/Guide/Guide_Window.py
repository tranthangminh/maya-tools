# UV Max Power - Guide: the window. Top: the pages in working order; 3 steps with moving pictures
# (Guide_Pictures.py); what each button of the tab does, with its icon (the words: Guide_Pages.py); Back / Next.
# A window of its own (Qt) over Maya: the tool can be used beside it. Opened by the ? button left of Map size
# (Guide_Button.mel). The pictures move only while the window is seen.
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

import os
import time

import maya.cmds as cmds
import maya.mel as mel
import maya.OpenMayaUI as omui

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    try:
        from PySide2 import QtCore, QtGui, QtWidgets
        from shiboken2 import wrapInstance
    except ImportError:
        QtWidgets = None

from UVMaxPower.Guide.Guide_Pages import PAGES, SMART
from UVMaxPower.Guide.Guide_Pictures import GREEN, HIGH, PICTURES, RED, WIDE, YELLOW, token

NAME = "UVMaxPowerGuide"
SIZE = (1040, 880)
FRAME_MS = 40
PANEL, CARD, CONTROL = "#444444", "#2b2b2b", token("bgControl", "#5d5d5d")
HEADER, ON_GREEN = token("headerUV", "#4b5b53"), "#0c2419"
_Widget = QtWidgets.QWidget if QtWidgets else object
_Frame = QtWidgets.QFrame if QtWidgets else object


def _scale():
    """Maya's interface scaling."""
    try:
        return omui.MQtUtil.dpiScale(100.0) / 100.0
    except (AttributeError, RuntimeError):
        return 1.0


def _icon_file(name):
    """The file or Maya resource of an icon, "" when this Maya does not have it (as in the panel)."""
    path = ":/" + name
    if "/" in name:         # __file__ is asked here: a file pasted in the Script Editor has none
        path = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/") + "/" + name
    return path if QtCore.QFile.exists(path) else ""


def _icon(name, wide, high, widget):
    """An icon drawn at this size, sharp on a high resolution screen; None: there is none."""
    path = _icon_file(name)
    if not path:
        return None
    sharp = widget.devicePixelRatioF() if hasattr(widget, "devicePixelRatioF") else 1.0
    reader = QtGui.QImageReader(path)
    size = reader.size()
    if not size.isValid():
        return None
    size.scale(int(wide * sharp), int(high * sharp), QtCore.Qt.KeepAspectRatio)
    reader.setScaledSize(size)
    image = QtGui.QPixmap.fromImage(reader.read())
    image.setDevicePixelRatio(sharp)
    return image


class _Picture(_Widget):
    """One moving picture; "smart": the 4 pictures of the frame Straighten, one lit after the other."""

    def __init__(self, name, scale):
        super(_Picture, self).__init__()
        self.name, self.scale, self.start = name, scale, time.time()
        self.setFixedHeight(int(150 * scale))
        self.icons = None

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        try:
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            if self.name == "smart":
                self._smart(p, time.time() - self.start)
                return
            p.fillRect(self.rect(), QtGui.QColor("#1f1f1f"))
            k = min(self.width() / WIDE, self.height() / HIGH)
            p.translate((self.width() - WIDE * k) / 2.0, (self.height() - HIGH * k) / 2.0)
            p.scale(k, k)
            PICTURES[self.name](p, time.time() - self.start)
        finally:
            p.end()

    def _smart(self, p, t):
        s, gap = self.scale, 4 * self.scale
        w, h = (self.width() - gap) / 2.0, (self.height() - gap) / 2.0
        if self.icons is None:
            self.icons = [_icon(icon, w - 12 * s, 36 * s, self) for icon, _ in SMART]
        font = QtGui.QFont(self.font())
        font.setPixelSize(int(11 * s))
        p.setFont(font)
        lit = int(t / 1.6) % len(SMART)
        for i, (_, words) in enumerate(SMART):
            box = QtCore.QRectF((i % 2) * (w + gap), (i // 2) * (h + gap), w, h)
            p.fillRect(box, QtGui.QColor(CONTROL))
            image = self.icons[i]
            if image is not None:
                sharp = image.devicePixelRatio()
                p.drawPixmap(QtCore.QPointF(box.x() + (w - image.width() / sharp) / 2.0, box.y() + 4 * s), image)
            p.setPen(QtGui.QColor("#ffffff"))
            p.drawText(QtCore.QRectF(box.x() + 4 * s, box.y() + 41 * s, w - 8 * s, h - 42 * s),
                       int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop | QtCore.Qt.TextWordWrap), words)
            if i == lit:
                p.setPen(QtGui.QPen(QtGui.QColor(GREEN), 2 * s))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawRect(box.adjusted(s, s, -s, -s))


class _Row(_Frame):
    """One button: its icon, its name, what it does. A click opens its tab and frame in the panel."""

    def __init__(self, row, icon_wide, tab, key, scale):
        super(_Row, self).__init__()
        icon, name, words = row
        self.go = (tab, key)
        self.setObjectName("row")
        line = QtWidgets.QHBoxLayout(self)
        line.setContentsMargins(int(8 * scale), int(3 * scale), int(6 * scale), int(4 * scale))
        line.setSpacing(int(8 * scale))
        if icon_wide:
            pic = QtWidgets.QLabel()
            pic.setFixedWidth(int(icon_wide * scale))
            pic.setAlignment(QtCore.Qt.AlignCenter)
            if icon in ("red", "yellow"):
                light = QtGui.QPixmap(int(10 * scale), int(12 * scale))
                light.fill(QtGui.QColor(RED if icon == "red" else YELLOW))
                pic.setPixmap(light)
            elif icon:
                image = _icon(icon, icon_wide * scale, 26 * scale, self)
                if image is not None:
                    pic.setPixmap(image)
            line.addWidget(pic)
        text = QtWidgets.QLabel('<span style="color:#ffffff">%s</span><br><span style="color:#b8b8b8; font-size:%dpx">%s</span>'
                                % (name, int(11 * scale), words.replace(">", "&gt;")))
        text.setWordWrap(True)
        line.addWidget(text, 1)
        if tab:
            self.setCursor(QtCore.Qt.PointingHandCursor)
            self.setToolTip("Click: show it in the panel (%s tab)" % tab)

    def mouseReleaseEvent(self, event):
        if self.go[0] and self.rect().contains(event.pos()):
            mel.eval('UVMP_GuideGo("%s", "%s")' % self.go)


def _button(text, call, green=False):
    b = QtWidgets.QPushButton(text)
    b.setFocusPolicy(QtCore.Qt.NoFocus)
    b.setProperty("green", green)
    b.clicked.connect(lambda *args: call())
    return b


def _label(text, style=""):
    out = QtWidgets.QLabel(text)
    out.setWordWrap(True)
    out.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
    out.setStyleSheet(style)
    return out


class Guide(_Widget):
    def __init__(self, page, parent=None):
        super(Guide, self).__init__(parent)
        s = self.scale = _scale()
        self.setObjectName(NAME)
        self.setWindowTitle("UV Max Power - Guide")
        self.setWindowFlags(QtCore.Qt.Window)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setAttribute(QtCore.Qt.WA_StyledBackground)
        self.setStyleSheet("""
            #%s, #page, #columns { background: %s; }
            QLabel { color: #dddddd; font-size: %dpx; background: transparent; }
            QPushButton { background: %s; color: #eeeeee; border: 0px; border-radius: 0px; padding: %dpx %dpx; font-size: %dpx; }
            QPushButton:hover { background: #6b6b6b; }
            QPushButton[green="true"] { background: %s; color: %s; }
            #card { background: %s; }
            #box { background: #383838; }
            #row { background: transparent; border: 0px; border-top: 1px solid %s; }
            #row:hover { background: #4a4a4a; }
            QScrollArea { background: transparent; border: 0px; }
            """ % (NAME, PANEL, 12 * s, CONTROL, 6 * s, 14 * s, 12 * s, GREEN, ON_GREEN, CARD, PANEL))
        self.main = QtWidgets.QVBoxLayout(self)
        self.main.setContentsMargins(0, 0, 0, 0)
        self.body = None
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        room = self._screen()
        self.resize(min(int(SIZE[0] * s), int(room.width() * 0.95)), min(int(SIZE[1] * s), int(room.height() * 0.9)))
        self.move(room.center() - self.rect().center())
        self.show_page(page)

    def _screen(self):
        """The free room of the screen Maya is on."""
        over = self.parentWidget()
        screen = None
        if over is not None and hasattr(QtGui.QGuiApplication, "screenAt"):         # Qt 5.10, Maya 2020
            screen = QtGui.QGuiApplication.screenAt(over.geometry().center())
        return (screen or QtGui.QGuiApplication.primaryScreen()).availableGeometry()

    # ---- the pictures move only while they are seen
    def showEvent(self, event):
        self.timer.start(FRAME_MS)

    def hideEvent(self, event):
        self.timer.stop()

    def _tick(self):
        if not self.isMinimized():
            for picture in self.pictures:
                picture.update()

    def keyPressEvent(self, event):
        way = {QtCore.Qt.Key_Left: -1, QtCore.Qt.Key_Right: 1}.get(event.key())
        if way:
            self.show_page(max(0, min(len(PAGES) - 1, self.page + way)))
        elif event.key() == QtCore.Qt.Key_Escape:
            self.close()

    # ---- one page
    def show_page(self, number):
        s, self.page = self.scale, number
        title, tab, steps, columns, tip = PAGES[number]
        old, self.body = self.body, QtWidgets.QWidget()
        self.body.setObjectName("page")
        page = QtWidgets.QVBoxLayout(self.body)
        page.setContentsMargins(int(12 * s), int(10 * s), int(12 * s), int(10 * s))
        page.setSpacing(int(10 * s))
        page.addLayout(self._flow())
        page.addLayout(self._steps(steps))
        page.addWidget(_label("What each button does", "color:#ffffff; font-size:%dpx;" % int(14 * s)))
        page.addWidget(self._columns(columns, tab), 1)
        page.addWidget(_label("Tip: " + tip, "background:%s; border-left:%dpx solid %s; padding:%dpx;"
                              % (CARD, int(3 * s), YELLOW, int(7 * s))))
        page.addLayout(self._bottom(tab))
        self.main.addWidget(self.body)
        if old is not None:
            self.main.removeWidget(old)
            old.hide()
            old.deleteLater()       # not now: its own button may be running this

    def _flow(self):
        line = QtWidgets.QHBoxLayout()
        line.setSpacing(2)
        for i, page in enumerate(PAGES):
            name = page[0] + (u"  \u203a" if 0 < i < len(PAGES) - 1 else "")
            line.addWidget(_button(name, lambda n=i: self.show_page(n), i == self.page), 1)
        return line

    def _steps(self, steps):
        s, self.pictures = self.scale, []
        line = QtWidgets.QHBoxLayout()
        line.setSpacing(int(10 * s))
        for title, picture, words in steps:
            card = QtWidgets.QFrame()
            card.setObjectName("card")
            inside = QtWidgets.QVBoxLayout(card)
            inside.setContentsMargins(int(8 * s), int(8 * s), int(8 * s), int(8 * s))
            inside.setSpacing(int(3 * s))
            self.pictures.append(_Picture(picture, s))
            inside.addWidget(self.pictures[-1])
            inside.addWidget(_label(title, "color:#ffffff; font-size:%dpx;" % int(14 * s)))
            inside.addWidget(_label(words), 1)
            line.addWidget(card, 4 if picture == "smart" else 3)
        return line

    def _columns(self, columns, tab):
        s = self.scale
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        inside = QtWidgets.QWidget()
        inside.setObjectName("columns")
        line = QtWidgets.QHBoxLayout(inside)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(int(10 * s))
        for frames in columns:
            column = QtWidgets.QVBoxLayout()
            column.setSpacing(int(10 * s))
            for title, key, rows in frames:
                box = QtWidgets.QFrame()
                box.setObjectName("box")
                stack = QtWidgets.QVBoxLayout(box)
                stack.setContentsMargins(0, 0, 0, 0)
                stack.setSpacing(0)
                if title.strip():
                    stack.addWidget(_label(title, "color:#ffffff; background:%s; padding:%dpx %dpx;" % (HEADER, int(4 * s), int(8 * s))))
                wide = max([0] + [62 if row[0].startswith("icons/") else 26 if row[0].count(".") else 10 for row in rows if row[0]])
                for row in rows:
                    stack.addWidget(_Row(row, wide, tab, key, s))
                column.addWidget(box)
            column.addStretch(1)
            line.addLayout(column, 1)
        area.setWidget(inside)
        return area

    def _bottom(self, tab):
        line = QtWidgets.QHBoxLayout()
        last = self.page == len(PAGES) - 1
        line.addWidget(_button("Back", lambda: self.show_page(max(0, self.page - 1))))
        line.addStretch(1)
        line.addWidget(QtWidgets.QLabel("Page %d of %d" % (self.page + 1, len(PAGES))))
        line.addStretch(1)
        if tab:
            line.addWidget(_button("Open the %s tab" % tab, lambda: mel.eval('UVMP_GuideGo("%s", "")' % tab)))
        line.addWidget(_button("Close" if last else "Next", self.close if last else lambda: self.show_page(self.page + 1), True))
        return line


def guide_open(tab=""):
    """Open the window on the page of the tab the panel shows; the first time ever on the first page."""
    if QtWidgets is None:
        return "Guide: this Maya has no PySide, the window cannot open."
    for old in QtWidgets.QApplication.topLevelWidgets():
        if old.objectName() == NAME:
            old.close()
    page = 0
    if cmds.optionVar(exists="UVMP_GuideSeen"):
        page = ([i for i, p in enumerate(PAGES) if p[1] == tab and tab] + [0])[0]
    cmds.optionVar(intValue=("UVMP_GuideSeen", 1))
    try:
        to_int = long  # noqa: F821 (Python 2)
    except NameError:
        to_int = int
    over = omui.MQtUtil.mainWindow()
    window = Guide(page, wrapInstance(to_int(over), QtWidgets.QWidget) if over else None)
    window.show()
    globals()["_WINDOW"] = window       # else Python may let it go
    return "Guide: open."
