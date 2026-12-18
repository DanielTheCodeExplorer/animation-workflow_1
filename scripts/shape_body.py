"""Install native Blender sliders on a standing, Z-up body and its fitted parts."""

import json
from pathlib import Path

import bpy
import numpy as np


# Landmarks are fractions of standing height. X is left/right, Y is depth.
DEFAULTS = dict(ankle=.08, knee=.265, hips=.475, waist=.59, chest=.72,
                shoulders=.79, neck=.86, wrist=.49, elbow=.63,
                arm_boundary=.102, leg_center=.075)
PREFIX = 'Shape - '


def ramp(x, start, end):
    t = np.clip((x-start)/(end-start), 0, 1)
    return t*t*(3-2*t)


def band(x, center, radius):
    return 1-ramp(np.abs(x-center), 0, radius)


def coordinates(obj):
    data = np.empty(len(obj.data.vertices)*3, dtype=np.float32)
    obj.data.vertices.foreach_get('co', data)
    return data.reshape(-1, 3)


def arm_region(points, marks, kind, body=None):
    """Follow connected arms below the armpits, even alongside wide hips."""
    x, _, z = points.T
    if kind != 'body':
        return np.zeros_like(z)
    shoulder, elbow, wrist = marks['shoulders'], marks['elbow'], marks['wrist']
    boundary = marks['arm_boundary'] + np.interp(z, [wrist,marks['waist'],shoulder], [.015,-.008,-.025])
    arm = ramp(abs(x),boundary-.042,boundary+.042)
    arm *= ramp(z,wrist-.14,wrist-.08)
    arm *= 1-ramp(z, shoulder-.025, shoulder+.05)
    if body is None:
        return arm

    import bmesh
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from scripts.rigging.helpers.finger_fit import components
    finally:
        sys.path.pop(0)
    mesh = bmesh.new()
    try:
        mesh.from_mesh(body.data)
        for cut in (elbow+.45*(shoulder-elbow), elbow+.2*(shoulder-elbow), elbow):
            patches = components(v for v in mesh.verts if z[v.index] < cut)
            arms = []
            for patch in patches:
                ids = np.fromiter((v.index for v in patch),dtype=int)
                if (z[ids].min() > marks['knee'] and z[ids].min() < wrist
                        and z[ids].max() > cut-.02 and abs(x[ids].mean()) > .04):
                    arms.append(ids)
            if len(arms)==2 and x[arms[0]].mean()*x[arms[1]].mean()<0:
                connected = np.zeros_like(z)
                for ids in arms:
                    connected[ids] = 1
                blend = ramp(z, cut-.08, cut)
                return connected*(1-blend) + arm*blend
    finally:
        mesh.free()
    return arm


