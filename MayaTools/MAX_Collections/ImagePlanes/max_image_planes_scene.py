# MAX Image Planes - scene: the images around the model, one per side, on the display layer Image_Plane.
# Everything is read back from the scene, so a scene opened again shows its images. Python 2 and 3 (Maya 2018-2027).
#
#   Image_Planes            group; its place = the middle of the box; height, distance, opacity are attributes on it
#     front_place           where the side's image goes (written here only: move, turn, size)
#       front_image         the picture, 1 cm high: a one-sided mesh, or a Maya image plane. Its own move /
#                           rotate / scale is the user's and stays when the image is replaced
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/ImagePlanes")
    import max_image_planes as _tool
    _tool.open_image_planes()

import functools
import os

import maya.cmds as cmds
import maya.api.OpenMaya as om

GROUP, LAYER = 'Image_Planes', 'Image_Plane'
TEXTURED, IMAGE_PLANE = 0, 1
# side: (rotate X, rotate Y, where it is from the middle); Y up, the image faces the camera of its view from
# behind the model. For Z up the group is turned
SIDES = {'front': (0, 0, (0, 0, -1)), 'back': (0, 180, (0, 0, 1)), 'right': (0, 90, (-1, 0, 0)), 'left': (0, -90, (1, 0, 0)),
         'top': (-90, 0, (0, -1, 0)), 'bottom': (90, 0, (0, 1, 0))}
OPPOSITE = {'front': 'back', 'back': 'front', 'left': 'right', 'right': 'left', 'top': 'bottom', 'bottom': 'top'}
# before there is an image: what the first one gets (cm, cm, 0-1), and the middle of the box (world, cm)
START = {'height': 100.0, 'distance': 100.0, 'opacity': 0.7}
MIDDLE = [0.0, 0.0, 0.0]
ATTRS = {'height': 'maxRefHeight', 'distance': 'maxRefDistance', 'opacity': 'maxRefOpacity'}
SMALL = 1e-4


class ImageError(Exception):
    """Cannot be done: shown as a warning, nothing is changed."""


def to_ui(cm):
    return om.MDistance.internalToUI(cm)


def to_cm(ui):
    return om.MDistance.uiToInternal(ui)


def _step(work):
    """One undo step; the selection stays (what is left of it)."""
    @functools.wraps(work)
    def go(*args, **kwargs):
        picked = cmds.ls(sl=True, long=True)
        cmds.undoInfo(openChunk=True, chunkName='Image Planes')
        try:
            return work(*args, **kwargs)
        finally:
            left = [x for x in picked if cmds.objExists(x)]
            if left:
                cmds.select(left, replace=True)
            else:
                cmds.select(clear=True)
            cmds.undoInfo(closeChunk=True)
    return go


# ---------------------------------------------------------------- reading
def group():
    """The group of the images, or None."""
    for node in cmds.ls(GROUP + '*', type='transform', long=True, recursive=True) or []:
        if cmds.attributeQuery(ATTRS['height'], node=node, exists=True):
            return node
    return None


class Image(object):
    """The image on one side."""

    def __init__(self, place, plane):
        get = lambda name: cmds.getAttr('%s.%s' % (place, name))
        self.place, self.plane = place, plane
        self.side, self.turn, self.flip, self.aspect = get('maxRefSide'), get('maxRefTurn'), get('maxRefFlip'), get('maxRefAspect')
        self.nodes = cmds.listConnections(place + '.maxRefNodes', source=True, destination=False) or []
        shape = cmds.listRelatives(plane, shapes=True, noIntermediate=True, fullPath=True)[0]
        self.shape, self.kind = shape, IMAGE_PLANE if cmds.nodeType(shape) == 'imagePlane' else TEXTURED
        found = [shape + '.imageName'] if self.kind == IMAGE_PLANE else [n + '.fileTextureName' for n in self.nodes if cmds.nodeType(n) == 'file']
        self.path = (cmds.getAttr(found[0]) or '') if found else ''
        self.hidden = not get('visibility')

    def shown_aspect(self):
        return 1.0 / self.aspect if self.turn % 2 else self.aspect


