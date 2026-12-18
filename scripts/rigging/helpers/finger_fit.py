"""Measure each hand on a roughly skinned Mixamo body and fit five fingers.

The local frame points up the forearm (Z), across the knuckles (Y) and
through the palm (X). All fitting distances are fractions of measured lengths.
"""

from math import atan2, cos, pi, sin

import bmesh
from mathutils import Matrix, Vector

DIGITS = ('Index', 'Middle', 'Ring', 'Pinky')
KNOTS = (0, .43, .74, .93, 1)


def clamp(value):
    return min(1, max(0, value))


def bounds(points):
    points = list(points)
    low = Vector([min(p[i] for p in points) for i in range(3)])
    high = Vector([max(p[i] for p in points) for i in range(3)])
    return (low + high) / 2, high - low


def hand_frame(bones, prefix):
    """Use the existing hand direction and knuckle order, not a fixed pose."""
    hand = bones[prefix + 'Hand']
    up = (hand.head_local - hand.tail_local).normalized()
    across = (bones[prefix + 'HandPinky1'].head_local
              - bones[prefix + 'HandIndex1'].head_local)
    # Stabilize slightly tilted template bones in a standing pose.
    for axis in (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))):
        if abs(up.dot(axis)) > .98:
            up = axis if up.dot(axis) > 0 else -axis
        if abs(across.normalized().dot(axis)) > .97:
            across = axis if across.dot(axis) > 0 else -axis
    normal = across.cross(up).normalized()
    if not normal.length:
        raise ValueError(f'{prefix} needs a hand direction and spaced knuckles')
    return Matrix((normal, up.cross(normal), up)).to_4x4()


def components(vertices):
    """Connected patches below a candidate plane through the hand."""
    pending = set(vertices)
    while pending:
        patch = set()
        stack = [pending.pop()]
        while stack:
            v = stack.pop()
            patch.add(v)
            for e in v.link_edges:
                other = e.other_vert(v)
                if other in pending:
                    pending.remove(other)
                    stack.append(other)
        yield patch


def section(vertices, height):
    """Intersections of a mesh with one plane in the hand frame."""
    points = []
    for v in vertices:
        if v.co.z >= height:
            continue
        for e in v.link_edges:
            p = e.other_vert(v).co
            if p.z >= height:
                points.append(v.co.lerp(p, (height-v.co.z)/(p.z-v.co.z)))
    if len(points) < 3:
        raise ValueError('Missing hand cross section. Check the forearm weights.')
    return points


def measure_hand(vertices):
    """Locate the wrist, thumb and either four fingers or a single fused patch."""
    tip = min(v.co.z for v in vertices)
    span = max(v.co.z for v in vertices) - tip
    # Start at the tips. A separate thumb must remain visible below the web.
    candidates = []
    for i in range(9, 34):
        height = tip + span * i / 100
        patches = [p for p in components(v for v in vertices if v.co.z < height)
                   if len(p) >= 4 and height-min(v.co.z for v in p) > span*.012]
        if len(patches) in (2, 5):
            candidates.append((len(patches), height, patches))
    if not candidates:
        raise ValueError('Cannot distinguish fingers from thumb. Check the resting pose.')
    count = max(c[0] for c in candidates)
    choices = [c for c in candidates if c[0] == count]
    _, cut, patches = choices[int((len(choices)-1)*.8)]
    patches.sort(key=lambda p: bounds(v.co for v in p)[0].y)
    if count == 2:
        # Never replace a partly separated set of fingers.
        patches.sort(key=lambda p: bounds(v.co for v in p)[1].y)
        thumb, fused = patches
        if bounds(v.co for v in fused)[1].y < 1.65*bounds(v.co for v in thumb)[1].y:
            raise ValueError('Ambiguous finger shapes. Check the thumb and palm.')
        if min(v.co.z for v in fused) > tip + .02*span:
            raise ValueError('Could not isolate the longest fingertip')
        for fraction in (.32, .53, .74):
            if sum(1 for p in components(v for v in fused if v.co.z < tip+(cut-tip)*fraction)
                   if len(p) >= 5) > 1:
                raise ValueError('Partly separated digits need a manual topology check')
    else:
        # For an open hand the thumb is the shorter, offset outer branch.
        if min(v.co.z for v in patches[-1]) > min(v.co.z for v in patches[0]):
            patches.reverse()
    wrist_slices = []
    for i in range(44, 61):
        height = tip + span*i/100
        center, size = bounds(section(vertices, height))
        wrist_slices.append((size.x+size.y, center))
    wrist = min(wrist_slices, key=lambda item: item[0])[1]
    return wrist, cut, patches


