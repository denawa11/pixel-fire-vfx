"""
Generate lightweight, seamless procedural textures for TikTok Effect House
(Opsi B: Real-time Procedural Shader Graph + Particle VFX).
"""

import math
import os
import numpy as np
import bpy

OUT_DIR = "/Users/argiltech/Desktop/VFX/effect_house_pack/textures"
os.makedirs(OUT_DIR, exist_ok=True)


def save_png(arr, path, has_alpha=True):
    """Save HxWx3 or HxWx4 [0..1] float array as PNG via Blender."""
    h, w = arr.shape[:2]
    rgba = np.ones((h, w, 4), dtype=np.float32)
    if arr.ndim == 2:
        rgba[:, :, 0] = arr
        rgba[:, :, 1] = arr
        rgba[:, :, 2] = arr
        rgba[:, :, 3] = 1.0
    elif arr.shape[2] == 3:
        rgba[:, :, :3] = arr
    else:
        rgba = arr.astype(np.float32)
    rgba = np.clip(rgba, 0.0, 1.0)
    flipped = np.ascontiguousarray(rgba[::-1, :, :]).ravel()
    img = bpy.data.images.new("eh_tex", width=w, height=h, alpha=has_alpha)
    img.pixels.foreach_set(flipped)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"Saved {path} ({w}x{h})")


def tileable_value_noise_2d(res, freq_x, freq_y, seed):
    """Perfectly periodic (seamless tileable) 2D smoothstep value noise."""
    rng = np.random.default_rng(seed)
    grid = rng.random((freq_y, freq_x), dtype=np.float32)

    u = np.linspace(0.0, float(freq_x), res, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, float(freq_y), res, endpoint=False, dtype=np.float32)
    ux, vy = np.meshgrid(u, v)

    ix0 = np.floor(ux).astype(np.int32) % freq_x
    iy0 = np.floor(vy).astype(np.int32) % freq_y
    ix1 = (ix0 + 1) % freq_x
    iy1 = (iy0 + 1) % freq_y

    fx = ux - np.floor(ux)
    fy = vy - np.floor(vy)
    # Quintic smoothstep
    fx = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    fy = fy * fy * fy * (fy * (fy * 6.0 - 15.0) + 10.0)

    c00 = grid[iy0, ix0]
    c10 = grid[iy0, ix1]
    c01 = grid[iy1, ix0]
    c11 = grid[iy1, ix1]

    c0 = c00 + (c10 - c00) * fx
    c1 = c01 + (c11 - c01) * fx
    return c0 + (c1 - c0) * fy


def generate_all():
    # 1. fire_noise_seamless.png (256x256, RGB packed with 3 complementary tileable octaves!)
    # R = smooth multi-octave FBM (main flame turbulence)
    # G = medium curl-warp noise (UV horizontal distortion)
    # B = high-frequency detail flicker
    res = 256
    fbm = (
        0.52 * tileable_value_noise_2d(res, 4, 4, seed=101)
        + 0.28 * tileable_value_noise_2d(res, 8, 8, seed=202)
        + 0.14 * tileable_value_noise_2d(res, 16, 16, seed=303)
        + 0.06 * tileable_value_noise_2d(res, 32, 32, seed=404)
    )
    fbm = (fbm - fbm.min()) / max(fbm.max() - fbm.min(), 1e-5)

    warp = (
        0.65 * tileable_value_noise_2d(res, 4, 4, seed=505)
        + 0.35 * tileable_value_noise_2d(res, 8, 8, seed=606)
    )
    warp = (warp - warp.min()) / max(warp.max() - warp.min(), 1e-5)

    detail = (
        0.60 * tileable_value_noise_2d(res, 16, 16, seed=707)
        + 0.40 * tileable_value_noise_2d(res, 32, 32, seed=808)
    )
    detail = (detail - detail.min()) / max(detail.max() - detail.min(), 1e-5)

    noise_rgb = np.stack([fbm, warp, detail], axis=-1)
    save_png(noise_rgb, os.path.join(OUT_DIR, "fire_noise_seamless.png"), has_alpha=False)

    # 2. flame_mask_head_arch.png (256x256 grayscale)
    # Curves along the top of a human head crown (bottom of UV) and tapers upward into a roaring flame dome!
    u = np.linspace(-1.0, 1.0, res, dtype=np.float32)
    v = np.linspace(1.0, 0.0, res, dtype=np.float32)  # v=0 at bottom (head crown), v=1 at top
    uu, vv = np.meshgrid(u, v)

    # Curved head crown contour: highest at center (u=0 -> y_base=0.18), curving down at sides (u=±0.8 -> y_base=0.04)
    crown_y = 0.18 - 0.18 * (uu ** 2)
    h_above = vv - crown_y

    # Horizontal arch bell envelope (zero at |u| >= 0.86)
    arch_x = np.clip(1.0 - (uu / 0.86) ** 2, 0.0, 1.0) ** 1.15
    # Max height tapers smoothly toward sides
    max_h = 0.72 * arch_x + 0.08
    vert = np.clip(1.0 - np.maximum(h_above, 0.0) / np.maximum(max_h, 0.01), 0.0, 1.0)
    # Smooth bottom fade right at crown contact so head-hair seam blends cleanly
    bottom_fade = np.clip((h_above + 0.05) / 0.09, 0.0, 1.0)

    mask = (vert ** 1.15) * arch_x * bottom_fade
    mask = np.clip(mask, 0.0, 1.0)
    save_png(mask, os.path.join(OUT_DIR, "flame_mask_head_arch.png"), has_alpha=False)

    # 3. pixel_spark_square.png (32x32 RGBA)
    # Crisp pure-white square core (24x24 inside 32x32) with subtle 2px padding to avoid bilinear edge bleed
    spark = np.zeros((32, 32, 4), dtype=np.float32)
    spark[3:29, 3:29, :] = 1.0
    save_png(spark, os.path.join(OUT_DIR, "pixel_spark_square.png"), has_alpha=True)

    # 4. face_glow_forehead.png (256x256 RGBA)
    # Soft warm golden-amber light spill gradient to place on top forehead/hair area of a Face Mesh
    ug, vg = np.meshgrid(
        np.linspace(-1.0, 1.0, res, dtype=np.float32),
        np.linspace(0.0, 1.0, res, dtype=np.float32),  # 0=top of forehead/hairline, 1=chin
    )
    # Strongest at top center (v ~ 0.12, u ~ 0), softly fading downward toward eyebrows/cheeks
    dist2 = (ug / 0.72) ** 2 + ((vg - 0.10) / 0.48) ** 2
    falloff = np.exp(-1.8 * dist2) * np.clip(1.0 - vg * 1.15, 0.0, 1.0)
    glow_rgba = np.zeros((res, res, 4), dtype=np.float32)
    glow_rgba[:, :, 0] = 1.00
    glow_rgba[:, :, 1] = 0.72
    glow_rgba[:, :, 2] = 0.22
    glow_rgba[:, :, 3] = np.clip(falloff * 0.85, 0.0, 1.0)
    save_png(glow_rgba, os.path.join(OUT_DIR, "face_glow_forehead.png"), has_alpha=True)


if __name__ == "__main__":
    generate_all()
