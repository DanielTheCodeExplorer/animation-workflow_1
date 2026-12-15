"""Build the reference-inspired cel-shaded pair on the existing X/Y-Bot rigs.

Run animation/cel_shaded_characters/showcase.py through MCP/run.py.
All generated surfaces use metres; the original skeletons retain their bind poses.
"""

from pathlib import Path
import json
import math
import random

import bpy
import bmesh
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[2]


def color(value):
    rgb = [int(value[i:i+2], 16) / 255 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb) + (1,)


def toon(name, base):
    material = bpy.data.materials.new(name)
    material.diffuse_color = color(base)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    diffuse = nodes.new('ShaderNodeBsdfDiffuse')
    diffuse.inputs['Color'].default_value = (1, 1, 1, 1)
    convert = nodes.new('ShaderNodeShaderToRGB')
    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.interpolation = 'CONSTANT'
    shade = color(base)
    for index, (position, strength) in enumerate(((.08, .36), (.42, .72), (.78, 1.))):
        element = ramp.color_ramp.elements[index] if index < 2 else ramp.color_ramp.elements.new(position)
        element.position = position
        element.color = tuple(c * strength for c in shade[:3]) + (1,)
    emission = nodes.new('ShaderNodeEmission')
    output = nodes.new('ShaderNodeOutputMaterial')
    links = material.node_tree.links
    for source, destination in ((diffuse.outputs[0], convert.inputs[0]),
                                (convert.outputs[0], ramp.inputs[0]),
                                (ramp.outputs[0], emission.inputs['Color']),
                                (emission.outputs[0], output.inputs['Surface'])):
        links.new(source, destination)
    return material