def remove_fused_tips(bm, patch, cut):
    """Cut only the distal finger patch. Keep the thumb, palm and body."""
    if any(e.other_vert(v) not in patch and e.other_vert(v).co.z < cut
           for v in patch for e in v.link_edges):
        raise ValueError('Hand region is incomplete. Review its weights.')
    faces = {f for v in patch for f in v.link_faces}
    edges = {e for f in faces for e in f.edges}
    result = bmesh.ops.bisect_plane(bm, geom=list(edges | faces),
                                    plane_co=(0,0,cut), plane_no=(0,0,1), dist=0)
    rim = [e for e in result['geom_cut'] if isinstance(e, bmesh.types.BMEdge)]
    bmesh.ops.delete(bm, geom=list(patch), context='VERTS')
    if not rim or not all(e.is_valid and e.is_boundary for e in rim):
        raise ValueError('Could not isolate finger bases')
    return rim


def sockets(bm, rim):
    """Divide the palm opening into four loops sharing three short webs."""
    center, size = bounds(v.co for e in rim for v in e.verts)
    cuts = [center.y+size.y*t for t in (-.24, .025, .28)]
    loops = [set() for _ in DIGITS]
    for i, y in enumerate(cuts):
        crossing = [e for e in rim if min(v.co.y for v in e.verts)<y<max(v.co.y for v in e.verts)]
        if len(crossing) != 2:
            raise ValueError('Unexpected palm cross section. Check the hand orientation.')
        pair = []
        for edge in crossing:
            a,b = edge.verts
            factor = (y-a.co.y)/(b.co.y-a.co.y)
            extra, v = bmesh.utils.edge_split(edge, a, factor)
            rim.append(extra)
            pair.append(v)
        web = [bm.verts.new(pair[0].co.lerp(pair[1].co, t)) for t in (.25,.5,.75)]
        for loop in loops[i:i+2]:
            loop.update(web + pair)
    for edge in rim:
        y = sum(v.co.y for v in edge.verts)/2
        loops[sum(y > cut for cut in cuts)].update(edge.verts)
    return loops


def assign(weights, groups, knots, t, blend):
    """Blend two adjacent phalanges around each joint."""
    weights.clear()
    for i, knot in enumerate(knots):
        if t < knot+blend:
            factor = clamp(.5 + (t-knot)/(2*blend))
            weights[groups[i]] = 1-factor
            if factor:
                weights[groups[i+1]] = factor
            return
    weights[groups[-1]] = 1


def build_finger(bm, loop, end, radius, groups, layer, material):
    base, size = bounds(v.co for v in loop)
    radius = min(radius, .45*size.y)
    def path(t):
        p = base.lerp(end, t*t)
        p.z = base.z + (end.z-base.z)*t
        return p

    def angle(v):
        d = v.co - base
        return atan2(d.y, d.x)

    ring = sorted(loop, key=angle)
    angles = list(map(angle, ring))
    step = 2*pi/len(ring)
    start = sum(a-i*step for i,a in enumerate(angles))/len(ring)
    for v in ring:
        v[layer].clear()
        v[layer][groups[0]] = 1
    for t, taper in [(.06,1),(.14,1),(.27,.96),(.38,.95),(.43,.98),(.49,.94),
                     (.62,.87),(.69,.85),(.74,.87),(.79,.84),(.88,.8),(.93,.74),(.97,.56),(.99,.32)]:
        c = path(t)
        new = []
        for i, a in enumerate(angles):
            blend = min(1,t/.26)
            theta = a*(1-blend) + (start+i*step)*blend
            pos = c + Vector((cos(theta), sin(theta), 0))*radius*taper
            if t < .14:
                pos = pos.lerp(ring[i].co, .28)
                pos.z = c.z
            v = bm.verts.new(pos)
            assign(v[layer], groups, KNOTS[:-1], t, .08)
            new.append(v)
        for i in range(len(ring)):
            face = bm.faces.new((ring[i-1],new[i-1],new[i],ring[i]))
            face.smooth = True
            face.material_index = material
        ring = new
    tip = bm.verts.new(end)
    tip[layer][groups[-1]] = 1
    for i in range(len(ring)):
        face = bm.faces.new((ring[i-1],tip,ring[i]))
        face.smooth = True
        face.material_index = material
    return [path(t) for t in KNOTS]