def standing_controls(points, marks, kind, arm):
    """Yield the label, influence and displacement of each anatomical control."""
    x, y, z = points.T
    side = np.sign(x)
    ankle, knee, hip, waist, chest, shoulder, neck, wrist, elbow = (
        marks[k] for k in ('ankle','knee','hips','waist','chest','shoulders','neck','wrist','elbow'))
    if not 0 < ankle < knee < hip < waist < chest < shoulder < neck < 1 or not hip-.1 < wrist < elbow < shoulder:
        raise ValueError('Check body landmark order')
    joint = marks.get('knee_width_center', knee)
    if not ankle < joint < hip:
        raise ValueError('Knee width center must lie between ankle and hips')
    full = np.ones_like(z)
    core = 1-arm
    head = full if kind == 'hair' else ramp(z,neck-.035,neck+.015)
    arm_x = np.interp(z,[wrist-.08,wrist,elbow,shoulder],[.155,.145,.12,.096])
    arm_y = np.interp(z,[wrist,elbow,shoulder],[.01,.026,.03])
    leg_x = np.interp(z,[ankle,joint,hip],[.095,marks['leg_center'],.055])
    # Avoid a jump across connected geometry at the crotch and trouser seam.
    leg_x *= 2*ramp(x,-.032,.032)-1
    leg_y = np.interp(z,[ankle, (ankle+joint)*.5, joint, hip],[.024,.034,.017,.01])

    def axis(i, amount):
        result = np.zeros_like(points)
        result[:,i] = amount
        return result

    def girth(dx,dy):
        return np.column_stack((dx,dy,z*0))

    yield 'Head width', head, axis(0,x)
    yield 'Head depth', head, axis(1,y-.02)
    yield 'Head height', head, axis(2,z-neck)
    shoulders = band(z,shoulder,.12)*(1-head)
    # Carry the upper arm with the shoulder and taper towards the wrist.
    span = ramp(z,wrist,shoulder-.035)
    yield 'Shoulder width', arm*span+core*shoulders, axis(0,side*np.minimum(abs(x),.10))
    yield 'Shoulder slope', arm+core*shoulders*ramp(abs(x),.025,.10), axis(2,-.075)
    for name, center, radius in [('Chest',chest,.115), ('Waist',waist,.11), ('Hips',hip,.12)]:
        mask = core*band(z,center,radius)
        yield name+' width', mask, axis(0,x)
        yield name+' depth', mask, axis(1,y-.015)
    yield 'Torso length', arm+core*ramp(z,hip,chest), axis(2,chest-hip)
    hand = 1-ramp(z,wrist-.025,wrist+.025)
    upper = ramp(z,elbow-.03,elbow+.03)
    yield 'Upper arm thickness', arm*upper, girth(x-side*arm_x,y-arm_y)
    yield 'Forearm thickness', arm*(1-upper)*(1-hand), girth(x-side*arm_x,y-arm_y)
    reach = np.clip(z-shoulder,wrist-shoulder,0)
    yield 'Arm length', arm, axis(2,reach*.85)
    yield 'Hand size', arm*hand, points-np.column_stack((side*.145,full*.01,full*wrist))
    foot = 1-ramp(z,ankle-.025,ankle+.025)
    thigh = ramp(z,joint-.035,joint+.035)
    yield 'Thigh thickness', core*thigh*(1-ramp(z,hip-.09,hip)), girth(x-leg_x,y-leg_y)
    yield 'Calf thickness', core*(1-thigh)*(1-foot), girth(x-leg_x,y-leg_y)
    knee_mask = band(z,joint,.36*min(joint-ankle,hip-joint))
    yield 'Knee width', core*knee_mask, axis(0,x-leg_x)
    yield 'Thigh length', full, axis(2,np.clip(z-joint,0,hip-joint))
    yield 'Shin length', full, axis(2,np.clip(z-ankle,0,joint-ankle))
    yield 'Foot width', foot, axis(0,x-leg_x)
    yield 'Foot length', foot, axis(1,y-.02)


PAIRED = ('Shoulder ', 'Upper arm ', 'Forearm ', 'Arm ', 'Hand ', 'Thigh ',
          'Calf ', 'Knee ', 'Shin ', 'Foot ')


def geometry(body):
    base = coordinates(body)
    origin = (base.min(0)+base.max(0))/2
    origin[2] = base[:,2].min()
    height = np.ptp(base[:,2])
    if height <= 0:
        raise ValueError('Body has no height')
    return origin, height, (base.min(0)-origin)/height, np.ptp(base,axis=0)/height


def controls(points, config, kind, bounds, body=None, joint_names=None):
    """Use the same deformation field for the skin, clothes and rest joints."""
    template = config.get('template', 'standing')
    if template not in ('standing', 'custom'):
        raise ValueError('Use standing or custom for body_shape.template')
    if template == 'standing':
        marks = DEFAULTS | config.get('landmarks', {})
        arm = arm_region(points, marks, kind, body)
        if joint_names is not None:
            for i, name in enumerate(joint_names):
                if 'mixamorig:' in name:
                    if 'Hand' in name or 'ForeArm' in name:
                        arm[i] = 1
                    elif 'Leg' in name or 'Foot' in name or name.endswith('Hips'):
                        arm[i] = 0
        left = ramp(points[:,0], -.012, .012)
        joint = marks.get('knee_width_center',marks['knee'])
        for label, weights, delta in standing_controls(points, marks, kind, arm):
            yield label, weights, delta
            if not label.startswith(PAIRED):
                continue
            if label in ('Thigh length', 'Shin length'):
                # A single leg extends down from the hip, keeping the pelvis level.
                top, bottom = ((marks['hips'], joint) if label == 'Thigh length'
                               else (joint, marks['ankle']))
                delta = delta.copy()
                delta[:,2] = np.clip(points[:,2]-top, bottom-top, 0)
                weights = 1-arm
            yield label+' L', weights*left, delta
            yield label+' R', weights*(1-left), delta

    # Custom regions use fractions of the body's bounding box on each axis.
    low, size = bounds
    for name, region in config.get('regions', {}).items():
        center = low + size*np.array(region['center'])
        radius = size*np.array(region['radius'])
        pivot = low + size*np.array(region.get('pivot',region['center']))
        scale = np.array(region['scale'])
        if (not name.strip() or len((PREFIX+name).encode()) > 63
                or any(v.shape != (3,) or not np.isfinite(v).all()
                       for v in (center,radius,pivot,scale)) or np.any(radius <= 0)):
            raise ValueError(f'Invalid region {name}')
        distance = np.linalg.norm((points-center)/radius,axis=1)
        yield name, 1-ramp(distance,.65,1), (points-pivot)*scale


