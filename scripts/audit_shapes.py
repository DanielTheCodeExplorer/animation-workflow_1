"""Exercise shape-key limits on a disposable background Blender session."""
import argparse
import csv
from pathlib import Path
import sys

import bpy
import numpy as np


def positions(obj):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.data
    data = np.empty(len(mesh.vertices)*3, dtype=np.float32)
    mesh.vertices.foreach_get('co', data)
    return data.reshape(-1, 3).astype(float)


def lengths(points, edges):
    return np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)


def geometry(obj):
    points = positions(obj)
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    edges = np.empty(len(mesh.edges)*2, dtype=np.int32)
    mesh.edges.foreach_get('vertices', edges)
    edges = edges.reshape(-1, 2)
    valid = lengths(points, edges) > np.ptp(points,axis=0).max()*1e-5
    edges = edges[valid]
    return points, edges, lengths(points, edges)


def arm_weights(body, points):
    """Identify the arms independently of the shape-key masks."""

    groups = {g.index for g in body.vertex_groups if g.name.startswith('mixamorig:')
              and ('Hand' in g.name or 'Arm' in g.name)}
    if not groups or len(points) != len(body.data.vertices):
        return None
    return np.array([sum(w.weight for w in v.groups if w.group in groups) > .5
                    for v in body.data.vertices])


def arm_collisions(body, points, arm):
    from mathutils.bvhtree import BVHTree
    if arm is None:
        return None
    body.data.calc_loop_triangles()
    faces = np.empty(len(body.data.loop_triangles)*3, dtype=np.int32)
    body.data.loop_triangles.foreach_get('vertices', faces)
    faces = faces.reshape(-1,3)
    cutoff = points[:,2].min()+.64*np.ptp(points[:,2])
    faces = faces[(points[faces,2] < cutoff).all(axis=1)]
    arms = faces[arm[faces].all(axis=1)]
    lower = faces[~arm[faces].any(axis=1)]
    if not len(arms) or not len(lower):
        return None

    def tree(coords, triangles):
        indices, remap = np.unique(triangles.ravel(),return_inverse=True)
        return BVHTree.FromPolygons(coords[indices].tolist(),remap.reshape(-1,3).tolist(),
                                    all_triangles=True)

    def count(coords):
        return len(tree(coords,arms).overlap(tree(coords,lower)))

    return count


def body_space(body, obj, points):
    transform = np.array(body.matrix_world.inverted() @ obj.matrix_world)
    return points @ transform[:3,:3].T + transform[:3,3]


def response(label, before, after, moved, arm):
    """Measure signed travel or change in section width, in body local units."""
    name = label.split(' - ',1)[-1].removesuffix(' L').removesuffix(' R')
    if arm is not None:
        if name.startswith(('Chest','Waist','Hips','Thigh','Knee','Calf')):
            before, after, moved = before[~arm], after[~arm], moved[~arm]
        if name.startswith(('Hand','Upper arm','Forearm','Arm length')):
            before, after, moved = before[arm], after[arm], moved[arm]
    delta = after-before
    if name in ('Arm length','Shoulder slope','Torso length','Thigh length','Shin length','Head height'):
        direction = -1 if name in ('Arm length','Shoulder slope') or label.endswith((' L',' R')) else 1
        shift = delta[:,2]
        return 'vertical travel', direction*shift[np.argmax(abs(shift))]
    if name.endswith(('width','depth','thickness','size','room','length')) and moved.any():
        axis = 1 if name.endswith('depth') or name=='Foot length' else 0
        # Measure the same vertices at both limits, on a slice through peak motion.
        z = before[np.argmax(abs(delta[:,axis])),2]
        region = (abs(before[:,2]-z) < .015) & moved
        if name.startswith(('Thigh','Calf','Knee','Hand','Upper arm','Forearm','Foot')):
            region &= before[:,0]*before[np.argmax(abs(delta[:,axis])),0] > 0
        if region.sum()>1:
            return 'depth' if axis==1 else 'width', np.ptp(after[region,axis])-np.ptp(before[region,axis])
    return 'peak travel',np.linalg.norm(delta,axis=1).max()


