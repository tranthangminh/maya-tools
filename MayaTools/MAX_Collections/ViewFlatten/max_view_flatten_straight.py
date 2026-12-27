# MAX View Flatten - straight: straight lines and flat faces in space, the view plays no part.
#   Straight Edges: each piece of picked edges onto the line between its 2 ends, which stay. Points / faces / a mix: one
#   line between the 2 points furthest apart.
#   Base: 2 points or 1 edge = a line, 3 points or faces = a plane. Move to Base brings what is picked onto it, the
#   shortest way (for a plane: along its normal). It is kept as a place in the world until another one is set or another
#   scene is opened.
from __future__ import division, print_function

if __name__ == "__main__":
    # Pasted alone in the Script Editor's Python tab: open the whole tool.
    import sys as _sys
    import maya.mel as _mel
    _sys.path.insert(0, _mel.eval("internalVar -uad") + "scripts/MayaTools/MAX_Collections/ViewFlatten")
    import max_view_flatten as _tool
    _tool.open_view_flatten()

import maya.cmds as cmds
import maya.api.OpenMaya as om

from max_view_flatten_base import FlattenError, add, cross, dot, length, picked, selected, shape_of, sub, unit
from max_view_flatten_target import Target
from max_view_flatten_groups import edge_pieces

THIN = 0.001        # 3 points this close to one line (height against length) give no plane
NEAR = 1.00001      # the 2 ends: a pair longer by less than this is not looked for (a round mesh has thousands of them)
# A reload of this file keeps both: the base {'spot', 'way', 'plane', 'text', 'items'}, and the scene callbacks
BASE = globals().get('BASE', {})
WATCH = globals().get('WATCH', [])


def _furthest(points):
    """The 2 points furthest apart in space."""
    middle = tuple((min(p[i] for p in points) + max(p[i] for p in points)) / 2.0 for i in range(3))
    a = max(points, key=lambda p: length(sub(p, middle)))
    b = max(points, key=lambda p: length(sub(p, a)))
    best = length(sub(a, b))                        # a good first guess, so the search below ends early
    row = sorted(((length(sub(p, middle)), p) for p in points), reverse=True)
    for i, (r, p) in enumerate(row):
        if r + row[0][0] <= best * NEAR:
            break
        for s, q in row[:i]:
            if r + s <= best * NEAR:
                break
            far = length(sub(p, q))
            if far > best:
                a, b, best = p, q, far
    return a, b


def _line(a, b):
    """(a place on the line, its direction)"""
    if length(sub(b, a)) < 1e-7:
        raise FlattenError('the 2 ends are on the same place.')
    return a, unit(sub(b, a))


def _onto(line, points):
    """{key: place} -> {key: the nearest place on the line}"""
    spot, way = line
    return dict((k, add(spot, way, dot(sub(p, spot), way))) for k, p in points.items())


def straight_moves(meshes):
    """Straight Edges: ([(Mesh, {vertex: its new place})], how many lines, [why a piece stays])."""
    counts, edges, _faces = picked()
    if set(counts) != set(['edges']):
        points = [m.pts[v] for m in meshes for v in m.ids]
        if len(points) < 3:
            raise FlattenError('select 3 points or more, or edges.')
        line = _line(*_furthest(points))
        return [(m, _onto(line, dict((v, m.pts[v]) for v in m.ids))) for m in meshes], 1, []
    moves, left = [], []
    for m in meshes:
        ids = edges.get(m.fn.fullPathName(), [])
        uses = {}
        for e in set(ids):
            for v in m.fn.getEdgeVertices(e):
                uses[v] = uses.get(v, 0) + 1
        for piece in edge_pieces(m.fn, ids):
            ends = [v for v in piece if uses[v] == 1]
            if len(piece) < 3:
                left.append('a single edge is straight already')
            elif len(ends) != 2 or max(uses[v] for v in piece) > 2:
                left.append('closed or branched, no 2 ends')
            else:
                try:
                    line = _line(m.pts[ends[0]], m.pts[ends[1]])
                    moves.append((m, _onto(line, dict((v, m.pts[v]) for v in piece if v not in ends))))
                except FlattenError as exc:
                    left.append(str(exc).rstrip('.'))
    if not moves:
        raise FlattenError('no edge piece can be made straight (%s).' % (left or ['nothing picked'])[0])
    return moves, len(moves), left