def fitted_parts(body):
    for obj in body.children:
        if obj.get('hair_source'):
            yield obj, 'hair'
        elif obj.get('clothing_source'):
            yield obj, 'clothing'


def bake_shape_masks(body):
    """Make older generated keys show their painted influence in Edit Mode."""
    keys = body.data.shape_keys
    if keys is None or not keys.use_relative:
        return
    for key in keys.key_blocks:
        if not key.name.startswith(PREFIX) or key.vertex_group != key.name:
            continue
        group = body.vertex_groups.get(key.vertex_group)
        if group is None:
            continue
        weights = np.zeros(len(body.data.vertices), dtype=np.float32)
        for vertex in body.data.vertices:
            for entry in vertex.groups:
                if entry.group == group.index:
                    weights[vertex.index] = entry.weight
                    break
        base = np.empty(weights.size * 3, dtype=np.float32)
        target = np.empty_like(base)
        key.relative_key.data.foreach_get('co', base)
        key.data.foreach_get('co', target)
        masked = base + (target-base)*np.repeat(weights, 3)
        key.data.foreach_set('co', masked)
        key.vertex_group = ''
    body.data.update()


def protect_arms(body):
    """Remove spill from nearby torso and leg controls on a Mixamo rig."""
    keys = body.data.shape_keys
    if not keys or not body.find_armature():
        return
    protected = set(body.data.get('protected_arm_keys', []))
    if body.data.get('hips_width_arm_protection'):
        protected.add(PREFIX+'Hips width')
    pending = [key for key in keys.key_blocks if key.name not in protected
               and key.name.startswith(('Shape - Hips ', 'Shape - Waist ',
                                        'Shape - Thigh thickness', 'Shape - Thigh length '))]
    if not pending:
        return
    prefixes = tuple('mixamorig:'+side+part for side in ('Left','Right')
                     for part in ('Arm','ForeArm','Hand'))
    groups = {g.index for g in body.vertex_groups if g.name.startswith(prefixes)}
    if not groups:
        return
    arm = np.array([sum(g.weight for g in v.groups if g.group in groups)
                    for v in body.data.vertices], dtype=np.float32)
    blend = np.repeat(1-ramp(arm, .05, .75), 3)
    base = np.empty_like(blend)
    target = np.empty_like(blend)
    for key in pending:
        key.relative_key.data.foreach_get('co', base)
        key.data.foreach_get('co', target)
        key.data.foreach_set('co', base + (target-base)*blend)
        protected.add(key.name)
    body.data['protected_arm_keys'] = sorted(protected)
    body.data.update()


def enable_edit_preview(obj):
    # Without this, Edit Mode displays the active key at 100% even at value zero.
    obj.show_only_shape_key = False
    obj.use_shape_key_edit_mode = True
    for modifier in obj.modifiers:
        if modifier.type == 'ARMATURE' and modifier.show_viewport:
            modifier.show_in_editmode = True
            modifier.show_on_cage = True


def trouser_control(label):
    for source, target in [('Calf thickness', 'Calf width'), ('Knee width', 'Knee room')]:
        if label in (source, source+' L', source+' R'):
            return 'Fit - '+target+label[len(source):]
    return None


def detach_trouser_control(obj, source, new_name):
    """Keep the visible garment fit when upgrading a previously driven slider."""
    keys = obj.data.shape_keys
    old = keys.key_blocks.get(source.name)
    if old is None:
        return
    if keys.animation_data:
        driver = keys.animation_data.drivers.find(old.path_from_id('value'))
        if driver:
            variables = driver.driver.variables
            if (driver.driver.type != 'AVERAGE' or len(variables) != 1
                    or variables[0].targets[0].id != source.id_data
                    or variables[0].targets[0].data_path != source.path_from_id('value')):
                raise ValueError(f'Custom driver on {obj.name} / {old.name}')
            value = old.value
            old.driver_remove('value')
            old.value = value
    old.name = new_name