def measure(obj, key, neutral, end, body, origin, height, collisions, initial_hits, driven, arm):
    base, edges, original = neutral
    current = positions(obj)
    if current.shape != base.shape or not np.isfinite(current).all():
        raise ValueError(f'Invalid evaluated mesh for {obj.name} / {key.name}')
    offset = np.linalg.norm(current-base, axis=1)
    threshold = np.ptp(base,axis=0).max()*1e-6
    moved = offset > threshold
    ratios = lengths(current, edges)/original
    initial = (body_space(body,obj,base)-origin)/height
    final = (body_space(body,obj,current)-origin)/height
    wrong = np.zeros(len(base),dtype=bool)
    if key.name.endswith((' L',' R')):
        side = 1 if key.name.endswith(' L') else -1
        wrong = initial[:,0]*side < -.015
    hits = collisions(current)-initial_hits if obj == body and collisions else None
    metric, change = response(key.name,initial,final,moved,arm if obj==body else None)
    issues = []
    if not moved.any():
        issues.append('no motion')
    if (wrong & moved).any():
        issues.append('opposite side')
    if ratios.min()<.5 or ratios.max()>2:
        issues.append('edge distortion')
    if hits and hits>0:
        issues.append('arm contact')
    if not driven and metric!='peak travel' and change*key.value<=0:
        issues.append('direction')
    return dict(mesh=obj.name, control=key.name, limit=end, value=round(key.value,5),
                driven=driven, metric=metric, change_pct_height=round(100*change,6),
                arm_contacts_added=hits, issues=', '.join(issues), suggested_limit='',
                moved=int(moved.sum()), peak=round(offset.max(),6),
                opposite=int((wrong & moved).sum()), shortest=round(ratios.min(),4),
                longest=round(ratios.max(),4), severe=int(((ratios<.5)|(ratios>2)).sum()))


def audit(body, suggest=False):
    objects = [body, *(o for o in body.children if o.type=='MESH' and o.data.shape_keys)]
    inputs = {}
    followers = {}
    for obj in objects:
        keys = obj.data.shape_keys
        drivers = keys.animation_data.drivers if keys.animation_data else []
        for key in list(keys.key_blocks)[1:]:
            driver = next((f for f in drivers if f.data_path == key.path_from_id('value')), None)
            if driver:
                source = driver.driver.variables[0].targets[0]
                followers.setdefault((source.id,source.data_path), []).append((obj,key))
            else:
                inputs[keys,key.path_from_id('value')] = (obj,key)
                key.value = 0
    if followers.keys()-inputs.keys():
        raise ValueError('A driven shape targets a control outside this assembly')
    bpy.context.view_layer.update()
    neutral = {obj:geometry(obj) for obj in objects}
    points = neutral[body][0]
    origin = (points.max(0)+points.min(0))/2
    height = np.ptp(points[:,2])
    arm = arm_weights(body,points)
    collisions = arm_collisions(body,points,arm)
    initial_hits = collisions(points) if collisions else 0
    rows = []
    for source, (obj,key) in inputs.items():
        for end,value in [('min',key.slider_min), ('max',key.slider_max)]:
            def evaluate(amount):
                key.value = amount
                bpy.context.view_layer.update()
                results = []
                for part,control in [(obj,key),*followers.get(source,[])]:
                    if not np.isclose(control.value,amount):
                        raise ValueError(f'Broken driver on {part.name} / {control.name}')
                    results.append(measure(part,control,neutral[part],end,body,origin,height,
                                           collisions,initial_hits,part!=obj,arm))
                return results

            results = evaluate(value)
            if suggest and any(row['issues'] for row in results):
                # Keep the failing measurement. Only suggest a bound after
                # retesting that value on every mesh driven by the same key.
                for fraction in (.8, .6, .4, .2, .1):
                    candidate = round(value*fraction,5)
                    if all(not r['issues'] for r in evaluate(candidate)):
                        results[0]['suggested_limit'] = candidate
                        break
            rows.extend(results)
        key.value = 0
    bpy.context.view_layer.update()
    for obj in objects:
        if not np.allclose(positions(obj),neutral[obj][0],atol=2e-6):
            raise ValueError(f'{obj.name} failed to reset')
    return rows


if __name__ == '__main__':
    if not bpy.app.background:
        raise RuntimeError('Use a background session to keep your live edits safe')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--body',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--suggest-limits',action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    if args.output.suffix.lower() != '.csv':
        parser.error('Choose a .csv report path')
    rows = audit(bpy.context.scene.objects[args.body], args.suggest_limits)
    with args.output.open('w',newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    failures = [r for r in rows if r['issues']]
    print(len(rows), 'endpoints checked.',len(failures),'flagged.',flush=True)
    if failures:
        raise ValueError(f'Inspect flagged endpoints in {args.output}')