def _forget(*_args):
    BASE.clear()


def set_base():
    """Take the picked points / edge / faces as the base."""
    counts, _edges, faces = picked()
    meshes = selected()
    if counts and set(counts) == set(['faces']):
        normal, middle, size = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 0.0
        for path, ids in faces.items():
            fn = shape_of(path)
            pts = [(p.x, p.y, p.z) for p in fn.getPoints(om.MSpace.kWorld)]
            for f in set(ids):
                ring = [pts[v] for v in fn.getPolygonVertices(f)]
                n = (0.0, 0.0, 0.0)
                for i in range(1, len(ring) - 1):
                    n = add(n, cross(sub(ring[i], ring[0]), sub(ring[i + 1], ring[0])), 0.5)
                area = length(n)
                normal, size = add(normal, n), size + area
                middle = add(middle, tuple(sum(p[i] for p in ring) / len(ring) for i in range(3)), area)
        if not size or length(normal) < THIN * size:
            raise FlattenError('the picked faces have no common direction.')
        plane, spot, way = True, tuple(x / size for x in middle), unit(normal)
        what = '%d face%s' % (counts['faces'], '' if counts['faces'] == 1 else 's')
    else:
        points = [m.pts[v] for m in meshes for v in m.ids]
        if len(points) not in (2, 3):
            raise FlattenError('for the base select 2 points or 1 edge (a line), 3 points or faces (a plane).')
        plane, what = len(points) == 3, '%d points' % len(points)
        if plane:
            a, b, c = points
            spot, way = a, cross(sub(b, a), sub(c, a))
            longest = max(length(sub(b, a)), length(sub(c, a)), length(sub(c, b)))
            if length(way) <= THIN * longest * longest:
                raise FlattenError('the 3 points are on one line, they give no plane.')
            way = unit(way)
        else:
            spot, way = _line(*points)
    items = []
    for item in cmds.ls(selection=True, long=True) or []:
        if '.' in item:
            node, part = item.split('.', 1)
            items.append((cmds.ls(node, uuid=True)[0], part))
    names = sorted(set(m.node.split('|')[-1] for m in meshes))
    BASE.clear()
    BASE.update(spot=spot, way=way, plane=plane, items=items,
                text='%s: %s, %s' % ('Plane' if plane else 'Line', what, names[0] if len(names) == 1 else '%d meshes' % len(names)))
    if not WATCH:
        WATCH.extend(om.MSceneMessage.addCallback(when, _forget)
                     for when in (om.MSceneMessage.kAfterNew, om.MSceneMessage.kAfterOpen))


def select_base():
    """Pick what the base was taken from."""
    if not BASE:
        raise FlattenError('no base yet: select 2 points, 3 points, 1 edge or faces and press Set Base.')
    found = [node + '.' + part for uuid, part in BASE['items'] for node in (cmds.ls(uuid, long=True) or [])[:1]]
    if not found:
        raise FlattenError('what the base was taken from is gone, the base itself still works.')
    cmds.select(found)


def base_target():
    """The Target of a plane base, None for a line base."""
    if not BASE:
        raise FlattenError('no base yet: select 2 points, 3 points, 1 edge or faces and press Set Base.')
    return Target(BASE['way'], dot(BASE['way'], BASE['spot']), BASE['way']) if BASE['plane'] else None


def line_moves(meshes):
    """Move to Base with a line base."""
    return [(m, _onto((BASE['spot'], BASE['way']), dict((v, m.pts[v]) for v in m.ids))) for m in meshes]
