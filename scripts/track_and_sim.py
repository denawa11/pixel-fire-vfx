"""
Pillow Tracking & Procedural HDR Pixel Fire Simulation
Runs inside Blender's bundled Python (requires NumPy + FFmpeg).
"""

import argparse
import math
import os
import subprocess
import sys
import numpy as np
import bpy


# ---------- Fast Vectorized 3D Value Noise for Organic Turbulent Fire ----------
_PERM = None


def _init_noise(seed=777):
    global _PERM
    rng = np.random.default_rng(seed)
    p = np.arange(256, dtype=np.int32)
    rng.shuffle(p)
    _PERM = np.concatenate([p, p])


def _fade(t):
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _hash3(ix, iy, iz):
    return _PERM[(_PERM[(_PERM[ix & 255] + (iy & 255)) & 255] + (iz & 255)) & 255] * (1.0 / 255.0)


def value_noise_3d(x, y, z):
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    iz = np.floor(z).astype(np.int32)
    fx = _fade(x - ix)
    fy = _fade(y - iy)
    fz = _fade(z - iz)

    c000 = _hash3(ix,     iy,     iz)
    c100 = _hash3(ix + 1, iy,     iz)
    c010 = _hash3(ix,     iy + 1, iz)
    c110 = _hash3(ix + 1, iy + 1, iz)
    c001 = _hash3(ix,     iy,     iz + 1)
    c101 = _hash3(ix + 1, iy,     iz + 1)
    c011 = _hash3(ix,     iy + 1, iz + 1)
    c111 = _hash3(ix + 1, iy + 1, iz + 1)

    c00 = c000 + (c100 - c000) * fx
    c10 = c010 + (c110 - c010) * fx
    c01 = c001 + (c101 - c001) * fx
    c11 = c011 + (c111 - c011) * fx

    c0 = c00 + (c10 - c00) * fy
    c1 = c01 + (c11 - c01) * fy
    return c0 + (c1 - c0) * fz


def fbm3(x, y, z, octaves=4):
    val = np.zeros_like(x, dtype=np.float32)
    amp = 0.52
    freq = 1.0
    norm = 0.0
    for _ in range(octaves):
        val += amp * value_noise_3d(x * freq, y * freq, z * freq)
        norm += amp
        freq *= 2.05
        amp *= 0.50
    return val / norm


def gaussian_blur_2d(img, sigma):
    """Separable 2D Gaussian blur in pure NumPy."""
    if sigma < 0.3:
        return img
    radius = int(math.ceil(3.0 * sigma))
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()

    def _conv1d(arr, axis):
        pad_width = [(0, 0)] * arr.ndim
        pad_width[axis] = (radius, radius)
        padded = np.pad(arr, pad_width, mode="edge")
        out = np.zeros_like(arr, dtype=np.float32)
        for i, w in enumerate(k):
            sl = [slice(None)] * arr.ndim
            sl[axis] = slice(i, i + arr.shape[axis])
            out += w * padded[tuple(sl)]
        return out

    return _conv1d(_conv1d(img, 0), 1)


def probe_video(video_path):
    """Read display dimensions (accounting for rotation), FPS, and frame count."""
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,nb_frames:stream_side_data=rotation",
        "-of", "default=noprint_wrappers=1", video_path,
    ]
    out = subprocess.check_output(cmd, text=True)
    meta = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            meta[k.strip()] = v.strip()
    w = int(meta["width"])
    h = int(meta["height"])
    rot = abs(int(float(meta.get("rotation", "0"))))
    if rot in (90, 270):
        w, h = h, w
    num, den = meta["r_frame_rate"].split("/")
    fps = float(num) / float(den)
    n_frames = int(meta["nb_frames"])
    return w, h, fps, n_frames


