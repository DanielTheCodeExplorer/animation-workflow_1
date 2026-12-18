"""Gold and crimson cel materials for the animated comparison scene."""

import bmesh
import bpy
from mathutils import Vector

# Eye line and temple width on the four original rest meshes, in metres.
FACES = {
    'cel-shaded-female': (1.687, .070),
    'hunyuan-female': (1.677, .075),
    'cel-shaded-male': (1.757, .076),
    'hunyuan-male': (1.753, .082),
}


def color(hex_rgb):
    def linear(channel):
        c = int(channel, 16)/255
        return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4
    return tuple(linear(hex_rgb[i:i+2]) for i in (0,2,4)) + (1,)


def mark_trousers(mesh):
    """Follow the surface from the feet to the waist, excluding both arms."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        pending = [v for v in bm.verts if v.co.z < .04]
        lower = set()
        while pending:
            vertex = pending.pop()
            if vertex in lower or vertex.co.z > 1.24:
                continue
            lower.add(vertex)
            pending.extend(edge.other_vert(vertex) for edge in vertex.link_edges)
        attr = mesh.attributes.get('Lower body') or mesh.attributes.new('Lower body','FLOAT','POINT')
        attr.data.foreach_set('value', [float(v in lower) for v in bm.verts])
    finally:
        bm.free()


def paint(body, eye_z, width):
    gold = body.name.endswith('female')
    label = 'Gold' if gold else 'Crimson'
    name = label + ' | ' + body.name
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    links = mat.node_tree.links
    rows = {}

    def node(kind, column, title=''):
        item = nodes.new('ShaderNode'+kind)
        item.location = (column*235, -rows.get(column, 0))
        rows[column] = rows.get(column, 0) + (320 if kind == 'ValToRGB' else 220)
        item.label = title
        return item

    def feed(value, socket):
        if isinstance(value, bpy.types.NodeSocket):
            links.new(value, socket)
        else:
            socket.default_value = value

    def math(op, a, b=0, title=''):
        col = max((v.node.location.x/235 for v in (a,b) if isinstance(v,bpy.types.NodeSocket)),default=0)
        item = node('Math',round(col)+1,title)
        item.operation = op
        feed(a,item.inputs[0])
        feed(b,item.inputs[1])
        return item.outputs[0]

    def mix(mask, a, b, col, title):
        item = node('MixRGB',col,title)
        feed(mask,item.inputs[0])
        feed(a,item.inputs[1])
        feed(b,item.inputs[2])
        return item.outputs[0]

    def band(value, center, radius):
        return math('LESS_THAN',math('ABSOLUTE',math('SUBTRACT', value, center)),radius)

    def palette(title, colors):
        item = node('ValToRGB', 4, title)
        ramp = item.color_ramp
        ramp.interpolation = 'CONSTANT'
        ramp.elements.remove(ramp.elements[-1])
        for index, (position, shade) in enumerate(zip((0,.31,.52,.87),colors)):
            entry = ramp.elements.new(position) if index else ramp.elements[0]
            entry.color = color(shade)
        links.new(light,item.inputs[0])
        return item.outputs[0]

    # The generated coordinates follow the undeformed surface during playback.
    xyz = node('SeparateXYZ',1,'Rest coordinates')
    links.new(node('TexCoord',0).outputs['Generated'],xyz.inputs[0])
    lo = Vector([min(v.co[i] for v in body.data.vertices) for i in range(3)])
    hi = Vector([max(v.co[i] for v in body.data.vertices) for i in range(3)])
    x,y,z = [math('ADD',math('MULTIPLY',xyz.outputs[i],hi[i]-lo[i]),lo[i]) for i in range(3)]
    side = math('ABSOLUTE',x)
    normal = node('NewGeometry',0).outputs['Normal']
    key = node('VectorMath',1,'Upper left key')
    key.operation = 'DOT_PRODUCT'
    links.new(normal,key.inputs[0])
    key.inputs[1].default_value = Vector((-.52,-.62,.69)).normalized()
    light = math('ADD',math('MULTIPLY',key.outputs['Value'],.5),.5)
    main = ('733508','C27409','F4B91E','FFDC57') if gold else ('470E1B','921627','D92B34','FF5943')
    cloth = ('62300F','AD5808','E7990D','FFC738') if gold else ('280D1B','621323','A61A28','CF3030')
    dark = ('1C0F19','321521','54251E','81421E') if gold else ('130D19','240E20','421123','671825')
    mat.diffuse_color = color(main[2])
    base = palette('Body',main)
    shadow = palette('Fabric',cloth)
    trim = palette('Ink and wraps',dark)
    mark_trousers(body.data)
    lower = node('Attribute', 3, 'Lower body')
    lower.attribute_name = 'Lower body'
    inside = lower.outputs['Fac']
    waist = math('ADD',z,math('MULTIPLY',x,-.30 if gold else .24))
    bottom = math('MULTIPLY',math('LESS_THAN',waist,1.096),math('GREATER_THAN',z,.205))
    pants = math('MULTIPLY',inside,bottom)
    result = mix(pants,base,shadow,10,'Trousers')
    sash = math('MULTIPLY',inside,band(waist,1.095,.037))
    result = mix(sash,result,trim,11,'Diagonal sash')
    edging = math('MULTIPLY',inside,band(waist,1.12,.003))
    result = mix(edging,result,color('FFEA88' if gold else 'FF9970'),12,'Sash edge')
    ankle = band(z,.218,.073)
    wrist = math('MULTIPLY',math('SUBTRACT',1,inside),band(z,1.012,.042))
    result = mix(math('MAXIMUM',wrist,ankle),result,trim,13,'Wrist and ankle wraps')
    if gold:
        line = math('SUBTRACT',eye_z+.091,math('MULTIPLY',side,.36))
        hair = math('MAXIMUM',math('GREATER_THAN',z,line),math('MULTIPLY',
            math('GREATER_THAN',y,.005),math('GREATER_THAN',z,eye_z-.025)))
        result = mix(hair,result,trim,14,'Hair')

    # Use two tapered slits inside a dark, swept mask on the front of the face.
    u = math('DIVIDE',side,width)
    slope = math('MULTIPLY',u,.018 if gold else .026)
    dz = math('SUBTRACT',math('SUBTRACT',z,eye_z-.011),slope)
    front = math('LESS_THAN',y,-.033)
    span = math('MAXIMUM',0,math('SUBTRACT',1,math('ABSOLUTE',math('SUBTRACT',u,.55))))
    mask = math('MULTIPLY',front,math('MULTIPLY',math('LESS_THAN',u,1.07),
                           band(dz,0,math('MULTIPLY',span,.035))))
    result = mix(mask,result,color('4C210E' if gold else '220D18'),15,'Eye mask')
    facing = node('LayerWeight',2,'Silhouette')
    facing.inputs['Blend'].default_value = .5
    ink = math('GREATER_THAN',facing.outputs['Facing'],.85)
    result = mix(ink,result,color('3B1D18' if gold else '230918'),16,'Ink rim')
    tip = math('MULTIPLY',math('ABSOLUTE',math('SUBTRACT',u,.49)),2.65)
    eye = math('MULTIPLY',front,band(dz,0,math('MULTIPLY',math('SUBTRACT',1,tip),.008)))
    result = mix(eye,result,color('83FAFF' if gold else 'FFF7E9'),17,'Eyes')
    emission = node('Emission',18)
    emission.inputs['Strength'].default_value = 2**(-bpy.context.scene.view_settings.exposure)
    links.new(result,emission.inputs[0])
    links.new(emission.outputs[0],node('OutputMaterial',19).inputs[0])
    body.data.materials.clear()
    body.data.materials.append(mat)


def main():
    scene = bpy.context.scene
    scene.view_settings.view_transform = 'Standard'
    for name, (eye_z,width) in FACES.items():
        paint(scene.objects[name],eye_z,width)
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.shading.type = 'RENDERED'
            area.spaces.active.overlay.show_overlays = False
    print('Applied gold and crimson materials to the comparison',flush=True)


if __name__ == '__main__':
    main()
