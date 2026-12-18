#!/usr/bin/env python3
"""Resident 3D brand film -- Blender scene, rendered with Cycles CPU.

    blender -b --factory-startup -P film.py -- --still 200 --out /data/tmp/still.jpg
    blender -b --factory-startup -P film.py -- --frames 1 264 --outdir /data/tmp/frames

Four composed shots: a macro glide over the yellow monolith, the five SubQ
monoliths assembling into the mark, an orbit with glints, and the end card
with the wordmark. One continuous soundtrack, hard cuts.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

# ---------------------------------------------------------------- brand

REPO_URL = "github.com/tejas0111/resident"
CREAM = (0.93, 0.91, 0.86)
BLUE = (0.031, 0.204, 0.737)
ORANGE = (0.922, 0.322, 0.118)
YELLOW = (1.0, 0.886, 0.216)
GREEN = (0.247, 0.49, 0.192)
GRAY = (0.55, 0.53, 0.5)

SUBQ = [(0, 0, YELLOW), (1, 1, GRAY), (2, 0, ORANGE), (0, 2, GREEN), (2, 2, BLUE)]

FPS = 12
DURATION = 22
END = FPS * DURATION
SPACING = 1.55
CUBE = 1.0
MARK_Z = 2.7

def srgb(c: tuple[float, ...]) -> tuple[float, float, float, float]:
    out = []
    for x in c:
        out.append(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4)
    return (*out, 1.0)

def smooth(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

# ---------------------------------------------------------------- helpers

def material(name: str, base: tuple, metallic: float = 0.0, roughness: float = 0.3,
             emission: float = 0.0, coat: float = 0.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = srgb(base)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.04
    if emission:
        bsdf.inputs["Emission Color"].default_value = srgb(base)
        bsdf.inputs["Emission Strength"].default_value = emission
    return mat

def cube(size: float, loc: Vector, mat: bpy.types.Material, name: str,
         bevel: float = 0.02) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=size, location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.data.materials.append(mat)
    if bevel:
        mod = ob.modifiers.new("bevel", "BEVEL")
        mod.width = bevel * size
        mod.segments = 3
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.modifier_apply(modifier=mod.name)
        ob.data.shade_smooth()
    return ob

def area(name: str, loc: tuple, rot: tuple, energy: float, color: tuple, size: float) -> None:
    bpy.ops.object.light_add(type="AREA", location=loc, rotation=rot)
    ob = bpy.context.object
    ob.name = name
    ob.data.energy = energy
    ob.data.color = color
    ob.data.size = size

def spot(name: str, loc: tuple, aim: tuple, energy: float, color: tuple,
         angle: float = 0.8) -> None:
    bpy.ops.object.light_add(type="SPOT", location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    ob.data.energy = energy
    ob.data.color = color
    ob.data.spot_size = angle
    ob.data.shadow_soft_size = 1.5

_MESH_CACHE: dict[str, bpy.types.Mesh] = {}

def _shard_mesh(mat: bpy.types.Material) -> bpy.types.Mesh:
    key = mat.name
    if key not in _MESH_CACHE:
        bpy.ops.mesh.primitive_cube_add(size=0.03)
        ob = bpy.context.object
        ob.data.materials.append(mat)
        _MESH_CACHE[key] = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
    return _MESH_CACHE[key]

def set_interp(kind: str = "BEZIER") -> None:
    for action in bpy.data.actions:
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = kind

# ---------------------------------------------------------------- scene

def build(seed: int = 7) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = END
    rng = random.Random(seed)

    # ---- studio floor
    floor_mat = material("floor", (0.02, 0.022, 0.026), roughness=0.22, coat=0.35)
    bpy.ops.mesh.primitive_plane_add(size=50, location=(0, 0, -1.2))
    bpy.context.object.data.materials.append(floor_mat)

    # ---- the mark
    mark = []
    for i, (gx, gy, col) in enumerate(SUBQ):
        x = (gx - 1) * SPACING
        z = MARK_Z + (1 - gy) * SPACING
        mat = material(f"mark-{i}", col, metallic=0.2, roughness=0.12, coat=0.85)
        ob = cube(CUBE, Vector((x, 0, z)), mat, f"mark-{i}", bevel=0.1)
        ob.rotation_euler = (0.05 * (i - 2), 0.04 * (i - 2), 0.0)
        mark.append(ob)

    # ---- shard field
    shard_mat = material("shard", CREAM, metallic=0.5, roughness=0.18, coat=0.6)
    spark_mat = material("spark", CREAM, emission=5.0)
    shards = []
    for i in range(160):
        mesh = _shard_mesh(shard_mat)
        ob = bpy.data.objects.new(f"shard-{i}", mesh)
        scene.collection.objects.link(ob)
        p = Vector((rng.uniform(-6, 6), rng.uniform(-4, 2), rng.uniform(0.2, 6.5)))
        ob.location = p
        s = rng.uniform(0.3, 2.4)
        ob.scale = (s, s * rng.uniform(0.2, 1.0), s * rng.uniform(0.2, 1.0))
        ob.rotation_euler = (rng.uniform(0, 3), rng.uniform(0, 3), rng.uniform(0, 3))
        shards.append(ob)
    sparks = []
    for i in range(16):
        ob = bpy.data.objects.new(f"spark-{i}", _shard_mesh(spark_mat))
        scene.collection.objects.link(ob)
        ob.location = Vector((rng.uniform(-5, 5), rng.uniform(-3.5, 1.5), rng.uniform(0.5, 6)))
        ob.scale = (rng.uniform(0.5, 1.5),) * 3
        sparks.append(ob)

    # ---- wordmark: left-aligned lockup to the right of the mark
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
    title_mat = material("wordmark", CREAM, roughness=0.35)
    title_mat.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = srgb(CREAM)
    bpy.ops.object.text_add(location=(1.05, 0.4, 2.65))
    title = bpy.context.object
    title.data.body = "RESIDENT"
    title.data.font = bpy.data.fonts.load(font)
    title.data.align_x = "LEFT"
    title.data.size = 0.36
    title.data.extrude = 0.02
    title.data.bevel_depth = 0.004
    title.data.materials.append(title_mat)
    title.rotation_euler = (math.pi / 2, 0, 0)

    sub_mat = material("subline", (0.62, 0.6, 0.56))
    sub_mat.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = srgb((0.62, 0.6, 0.56))
    bpy.ops.object.text_add(location=(1.05, 0.4, 2.18))
    sub = bpy.context.object
    sub.data.body = "whole-repo residency\nfor long-context agents"
    sub.data.font = bpy.data.fonts.load(font)
    sub.data.align_x = "LEFT"
    sub.data.size = 0.095
    sub.data.materials.append(sub_mat)
    sub.rotation_euler = (math.pi / 2, 0, 0)

    url_mat = material("url", (0.62, 0.6, 0.56))
    url_mat.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = srgb((0.62, 0.6, 0.56))
    bpy.ops.object.text_add(location=(1.05, 0.4, 1.62))
    url = bpy.context.object
    url.data.body = REPO_URL
    url.data.font = bpy.data.fonts.load(font)
    url.data.align_x = "LEFT"
    url.data.size = 0.075
    url.data.materials.append(url_mat)
    url.rotation_euler = (math.pi / 2, 0, 0)
    title.hide_render = sub.hide_render = url.hide_render = True  # typography is a 2D overlay

    # ---- low-key lighting with a readable front
    area("key", (3.5, -4.5, 6.5), (0.85, 0, 0.62), 700, CREAM, 4)
    area("fill", (-1.0, -7.0, 3.0), (1.35, 0, -0.15), 220, (0.85, 0.87, 1.0), 6)
    spot("rim", (-4.5, 4.0, 5.5), (0, 0, 2.6), 2200, (0.35, 0.55, 1.0), 0.9)
    area("kick", (4.5, 2.0, 0.8), (1.5, 0, 2.75), 320, (1.0, 0.5, 0.22), 2)
    area("top", (0, 0.5, 9), (0, 0, 0), 450, CREAM, 3)

    # ---- world
    world = bpy.data.worlds.new("void")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.0015, 0.002, 0.0035, 1)
    bg.inputs["Strength"].default_value = 1.0

    # ---- camera
    bpy.ops.object.camera_add(location=(0, -9, 2))
    cam = bpy.context.object
    scene.camera = cam
    cam.data.lens = 38
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = 2.2
    focus = bpy.data.objects.new("focus", None)
    scene.collection.objects.link(focus)
    cam.data.dof.focus_object = focus

    # ---- shots: (start_s, end_s, pos0, pos1, aim0, aim1, fstop)
    yellow = Vector((-(SPACING), 0, MARK_Z + SPACING))
    center = Vector((0, 0, MARK_Z))
    lockup = Vector((0, 0, 2.2))
    shots = [
        (0.0, 5.5, Vector((-2.1, -2.6, 4.6)), Vector((-1.4, -3.2, 4.3)), yellow, yellow, 1.4),
        (5.5, 10.5, Vector((1.6, -8.2, 2.3)), Vector((1.1, -6.8, 2.7)), center, center, 2.4),
        (10.5, 15.5, Vector((-2.0, -6.6, 3.4)), Vector((-1.4, -6.2, 3.0)), center, center, 2.0),
        (15.5, 22.0, Vector((0.0, -10.4, 2.3)), Vector((0.0, -9.4, 2.25)), lockup, lockup, 2.8),
    ]

    def cam_at(seconds: float) -> tuple[Vector, Vector, float]:
        for s0, s1, p0, p1, a0, a1, fstop in shots:
            if seconds < s1 or (s0, s1) == shots[-1][:2]:
                k = smooth((seconds - s0) / (s1 - s0))
                return p0.lerp(p1, k), a0.lerp(a1, k), fstop
        return shots[-1][2], shots[-1][4], shots[-1][6]

    # camera keys at shot boundaries and mid-shot; CUT by holding a frame
    keyframes = []
    for s0, s1, *_ in shots:
        keyframes.append((int(s0 * FPS) + 1, s0))
        keyframes.append((int(s1 * FPS), s1 - 1.0 / FPS))
    seen = set()
    for f, seconds in keyframes:
        if f in seen:
            continue
        seen.add(f)
        pos, aim, fstop = cam_at(seconds)
        cam.location = pos
        cam.rotation_euler = (aim - pos).to_track_quat("-Z", "Y").to_euler()
        cam.data.dof.aperture_fstop = fstop
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
        focus.location = aim
        focus.keyframe_insert("location", frame=f)
    # also key mid-shot positions so the eased move is followed within each shot
    for s0, s1, *_ in shots:
        for frac in (0.25, 0.5, 0.75):
            f = int((s0 + (s1 - s0) * frac) * FPS) + 1
            if f in seen:
                continue
            seen.add(f)
            pos, aim, fstop = cam_at(s0 + (s1 - s0) * frac)
            cam.location = pos
            cam.rotation_euler = (aim - pos).to_track_quat("-Z", "Y").to_euler()
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_euler", frame=f)
            focus.location = aim
            focus.keyframe_insert("location", frame=f)

    # camera cuts are hard: CONSTANT interpolation on the key at each shot start
    # (set after all keys exist)

    # ---- mark assembly (shot 2) and slow float afterwards
    for i, ob in enumerate(mark):
        target = ob.location.copy()
        spin = ob.rotation_euler.copy()
        r = random.Random(100 + i)
        start = target + Vector((r.uniform(-4, 4), r.uniform(-3, 1), r.uniform(-1.5, 2.5)))
        ob.location = start
        ob.rotation_euler = (r.uniform(-1.5, 1.5), r.uniform(-1.5, 1.5), r.uniform(-1.5, 1.5))
        ob.keyframe_insert("location", frame=1)
        ob.keyframe_insert("rotation_euler", frame=1)
        f1 = int((5.5 + 2.4) * FPS) + i * 2
        ob.location = target
        ob.rotation_euler = spin
        ob.keyframe_insert("location", frame=f1)
        ob.keyframe_insert("rotation_euler", frame=f1)
        ob.location = target + Vector((0, 0, 0.04))
        ob.keyframe_insert("location", frame=f1 + 50)

    # ---- shard drift
    for i, ob in enumerate(shards):
        r = random.Random(500 + i)
        p0 = ob.location.copy()
        ob.keyframe_insert("location", frame=1)
        ob.location = p0 + Vector((r.uniform(-1.0, 1.0), r.uniform(-0.6, 0.6), r.uniform(0.3, 1.6)))
        ob.keyframe_insert("location", frame=END)
        rot = ob.rotation_euler.copy()
        ob.rotation_euler = (rot.x + r.uniform(-0.7, 0.7), rot.y + r.uniform(-0.7, 0.7), rot.z + r.uniform(-0.7, 0.7))
        ob.keyframe_insert("rotation_euler", frame=END)

    # ---- wordmark enters in the last shot
    f_in = int(15.5 * FPS)
    for ob, delay in ((title, 6), (sub, 12), (url, 18)):
        final = ob.location.copy()
        ob.location = final + Vector((1.2, 0, 0))
        ob.keyframe_insert("location", frame=f_in + delay)
        ob.location = final
        ob.keyframe_insert("location", frame=f_in + delay + 18)
        bsdf = ob.data.materials[0].node_tree.nodes["Principled BSDF"]
        sock = bsdf.inputs["Emission Strength"]
        sock.default_value = 0.0
        sock.keyframe_insert("default_value", frame=f_in + delay)
        sock.default_value = 2.2 if ob is title else 1.1
        sock.keyframe_insert("default_value", frame=f_in + delay + 18)

    set_interp("BEZIER")
    # hard cuts: constant interpolation at each shot start key
    for fc in cam.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            seconds = (kp.co.x - 1) / FPS
            if any(abs(seconds - s0) < 0.1 for s0, *_ in shots[1:]):
                kp.interpolation = "CONSTANT"

    # ---- render settings
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.1
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 2
    scene.cycles.use_caustics_reflective = False
    scene.cycles.use_caustics_refractive = False
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 95
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"

    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    rl = tree.nodes.new("CompositorNodeRLayers")
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "MEDIUM"
    glare.threshold = 0.85
    glare.size = 7
    comp = tree.nodes.new("CompositorNodeComposite")
    tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], comp.inputs["Image"])

def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--still", type=int, default=0)
    p.add_argument("--out", default="/data/tmp/still.jpg")
    p.add_argument("--frames", nargs=2, type=int)
    p.add_argument("--outdir", default="/data/tmp/frames")
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--percent", type=int, default=100)
    args = p.parse_args(argv)

    build()
    scene = bpy.context.scene
    scene.cycles.samples = args.samples
    scene.render.resolution_percentage = args.percent

    if args.still:
        scene.frame_set(args.still)
        scene.render.filepath = args.out
        bpy.ops.render.render(write_still=True)
    else:
        outdir = Path(args.outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(outdir / "f_")
        if args.frames:
            scene.frame_start, scene.frame_end = args.frames
        bpy.ops.render.render(animation=True)

if __name__ == "__main__":
    main()
