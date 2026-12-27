# MAX Image Planes: reference images around the model, one per side (front, back, left, right, top, bottom), on the
# display layer Image_Plane. Python 2 and 3 (Maya 2018-2027).
# MAX Collections button (Model > Tools): MAX_RunPythonModuleCMD imports this module and calls open_image_planes().
# Pasted alone in the Script Editor's Python tab and run: the window opens too.
#
# Drop an image file on a side, or click it to browse. Each image stands behind the model as its view sees it.
#   Textured Plane: a mesh with the picture, seen from its front only, so opposite sides never hide the model. The view
#     must show textures (6).
#   Image Plane: Maya's own. Shows in every display mode and from both sides: with 2 opposite images, hide one.
#
# Files (all in MAX_Collections/ImagePlanes):
#   max_image_planes.py          this file: the window
#   max_image_planes_slots.py    the 6 slots: small pictures, drop, click
#   max_image_planes_scene.py    the nodes in the scene
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: find the other parts where Install put them.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/ImagePlanes")

import os

import maya.cmds as cmds
import maya.mel as mel

import max_image_planes_scene
import max_image_planes_slots

# The button reloads only this file: reload the parts too, so an edited part works without a restart
try:
    from importlib import reload as _reload     # Python 3
except ImportError:
    _reload = reload                            # Python 2
for _part in (max_image_planes_scene, max_image_planes_slots):
    _reload(_part)

import max_image_planes_scene as scene
from max_image_planes_scene import IMAGE_PLANE, LAYER, OPPOSITE, TEXTURED, ImageError, to_cm, to_ui
from max_image_planes_slots import Slot

WINDOW = 'MAXImagePlanesWindow'
OV_KIND, OV_FOLDER = 'MAXIP_kind', 'MAXIP_folder'       # optionVars
KINDS = ((TEXTURED, 'Textured Plane', 'A mesh with the picture, seen from its front only. The view must show textures (6)'),
         (IMAGE_PLANE, 'Image Plane', "Maya's image plane: shows in every display mode, from both sides. Not a mesh"))
# (side, label, column, row) of the unfolded box
SLOTS = (('top', 'Top', 1, 0), ('left', 'Left', 0, 1), ('front', 'Front', 1, 1), ('right', 'Right', 2, 1), ('back', 'Back', 3, 1),
         ('bottom', 'Bottom', 1, 2))
SLOT_H = 84
NAMES = dict((s[0], s[1]) for s in SLOTS)
FILES = 'Images (*.png *.jpg *.jpeg *.tga *.tif *.tiff *.bmp *.exr *.hdr *.psd *.gif *.iff);;All files (*.*)'
PRODUCTS = 'tranthangminh.github.io/products'
ORANGE, PLAIN = (0.859, 0.580, 0.337), (0.365, 0.365, 0.365)
HINT = '9a9a9a'
SLIDERS = (('height', 'Height', 'Height of the images (scene unit). Top and Bottom follow the width of Front, or the length of the side view'),
           ('distance', 'Distance', 'From the middle to each image (scene unit)'),
           ('opacity', 'Opacity', '0 to 100'))
SHOWN = {}          # side: Slot
DRAG = {}           # slider: its value before the drag


def _token(name, fallback):
    """A MAX Collections theme colour, or the same colour without MAX Collections."""
    try:
        mel.eval('if (!`exists MAX_ThemeInitCMD`) source "%sscripts/MayaTools/MAX_Collections/MAX_Collections_Theme.mel";'
                 % cmds.internalVar(userAppDir=True))
        mel.eval('MAX_ThemeInitCMD();')
        v = mel.eval('global float $gMAX_%s[]; $tmp_maxip = $gMAX_%s;' % (name, name))
        if v and len(v) == 3:
            return tuple(v)
    except Exception:
        pass
    return fallback


def _kind():
    """The kind of the images in the scene; none yet: the one last picked."""
    kinds = [image.kind for image in scene.images().values()]
    if kinds:
        return IMAGE_PLANE if kinds.count(IMAGE_PLANE) * 2 > len(kinds) else TEXTURED
    return cmds.optionVar(q=OV_KIND) if cmds.optionVar(exists=OV_KIND) else TEXTURED


def _say(text=''):
    cmds.text('MAXIP_info', e=True, l=text, ann=text)


def _do(work, *args):
    """A button: what cannot be done is a warning. Then the window shows the scene again."""
    try:
        done = work(*args)
        _say(_advice())
        return done
    except ImageError as exc:
        text = '%s' % exc
        cmds.warning('Image Planes: ' + text)
        _say(text[:1].upper() + text[1:])
    finally:
        refresh()