class Builder:
    def __init__(self, female):
        self.female = female
        self.label = 'cel-shaded female' if female else 'cel-shaded male'
        source = 'xbot' if female else 'ybot'
        profile = json.loads((ROOT / 'characters' / source / 'profile.json').read_text())
        with bpy.data.libraries.load(str(ROOT / 'characters' / source / 'asset.blend'), link=False) as (_, requested):
            requested.collections = [profile['asset']['collection']]
        self.collection = requested.collections[0]
        self.collection.name = self.label
        self.collection['source_character'] = source
        bpy.context.scene.collection.children.link(self.collection)
        self.rig = next(o for o in self.collection.all_objects if o.type == 'ARMATURE')
        self.root = next(o for o in self.collection.all_objects if o.get('character_role') == 'root')
        self.root.name = self.label + '.root'
        self.rig.name = self.label + '.rig'
        self.rig.animation_data_clear()
        for bone in self.rig.pose.bones:
            bone.matrix_basis = Matrix.Identity(4)
        bpy.context.view_layer.update()
        palette = dict(skin='A57443' if female else '805631',
                       cloth='C58A36' if female else '503B26',
                       sash='A86A27' if female else '392B1D',
                       trousers='B77D30' if female else '302B21',
                       wrap='353024', hair='2B2015', ink='211B15',
                       white='E4DAB8', iris='5D9491' if female else '7A613B', lip='704326')
        self.materials = {key: toon(self.label + '.' + key, value) for key, value in palette.items()}
        # Keep the original weighted hands and feet. Custom skin/clothes cover the rest.
        for obj in list(self.collection.all_objects):
            obj.name = self.label + '.' + obj.name
            if obj.type == 'MESH':
                part = obj.get('character_component', '')
                keep = part.endswith(('hand', 'foot', 'toes'))
                obj.hide_render = not keep
                obj.hide_viewport = not keep
                obj.hide_set(not keep)
                if keep:
                    obj.data = obj.data.copy()
                    obj.data.materials.clear()
                    obj.data.materials.append(self.materials['skin'])
                    for polygon in obj.data.polygons:
                        polygon.material_index = 0
        self.rig.show_in_front = False
        self.rig.hide_set(True)

    def bone(self, name):
        return self.rig.matrix_world @ self.rig.data.bones['mixamorig:' + name].head_local

    def mesh(self, name, vertices, faces, material, weights):
        data = bpy.data.meshes.new(self.label + '.' + name)
        data.from_pydata(vertices, [], faces)
        data.update()
        editable = bmesh.new()
        editable.from_mesh(data)
        bmesh.ops.recalc_face_normals(editable, faces=list(editable.faces))
        editable.to_mesh(data)
        editable.free()
        obj = bpy.data.objects.new(data.name, data)
        self.collection.objects.link(obj)
        obj.parent = self.root
        obj.matrix_world = Matrix.Identity(4)
        obj.data.materials.append(self.materials[material])
        for polygon in data.polygons:
            polygon.use_smooth = True
        if len(vertices) > 200:
            smooth = obj.modifiers.new('Smooth modeled surface', 'SUBSURF')
            smooth.levels = 1
            smooth.render_levels = 2
        if isinstance(weights, str):
            obj.vertex_groups.new(name='mixamorig:' + weights).add(list(range(len(vertices))), 1, 'REPLACE')
        else:
            for index, assignments in enumerate(weights):
                for bone, weight in assignments.items():
                    group = obj.vertex_groups.get('mixamorig:' + bone) or obj.vertex_groups.new(name='mixamorig:' + bone)
                    group.add([index], weight, 'REPLACE')
        modifier = obj.modifiers.new('Follow original skeleton', 'ARMATURE')
        modifier.object = self.rig
        obj['generated_character_part'] = name
        return obj

    def sphere(self, name, center, scale, material, bone='Head', segments=24, rings=12):
        vertices = []
        for j in range(rings + 1):
            latitude = math.pi * j / rings
            for i in range(segments):
                angle = math.tau * i / segments
                vertices.append(tuple(center[k] + scale[k] * v for k, v in enumerate((math.sin(latitude)*math.cos(angle), math.sin(latitude)*math.sin(angle), math.cos(latitude)))))
        faces = [(j*segments+i, j*segments+(i+1)%segments, (j+1)*segments+(i+1)%segments, (j+1)*segments+i)
                 for j in range(rings) for i in range(segments)]
        return self.mesh(name, vertices, faces, material, bone)

    def torso_weights(self, z):
        anchors = [('Hips', self.bone('Hips').z), ('Spine', self.bone('Spine').z),
                   ('Spine1', self.bone('Spine1').z), ('Spine2', self.bone('Spine2').z)]
        if z <= anchors[0][1]:
            return {'Hips': 1.}
        for (a, za), (b, zb) in zip(anchors, anchors[1:]):
            if za <= z <= zb:
                t = (z-za)/(zb-za)
                return {a: 1-t, b: t}
        return {'Spine2': 1.}

    def torso(self, name, rings, material, diagonal=0):
        vertices, weights = [], []
        segments = 48
        for row, (z, width, depth, cy) in enumerate(rings):
            for i in range(segments):
                angle = math.tau*i/segments
                x, y = width*math.cos(angle), cy+depth*math.sin(angle)
                zz = z + (diagonal*x if row == 0 else 0)
                vertices.append((x,y,zz))
                weights.append(self.torso_weights(zz))
        faces = [(j*segments+i,j*segments+(i+1)%segments,(j+1)*segments+(i+1)%segments,(j+1)*segments+i)
                 for j in range(len(rings)-1) for i in range(segments)]
        faces.extend([tuple(reversed(range(segments))), tuple((len(rings)-1)*segments+i for i in range(segments))])
        return self.mesh(name,vertices,faces,material,weights)

    def limb(self, name, points, radii, bones, material):
        vertices, weights = [], []
        segments = 32
        for j, (point, radius) in enumerate(zip(points, radii)):
            direction = (Vector(points[min(j+1,len(points)-1)])-Vector(points[max(j-1,0)])).normalized()
            normal = Vector((0,1,0))
            tangent = direction.cross(normal).normalized()
            for i in range(segments):
                a=math.tau*i/segments
                vertices.append(tuple(Vector(point)+normal*(math.cos(a)*radius[0])+tangent*(math.sin(a)*radius[1])))
                weights.append(bones[j])
        faces=[(j*segments+i,j*segments+(i+1)%segments,(j+1)*segments+(i+1)%segments,(j+1)*segments+i)
               for j in range(len(points)-1) for i in range(segments)]
        faces.extend([tuple(reversed(range(segments))),tuple((len(points)-1)*segments+i for i in range(segments))])
        return self.mesh(name,vertices,faces,material,weights)

    def line(self, name, points, material='ink', radius=.0014, bone='Head'):
        # Small round tubes also deform with the same rig as their surrounding surface.
        return self.limb(name, points, [(radius,radius)]*len(points), [{bone:1}]*len(points), material)

    def body(self):
        f=self.female
        hip=self.bone('Hips').z
        self.torso('neck',[(1.43,.047,.047,.04),(1.57,.044,.044,.028)],'skin')
        self.torso('sleeveless wrap tunic',[(hip-.12,.152 if f else .18,.10,.025),
                   (hip,.13 if f else .15,.092,.025),(1.17,.105 if f else .145,.085,.025),
                   (1.29,.15 if f else .195,.12,.03),(1.37,.177 if f else .217,.12,.04),
                   (1.44,.162 if f else .197,.089,.058),(1.485,.065,.05,.04)],'cloth',diagonal=-.28)
        self.torso('crossed waist sash',[(hip-.015,.146 if f else .165,.102,.025),
                   (hip+.06,.13 if f else .15,.102,.025),(hip+.095,.123 if f else .15,.096,.025)],'sash',diagonal=.22)
        self.torso('standing collar',[(1.465,.06,.055,.04),(1.525,.047,.048,.032)],'cloth')
        # Front diagonal wrap edge, following the chest rather than floating in front.
        self.line('diagonal chest binding',[(-.15,-.043,1.305),(-.11,-.075,1.34),(-.055,-.086,1.38),(.01,-.078,1.42),(.065,-.052,1.465)],'sash',.003,'Spine2')
        self.torso('trouser seat',[(hip-.14,.156 if f else .175,.111,.027),(hip-.04,.155 if f else .17,.108,.027),(hip+.015,.14 if f else .16,.10,.027)],'trousers')
        for side, sign in [('Left',1),('Right',-1)]:
            shoulder,elbow,wrist=[self.bone(side+n) for n in ('Arm','ForeArm','Hand')]
            points=[shoulder.lerp(elbow,t) for t in (0,.12,.40,.70,1)] + [elbow.lerp(wrist,t) for t in (.15,.45,.75,1)]
            sizes=[.065,.07,.067,.052,.043,.052,.046,.033,.027] if f else [.078,.085,.082,.066,.048,.065,.056,.04,.03]
            weights=[{side+'Arm':1}]*4+[{side+'Arm':.5,side+'ForeArm':.5}]+[{side+'ForeArm':1}]*4
            self.limb(side+' bare arm',points,[(r*.90,r) for r in sizes],weights,'skin')
            thigh,knee,ankle=[self.bone(side+n) for n in ('UpLeg','Leg','Foot')]
            points=[thigh.lerp(knee,t) for t in (0,.15,.4,.72,1)]+[knee.lerp(ankle,t) for t in (.2,.45,.63,.76)]
            sizes=[.09,.105,.10,.083,.067,.075,.074,.052,.033] if f else [.112,.131,.134,.12,.09,.12,.103,.069,.038]
            weights=[{side+'UpLeg':1}]*4+[{side+'UpLeg':.5,side+'Leg':.5}]+[{side+'Leg':1}]*4
            self.limb(side+' trousers',points,[(r*.92,r) for r in sizes],weights,'trousers')
            start=ankle+Vector((0,0,.01))
            end=ankle+Vector((0,0,.16))
            self.limb(side+' ankle wrap',[start,start.lerp(end,.5),end],[(.038,.038),(.042,.042),(.046,.046)],[{side+'Leg':1}]*3,'wrap')

    def face(self):
        f=self.female
        cy=.025
        # Angular jaw and cheek contour, with a flattened front facial plane.
        rings=[(1.565,.029,.033),(1.585,.05,.051),(1.62,.068,.067),(1.665,.084,.075),(1.705,.086,.074),(1.745,.077,.067),(1.78,.053,.049),(1.792,.008,.009)]
        vertices=[]
        for z,rx,ry in rings:
            for i in range(40):
                a=math.tau*i/40
                x=rx*math.cos(a)
                y=cy+ry*math.sin(a)
                if math.sin(a)<-.6:
                    y=cy-ry*(.88+.12*abs(math.sin(a)))
                vertices.append((x,y,z))
        faces=[(j*40+i,j*40+(i+1)%40,(j+1)*40+(i+1)%40,(j+1)*40+i) for j in range(len(rings)-1) for i in range(40)]
        faces.extend([tuple(reversed(range(40))),tuple((len(rings)-1)*40+i for i in range(40))])
        self.mesh('sculpted head',vertices,faces,'skin','Head')
        for sign in (-1,1):
            self.sphere('ear', (sign*.084,.025,1.663),(.014,.018,.03),'skin')
            self.sphere('ear inset',(sign*.091,.008,1.664),(.005,.005,.016),'sash')
            # Slim almond shapes with a dark eyelid perimeter.
            cx=sign*.034
            outline=[(cx-.023,-.052,1.682),(cx-.011,-.059,1.688),(cx+.013,-.059,1.686),(cx+.023,-.052,1.681),(cx+.012,-.058,1.677),(cx-.012,-.059,1.678)]
            self.mesh('eye white',outline,[tuple(range(6))],'white','Head')
            self.line('upper eyelid',outline[:4],'ink',.0014)
            self.sphere('iris',(cx,-.061,1.682),(.005,.0015,.005),'iris',segments=16,rings=8)
            self.sphere('pupil',(cx,-.0625,1.682),(.0022,.001,.0035),'ink',segments=12,rings=6)
            self.line('strong eyebrow',[(sign*.013,-.054,1.701),(sign*.033,-.055,1.706),(sign*.059,-.048,1.713)],'hair',.0033 if f else .004)
        self.mesh('angular nose',[(0,-.054,1.692),(-.012,-.06,1.643),(0,-.091,1.649),(.012,-.06,1.643),(0,-.065,1.637)],[(0,1,2),(0,2,3),(1,4,2),(2,4,3)],'skin','Head')
        self.line('mouth',[(-.018,-.041,1.615),(-.006,-.046,1.617),(.004,-.046,1.617),(.018,-.041,1.615)],'lip',.0018)
        self.line('lower lip',[(-.009,-.045,1.609),(0,-.048,1.608),(.01,-.045,1.609)],'skin',.0018)
        if f:
            self.sphere('afro crown',(0,.039,1.79),(.109,.099,.105),'hair')
            random.seed(9)
            for j in range(3):
                for i in range(13):
                    a=math.tau*i/13+j*.19
                    radius=(.083,.094,.067)[j]
                    center=(radius*math.cos(a),.045+radius*.85*math.sin(a),(1.755,1.805,1.858)[j])
                    r=random.uniform(.026,.037)
                    self.sphere('afro curl',center,(r,r*.95,r),'hair',segments=12,rings=8)
        else:
            vertices=[]
            for j in range(9):
                angle=.5*math.pi*j/8
                for i in range(40):
                    a=math.tau*i/40
                    z=1.737+.072*math.sin(angle)
                    vertices.append((.087*math.cos(angle)*math.cos(a),.028+.076*math.cos(angle)*math.sin(a),z))
            faces=[(j*40+i,j*40+(i+1)%40,(j+1)*40+(i+1)%40,(j+1)*40+i) for j in range(8) for i in range(40)]
            self.mesh('close cropped hair',vertices,faces,'hair','Head')

    def finish(self):
        self.body()
        self.face()
        if not self.female:
            for obj in self.collection.all_objects:
                if obj.type == 'MESH' and obj.get('generated_character_part') and obj.vertex_groups.get('mixamorig:Head'):
                    for vertex in obj.data.vertices:
                        vertex.co.x *= 1.07
        add_outlines(self.collection, self.materials['ink'])
        # Relax the arms from the original T-pose, preserving the rest skeleton.
        for side,sign in [('Left',1),('Right',-1)]:
            bone=self.rig.pose.bones['mixamorig:'+side+'Arm']
            world_rotation=(self.rig.matrix_world.to_quaternion() @ bone.bone.matrix_local.to_quaternion())
            rotation=Quaternion(Vector((0,1,0)),math.radians(72)*sign)
            bone.rotation_mode='QUATERNION'
            bone.rotation_quaternion=world_rotation.inverted() @ rotation @ world_rotation
        bpy.context.view_layer.update()
        save_character(self.collection,self.root,self.rig)
        return self.collection,self.root,self.rig


