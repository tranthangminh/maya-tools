# UV Max Power - Unwrap tab, Keep Straight. The relax solver of Straighten Locked: ARAP (as rigid as
# possible) with the straight lines built into the unknowns, so relaxing and keeping straight happen in
# ONE solve. Pure Python (no Maya, no numpy): Python 2 (Maya 2018) and 3.
# Part of the UVMaxPower package (MAX_Collections/UVMaxPower).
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

import heapq
import math
from operator import itemgetter, mul

# ARAP (Liu et al. 2008, local / global): every triangle wants its 3D shape, only turned.
#   local:  the best turn of each triangle from where its UVs are now,
#   global: the UVs that fit all those turned triangles best (a linear system, the same matrix every
#           round: cotangent weights of the 3D triangles).
# Straight lines: all points of a U line share ONE v unknown, all points of a V line ONE u unknown (a
# joint is in both), so every solve gives straight lines and moves them freely: lines shift, points
# slide along them. Pinned UVs keep their place (large weight). The u and v systems are solved apart:
# each matrix is taken apart once (_factor), then every round only solves.
ITERATIONS = 40       # most local / global rounds
SETTLED = 2e-4        # ... stop once no point moved more than this (part of the shell's size) in a round


def _frames(tris, pos3, flip):
    """Per triangle: (i, j, k) indices, its 3D shape laid flat [(x, y)] * 3, half-cotangent weights of
    its edges (ij, jk, ki). flip: the UVs are mirrored against the 3D order (frames mirrored too)."""
    out = []
    for i, j, k in tris:
        p0, p1, p2 = pos3[i], pos3[j], pos3[k]
        e1 = [p1[n] - p0[n] for n in range(3)]
        e2 = [p2[n] - p0[n] for n in range(3)]
        l1 = math.sqrt(sum(c * c for c in e1))
        cx = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]
        area2 = math.sqrt(sum(c * c for c in cx))
        if l1 < 1e-12 or area2 < 1e-12 * max(l1 * l1, 1e-24):
            continue
        x = [(0.0, 0.0), (l1, 0.0), (sum(e1[n] * e2[n] for n in range(3)) / l1, area2 / l1 * (-1.0 if flip else 1.0))]

        def cot(a, b, c):
            # cotangent of the angle at a
            u = (b[0] - a[0], b[1] - a[1])
            v = (c[0] - a[0], c[1] - a[1])
            cr = abs(u[0] * v[1] - u[1] * v[0])
            return (u[0] * v[0] + u[1] * v[1]) / cr if cr > 1e-18 else 0.0
        # weight of an edge: half the cotangent of the angle opposite it, kept positive
        w_ij = max(0.5 * cot(x[2], x[0], x[1]), 1e-3)
        w_jk = max(0.5 * cot(x[0], x[1], x[2]), 1e-3)
        w_ki = max(0.5 * cot(x[1], x[2], x[0]), 1e-3)
        out.append(((i, j, k), x, (w_ij, w_jk, w_ki)))
    return out


def _vars(n, groups):
    """Unknown index of each point: points of one group (or of groups sharing a point) share one."""
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for g in groups:
        g = list(g)
        for p in g[1:]:
            ra, rb = find(g[0]), find(p)
            if ra != rb:
                parent[rb] = ra
    roots, var = {}, []
    for p in range(n):
        var.append(roots.setdefault(find(p), len(roots)))
    return var, len(roots)


def _matrix(frames, var, nvar):
    """The global matrix in the merged unknowns, as rows {col: value}."""
    rows = [dict() for _ in range(nvar)]
    for (i, j, k), _x, ws in frames:
        for (a, b), w in zip(((i, j), (j, k), (k, i)), ws):
            va, vb = var[a], var[b]
            if va == vb:
                continue
            rows[va][va] = rows[va].get(va, 0.0) + w
            rows[vb][vb] = rows[vb].get(vb, 0.0) + w
            rows[va][vb] = rows[va].get(vb, 0.0) - w
            rows[vb][va] = rows[vb].get(va, 0.0) - w
    return rows


