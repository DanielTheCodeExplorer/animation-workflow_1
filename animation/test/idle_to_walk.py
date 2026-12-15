"""Assemble this animation project using the reusable base scene setup."""

from scenes.base_scene.base_scene import setup_scene
from characters.xbot.xbot import load_xbot
from characters.xbot.actions import load_action

import bpy
import math


# At 30 fps: two seconds idle, then four walking cycles.
IDLE_FRAMES = 60
WALK_CYCLES = 4
BLEND_FRAMES = 10


def idle_to_walk(rig):
    """Place the character's actions on this project's animation timeline."""
    idle = load_action('idle', rig)
    walk = load_action('walk', rig)
    if not 0 < BLEND_FRAMES < IDLE_FRAMES <= idle.frame_range[1] - idle.frame_range[0]:
        raise ValueError('Use 0 < BLEND_FRAMES < IDLE_FRAMES, within the idle clip length')
    if WALK_CYCLES <= 0:
        raise ValueError('WALK_CYCLES must be positive')
    rig.animation_data_create()
    animation = rig.animation_data
    if animation.action is not None:
        raise ValueError('X-Bot has an active action; clear it before running this sequence')

    # Update only this sequence's tracks, preserving other animation tracks.
    for track in list(animation.nla_tracks):
        if track.name in ('Idle to walk: idle', 'Idle to walk: walk'):
            animation.nla_tracks.remove(track)

    idle_track = animation.nla_tracks.new()
    idle_track.name = 'Idle to walk: idle'
    idle_strip = idle_track.strips.new('Idle', 1, idle)
    idle_strip.action_slot = idle.slots[0]
    idle_strip.action_frame_start = idle.frame_range[0]
    idle_strip.action_frame_end = idle.frame_range[0] + IDLE_FRAMES
    idle_strip.extrapolation = 'NOTHING'

    walk_track = animation.nla_tracks.new()
    walk_track.name = 'Idle to walk: walk'
    walk_strip = walk_track.strips.new('Walk', 1 + IDLE_FRAMES - BLEND_FRAMES, walk)
    walk_strip.action_slot = walk.slots[0]
    walk_strip.repeat = WALK_CYCLES
    walk_strip.blend_type = 'REPLACE'
    walk_strip.blend_in = BLEND_FRAMES
    walk_strip.extrapolation = 'NOTHING'

    bpy.context.scene.frame_end = math.ceil(walk_strip.frame_end)
    bpy.context.scene.frame_set(1)
    print(f'X-Bot: idle → walk, frames 1–{bpy.context.scene.frame_end}')


if __name__ == '__main__':
    setup_scene()
    xbot = load_xbot()
    idle_to_walk(xbot)