def images():
    """{side: Image}."""
    top, out = group(), {}
    for place in (cmds.listRelatives(top, children=True, type='transform', fullPath=True) or []) if top else []:
        if not cmds.attributeQuery('maxRefSide', node=place, exists=True):
            continue
        planes = [p for p in cmds.listRelatives(place, children=True, type='transform', fullPath=True) or []
                  if cmds.listRelatives(p, shapes=True, noIntermediate=True, type=('mesh', 'imagePlane'))]
        if planes:
            out[cmds.getAttr(place + '.maxRefSide')] = Image(place, planes[0])
    return out


def value(name):
    """Height and distance in cm, opacity 0 to 1."""
    top = group()
    if not top:
        return START[name]
    v = cmds.getAttr('%s.%s' % (top, ATTRS[name]))
    return v if name == 'opacity' else to_cm(v)


def layer():
    """The display layer of the images, or None."""
    for image in images().values():
        found = cmds.listConnections(image.plane + '.drawOverride', type='displayLayer')
        if found and found[0] != 'defaultLayer':
            return found[0]
    return LAYER if cmds.objExists(LAYER) and cmds.nodeType(LAYER) == 'displayLayer' else None


# ---------------------------------------------------------------- building
def _aspect(path):
    """Width / height of the picture."""
    if not os.path.isfile(path):
        raise ImageError('file not found: %s' % path)
    try:                                    # Maya keeps file names in the code page of Windows only
        (path if isinstance(path, type(u'')) else path.decode('utf-8')).encode('cp%s' % cmds.about(codeset=True))
    except UnicodeError:
        raise ImageError('Maya cannot open this file or folder name on this computer: rename it without accents.')
    except LookupError:                     # not a Windows code page number: any name works
        pass
    picture = om.MImage()
    try:
        picture.readFromFile(path)
        w, h = picture.getSize()
    except Exception:
        w = h = 0
    if not (w and h):
        raise ImageError('Maya cannot read this image: %s' % os.path.basename(path))
    return w / float(h)


def _group():
    top = group()
    if top:
        return top
    top = cmds.ls(cmds.createNode('transform', name=GROUP, skipSelect=True), long=True)[0]
    for name, unit in (('height', 'doubleLinear'), ('distance', 'doubleLinear'), ('opacity', 'double')):
        cmds.addAttr(top, longName=ATTRS[name], attributeType=unit, keyable=False)
    _write(top, START)
    if cmds.upAxis(q=True, axis=True) == 'z':
        cmds.setAttr(top + '.rotateX', 90)
    _center(top, MIDDLE)
    return top


def _center(top, cm):
    cmds.xform(top, worldSpace=True, translation=[to_ui(x) for x in cm])


def _write(top, values):
    for name, v in values.items():
        cmds.setAttr('%s.%s' % (top, ATTRS[name]), v if name == 'opacity' else to_ui(v))


def _place(top, side):
    for place in cmds.listRelatives(top, children=True, type='transform', fullPath=True) or []:
        if cmds.attributeQuery('maxRefSide', node=place, exists=True) and cmds.getAttr(place + '.maxRefSide') == side:
            return place
    place = cmds.ls(cmds.createNode('transform', name=side + '_place', parent=top, skipSelect=True), long=True)[0]
    cmds.addAttr(place, longName='maxRefSide', dataType='string')
    cmds.addAttr(place, longName='maxRefTurn', attributeType='long')
    cmds.addAttr(place, longName='maxRefFlip', attributeType='bool')
    cmds.addAttr(place, longName='maxRefAspect', attributeType='double')
    cmds.addAttr(place, longName='maxRefNodes', attributeType='message', multi=True, indexMatters=False)
    cmds.setAttr(place + '.maxRefSide', side, type='string')
    return place


