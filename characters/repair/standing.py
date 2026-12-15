"""Find joints on an upright, forward-facing humanoid with relaxed arms."""

from mathutils import Vector
import bmesh
from .finger_fit import bounds, components, section, DIGITS


def locate(body):
    """Measure at fractions of body height, independently for each side."""
    bm = bmesh.new()
    try:
        bm.from_mesh(body.data)
        height = max(v.co.z for v in bm.verts)
        arms_and_trunk = sorted(components(v for v in bm.verts if v.co.z < height*.63),
                                key=len, reverse=True)
        if len(arms_and_trunk) < 3:
            raise ValueError('Need space between arms and torso. Use a custom skeleton for this pose.')
        trunk = arms_and_trunk[0]
        arms = sorted(arms_and_trunk[1:3], key=lambda part: bounds(v.co for v in part)[0].x)
        if any(min(v.co.z for v in arm) < height*.22 for arm in arms):
            raise ValueError('Could not isolate both forearms in the rest pose')

        def center(fraction):
            return bounds(section(bm.verts, height*fraction))[0]

        # The narrowest slice between the shoulders and chin locates the neck.
        neck_sections = [bounds(section(bm.verts, height*i/200)) for i in range(161, 178)]
        neck, _ = min(neck_sections, key=lambda item: item[1].x)
        hips = bounds(section(trunk, .535*height))[0]
        neck_base = neck - Vector((0,0,.019*height))
        spine = [hips, bounds(section(trunk, .59*height))[0], hips.lerp(neck_base,.5),
                 hips.lerp(neck_base,.74), neck_base, neck.lerp(center(.92),.32),
                 center(.966), center(.992)]
        chains = [(None, ['Hips','Spine','Spine1','Spine2','Neck','Head','HeadTop_End'], spine)]
        regions = {}
        for side, sign, arm in [('Left',1,arms[1]), ('Right',-1,arms[0])]:
            regions[side] = [v.index for v in arm]
            elbow = bounds(section(arm, .623*height))[0]
            wrist = bounds(section(arm, .51*height))[0]
            if sign*wrist.x <= 0:
                raise ValueError('Check arm orientation. The character should face Blender front.')
            shoulder = Vector((elbow.x*.81, elbow.y*.86, neck.z-height*.058))
            clavicle = shoulder.lerp(neck_base, .73)
            palm = wrist - Vector((0,0,height*.065))
            chains.append(('Spine2', [side+n for n in ('Shoulder','Arm','ForeArm','Hand')],
                           [clavicle, shoulder, elbow, wrist, palm]))
            # Temporary guides establish the hand axis for the finger fitter.
            for j, digit in enumerate(('Thumb', *DIGITS)):
                base = palm + Vector((0,(j-2)*.011*height,0))
                points = [base - Vector((0,0,height*.01*k)) for k in range(5)]
                chains.append((side+'Hand', [side+'Hand'+digit+str(k) for k in range(1,5)], points))

            def leg_section(fraction):
                return bounds(p for p in section(trunk, height*fraction) if sign*p.x > 0)

            thigh, _ = leg_section(.5)
            knee, _ = leg_section(.30)
            ankle, _ = leg_section(.072)
            foot, size = leg_section(.015)
            toe = foot - Vector((0,size.y*.26,0))
            tip = foot - Vector((0,size.y*.43,height*.004))
            chains.append(('Hips', [side+n for n in ('UpLeg','Leg','Foot','ToeBase','Toe_End')],
                           [thigh, knee, ankle, toe, tip, tip + (tip-toe)*.12]))
        return chains, regions
    finally:
        bm.free()