def split_fingers(bm, patch, thumb, cut, groups, layer):
    """Estimate finger lengths and curvature from the shared silhouette."""
    tip = min(v.co.z for v in patch)
    length = cut-tip
    base, size = bounds(section(patch, cut))
    lower, _ = bounds(section(patch, tip + length*.32))
    thumb_center, _ = bounds(v.co for v in thumb)
    if not .45 < length/size.y < 2:
        raise ValueError('Unexpected finger proportions. Check the hand frame.')
    material = next(iter(patch)).link_faces[0].material_index
    loops = sockets(bm, remove_fused_tips(bm, patch, cut))
    if thumb_center.y > base.y:
        loops.reverse()
    paths = {}
    for digit, loop, fraction in zip(DIGITS, loops, (.91, 1, .87, .69)):
        center, _ = bounds(v.co for v in loop)
        end = center + (lower - base)*fraction
        end.z = cut-length*fraction
        paths[digit] = build_finger(bm, loop, end, size.y*.119, groups[digit], layer, material)
    return paths


def fit_existing(patch, cut, groups, layer):
    """Find joint centers by slicing an existing finger without changing its mesh."""
    tip = min(v.co.z for v in patch)
    length = cut-tip
    path = []
    for fraction in KNOTS:
        z = cut - length*min(fraction, .985)
        p, _ = bounds(section(patch, z))
        p.z = cut - length*fraction
        path.append(p)
    for v in patch:
        assign(v[layer], groups, KNOTS[:-1], (cut-v.co.z)/length, .08)
    return path


def skin_palm(region, wrist, cut, patches, groups, forearm, layer):
    """Follow the thumb from its isolated tip into the side of the palm."""
    thumb = patches[0]
    height = wrist.z-cut
    root = cut + .62*height
    tip = min(v.co.z for v in thumb)
    thumb_base, thumb_size = bounds(section(thumb, cut))
    thumb_end, _ = bounds(section(thumb, tip + .05*(cut-tip)))
    thumb_end.z = tip
    start = thumb_base.lerp(wrist, .43)
    start.z = root
    path = [start, start.lerp(thumb_base,.55), thumb_base,
            thumb_base.lerp(thumb_end,.66), thumb_end]
    # Narrow transition bands on short thumbs so the last joint still has
    # vertices of its own after a change in body proportions.
    knots = [root-p.z for p in path[1:4]]
    blend = min(height*.06, (cut-tip)*.25)
    palm = groups['Thumb'][0]
    width = max(thumb_size.x, thumb_size.y)
    for v in region:
        z = v.co.z
        if z < cut and v not in thumb:
            continue
        w = v[layer]
        if z >= root:
            assign(w, (palm, forearm), (wrist.z,), z, height*.28)
        elif v in thumb:
            assign(w, groups['Thumb'][1:], knots, root-z, blend)
        else:
            along = (z-cut)/(root-cut)
            distance = (v.co - thumb_base.lerp(start, along)).length
            influence = clamp(1.6-distance/width) * clamp(1.8*(1-along))
            assign(w, groups['Thumb'][1:], knots, root-z, blend)
            for key in list(w.keys()):
                w[key] *= influence
            if influence < 1:
                w[palm] = 1-influence
    return path


