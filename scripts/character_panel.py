"""Blender sidebar for the workflow's character assemblies."""

bl_info = {
    "name": "Character Controls",
    "author": "Animation Workflow",
    "version": (1, 0, 0),
    "blender": (5, 0, 0),
    "location": "3D Viewport > Sidebar > Character",
    "category": "3D View",
}

from array import array

import bpy


GROUPS = {
    'Head': ('Head ',),
    'Torso': ('Shoulder ', 'Chest ', 'Waist ', 'Hips ', 'Torso '),
    'Arms and hands': ('Arm ', 'Upper arm ', 'Forearm ', 'Hand '),
    'Legs and feet': ('Thigh ', 'Shin ', 'Knee ', 'Calf ', 'Foot '),
}

# A fit key adds a local adjustment on top of the usual body-driven deformation.
FIT_KEYS = {
    'Hair': {'Head width': 'Width', 'Head depth': 'Depth', 'Head height': 'Height'},
    'Top': {name: name for name in ('Shoulder width', 'Chest width', 'Chest depth',
                                    'Waist width', 'Waist depth', 'Hips width')},
    'Trousers': {'Hips width': 'Hips width', 'Hips depth': 'Hips depth',
                 'Waist width': 'Waist width', 'Thigh thickness': 'Thigh room'},
}


def role(obj):
    if obj.get('hair_source'):
        return 'Hair'
    if obj.get('clothing_source'):
        return {'top': 'Top', 'trousers': 'Trousers'}.get(obj.get('garment_type'), obj.name)
    return 'Body'


def assembly(context):
    obj = context.active_object
    if obj and obj.type == 'ARMATURE':
        obj = obj.get('shape_body')
    if obj and role(obj) != 'Body':
        obj = obj.parent
    if not obj or obj.type != 'MESH' or not obj.data.shape_keys:
        return []
    parts = [part for part in obj.children if part.type == 'MESH' and role(part) != 'Body'
             and part.name in context.view_layer.objects]
    return [obj, *sorted(parts, key=role)]


def available_fits(obj):
    if not obj.data.shape_keys:
        return
    keys = obj.data.shape_keys.key_blocks
    for label, name in FIT_KEYS.get(role(obj), {}).items():
        source = keys.get('Shape - '+label)
        target = 'Fit - '+name
        if source and target not in keys:
            yield source, target


class CHARACTER_OT_part(bpy.types.Operator):
    bl_idname = 'character_controls.select_part'
    bl_label = 'Select character part'
    bl_options = {'UNDO'}
    part: bpy.props.StringProperty()

    def execute(self, context):
        obj = context.view_layer.objects.get(self.part)
        if obj not in assembly(context) or obj.hide_viewport or obj.hide_select:
            self.report({'WARNING'}, 'Enable selection and visibility in the Outliner')
            return {'CANCELLED'}
        obj.hide_set(False)
        for other in context.selected_objects:
            other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {'FINISHED'}


class CHARACTER_OT_fits(bpy.types.Operator):
    """Add independent adjustments to this part. Zero restores its current fit"""
    bl_idname = 'character_controls.add_fits'
    bl_label = 'Add fit sliders'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if (context.mode != 'OBJECT' or not obj or obj.type != 'MESH' or
                obj.data.library or obj.override_library or obj.data.users != 1):
            self.report({'WARNING'}, 'Select a local, single-user mesh in Object Mode')
            return {'CANCELLED'}
        active = obj.active_shape_key_index
        added = []
        try:
            for source, name in list(available_fits(obj)):
                coords = array('f', [0.0]) * (len(obj.data.vertices)*3)
                source.data.foreach_get('co', coords)
                key = obj.shape_key_add(name=name, from_mix=False)
                added.append(key)
                key.data.foreach_set('co', coords)
                key.relative_key = source.relative_key
                key.vertex_group = source.vertex_group
                key.slider_min, key.slider_max = -.15, .15
                key.value = 0
        except Exception:
            for key in reversed(added):
                obj.shape_key_remove(key)
            raise
        finally:
            obj.active_shape_key_index = active
        obj.data.update()
        return {'FINISHED'}


def draw_sliders(layout, items):
    for label, key in items:
        row = layout.row(align=True)
        row.prop(key, 'value', text=label, slider=True)
        if key.mute:
            row.prop(key, 'mute', text='', icon='HIDE_ON')


class CHARACTER_PT_controls(bpy.types.Panel):
    bl_idname = 'CHARACTER_PT_controls'
    bl_label = 'Character controls'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Character'

    def draw(self, context):
        layout = self.layout
        parts = assembly(context)
        if not parts:
            layout.label(text='Select a character mesh or rig')
            return
        obj = context.active_object
        if parts[0].data.library or parts[0].override_library:
            layout.label(text='Open the library character to edit')
            return
        if context.mode != 'OBJECT':
            layout.label(text='Switch to Object Mode for sliders')
            return
        grid = layout.grid_flow(columns=2, even_columns=True)
        for part in parts:
            row = grid.row(align=True)
            button = row.operator(CHARACTER_OT_part.bl_idname, text=role(part), depress=part==obj)
            button.part = part.name
            if part != parts[0]:
                row.prop(part, 'hide_viewport', text='', emboss=False,
                         icon='HIDE_ON' if part.hide_viewport else 'HIDE_OFF')
        if obj not in parts:
            return
        if obj.hide_viewport or not obj.data.shape_keys:
            return
        if obj.show_only_shape_key:
            layout.prop(obj, 'show_only_shape_key', text='Show only active key')
        keys = obj.data.shape_keys
        driven = {f.data_path for f in keys.animation_data.drivers} if keys.animation_data else set()
        editable = [(k.name.removeprefix('Shape - ').removeprefix('Fit - '), k)
                    for k in list(keys.key_blocks)[1:] if k.path_from_id('value') not in driven]
        if any(available_fits(obj)):
            layout.operator(CHARACTER_OT_fits.bl_idname, icon='ADD')
        groups = GROUPS if obj == parts[0] else {role(obj)+' fit': ('',)}
        for title, prefixes in [*groups.items(), ('Other', ('',))]:
            items = [(name,k) for name,k in editable if name.startswith(prefixes)]
            if not items:
                continue
            editable = [pair for pair in editable if pair not in items]
            header, panel = layout.panel('character_controls_'+title, default_closed=obj==parts[0])
            header.label(text=title)
            if panel:
                draw_sliders(panel, [(name,k) for name,k in items if not name.endswith((' L',' R'))])
                sided = [(name,k) for name,k in items if name.endswith((' L',' R'))]
                if sided:
                    subheader, side = panel.panel('character_sides_'+title, default_closed=True)
                    subheader.label(text='Left and right')
                    if side:
                        draw_sliders(side, sided)


CLASSES = (CHARACTER_OT_part, CHARACTER_OT_fits, CHARACTER_PT_controls)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == '__main__':
    register()
