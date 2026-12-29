#!/usr/bin/env bash
set -euo pipefail

INPUT_VIDEO="${1:-IMG_3776.MOV}"
OUTPUT_VIDEO="${2:-IMG_3776_pixel_fire.mp4}"
BUILD_DIR="${3:-build}"
BLOCK_SIZE="${BLOCK_SIZE:-20}"

mkdir -p "$BUILD_DIR/src_frames" "$BUILD_DIR/passes" "$BUILD_DIR/comp_frames"

echo "[1/4] Extracting source frames with FFmpeg..."
ffmpeg -y -v error -i "$INPUT_VIDEO" -fps_mode passthrough "$BUILD_DIR/src_frames/frame_%04d.png"

echo "[2/4] Tracking pillow & simulating HDR pixel fire passes..."
blender --background --python scripts/track_and_sim.py -- \
  --input "$INPUT_VIDEO" \
  --build-dir "$BUILD_DIR" \
  --block-size "$BLOCK_SIZE"

echo "[3/4] Compositing Bloom, Fog Glow & light spill in Blender..."
blender --background --python scripts/render_comp.py -- \
  --build-dir "$BUILD_DIR"

echo "[4/4] Encoding final 60fps H.264 MP4 with original audio..."
ffmpeg -y -v error \
  -framerate 60 \
  -i "$BUILD_DIR/comp_frames/comp_%04d.png" \
  -i "$INPUT_VIDEO" \
  -map 0:v:0 -map 1:a:0 \
  -c:v libx264 -preset slow -crf 16 \
  -pix_fmt yuv420p \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
  -c:a copy -movflags +faststart -shortest \
  "$OUTPUT_VIDEO"

echo "Done! Saved VFX output to: $OUTPUT_VIDEO"