def extract_all_tracks(video_path, track_cache, w, h, n_frames):
    """Stream all frames via FFmpeg rawvideo and track orange pillow contour & centroid."""
    if os.path.exists(track_cache):
        print("Loaded cached pillow tracking data:", track_cache)
        return np.load(track_cache)

    print(f"Tracking orange pillow across {n_frames} frames ({w}x{h})...")
    cmd = [
        "ffmpeg", "-v", "error", "-i", video_path,
        "-fps_mode", "passthrough",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    frame_bytes = w * h * 3

    centroids = np.zeros((n_frames, 2), dtype=np.float32)
    bboxes = np.zeros((n_frames, 4), dtype=np.int32)
    top_contours = np.full((n_frames, w), -1, dtype=np.int16)
    masks_q = np.zeros((n_frames, h // 4, w // 4), dtype=np.uint8)

    for f in range(n_frames):
        raw = proc.stdout.read(frame_bytes)
        if len(raw) < frame_bytes:
            break
        rgb = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 3)).astype(np.float32) * (1.0 / 255.0)
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

        # Isolate vivid coral-orange pillow from neutral wall/desk
        rg_ratio = r / np.maximum(g, 0.02)
        raw_mask = (r > 0.30) & ((r - g) > 0.25) & (rg_ratio > 1.70) & ((r - b) > 0.30)

        # Keep largest connected component on 1/4 grid to exclude stray edge objects
        ds = raw_mask[::4, ::4]
        dh, dw = ds.shape
        visited = np.zeros_like(ds, dtype=bool)
        best_comp = None
        best_size = 0
        ys, xs = np.where(ds)
        for i in range(len(ys)):
            sy, sx = int(ys[i]), int(xs[i])
            if visited[sy, sx]:
                continue
            stack = [(sy, sx)]
            visited[sy, sx] = True
            comp = []
            while stack:
                cy, cx = stack.pop()
                comp.append((cy, cx))
                if cy > 0 and ds[cy - 1, cx] and not visited[cy - 1, cx]:
                    visited[cy - 1, cx] = True; stack.append((cy - 1, cx))
                if cy + 1 < dh and ds[cy + 1, cx] and not visited[cy + 1, cx]:
                    visited[cy + 1, cx] = True; stack.append((cy + 1, cx))
                if cx > 0 and ds[cy, cx - 1] and not visited[cy, cx - 1]:
                    visited[cy, cx - 1] = True; stack.append((cy, cx - 1))
                if cx + 1 < dw and ds[cy, cx + 1] and not visited[cy, cx + 1]:
                    visited[cy, cx + 1] = True; stack.append((cy, cx + 1))
            if len(comp) > best_size:
                best_size = len(comp)
                best_comp = comp

        clean_ds = np.zeros_like(ds, dtype=bool)
        if best_comp:
            arr_c = np.array(best_comp, dtype=np.int32)
            clean_ds[arr_c[:, 0], arr_c[:, 1]] = True

        masks_q[f] = clean_ds.astype(np.uint8)

        padded = np.pad(clean_ds, 2, mode="constant", constant_values=False)
        dil = np.zeros_like(clean_ds)
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                dil |= padded[2 + dy:2 + dy + dh, 2 + dx:2 + dx + dw]
        full_mask = raw_mask & np.repeat(np.repeat(dil, 4, axis=0), 4, axis=1)

        my, mx = np.where(full_mask)
        centroids[f, 0] = float(mx.mean())
        centroids[f, 1] = float(my.mean())
        bboxes[f] = [int(mx.min()), int(mx.max()), int(my.min()), int(my.max())]

        has_col = full_mask.any(axis=0)
        first_y = full_mask.argmax(axis=0)
        top_contours[f] = np.where(has_col, first_y, -1).astype(np.int16)

        if (f + 1) % 30 == 0 or f == 0 or f == n_frames - 1:
            print(f"  Tracked frame {f+1}/{n_frames}: centroid=({centroids[f,0]:.1f}, {centroids[f,1]:.1f})")

    proc.stdout.close()
    proc.wait()

    np.savez_compressed(
        track_cache,
        centroids=centroids,
        bboxes=bboxes,
        top_contours=top_contours,
        masks_q=masks_q,
    )
    return np.load(track_cache)


def heat_to_hdr_rgba(heat):
    """Map scalar heat [0..1.4] to Linear HDR RGBA pixel fire palette."""
    h = np.clip(heat, 0.0, 1.5)
    xp = np.array([0.00, 0.14, 0.24, 0.40, 0.58, 0.78, 0.96, 1.40], dtype=np.float32)
    rp = np.array([0.00, 0.85, 1.35, 1.90, 2.55, 3.25, 4.10, 4.80], dtype=np.float32)
    gp = np.array([0.00, 0.20, 0.42, 0.82, 1.45, 2.35, 3.55, 4.45], dtype=np.float32)
    bp = np.array([0.00, 0.01, 0.02, 0.05, 0.14, 0.65, 2.15, 3.60], dtype=np.float32)
    ap = np.array([0.00, 0.00, 0.62, 0.90, 0.98, 1.00, 1.00, 1.00], dtype=np.float32)

    r = np.interp(h, xp, rp)
    g = np.interp(h, xp, gp)
    b = np.interp(h, xp, bp)
    a = np.interp(h, xp, ap)

    active = heat >= 0.155
    r = np.where(active, r, 0.0)
    g = np.where(active, g, 0.0)
    b = np.where(active, b, 0.0)
    a = np.where(active, np.maximum(a, 0.40), 0.0)
    return np.stack([r, g, b, a], axis=-1).astype(np.float32)


def simulate_sparks(n_frames, fps, w, ref_cx, ref_top_contour, ref_bbox, seed=2026):
    """Simulate persistent grid-snapped floating pixel embers in pillow-local space."""
    rng = np.random.default_rng(seed)
    xmin, xmax, ymin, _ = ref_bbox
    half_w = 0.5 * (xmax - xmin)

    sparks = []
    out_per_frame = []
    prewarm = 80
    dt = 1.0 / fps

    for step in range(prewarm + n_frames):
        for _ in range(int(rng.integers(3, 6))):
            u = rng.uniform(-0.80, 0.80)
            if abs(u) > 0.65 and rng.random() < 0.4:
                continue
            sx = ref_cx + u * half_w
            ix = int(np.clip(round(sx), 0, w - 1))
            y_surf = ref_top_contour[ix]
            if y_surf < 0:
                continue
            arch_factor = max(0.18, (1.0 - (u / 0.82) ** 2) ** 1.1)
            spawn_h = rng.uniform(90.0, 260.0) * arch_factor
            sy = float(y_surf) - spawn_h
            vx = rng.uniform(-60.0, 60.0) + u * 22.0
            vy = -rng.uniform(190.0, 380.0)
            life = rng.uniform(0.32, 0.85)
            heat0 = rng.uniform(0.28, 0.72)
            phase = rng.uniform(0.0, 6.283)
            shape = 0 if rng.random() < 0.78 else (1 if rng.random() < 0.5 else 2)
            sparks.append([sx - ref_cx, sy - ymin, vx, vy, 0.0, life, heat0, phase, shape])

        alive = []
        frame_sparks = []
        t_now = step * dt
        for sp in sparks:
            sp[4] += dt
            if sp[4] >= sp[5]:
                continue
            age_frac = sp[4] / sp[5]
            sway = math.sin(t_now * 9.0 + sp[7] + sp[1] * 0.02) * 85.0
            sp[0] += (sp[2] + sway) * dt
            sp[1] += sp[3] * dt
            sp[3] *= 0.992
            flicker = 0.82 + 0.18 * math.sin(t_now * 26.0 + sp[7] * 3.0)
            cur_heat = sp[6] * ((1.0 - age_frac) ** 1.15) * flicker
            if cur_heat > 0.15:
                alive.append(sp)
                frame_sparks.append((sp[0], sp[1], cur_heat, sp[8]))
        sparks = alive
        if step >= prewarm:
            out_per_frame.append(frame_sparks)

    return out_per_frame


def save_exr_rgba(arr, path):
    """Save HxWx4 Linear Rec.709 float32 array as 16-bit half-float OpenEXR."""
    h, w, _ = arr.shape
    flipped = np.ascontiguousarray(arr[::-1, :, :]).ravel()
    img = bpy.data.images.new("tmp_exr", width=w, height=h, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Linear Rec.709"
    img.pixels.foreach_set(flipped)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "16"
    scene.render.image_settings.exr_codec = "ZIP"
    img.save_render(filepath=path, scene=scene)
    bpy.data.images.remove(img)


def generate_passes(video_path, build_dir, block_size=20, preview=False):
    _init_noise(seed=777)
    w, h, fps, n_frames = probe_video(video_path)
    track_cache = os.path.join(build_dir, "pillow_track.npz")
    pass_dir = os.path.join(build_dir, "passes")
    os.makedirs(pass_dir, exist_ok=True)

    track = extract_all_tracks(video_path, track_cache, w, h, n_frames)
    centroids = track["centroids"]
    bboxes = track["bboxes"]
    top_contours = track["top_contours"]
    masks_q = track["masks_q"]

    ref_cx, ref_cy = float(centroids[0, 0]), float(centroids[0, 1])
    ref_bbox = bboxes[0]
    ref_top = top_contours[0]

    sparks_all = simulate_sparks(n_frames, fps, w, ref_cx, ref_top, ref_bbox, seed=2026)

    gw = w // block_size + 6
    gh = h // block_size + 6
    gx_idx, gy_idx = np.meshgrid(np.arange(gw, dtype=np.float32), np.arange(gh, dtype=np.float32))
    full_x = np.arange(w, dtype=np.float32)
    full_y = np.arange(h, dtype=np.float32)

    qw, qh = w // 4, h // 4
    qx_grid, qy_grid = np.meshgrid(
        np.linspace(0, w - 1, qw, dtype=np.float32),
        np.linspace(0, h - 1, qh, dtype=np.float32),
    )

    frame_indices = [0, 54, 114, 174] if preview else list(range(n_frames))
    frame_indices = [f for f in frame_indices if f < n_frames]

    for f in frame_indices:
        t = f / fps
        cx, cy = float(centroids[f, 0]), float(centroids[f, 1])
        dx = cx - ref_cx
        dy = cy - ref_cy
        xmin, xmax, ymin, _ = bboxes[f]
        half_w = 0.5 * (xmax - xmin)
        y_top_row = top_contours[f].astype(np.float32)

        valid_cols = np.where(y_top_row >= 0)[0]
        if len(valid_cols) > 20:
            v0, v1 = valid_cols[0], valid_cols[-1]
            seg = y_top_row[v0:v1 + 1].copy()
            bad = seg < 0
            if bad.any():
                good_idx = np.where(~bad)[0]
                seg[bad] = np.interp(np.where(bad)[0], good_idx, seg[good_idx])
            win = 15
            pad_s = np.pad(seg, win // 2, mode="edge")
            seg_smooth = np.convolve(pad_s, np.ones(win, dtype=np.float32) / win, mode="valid")
            y_top_smooth = np.full(w, -1.0, dtype=np.float32)
            y_top_smooth[v0:v1 + 1] = seg_smooth
        else:
            y_top_smooth = y_top_row

        # World-locked pixel grid shifted smoothly by handheld camera drift
        origin_x = -3.0 * block_size + dx
        origin_y = -3.0 * block_size + dy
        cell_x = origin_x + (gx_idx + 0.5) * block_size
        cell_y = origin_y + (gy_idx + 0.5) * block_size

        loc_x = cell_x - cx
        loc_y = cell_y - ymin

        ix_clamped = np.clip(np.round(cell_x).astype(np.int32), 0, w - 1)
        y_surf = y_top_smooth[ix_clamped]
        on_span = (cell_x >= xmin + 18) & (cell_x <= xmax - 18) & (y_surf >= 0)
        h_above = np.where(on_span, y_surf - cell_y, -9999.0)
        u = (cell_x - cx) / max(half_w, 1.0)

        # Asymmetric multi-plume flame height across the pillow arch
        plume_noise = fbm3(u * 2.6 + 1.7, np.full_like(u, t * 2.2), np.full_like(u, 4.3), octaves=3)
        plume_wave = (
            0.35
            + 0.75 * plume_noise
            + 0.22 * np.sin(u * 6.2 + t * 4.8)
            + 0.16 * np.sin(u * 10.5 - t * 7.5 + 1.1)
        )
        arch_base = np.clip(1.0 - (u / 0.80) ** 2, 0.0, 1.0) ** 1.18
        max_h = (195.0 + 255.0 * np.clip(plume_wave, 0.1, 1.35)) * arch_base

        # Upward-advected domain-warped 3D FBM turbulence
        nx = loc_x * 0.0064
        ny = loc_y * 0.0054 + t * 2.75
        nz = np.full_like(nx, t * 1.35)

        h_norm = np.clip(h_above / np.maximum(max_h, 50.0), -0.2, 2.0)
        warp_strength = np.clip(h_norm, 0.0, 1.5) * 0.82
        wx = (fbm3(nx * 1.15 + 3.1, ny * 0.95, nz * 1.2, octaves=3) - 0.5) * 2.2 * warp_strength
        wy = (fbm3(nx * 1.15 - 7.4, ny * 0.95 + 4.2, nz * 1.1, octaves=3) - 0.5) * 1.35 * warp_strength

        turb = fbm3(nx * 1.60 + wx, ny * 1.28 + wy, nz * 1.48, octaves=4)
        fine = value_noise_3d(nx * 4.2 + wx * 1.6, ny * 3.6 + t * 5.6, nz * 3.2)

        bottom_jitter = (-6.0 - 28.0 * turb) * np.clip(arch_base * 1.5, 0.0, 1.0)
        above_bottom = h_above >= bottom_jitter

        bottom_ramp = np.clip((h_above - bottom_jitter) / 26.0, 0.0, 1.0)
        raw_vert = 1.0 - np.maximum(h_above, 0.0) / np.maximum(max_h, 1.0)
        vert_decay = np.clip(raw_vert, 0.0, 1.0)

        core_boost = (vert_decay ** 1.22) * (0.90 + 0.28 * arch_base)
        tip_env = np.clip((raw_vert + 0.28) * 1.35, 0.0, 1.0) ** 0.72
        tongue_mod = (turb - 0.44) * 1.28 * (0.28 + 0.95 * (1.0 - vert_decay)) * tip_env
        fine_mod = (fine - 0.50) * 0.36 * (0.25 + 0.80 * (1.0 - vert_decay)) * tip_env

        heat_grid = (core_boost + tongue_mod + fine_mod) * bottom_ramp
        heat_grid *= np.clip(arch_base * 2.2, 0.0, 1.0)
        heat_grid *= np.clip(cell_y / 70.0, 0.0, 1.0)
        heat_grid = np.where(on_span & above_bottom, np.maximum(heat_grid, 0.0), 0.0)

        # Stamp detached rising pixel sparks onto the same grid
        for sx_loc, sy_loc, s_heat, s_shape in sparks_all[f]:
            gx = int(math.floor((cx + sx_loc - origin_x) / block_size))
            gy = int(math.floor((ymin + sy_loc - origin_y) / block_size))
            if 0 <= gx < gw and 0 <= gy < gh:
                heat_grid[gy, gx] = max(heat_grid[gy, gx], s_heat)
                if s_shape == 1 and gy + 1 < gh:
                    heat_grid[gy + 1, gx] = max(heat_grid[gy + 1, gx], s_heat * 0.78)
                elif s_shape == 2 and gx + 1 < gw:
                    heat_grid[gy, gx + 1] = max(heat_grid[gy, gx + 1], s_heat * 0.78)

        rgba_grid = heat_to_hdr_rgba(heat_grid)
        map_gx = np.clip(np.floor((full_x - origin_x) / block_size).astype(np.int32), 0, gw - 1)
        map_gy = np.clip(np.floor((full_y - origin_y) / block_size).astype(np.int32), 0, gh - 1)
        fire_full = rgba_grid[np.ix_(map_gy, map_gx)]
        save_exr_rgba(fire_full, os.path.join(pass_dir, f"fire_{f+1:04d}.exr"))

        # Interactive light spill (wall bounce + pillow rim burn & warm key light)
        q_gx = np.clip(np.floor((qx_grid - origin_x) / block_size).astype(np.int32), 0, gw - 1)
        q_gy = np.clip(np.floor((qy_grid - origin_y) / block_size).astype(np.int32), 0, gh - 1)
        q_fire_rgb = rgba_grid[q_gy, q_gx, :3]

        mask_pillow_soft = gaussian_blur_2d(masks_q[f].astype(np.float32), sigma=2.0)

        wall_spill = (
            gaussian_blur_2d(q_fire_rgb, sigma=36.0) * 0.28
            + gaussian_blur_2d(q_fire_rgb, sigma=13.0) * 0.20
        ) * np.array([1.20, 0.62, 0.12], dtype=np.float32) * (1.0 - mask_pillow_soft[:, :, None])

        pillow_spill = (
            gaussian_blur_2d(q_fire_rgb, sigma=5.5) * 0.48 * np.array([1.22, 0.82, 0.28], dtype=np.float32)
            + gaussian_blur_2d(q_fire_rgb, sigma=26.0) * 0.26 * np.array([1.18, 0.55, 0.12], dtype=np.float32)
        ) * mask_pillow_soft[:, :, None]

        spill_q = wall_spill + pillow_spill

        sy = np.linspace(0, qh - 1, h, dtype=np.float32)
        sx = np.linspace(0, qw - 1, w, dtype=np.float32)
        y0, x0 = np.floor(sy).astype(np.int32), np.floor(sx).astype(np.int32)
        y1, x1 = np.minimum(y0 + 1, qh - 1), np.minimum(x0 + 1, qw - 1)
        wy_f, wx_f = (sy - y0)[:, None, None], (sx - x0)[None, :, None]
        top_row = spill_q[y0][:, x0] * (1.0 - wx_f) + spill_q[y0][:, x1] * wx_f
        bot_row = spill_q[y1][:, x0] * (1.0 - wx_f) + spill_q[y1][:, x1] * wx_f

        spill_rgba = np.ones((h, w, 4), dtype=np.float32)
        spill_rgba[:, :, :3] = top_row * (1.0 - wy_f) + bot_row * wy_f
        save_exr_rgba(spill_rgba, os.path.join(pass_dir, f"spill_{f+1:04d}.exr"))

        print(f"Generated HDR passes for frame {f+1:04d}/{n_frames} (max heat={heat_grid.max():.2f})")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Track orange pillow and generate HDR pixel fire passes.")
    parser.add_argument("--input", default="IMG_3776.MOV", help="Path to source video")
    parser.add_argument("--build-dir", default="build", help="Working directory for intermediate passes")
    parser.add_argument("--block-size", type=int, default=20, help="Pixel fire block size in pixels")
    parser.add_argument("--preview", action="store_true", help="Only generate 4 sample preview frames")
    args = parser.parse_args(argv)

    generate_passes(
        video_path=os.path.abspath(args.input),
        build_dir=os.path.abspath(args.build_dir),
        block_size=args.block_size,
        preview=args.preview,
    )


if __name__ == "__main__":
    main()