def _advice():
    """What keeps the images from being seen, or ''."""
    found = scene.images()
    if any(image.kind == TEXTURED for image in found.values()):
        for panel in cmds.getPanel(visiblePanels=True) or []:
            if cmds.getPanel(typeOf=panel) == 'modelPanel' and not (cmds.modelEditor(panel, q=True, displayTextures=True)
                                                                   and cmds.modelEditor(panel, q=True, displayAppearance=True) == 'smoothShaded'):
                return 'Press 6 in a view to see the pictures there'
    for side, image in sorted(found.items()):
        other = found.get(OPPOSITE[side])
        if other and image.kind == other.kind == IMAGE_PLANE and not image.hidden and not other.hidden:
            return '%s and %s cover the model: hide one' % (NAMES[side], NAMES[OPPOSITE[side]])
    return ''


# ---------------------------------------------------------------- the slots
def _add(side, path):
    _do(scene.add, side, path, _kind())


def _browse(side):
    now = scene.images().get(side)
    folder = os.path.dirname(now.path) if now else cmds.optionVar(q=OV_FOLDER) if cmds.optionVar(exists=OV_FOLDER) else ''
    path = cmds.fileDialog2(fileMode=1, caption='Image for ' + NAMES[side], fileFilter=FILES, okCaption='Add',
                            **({'startingDirectory': folder} if folder and os.path.isdir(folder) else {}))
    if path:
        cmds.optionVar(sv=(OV_FOLDER, os.path.dirname(path[0])))
        _add(side, path[0])


def _menu(side, menu):
    """Right-click on a slot."""
    cmds.popupMenu(menu, e=True, deleteAllItems=True)
    image = scene.images().get(side)
    rows = (('Replace...' if image else 'Add...', lambda *a: _browse(side)),
            ('Flip', lambda *a: _do(scene.flip, side)), ('Rotate 90', lambda *a: _do(scene.turn, side)),
            ('Show' if image and image.hidden else 'Hide', lambda *a: _do(scene.show, side, image.hidden)),
            ('Select', lambda *a: cmds.select(image.plane, replace=True)), ('Remove', lambda *a: _do(scene.remove, [side])))
    for i, (label, call) in enumerate(rows):
        cmds.menuItem(label=label, parent=menu, enable=bool(image) or i == 0, command=call)


def refresh(*args):
    """The window shows what is in the scene."""
    if not cmds.window(WINDOW, exists=True):
        return
    found, kind, on = scene.images(), _kind(), scene.layer()
    for side, slot in SHOWN.items():
        image = found.get(side)
        slot.show((image.path, image.turn, image.flip, image.hidden) if image else None)
    for i, _label, _ann in KINDS:
        cmds.button('MAXIP_kind%d' % i, e=True, bgc=ORANGE if i == kind else PLAIN)
    if not DRAG:
        for name, _label, _ann in SLIDERS:
            v, control = scene.value(name), 'MAXIP_' + name
            v = v * 100 if name == 'opacity' else to_ui(v)
            if v > cmds.floatSliderGrp(control, q=True, max=True):
                cmds.floatSliderGrp(control, e=True, max=v * 2)
            cmds.floatSliderGrp(control, e=True, v=v)
    cmds.button('MAXIP_visible', e=True, bgc=ORANGE if on and cmds.getAttr(on + '.visibility') else PLAIN)
    cmds.button('MAXIP_locked', e=True, bgc=ORANGE if on and cmds.getAttr(on + '.displayType') == 2 else PLAIN)


# ---------------------------------------------------------------- the other controls
def _set_kind(kind):
    cmds.optionVar(iv=(OV_KIND, kind))
    lost = _do(scene.convert, kind)
    if lost:
        _say('Not changed, file not found: ' + ', '.join(NAMES[s] for s in lost))


def _slide(name, v, undo):
    """A slider: live while dragged, one undo step when let go."""
    v = v / 100.0 if name == 'opacity' else to_cm(v)
    if not undo:
        DRAG.setdefault(name, scene.value(name))
        scene.set_values({name: v}, undo=False)
        return
    if name in DRAG:
        scene.set_values({name: DRAG.pop(name)}, undo=False)
    _do(scene.set_values, {name: v})


def _toggle(attr, off, on):
    now = scene.layer()
    _do(scene.set_layer, attr, off if now and cmds.getAttr('%s.%s' % (now, attr)) == on else on)


def _pair(a, b):
    """2 buttons of half the width each, in the form just made; the form is closed."""
    form = cmds.setParent(q=True)
    cmds.formLayout(form, e=True, attachForm=[(a, 'left', 0), (a, 'top', 0), (b, 'right', 0), (b, 'top', 0)],
                    attachPosition=[(a, 'right', 2, 50), (b, 'left', 2, 50)])
    cmds.setParent('..')


