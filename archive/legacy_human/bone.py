import bpy

# Constructure for each bone
def create_bone(armature , name , head , tail , parent=None, connected=False):

    bone = armature.edit_bones.new(name)
    bone.head = head
    bone.tail = tail

    if parent:
        bone.parent = armature.edit_bones[parent]
        bone.use_connect = connected

    return bone