def build_character(female):
    return Builder(female).finish()


def save_character(collection, root, rig):
    """Write an independently openable character file with its own preview scene."""
    female=collection.name=='cel-shaded female'
    folder=ROOT/'characters'/('cel_shaded_female' if female else 'cel_shaded_male')
    folder.mkdir(parents=True,exist_ok=True)
    original_location=root.location.copy()
    root.location=(0,0,0)
    bpy.context.view_layer.update()
    preview=bpy.data.scenes.new(collection.name+' asset')
    preview.collection.children.link(collection)
    preview.render.engine='BLENDER_EEVEE'
    preview.world=bpy.context.scene.world
    preview.view_settings.view_transform='Standard'
    preview.render.resolution_x=800
    preview.render.resolution_y=1000
    preview.render.resolution_percentage=100
    camera_data=bpy.data.cameras.new('Asset preview camera')
    camera=bpy.data.objects.new('Asset preview camera',camera_data)
    preview.collection.objects.link(camera)
    camera.location=(0,-4,1.75)
    camera.rotation_euler=(Vector((0,0,.96))-camera.location).to_track_quat('-Z','Y').to_euler()
    camera_data.type='ORTHO'
    camera_data.ortho_scale=2.15
    preview.camera=camera
    light_data=bpy.data.lights.new('Asset preview light','AREA')
    light_data.energy=1200
    light_data.size=4
    light=bpy.data.objects.new('Asset preview light',light_data)
    preview.collection.objects.link(light)
    light.location=(-3,-4,5)
    light.rotation_euler=(Vector((0,0,1))-light.location).to_track_quat('-Z','Y').to_euler()
    rig.hide_set(True,view_layer=preview.view_layers[0])
    try:
        bpy.data.libraries.write(str(folder/(collection.name+'.blend')),{preview},fake_user=True,compress=True)
    finally:
        bpy.data.scenes.remove(preview)
        bpy.data.objects.remove(camera,do_unlink=True)
        bpy.data.objects.remove(light,do_unlink=True)
        bpy.data.cameras.remove(camera_data)
        bpy.data.lights.remove(light_data)
        root.location=original_location
        bpy.context.view_layer.update()


def add_outlines(collection, material):
    """An inverted, backface-culled shell gives the generated surfaces ink edges."""
    material.use_backface_culling = True
    material.use_backface_culling_shadow = True
    for obj in list(collection.all_objects):
        part=obj.get('generated_character_part', '')
        if not any(word in part for word in ('head','bare arm','tunic','trousers','seat','collar','neck','ankle wrap','afro','cropped hair')):
            continue
        if obj.get('ink_outline'):
            continue
        outline=obj.copy()
        outline.data=obj.data.copy()
        outline.name=obj.name+'.ink'
        collection.objects.link(outline)
        for vertex in outline.data.vertices:
            vertex.co += vertex.normal*.0015
        editable=bmesh.new()
        editable.from_mesh(outline.data)
        bmesh.ops.reverse_faces(editable,faces=list(editable.faces))
        editable.to_mesh(outline.data)
        editable.free()
        outline.data.materials.clear()
        outline.data.materials.append(material)
        outline['ink_outline']=True
        outline['generated_character_part']='outline'
