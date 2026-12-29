"""
Blender 5.3 Linear HDR Compositor Pass
Combines source video frames, interactive light spill, crisp pixel fire blocks,
optical Bloom + Fog Glow halation, and soft filmic highlight roll-off.
"""

import argparse
import glob
import os
import sys
import bpy


def setup_blender_compositor(width, height):
    scene = bpy.context.scene
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    nt = bpy.data.node_groups.new("PixelFireVFX_Comp", "CompositorNodeTree")
    nt.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = nt
    scene.use_nodes = True

    nodes = nt.nodes
    links = nt.links

    n_plate = nodes.new("CompositorNodeImage")
    n_plate.name = "Plate"
    n_plate.location = (-900, 300)

    n_spill = nodes.new("CompositorNodeImage")
    n_spill.name = "Spill"
    n_spill.location = (-900, 0)

    n_fire = nodes.new("CompositorNodeImage")
    n_fire.name = "Fire"
    n_fire.location = (-900, -350)

    # 1. Add Interactive Light Spill onto Plate
    n_add_spill = nodes.new("ShaderNodeMix")
    n_add_spill.data_type = "RGBA"
    n_add_spill.blend_type = "ADD"
    n_add_spill.clamp_result = False
    n_add_spill.inputs["Factor"].default_value = 0.85
    n_add_spill.location = (-600, 200)
    links.new(n_plate.outputs["Image"], n_add_spill.inputs[6])
    links.new(n_spill.outputs["Image"], n_add_spill.inputs[7])

    # 2. Composite Crisp HDR Pixel Fire over Illuminated Plate
    n_over = nodes.new("CompositorNodeAlphaOver")
    n_over.inputs["Factor"].default_value = 1.0
    n_over.inputs["Straight Alpha"].default_value = True
    n_over.location = (-320, 150)
    links.new(n_add_spill.outputs[2], n_over.inputs["Background"])
    links.new(n_fire.outputs["Image"], n_over.inputs["Foreground"])

    # 3. Tight Hot Creamy Bloom around the pixel fire core
    n_bloom = nodes.new("CompositorNodeGlare")
    n_bloom.inputs["Type"].default_value = "Bloom"
    n_bloom.inputs["Quality"].default_value = "High"
    n_bloom.inputs["Threshold"].default_value = 0.65
    n_bloom.inputs["Smoothness"].default_value = 0.25
    n_bloom.inputs["Strength"].default_value = 0.48
    n_bloom.inputs["Saturation"].default_value = 1.05
    n_bloom.inputs["Tint"].default_value = (1.0, 0.84, 0.44, 1.0)
    n_bloom.inputs["Size"].default_value = 0.56
    n_bloom.location = (-550, -300)
    links.new(n_fire.outputs["Image"], n_bloom.inputs["Image"])

    # 4. Wide Atmospheric Fog Glow (golden-amber cinema halation)
    n_fog = nodes.new("CompositorNodeGlare")
    n_fog.inputs["Type"].default_value = "Fog Glow"
    n_fog.inputs["Quality"].default_value = "High"
    n_fog.inputs["Threshold"].default_value = 0.30
    n_fog.inputs["Smoothness"].default_value = 0.38
    n_fog.inputs["Strength"].default_value = 0.62
    n_fog.inputs["Saturation"].default_value = 1.15
    n_fog.inputs["Tint"].default_value = (1.0, 0.62, 0.16, 1.0)
    n_fog.inputs["Size"].default_value = 0.84
    n_fog.location = (-550, -650)
    links.new(n_fire.outputs["Image"], n_fog.inputs["Image"])

    n_add_bloom = nodes.new("ShaderNodeMix")
    n_add_bloom.data_type = "RGBA"
    n_add_bloom.blend_type = "ADD"
    n_add_bloom.clamp_result = False
    n_add_bloom.inputs["Factor"].default_value = 0.54
    n_add_bloom.location = (0, 100)
    links.new(n_over.outputs["Image"], n_add_bloom.inputs[6])
    links.new(n_bloom.outputs["Glare"], n_add_bloom.inputs[7])

    n_add_fog = nodes.new("ShaderNodeMix")
    n_add_fog.data_type = "RGBA"
    n_add_fog.blend_type = "ADD"
    n_add_fog.clamp_result = False
    n_add_fog.inputs["Factor"].default_value = 0.58
    n_add_fog.location = (260, 100)
    links.new(n_add_bloom.outputs[2], n_add_fog.inputs[6])
    links.new(n_fog.outputs["Glare"], n_add_fog.inputs[7])

    # 5. Soft Filmic Highlight Roll-Off (identity <= 0.72; smooth knee above 0.72)
    n_sep = nodes.new("CompositorNodeSeparateColor")
    n_sep.location = (520, 100)
    links.new(n_add_fog.outputs[2], n_sep.inputs["Image"])

    n_comb = nodes.new("CompositorNodeCombineColor")
    n_comb.location = (1350, 100)

    for idx, ch in enumerate(["Red", "Green", "Blue"]):
        y_off = 280 - idx * 240
        m_sub = nodes.new("ShaderNodeMath")
        m_sub.operation = "SUBTRACT"
        m_sub.inputs[1].default_value = 0.72
        m_sub.location = (700, y_off)
        links.new(n_sep.outputs[ch], m_sub.inputs[0])

        m_pos = nodes.new("ShaderNodeMath")
        m_pos.operation = "MAXIMUM"
        m_pos.inputs[1].default_value = 0.0
        m_pos.location = (840, y_off)
        links.new(m_sub.outputs[0], m_pos.inputs[0])

        m_base = nodes.new("ShaderNodeMath")
        m_base.operation = "MINIMUM"
        m_base.inputs[1].default_value = 0.72
        m_base.location = (840, y_off - 100)
        links.new(n_sep.outputs[ch], m_base.inputs[0])

        m_denom = nodes.new("ShaderNodeMath")
        m_denom.operation = "ADD"
        m_denom.inputs[1].default_value = 0.55
        m_denom.location = (980, y_off)
        links.new(m_pos.outputs[0], m_denom.inputs[0])

        m_div = nodes.new("ShaderNodeMath")
        m_div.operation = "DIVIDE"
        m_div.location = (1080, y_off)
        links.new(m_pos.outputs[0], m_div.inputs[0])
        links.new(m_denom.outputs[0], m_div.inputs[1])

        m_scale = nodes.new("ShaderNodeMath")
        m_scale.operation = "MULTIPLY"
        m_scale.inputs[1].default_value = 0.28
        m_scale.location = (1180, y_off)
        links.new(m_div.outputs[0], m_scale.inputs[0])

        m_sum = nodes.new("ShaderNodeMath")
        m_sum.operation = "ADD"
        m_sum.location = (1260, y_off)
        links.new(m_base.outputs[0], m_sum.inputs[0])
        links.new(m_scale.outputs[0], m_sum.inputs[1])

        links.new(m_sum.outputs[0], n_comb.inputs[ch])

    n_out = nodes.new("NodeGroupOutput")
    n_out.location = (1550, 100)
    links.new(n_comb.outputs["Image"], n_out.inputs["Image"])

    return scene, n_plate, n_spill, n_fire