def _slots():
    form = cmds.formLayout()
    for side, label, column, row in SLOTS:
        control = cmds.text('MAXIP_slot_' + side, l='', w=1, h=SLOT_H, ann='%s: drop an image file here, or click to browse. '
                            'Right-click for more' % label)
        menu = cmds.popupMenu(parent=control)
        cmds.popupMenu(menu, e=True, postMenuCommand=lambda m, _p, side=side: _menu(side, m))
        cmds.formLayout(form, e=True, attachForm=[(control, 'top', row * (SLOT_H + 4))],
                        attachPosition=[(control, 'left', 2, column * 25), (control, 'right', 2, column * 25 + 25)])
        SHOWN[side] = Slot(control, label, lambda path, side=side: _add(side, path), lambda side=side: _browse(side))
    for row, text in ((0, 'Drop an image on a side,<br>or click it to browse'), (2, 'Right-click: Replace, Flip,<br>Rotate 90, Hide, Remove')):
        note = cmds.text(l='<span style="color:#%s">%s</span>' % (HINT, text), al='left', w=1, h=SLOT_H)
        cmds.formLayout(form, e=True, attachForm=[(note, 'top', row * (SLOT_H + 4)), (note, 'right', 0)], attachPosition=[(note, 'left', 6, 50)])
    cmds.setParent('..')


def open_image_planes(*args):
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW, window=True)
    if cmds.windowPref(WINDOW, exists=True):
        cmds.windowPref(WINDOW, remove=True)
    SHOWN.clear()
    DRAG.clear()
    header = _token('headerModel', (0.391, 0.336, 0.287))
    cmds.window(WINDOW, title='Image Planes', rtf=True, mnb=False, mxb=False, w=360)
    cmds.columnLayout(adj=True)
    cmds.frameLayout(lv=False, bv=False, mw=6, mh=6)
    cmds.formLayout()
    _pair(*[cmds.button('MAXIP_kind%d' % kind, l=label, h=28, ann=ann + '. Images already there change too', c=lambda _x, kind=kind: _set_kind(kind))
            for kind, label, ann in KINDS])
    cmds.setParent('..')
    cmds.frameLayout(l='Images', bgc=header, mw=6, mh=6)
    _slots()
    cmds.setParent('..')
    cmds.frameLayout(l='Placement', bgc=header, mw=6, mh=6)
    cmds.columnLayout(adj=True, rs=3)
    cmds.formLayout()
    _pair(cmds.button(l='Fit to selected object', h=26, c=lambda *a: _do(scene.fit),
                      ann='Middle, height and distance of the images from the selected objects'),
          cmds.button(l='Center on selected', h=26, c=lambda *a: _do(scene.fit, False), ann='Only the middle: the sizes stay'))
    for name, label, ann in SLIDERS:
        share = name == 'opacity'
        cmds.floatSliderGrp('MAXIP_' + name, l=label, ann=ann, field=True, adj=3, cw3=(56, 62, 60), cat=[(1, 'left', 0)], cal=[(1, 'left')],
                            pre=0 if share else 3, min=0 if share else to_ui(0.1), max=100 if share else to_ui(300.0),
                            fmn=0 if share else to_ui(0.001), fmx=100 if share else to_ui(1e7),
                            dc=lambda v, name=name: _slide(name, v, False), cc=lambda v, name=name: _slide(name, v, True))
    cmds.setParent('..')
    cmds.setParent('..')
    cmds.frameLayout(l='Layer: ' + LAYER, bgc=header, mw=6, mh=6)
    cmds.columnLayout(adj=True, rs=4)
    cmds.formLayout()
    _pair(cmds.button('MAXIP_visible', l='Visible', h=26, ann='Show or hide the layer', c=lambda *a: _toggle('visibility', 0, 1)),
          cmds.button('MAXIP_locked', l='Locked', h=26, ann='Images cannot be picked in the view', c=lambda *a: _toggle('displayType', 0, 2)))
    cmds.formLayout()
    _pair(cmds.button(l='Select All', h=26, ann='Select the images, locked or not', c=lambda *a: _do(scene.select)),
          cmds.button(l='Remove All', h=26, ann='Remove the images of this tool. The files stay', c=lambda *a: _do(scene.remove)))
    cmds.setParent('..')
    cmds.setParent('..')
    form = cmds.formLayout(h=20)            # a long line never widens the window
    cmds.text('MAXIP_info', l='', al='center')
    cmds.formLayout(form, e=True, attachForm=[('MAXIP_info', 'left', 4), ('MAXIP_info', 'right', 4), ('MAXIP_info', 'top', 3)])
    cmds.setParent('..')
    cmds.text(l='More products: <a href="https://%s" style="color:#%02x%02x%02x">%s</a>'
                % ((PRODUCTS,) + tuple(int(c * 255 + 0.5) for c in _token('cOrange', ORANGE)) + (PRODUCTS,)),
              hl=True, al='center', h=22, ann='Open the website')
    for event in ('SceneOpened', 'NewSceneOpened', 'Undo', 'Redo', 'SelectionChanged'):
        cmds.scriptJob(event=[event, refresh], parent=WINDOW)
    refresh()
    cmds.showWindow(WINDOW)
    cmds.setFocus('MAXIP_kind0')            # not a field: hotkeys would be typed into it


# Pasted in the Script Editor (Python tab) and run: open the window. Imported (the MAX Collections
# button, MAX_RunPythonModuleCMD): nothing runs until the button calls open_image_planes().
if __name__ == "__main__":
    open_image_planes()