def _factor(rows):
    """The matrix (rows {col: value}, symmetric positive definite) taken apart once (L D L'), so every
    solve after that is two quick passes. Returns solve(b) -> x. The unknowns with the fewest
    neighbours go first (minimum degree), which keeps L small."""
    n = len(rows)
    near = [set(r) for r in rows]
    for q in range(n):
        near[q].discard(q)
    queue = [(len(s), q) for q, s in enumerate(near)]
    heapq.heapify(queue)
    place, order = [-1] * n, []
    while queue:
        size, q = heapq.heappop(queue)
        if place[q] >= 0 or size != len(near[q]):
            continue
        place[q] = len(order)
        order.append(q)
        mine = near[q]
        for a in mine:
            s = near[a]
            s |= mine
            s.discard(a)
            s.discard(q)
            heapq.heappush(queue, (len(s), a))
    left = [dict((c, v) for c, v in r.items() if place[c] >= place[q]) for q, r in enumerate(rows)]
    diag, below, above = [0.0] * n, [None] * n, [[] for _ in range(n)]
    for k, q in enumerate(order):
        row = left[q]
        d = diag[k] = row[q]
        later = sorted(near[q], key=place.__getitem__)
        vals = [row.get(c, 0.0) for c in later]
        for m, c in enumerate(later):
            f = vals[m] / d
            above[place[c]].append((k, f))
            target = left[c]
            for e, v in zip(later[m:], vals[m:]):
                target[e] = target.get(e, 0.0) - f * v
        below[k] = _getter([(place[c], v / d) for c, v in zip(later, vals)])
        left[q] = None
    above = [_getter(r) for r in above]

    def solve(b):
        x = [0.0] * n
        for k, q in enumerate(order):
            get, vals = above[k]
            x[k] = b[q] - sum(map(mul, vals, get(x))) if vals else b[q]
        x = [v / d for v, d in zip(x, diag)]
        for k in range(n - 1, -1, -1):
            get, vals = below[k]
            if vals:
                x[k] -= sum(map(mul, vals, get(x)))
        return [x[p] for p in place]
    return solve


def _getter(pairs):
    """(function giving the items of a list at these places, values) of [(place, value)]. Always 2
    places or more: with one, itemgetter gives the item itself instead of a tuple."""
    if not pairs:
        return None, ()
    if len(pairs) == 1:
        pairs = pairs + [(pairs[0][0], 0.0)]
    return itemgetter(*[p for p, _v in pairs]), [v for _p, v in pairs]