def render_frames(build_dir, preview=False):
    src_dir = os.path.join(build_dir, "src_frames")
    pass_dir = os.path.join(build_dir, "passes")
    out_dir = os.path.join(build_dir, "comp_frames")
    os.makedirs(out_dir, exist_ok=True)

    plate_files = sorted(glob.glob(os.path.join(src_dir, "frame_*.png")))
    if not plate_files:
        raise RuntimeError(f"No source frames found in {src_dir}")
    n_frames = len(plate_files)

    bpy.ops.wm.read_factory_settings(use_empty=True)

    # Probe image dimensions from first frame
    probe_img = bpy.data.images.load(plate_files[0], check_existing=False)
    width, height = probe_img.size[0], probe_img.size[1]
    bpy.data.images.remove(probe_img)

    scene, n_plate, n_spill, n_fire = setup_blender_compositor(width, height)

    scene.render.use_compositing = True
    scene.render.use_sequencer = False
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"

    cam_data = bpy.data.cameras.new("Cam")
    cam_obj = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    fnums = [1, 55, 115, 175] if preview else list(range(1, n_frames + 1))
    fnums = [f for f in fnums if f <= n_frames]

    for fnum in fnums:
        plate_path = os.path.join(src_dir, f"frame_{fnum:04d}.png")
        spill_path = os.path.join(pass_dir, f"spill_{fnum:04d}.exr")
        fire_path = os.path.join(pass_dir, f"fire_{fnum:04d}.exr")
        out_path = os.path.join(out_dir, f"comp_{fnum:04d}.png")

        img_plate = bpy.data.images.load(plate_path, check_existing=False)
        img_plate.colorspace_settings.name = "sRGB"
        img_spill = bpy.data.images.load(spill_path, check_existing=False)
        img_spill.colorspace_settings.name = "Linear Rec.709"
        img_fire = bpy.data.images.load(fire_path, check_existing=False)
        img_fire.colorspace_settings.name = "Linear Rec.709"

        n_plate.image = img_plate
        n_spill.image = img_spill
        n_fire.image = img_fire

        scene.render.filepath = out_path
        bpy.ops.render.render(write_still=True)

        bpy.data.images.remove(img_plate)
        bpy.data.images.remove(img_spill)
        bpy.data.images.remove(img_fire)
        print(f"Composited frame {fnum:04d}/{n_frames} -> {out_path}")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Composite HDR pixel fire passes in Blender 5.3.")
    parser.add_argument("--build-dir", default="build", help="Working directory containing src_frames & passes")
    parser.add_argument("--preview", action="store_true", help="Only composite 4 sample preview frames")
    args = parser.parse_args(argv)

    render_frames(build_dir=os.path.abspath(args.build_dir), preview=args.preview)


if __name__ == "__main__":
    main()