def link_value(key, source):
    driver = key.driver_add('value').driver
    driver.type = 'AVERAGE'
    var = driver.variables.new()
    var.type = 'SINGLE_PROP'
    target = var.targets[0]
    target.id_type = 'KEY'
    target.id = source.id_data
    target.data_path = source.path_from_id('value')


def repair_right_key(key, local, expected, left_weights):
    """Replace only a generated right key that also received the left mask."""
    old = np.empty_like(local)
    key.data.foreach_get('co', old.ravel())
    previous = local + expected*left_weights[:,None]
    if np.allclose(old, previous, atol=1e-6) and not np.allclose(old, local+expected, atol=1e-6):
        key.data.foreach_set('co', np.ascontiguousarray(local+expected, dtype=np.float32).ravel())


def install(body, profile, *, rebuild=False):
    """Keep existing shapes and slider values on repeated runs."""
    record = json.loads(Path(profile).read_text())
    config = record.get('body_shape', {})
    values = config.get('values', {})
    limits = config.get('limits', {})
    objects = [(body, 'body'), *fitted_parts(body)]
    if bpy.context.mode != 'OBJECT':
        raise ValueError('Switch to Object Mode to install controls')
    origin, height, low, size = geometry(body)
    labels = [name for name, _, _ in controls(np.zeros((1,3)), config, 'body', (low,size))]
    if not labels or len(set(labels)) != len(labels):
        raise ValueError('Supply unique body shape controls')
    for label, (lower, upper) in limits.items():
        if label not in labels or not -.25 <= lower < 0 < upper <= .25:
            raise ValueError(f'Invalid limits for {label}')
    if any(not -.25 <= value <= .25 for value in (*values.values(), *config.get('trousers', {}).values())):
        raise ValueError('Shape values must be between -0.25 and 0.25')
    for obj, _ in objects:
        keys = obj.data.shape_keys
        if (obj.data.library or obj.override_library or obj.data.users != 1
                or (keys and not keys.use_relative)):
            raise ValueError(f'{obj.name} needs a single-user mesh with relative keys')
    bpy.context.view_layer.update()
    bake_shape_masks(body)
    for obj, kind in objects:
        local = coordinates(obj)
        transform = np.array(body.matrix_world.inverted() @ obj.matrix_world)
        if obj.get('garment_type') in ('top', 'trousers') and obj.get('fit_settings'):
            # combine_clother builds these meshes in world units at the body's
            # floor center. Use that fit even when a garment is set aside.
            transform[:3,:3] = np.array(obj.matrix_parent_inverse.to_3x3())
            transform[:3,3] = origin
        linear = transform[:3,:3].T
        inverse = np.linalg.inv(linear)
        points = (local @ linear + transform[:3,3]-origin)/height
        trousers = obj.get('garment_type') == 'trousers'
        check_pairs = kind == 'clothing' and not obj.data.get('shape_pairs_checked')
        left_masks = {}
        for label, weights, delta in controls(points, config, kind, (low,size), body):
            name = PREFIX+label
            if not obj.data.shape_keys:
                obj.shape_key_add(name='Basis', from_mix=False)
            keys = obj.data.shape_keys.key_blocks
            source = body.data.shape_keys.key_blocks.get(name)
            fit = trouser_control(label) if trousers else None
            if fit:
                if source and fit not in keys:
                    detach_trouser_control(obj, source, fit)
                name = fit
            if check_pairs and label.endswith(' L'):
                left_masks[label[:-2]] = weights
            if name in keys and not rebuild:
                if label in limits and not fit:
                    keys[name].slider_min, keys[name].slider_max = limits[label]
                if check_pairs and label.endswith(' R') and label[:-2] in left_masks:
                    expected = (delta*weights[:,None]*height) @ inverse
                    repair_right_key(keys[name], local, expected, left_masks[label[:-2]])
                continue
            if obj != body and not source:
                continue
            # Left and right use the same displacement array. Scaling it in
            # place would apply the left mask to the right side as well.
            offset = delta * weights[:,None]
            if not np.any(offset):
                continue
            existing = keys.get(name)
            key = existing or obj.shape_key_add(name=name, from_mix=False)
            data = local + (offset*height) @ inverse
            key.data.foreach_set('co', np.ascontiguousarray(data, dtype=np.float32).ravel())
            lower, upper = limits.get(label, (-.25, .25))
            if not existing or label in limits:
                key.slider_min, key.slider_max = lower, upper
            if existing:
                continue
            if obj == body:
                key.value = values.get(label, 0)
            elif fit:
                key.value = config.get('trousers', {}).get(fit, 0)
            else:
                link_value(key, source)
        enable_edit_preview(obj)
        if check_pairs:
            obj.data['shape_pairs_checked'] = True
        obj.data.update()
    protect_arms(body)
    bpy.context.view_layer.update()