def fit_side(bm, mesh, rig, side, layer, allow_split):
    prefix = 'mixamorig:' + side
    # Restrict the search to the existing hand and forearm. This also excludes
    # nearby trouser legs, even when the fingers are resting against the hips.
    arm = {g.index for g in mesh.vertex_groups
           if g.name.startswith(prefix+'Hand') or g.name == prefix+'ForeArm'}
    candidates = [v for v in bm.verts if sum(w for i,w in v[layer].items() if i in arm) > .5]
    region = max(components(candidates), key=len, default=None)
    if not region:
        raise ValueError(f'{prefix} needs initial forearm or hand weights')
    frame = hand_frame(rig.data.bones, prefix)
    transform = frame @ rig.matrix_world.inverted() @ mesh.matrix_world
    original = {v:v.co.copy() for v in region}
    for v in region:
        v.co = transform @ v.co
    wrist, cut, patches = measure_hand(region)
    # No cutting across the boundary of the isolated arm region.
    if any(e.other_vert(v) not in region for v in region if v.co.z < cut
           for e in v.link_edges):
        raise ValueError('Incomplete finger region. Check the initial weighting.')
    if len(patches) == 2 and not allow_split:
        raise ValueError('Fused fingertips detected. Use --split-fingers on a copy.')

    def group(name):
        name = prefix + name
        return (mesh.vertex_groups.get(name) or mesh.vertex_groups.new(name=name)).index

    groups = {name:[group('Hand')] + [group('Hand'+name+str(i)) for i in range(1,5)]
              for name in (*DIGITS, 'Thumb')}
    # Leave the upper forearm and elbow weights untouched.
    lower = [v for v in region if v.co.z <= wrist.z + (wrist.z-cut)*.28]
    thumb = skin_palm(lower, wrist, cut, patches, groups, group('ForeArm'), layer)
    if len(patches) == 2:
        existing = set(bm.verts)
        paths = split_fingers(bm, patches[1], patches[0], cut, groups, layer)
        inverse = transform.inverted()
        for v in bm.verts:
            if v not in existing:
                v.co = inverse @ v.co
    else:
        paths = {name:fit_existing(patch, cut, groups[name], layer)
                 for name, patch in zip(DIGITS, patches[1:])}
    paths['Thumb'] = thumb
    for v, co in original.items():
        if v.is_valid:
            v.co = co
    inverse = frame.inverted()
    return inverse @ wrist, {name:[inverse @ p for p in path] for name,path in paths.items()}


def bind_hands(mesh, rig, allow_split, refit=False):
    """Commit only after both hands have closed seams and usable weights."""
    if mesh.data.get('fitted_hands_v1') and not refit:
        return {}
    if mesh.data.shape_keys or mesh.data.users > 1:
        raise ValueError('Hand repair requires a single-user mesh without shape keys')
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh.data)
        layer = bm.verts.layers.deform.verify()
        original_bad = sum(not e.is_contiguous for e in bm.edges)
        fits = {side:fit_side(bm, mesh, rig, side, layer, allow_split)
                for side in ('Left','Right')}
        bad = sum(not e.is_contiguous for e in bm.edges)
        if bad > original_bad:
            raise ValueError(f'Open or reversed finger seams ({bad} vs {original_bad})')
        if any(not v[layer].items() for v in bm.verts):
            raise ValueError('Unweighted vertex detected')
        bm.to_mesh(mesh.data)
        mesh.data.update()
        mesh.data['fitted_hands_v1'] = True
        return fits
    finally:
        bm.free()


def place_hands(bones, fits):
    for side, (wrist, paths) in fits.items():
        prefix = 'mixamorig:'+side
        hand = bones[prefix+'Hand']
        bones[prefix+'ForeArm'].tail = wrist
        hand.head = wrist
        hand.tail = paths['Middle'][0]
        across = paths['Pinky'][0] - paths['Index'][0]
        inward = (hand.tail - hand.head).cross(across).normalized()
        if inward.dot(paths['Thumb'][1] - hand.tail) < 0:
            inward.negate()
        for finger,path in paths.items():
            for i in range(4):
                bone = bones[prefix+'Hand'+finger+str(i+1)]
                bone.head, bone.tail = path[i], path[i+1]
                bone.use_deform = True
                bone.align_roll(inward)