def _textured(side, path, aspect, place):
    """A mesh with the picture, seen from its front only, not lit."""
    name = side + '_image'
    plane = cmds.polyPlane(name=name, width=to_ui(aspect), height=to_ui(1.0), subdivisionsX=1, subdivisionsY=1, axis=(0, 0, 1),
                           constructionHistory=False)[0]
    shape = cmds.listRelatives(plane, shapes=True, fullPath=True)[0]
    cmds.setAttr(shape + '.doubleSided', False)
    shader = cmds.shadingNode('surfaceShader', asShader=True, name=name + '_mat')
    picture = cmds.shadingNode('file', asTexture=True, name=name + '_file')
    cmds.setAttr(picture + '.fileTextureName', path, type='string')
    cmds.connectAttr(picture + '.outColor', shader + '.outColor')
    # opacity = the file's Alpha Gain through a reverse node, never outTransparency itself: setting that one while the
    # view shows it can crash Maya 2027
    see = cmds.shadingNode('reverse', asUtility=True, name=name + '_alpha')
    for x, c in zip('XYZ', 'RGB'):
        cmds.connectAttr(picture + '.outAlpha', '%s.input%s' % (see, x))
        cmds.connectAttr('%s.output%s' % (see, x), '%s.outTransparency%s' % (shader, c))
    look = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=name + '_SG')
    cmds.connectAttr(shader + '.outColor', look + '.surfaceShader')
    cmds.sets(shape, edit=True, forceElement=look)
    for node in (shader, picture, see, look):
        cmds.connectAttr(node + '.message', place + '.maxRefNodes', nextAvailable=True)
    return plane


def _image_plane(side, path, aspect):
    plane, shape = cmds.imagePlane(name=side + '_image', fileName=path)[:2]
    cmds.setAttr(shape + '.maintainRatio', False)
    cmds.setAttr(shape + '.width', to_ui(aspect))
    cmds.setAttr(shape + '.height', to_ui(1.0))
    return plane


def _clear(image):
    """Take an image and its material away; its place stays."""
    cmds.delete([n for n in [image.plane] + image.nodes if cmds.objExists(n)])


def _put(side, path, kind):
    """The picture on its side. One that is there goes, the user's own move of it is kept."""
    aspect = _aspect(path)
    old, on = images().get(side), layer()
    place = _place(_group(), side)
    moved = cmds.xform(old.plane, q=True, matrix=True, objectSpace=True) if old else None
    if old:
        _clear(old)
    plane = _textured(side, path, aspect, place) if kind == TEXTURED else _image_plane(side, path, aspect)
    plane = cmds.ls(cmds.parent(plane, place, relative=True)[0], long=True)[0]
    if moved:
        cmds.xform(plane, matrix=moved, objectSpace=True)
    cmds.setAttr(place + '.maxRefAspect', aspect)
    if not on:
        on = cmds.createDisplayLayer(name=LAYER, empty=True, noRecurse=True)
        cmds.setAttr(on + '.displayType', 2)
    cmds.editDisplayLayerMembers(on, plane, noRecurse=True)
    return place


def _layout():
    """Every image to its place, size and opacity."""
    found = images()
    height, distance, opacity = value('height'), value('distance'), value('opacity')
    wide = dict((side, height * image.shown_aspect()) for side, image in found.items())
    for side, image in found.items():
        shown = height
        if side in ('top', 'bottom'):       # as wide as Front, or as long as the side view
            shown = (wide.get('front') or wide.get('back') or 0) / image.shown_aspect() or wide.get('right') or wide.get('left') or height
        size = shown / image.aspect if image.turn % 2 else shown       # the picture itself is 1 cm high
        rx, ry, way = SIDES[side]
        cmds.setAttr(image.place + '.rotateOrder', 2)       # zxy: the turn in the picture comes first
        cmds.setAttr(image.place + '.rotate', rx, ry, -90 * image.turn)
        cmds.setAttr(image.place + '.translate', *[to_ui(distance * x) for x in way])
        cmds.setAttr(image.place + '.scale', -size if image.flip else size, size, size)
        for node in [image.shape] if image.kind == IMAGE_PLANE else [n for n in image.nodes if cmds.nodeType(n) == 'file']:
            cmds.setAttr(node + '.alphaGain', opacity)