def save_settings(body, profile, skeleton=None):
    """Explicitly capture the current sliders for future assemblies."""
    path = Path(profile)
    record = json.loads(path.read_text())
    record.setdefault('body_shape', {})['values'] = {
        key.name.removeprefix(PREFIX): round(key.value, 5)
        for key in body.data.shape_keys.key_blocks if key.name.startswith(PREFIX)
    }
    for part, _ in fitted_parts(body):
        if part.get('garment_type') == 'trousers' and part.data.shape_keys:
            record['body_shape']['trousers'] = {
                key.name: round(key.value, 5) for key in part.data.shape_keys.key_blocks
                if key.name.startswith('Fit - ')
            }
    if skeleton is not None:
        record['skeleton'] = skeleton
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(record, indent=2, ensure_ascii=False)+'\n')
    temp.replace(path)


def fit_bones(body, profile, create=False):
    """Explicit rest-pose update, safe to repeat even after reopening a scene."""
    from scripts.rigging import shape_rig
    config = json.loads(Path(profile).read_text()).get('body_shape', {})
    origin, height, low, size = geometry(body)
    keys = body.data.shape_keys.key_blocks

    def displacement(coords, names):
        points = (coords-origin)/height
        offsets = np.zeros_like(points)
        for label, weights, delta in controls(points, config, 'body', (low,size), joint_names=names):
            key = keys.get(PREFIX+label)
            if key and not key.mute and not label.startswith('Knee width'):
                offsets += delta*(weights*key.value)[:,None]
        return offsets*height

    if create and not body.find_armature():
        if config.get('template','standing') != 'standing':
            raise ValueError('Custom anatomy requires its own armature')
        shape_rig.build(body, list(fitted_parts(body)))
        for obj in [body, *body.children]:
            if obj.type == 'MESH' and obj.data.shape_keys:
                enable_edit_preview(obj)
    protect_arms(body)
    shape_rig.refit(body, displacement)


def edit_character(args):
    """Resolve the open library file so animation scenes cannot change defaults."""
    from scripts.rigging.helpers.fit_profile import capture, metadata_for
    if not bpy.data.filepath:
        raise ValueError('Open a saved character from the HDD library')
    profile = metadata_for(Path(bpy.data.filepath))
    if not profile or profile.name != 'character.json':
        raise ValueError('Open the character library .blend to edit proportions')
    record = json.loads(profile.read_text())
    name = args.body or record['asset'].get('body')
    body = bpy.context.scene.objects.get(name) if name else bpy.context.active_object
    if not body or body.type != 'MESH' or body.library or body.override_library:
        raise ValueError('Select the local body mesh or specify --body')
    install(body, profile, rebuild=args.rebuild_shapes)
    if args.rig_body or args.fit_bones or args.save_shape:
        fit_bones(body, profile, create=args.rig_body)
    if args.save_shape:
        save_settings(body, profile, capture(body.find_armature()))
        print('Updated proportions and rest skeleton in', profile)
    print('Save the library .blend to publish your changes.')


if __name__ == '__main__':
    import argparse
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--body')
    parser.add_argument('--rebuild-shapes', action='store_true', help='Recalculate generated shape geometry, replacing manual edits on these keys')
    parser.add_argument('--fit-bones', action='store_true')
    parser.add_argument('--rig-body', action='store_true')
    parser.add_argument('--save-shape', action='store_true')
    options = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        edit_character(parser.parse_args(options))
    finally:
        sys.path.pop(0)
