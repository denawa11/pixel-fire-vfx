# Pixel Fire VFX (Blender + Python + FFmpeg)

Procedural **pixelated fire VFX** pipeline that automatically tracks an orange neck pillow across handheld 60fps footage, simulates turbulent HDR pixel-block flames with detached rising embers, and composites cinematic optical **Bloom**, **Fog Glow**, and **interactive light spill** in **Blender 5.3**.

![Pixel Fire VFX Preview](assets/preview.jpg)

## Output & Source Footage

- **Source footage:** [`IMG_3776.MOV`](IMG_3776.MOV) (1080×1920, 60 fps, ~3.08s)
- **Final VFX output:** [`IMG_3776_pixel_fire.mp4`](IMG_3776_pixel_fire.mp4) (1080×1920, 60 fps, H.264 + original AAC audio)

## Pipeline Architecture

1. **Frame Extraction (`FFmpeg`)**
   Decodes the source `.MOV` (respecting vertical rotation metadata) into lossless PNG frames.
2. **Object Tracking & Procedural Pixel Fire (`scripts/track_and_sim.py`)**
   - Segments the orange pillow per frame using color-ratio thresholding and largest-connected-component filtering to obtain the top arch contour and frame-to-frame centroid drift.
   - Locks a crisp 20×20px world-space pixel grid to the tracked pillow so handheld camera movement never causes grid sliding.
   - Simulates upward-advected, domain-warped 3D FBM fire turbulence plus persistent grid-snapped pixel sparks, outputting 16-bit Linear Rec.709 OpenEXR passes for the crisp pixel fire and interactive light spill (wall bounce + pillow rim burn).
3. **Linear HDR Compositing (`scripts/render_comp.py`)**
   - Uses **Blender 5.3's Compositor** (`CompositorNodeTree`) to layer interactive light spill, sharp pixel fire (`AlphaOver`), tight `Bloom` glare, wide warm `Fog Glow` halation, and a smooth highlight roll-off curve that preserves untouched plate colors.
4. **Final Encoding (`FFmpeg`)**
   Re-encodes all composited frames at 60 fps (`libx264`, CRF 16, Rec.709) while copying the original AAC audio stream.

## Requirements

- [Blender](https://www.blender.org/) 5.3+ (includes bundled Python + NumPy)
- [FFmpeg](https://ffmpeg.org/) (`ffmpeg` & `ffprobe`)

## Usage

Run the full pipeline end-to-end:

```bash
chmod +x run_pipeline.sh
./run_pipeline.sh IMG_3776.MOV IMG_3776_pixel_fire.mp4
```

You can customize the pixel block size via `BLOCK_SIZE` (default: `20`):

```bash
BLOCK_SIZE=24 ./run_pipeline.sh IMG_3776.MOV output_chunky.mp4
```

To quickly preview 4 sample frames before rendering the whole sequence:

```bash
blender --background --python scripts/track_and_sim.py -- --input IMG_3776.MOV --build-dir build --preview
blender --background --python scripts/render_comp.py -- --build-dir build --preview
```

## Project Structure

```text
.
├── assets/
│   └── preview.jpg          # 3-frame preview strip from final output
├── scripts/
│   ├── track_and_sim.py     # Pillow tracking, HDR pixel fire & light spill generator
│   └── render_comp.py       # Blender 5.3 Linear HDR Compositor script
├── run_pipeline.sh          # One-command end-to-end render pipeline
├── IMG_3776.MOV             # Original handheld footage
├── IMG_3776_pixel_fire.mp4  # Final rendered VFX video (60fps)
└── README.md
```