def arap(tris, pos3, uv, u_lines, v_lines, pinned=(), iterations=ITERATIONS):
    """Relax a UV shell keeping its lines straight.
    tris: [(i, j, k)] point indices; pos3: [(x, y, z)] 3D position of each point; uv: [(u, v)] start
    (a free unfold works best); u_lines: lists of points sharing one v (lines along U); v_lines: lists
    sharing one u; pinned: points that keep their place. Returns [(u, v)]."""
    n = len(uv)
    sa = area_uv = 0.0
    for i, j, k in tris:
        a = (uv[j][0] - uv[i][0]) * (uv[k][1] - uv[i][1]) - (uv[k][0] - uv[i][0]) * (uv[j][1] - uv[i][1])
        sa += a
        area_uv += abs(a)
    frames = _frames(tris, pos3, sa < 0)
    if not frames:
        return list(uv)
    # the 3D shapes at the size the UVs have now: pins keep their place, so the rest must fit between
    # them, and "settled" means the same in every scene unit
    area_3d = sum(abs(x[1][0] * x[2][1]) for _ids, x, _ws in frames)
    if area_uv > 0.0:
        fit = math.sqrt(area_uv / area_3d)
        frames = [(ids, [(a * fit, b * fit) for a, b in x], ws) for ids, x, ws in frames]
    out = [list(p) for p in uv]
    pinned = set(pinned)
    systems = []
    for c, groups in ((0, v_lines), (1, u_lines)):       # u: V lines share u; v: U lines share v
        var, nvar = _vars(n, groups)
        rows = _matrix(frames, var, nvar)
        members = [0] * nvar
        for p in range(n):
            members[var[p]] += 1
        mean = sum(sum(abs(v) for v in r.values()) for r in rows) / max(1, nvar) or 1.0
        eps = 1e-7 * mean                                # keeps the system solvable (shell's place)
        heavy = [False] * nvar
        for p in pinned:
            heavy[var[p]] = True
        reg = [(1e6 * mean if heavy[q] else eps * members[q]) for q in range(nvar)]
        for q in range(nvar):
            rows[q][q] = rows[q].get(q, 0.0) + reg[q]
        systems.append((c, var, nvar, _factor(rows), reg))
    # start: each line on the mean of its points
    for c, var, nvar, _solve, _reg in systems:
        acc, cnt = [0.0] * nvar, [0] * nvar
        for p in range(n):
            acc[var[p]] += out[p][c]
            cnt[var[p]] += 1
        for p in range(n):
            out[p][c] = acc[var[p]] / cnt[var[p]]
    size = max(max(p[0] for p in uv) - min(p[0] for p in uv), max(p[1] for p in uv) - min(p[1] for p in uv), 1e-12)
    now = [[p[0] for p in out], [p[1] for p in out]]      # all u, all v
    # per triangle: its points, and per side (ij, jk, ki) its 3D direction times its weight
    sides = []
    for (i, j, k), x, ws in frames:
        d = []
        for (xa, xb), w in zip(((x[0], x[1]), (x[1], x[2]), (x[2], x[0])), ws):
            d += [w * (xa[0] - xb[0]), w * (xa[1] - xb[1])]
        sides.append((i, j, k) + tuple(d))
    # a pinned point pulls to its place, the others (weakly) to where they are now
    pulls = []
    for c, var, nvar, _solve, reg in systems:
        cnt = [0] * nvar
        for p in range(n):
            cnt[var[p]] += 1
        pulls.append([r / q for r, q in zip(reg, cnt)])
    for it in range(iterations):
        us, vs = now
        wanted = [[0.0] * n, [0.0] * n]                   # right side per point, of u and of v
        bu, bv = wanted
        for i, j, k, ax, ay, bx, by, cx, cy in sides:
            # local: the best turn of the triangle (cosine, sine)
            ui, uj, uk, vi, vj, vk = us[i], us[j], us[k], vs[i], vs[j], vs[k]
            du0, du1, du2, dv0, dv1, dv2 = ui - uj, uj - uk, uk - ui, vi - vj, vj - vk, vk - vi
            co = du0 * ax + du1 * bx + du2 * cx + dv0 * ay + dv1 * by + dv2 * cy
            si = dv0 * ax + dv1 * bx + dv2 * cx - du0 * ay - du1 * by - du2 * cy
            size_ = math.sqrt(co * co + si * si)
            if size_ > 0.0:
                co /= size_
                si /= size_
            else:
                co, si = 1.0, 0.0
            # global: what its turned sides ask of its 3 points
            p, q, r = co * ax - si * ay, co * bx - si * by, co * cx - si * cy
            bu[i] += p - r
            bu[j] += q - p
            bu[k] += r - q
            p, q, r = si * ax + co * ay, si * bx + co * by, si * cx + co * cy
            bv[i] += p - r
            bv[j] += q - p
            bv[k] += r - q
        moved, after = 0.0, []
        for (c, var, nvar, solve, _reg), pull in zip(systems, pulls):
            b = [0.0] * nvar
            for q, t, p in zip(var, wanted[c], now[c]):
                b[q] += t + pull[q] * p
            for p in pinned:
                b[var[p]] += pull[var[p]] * (uv[p][c] - now[c][p])
            sol = solve(b)
            new = [sol[q] for q in var]
            moved = max(moved, max(abs(p - q) for p, q in zip(new, now[c])))
            after.append(new)
        now = after
        if it >= 4 and moved < SETTLED * size:
            break
    return list(zip(now[0], now[1]))