# ---------------------------------------------------------------- what the buttons do
@_step
def add(side, path, kind):
    place = _put(side, path.replace('\\', '/'), kind)
    cmds.setAttr(place + '.maxRefTurn', 0)
    cmds.setAttr(place + '.maxRefFlip', False)
    cmds.setAttr(place + '.visibility', True)
    _layout()


@_step
def convert(kind):
    """All images to the other kind, in place. Returns the sides left as they were (file gone)."""
    lost = []
    for side, image in sorted(images().items()):
        if image.kind != kind:
            try:
                _put(side, image.path, kind)
            except ImageError:
                lost.append(side)
    _layout()
    return lost


@_step
def flip(side):
    """Mirror left-right as seen."""
    image = images()[side]
    cmds.setAttr(image.place + '.maxRefFlip', not image.flip)
    cmds.setAttr(image.place + '.maxRefTurn', -image.turn % 4)
    _layout()


@_step
def turn(side):
    """90 degrees clockwise as seen."""
    image = images()[side]
    cmds.setAttr(image.place + '.maxRefTurn', (image.turn + 1) % 4)
    _layout()


@_step
def show(side, on):
    cmds.setAttr(images()[side].place + '.visibility', bool(on))


@_step
def remove(sides=None):
    """These sides, or all. After the last one the group goes, and the layer if nothing else is on it."""
    found, on, top = images(), layer(), group()
    for side in sides or list(found):
        _clear(found[side])
        cmds.delete(found[side].place)
    if images():
        _layout()
        return
    for name in START:                      # the next first image starts from these
        START[name] = value(name)
    if top:
        MIDDLE[:] = [to_cm(x) for x in cmds.xform(top, q=True, worldSpace=True, translation=True)]
        places = [x for x in cmds.listRelatives(top, children=True, fullPath=True) or [] if cmds.attributeQuery('maxRefSide', node=x, exists=True)]
        if places:                          # their images were deleted by hand
            cmds.delete(places)
        if not cmds.listRelatives(top, children=True):
            cmds.delete(top)
    if on and cmds.objExists(on) and not cmds.editDisplayLayerMembers(on, q=True):
        cmds.delete(on)


def select():
    planes = [image.plane for image in images().values()]
    if not planes:
        raise ImageError('no image yet.')
    cmds.select(planes, replace=True)


def set_values(values, undo=True):
    """{'height', 'distance' (cm) or 'opacity' (0-1): value}. undo False: while a slider is dragged."""
    top = group()
    if not top:
        START.update(values)
        return
    if undo:
        _set_step(top, values)
        return
    state = cmds.undoInfo(q=True, state=True)
    if state:
        cmds.undoInfo(stateWithoutFlush=False)
    try:
        _write(top, values)
        _layout()
    finally:
        if state:
            cmds.undoInfo(stateWithoutFlush=True)


@_step
def _set_step(top, values):
    _write(top, values)
    _layout()


@_step
def fit(size=True):
    """The middle of the images to the selected objects; size: their height too, and a distance that clears them."""
    top = group()
    mine = (top + '|') if top else None
    picked = [x for x in cmds.ls(sl=True, long=True) if not mine or not (x + '|').startswith(mine)]
    if not picked:
        raise ImageError('select the object to fit the images to.')
    box = cmds.exactWorldBoundingBox(picked)
    sizes = [box[i + 3] - box[i] for i in range(3)]
    if min(sizes) < 0 or max(sizes) < SMALL:
        raise ImageError('the selection has no size.')
    up = sizes[2 if cmds.upAxis(q=True, axis=True) == 'z' else 1]
    values = {'height': to_cm(up if up > SMALL else max(sizes)), 'distance': to_cm(max(sizes) * 0.6)} if size else {}
    middle = [to_cm((box[i] + box[i + 3]) / 2) for i in range(3)]
    if not top:                             # no image yet: the first one goes there
        START.update(values)
        MIDDLE[:] = middle
        return
    _write(top, values)
    _center(top, middle)
    _layout()


def set_layer(name, v):
    """'visibility' or 'displayType' (2: cannot be picked)."""
    on = layer()
    if not on:
        raise ImageError('no image yet.')
    cmds.setAttr('%s.%s' % (on, name), v)