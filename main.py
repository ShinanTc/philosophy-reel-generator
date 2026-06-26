#!/usr/bin/env python3
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

"""
Reel Maker - Generates 9:16 video reels from images, audio, and transcript.

Usage:
    python main.py

Folder structure required:
    images/      → numbered image files (1.jpg, 2.png, etc.)
    audios/      → one MP3 file
    transcript/  → one .txt file with your ground-truth transcript
    fonts/       → Lemonada-Variable.ttf  (place your font here)
    output/      → generated files appear here
"""

import os
import sys
import json
import re
import subprocess
import glob
import shutil
import textwrap
import colorsys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import numpy as np

# ─── CONFIG ───────────────────────────────────────────────────────────────────
REEL_W, REEL_H = 1080, 1920          # 9:16
FONT_SIZE       = 52                  # subtitle font size (px)
SUBTITLE_STROKE = 3                   # outline thickness (px)
MAX_WORDS_LINE  = 6                   # wrap after N words
DATA_FILE       = "output/positions.json"
WORK_DIR        = Path(__file__).parent
# ──────────────────────────────────────────────────────────────────────────────


def find_font() -> str:
    """Locate Lemonada font or fall back gracefully."""
    candidates = [
        WORK_DIR / "fonts" / "Lemonada-Variable.ttf",
        WORK_DIR / "fonts" / "Lemonada-Regular.ttf",
        WORK_DIR / "fonts" / "Lemonada-Light.ttf",
        Path("/usr/share/fonts/truetype/google-fonts/Poppins-Light.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for c in candidates:
        if c.exists():
            print(f"[font] Using: {c}")
            return str(c)
    raise FileNotFoundError(
        "No usable font found.\n"
        "  → Place Lemonada-Variable.ttf inside the fonts/ folder.\n"
        "  → Download from: https://fonts.google.com/specimen/Lemonada"
    )


def sorted_images(folder="images") -> list[Path]:
    """Return images sorted by numeric filename."""
    exts = ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp")
    imgs = []
    for ext in exts:
        imgs.extend(Path(folder).glob(ext))
    def key(p):
        m = re.match(r"(\d+)", p.stem)
        return int(m.group(1)) if m else 9999
    return sorted(imgs, key=key)


def find_audio(folder="audios") -> Path:
    hits = list(Path(folder).glob("*.mp3")) + list(Path(folder).glob("*.wav")) + list(Path(folder).glob("*.m4a"))
    if not hits:
        raise FileNotFoundError("No audio file found in audios/ folder.")
    return hits[0]


def find_transcript(folder="transcript") -> str:
    hits = list(Path(folder).glob("*.txt"))
    if not hits:
        raise FileNotFoundError("No transcript .txt found in transcript/ folder.")
    return Path(hits[0]).read_text(encoding="utf-8").strip()


# ─── STEP 1: GUI – mark subtitle position + color per image ──────────────────

def pick_color_xterm(img_name: str, default: tuple) -> tuple:
    """
    Interactive color picker using terminal input.
    Returns (R, G, B) tuple.
    """
    print(f"\n  [COLOR] Right-click = pick subtitle color for '{img_name}'")
    print(f"  Enter color as R,G,B  (0-255 each)  or press Enter for white:")
    raw = input("  Color > ").strip()
    if not raw:
        return (255, 255, 255)
    try:
        parts = [int(x.strip()) for x in raw.replace(" ", ",").split(",") if x.strip()]
        if len(parts) == 3:
            return tuple(max(0, min(255, v)) for v in parts)
    except Exception:
        pass
    print("  Invalid – using white.")
    return (255, 255, 255)


def run_gui_marker(images: list[Path]) -> list[dict]:
    """
    For each image, open an OpenCV window so the user can:
      • Left-click  → mark subtitle position (x, y as fractions 0–1)
      • Right-click → prompt for color in terminal
      • Press ENTER or SPACE → confirm and advance
    Returns list of {x_frac, y_frac, color_rgb} per image.
    On Linux uses xvfb-run; on Windows runs the worker directly.
    """
    results = []
    for idx, img_path in enumerate(images):
        out_file = WORK_DIR / f"output/_pos_{idx}.json"
        script_path = WORK_DIR / "_marker_worker.py"
        if sys.platform == "win32":
            cmd = [sys.executable, str(script_path), str(img_path), str(out_file)]
        else:
            cmd = [
                "xvfb-run", "--auto-servernum",
                sys.executable, str(script_path),
                str(img_path), str(out_file)
            ]
        print(f"\n{'─'*60}")
        print(f"  Image {idx+1}/{len(images)}: {img_path.name}")
        print(f"  A window will open. Instructions:")
        print(f"    LEFT-CLICK   → set subtitle position")
        print(f"    RIGHT-CLICK  → change subtitle color (enter in terminal)")
        print(f"    ENTER/SPACE  → confirm and move to next image")
        print(f"{'─'*60}")

        subprocess.run(cmd, cwd=WORK_DIR)

        if out_file.exists():
            data = json.loads(out_file.read_text())
            results.append(data)
            out_file.unlink()
            print(f"  ✓ Saved: pos=({data['x_frac']:.3f}, {data['y_frac']:.3f})  color={data['color']}")
        else:
            print(f"  ⚠ No position saved for {img_path.name}, using default center-bottom.")
            results.append({"x_frac": 0.5, "y_frac": 0.85, "color": [255, 255, 255]})

    return results


# ─── STEP 2: Whisper transcription ───────────────────────────────────────────

def transcribe_audio(audio_path: Path) -> list[dict]:
    """
    Transcribe audio using openai-whisper, returning word-level timestamps.
    Falls back to segment-level if word timestamps unavailable.
    Returns: [{"word": str, "start": float, "end": float}, ...]
    """
    print("\n[whisper] Loading model (base)…")
    import whisper
    model = whisper.load_model("base")
    print(f"[whisper] Transcribing: {audio_path}")
    result = model.transcribe(
        str(audio_path),
        word_timestamps=True,
        verbose=False
    )

    words = []
    for seg in result["segments"]:
        if "words" in seg:
            for w in seg["words"]:
                word = w["word"].strip()
                if word:
                    words.append({
                        "word":  word,
                        "start": w["start"],
                        "end":   w["end"],
                    })
        else:
            # Fallback: distribute timing evenly across words in segment
            seg_words = seg["text"].strip().split()
            n = len(seg_words)
            dur = (seg["end"] - seg["start"]) / max(n, 1)
            for i, w in enumerate(seg_words):
                words.append({
                    "word":  w,
                    "start": seg["start"] + i * dur,
                    "end":   seg["start"] + (i + 1) * dur,
                })
    return words


# ─── STEP 3: Align whisper output with ground-truth transcript ────────────────

def clean_word(w: str) -> str:
    """Strip punctuation for comparison."""
    return re.sub(r"[^a-zA-Z0-9']", "", w).lower()


def align_transcripts(whisper_words: list[dict], ground_truth: str) -> list[dict]:
    """
    Align whisper word-timing data against the user's ground-truth transcript.
    The GT is the authoritative source for spelling, punctuation, and word identity.
    Returns: [{"word": str, "start": float, "end": float, "punct_after": str}, ...]
    """
    # Tokenise GT preserving punctuation association
    # Each token: (display_word, punct_after)
    gt_tokens = []
    # Split on whitespace, track trailing punct
    for token in ground_truth.split():
        # Check trailing punctuation
        m = re.match(r"([a-zA-Z0-9''-]+)([.,;:!?]*)", token)
        if m:
            gt_tokens.append((m.group(1), m.group(2)))
        else:
            gt_tokens.append((token, ""))

    whisper_clean = [clean_word(w["word"]) for w in whisper_words]
    gt_clean      = [clean_word(t[0]) for t in gt_tokens]

    # Simple greedy alignment
    aligned = []
    wptr = 0
    for gi, (gt_word, punct) in enumerate(gt_tokens):
        gt_c = clean_word(gt_word)
        # Search forward in whisper for a match (within a window)
        best_match = None
        for delta in range(0, min(5, len(whisper_words) - wptr)):
            if wptr + delta < len(whisper_words):
                if whisper_clean[wptr + delta] == gt_c:
                    best_match = wptr + delta
                    break

        if best_match is not None:
            ww = whisper_words[best_match]
            aligned.append({
                "word":       gt_word,
                "start":      ww["start"],
                "end":        ww["end"],
                "punct_after": punct,
            })
            wptr = best_match + 1
        else:
            # No match found – interpolate timing from neighbours
            prev_end = aligned[-1]["end"] if aligned else 0.0
            if wptr < len(whisper_words):
                next_start = whisper_words[wptr]["start"]
            else:
                next_start = prev_end + 0.3
            mid = (prev_end + next_start) / 2
            aligned.append({
                "word":       gt_word,
                "start":      mid,
                "end":        mid + 0.25,
                "punct_after": punct,
            })

    return aligned


# ─── STEP 4: Assign words → slides (split on . and ,) ────────────────────────

def split_into_slides(aligned: list[dict]) -> list[list[dict]]:
    """
    Split aligned word list into slides.
    A new slide starts after every word whose punct_after contains '.' or ','.
    """
    slides = []
    current = []
    for entry in aligned:
        current.append(entry)
        if "." in entry["punct_after"] or "," in entry["punct_after"]:
            slides.append(current)
            current = []
    if current:
        slides.append(current)
    return slides


# ─── STEP 5: Render video ────────────────────────────────────────────────────

def draw_subtitle_frame(
    base_img: Image.Image,
    current_word: str,          # single word to display
    pos: dict,
    font: ImageFont.FreeTypeFont,
    font_size: int
) -> Image.Image:
    """
    Render a 9:16 frame: background image + single current word subtitle.
    """
    frame = base_img.copy()
    draw  = ImageDraw.Draw(frame)

    color = tuple(pos["color"])
    cx    = int(pos["x_frac"] * REEL_W)
    cy    = int(pos["y_frac"] * REEL_H)

    _draw_text_centered(draw, cx, cy, current_word, font, color)

    return frame


def _draw_text_centered(draw, cx, y, text, font, color):
    """Draw text horizontally centred at cx, y, with a black outline."""
    bbox = font.getbbox(text)
    w = bbox[2] - bbox[0]
    for dx in range(-SUBTITLE_STROKE, SUBTITLE_STROKE + 1):
        for dy in range(-SUBTITLE_STROKE, SUBTITLE_STROKE + 1):
            if dx != 0 or dy != 0:
                draw.text((cx - w // 2 + dx, y + dy), text, font=font, fill=(0, 0, 0))
    draw.text((cx - w // 2, y), text, font=font, fill=color)


def fit_image_to_reel(img: Image.Image) -> Image.Image:
    """Crop/pad image to 9:16 (1080×1920)."""
    img = img.convert("RGB")
    w, h = img.size
    target_ratio = REEL_W / REEL_H
    current_ratio = w / h

    if current_ratio > target_ratio:
        # Too wide – crop sides
        new_w = int(h * target_ratio)
        x0 = (w - new_w) // 2
        img = img.crop((x0, 0, x0 + new_w, h))
    elif current_ratio < target_ratio:
        # Too tall – crop top/bottom
        new_h = int(w / target_ratio)
        y0 = (h - new_h) // 2
        img = img.crop((0, y0, w, y0 + new_h))

    return img.resize((REEL_W, REEL_H), Image.LANCZOS)


def build_video(
    slides: list[list[dict]],
    positions: list[dict],
    images: list[Path],
    audio_path: Path,
    font_path: str,
) -> Path:
    """Render all frames and assemble final video with ffmpeg."""
    import math

    font = ImageFont.truetype(font_path, FONT_SIZE)
    frames_dir = WORK_DIR / "output" / "frames"
    frames_dir.mkdir(exist_ok=True)

    # Clean old frames
    for f in frames_dir.glob("*.png"):
        f.unlink()

    total_audio_dur = get_audio_duration(audio_path)
    fps = 30
    frame_idx = 0

    print("\n[render] Building frames…")

    # Flatten all words across all slides into one list,
    # keeping track of which image/pos each word belongs to
    flat_words = []
    for slide_i, slide_words in enumerate(slides):
        img_path = images[slide_i % len(images)]
        pos      = positions[slide_i % len(positions)]
        for word_entry in slide_words:
            flat_words.append({
                "word":  word_entry["word"],
                "start": word_entry["start"],
                "end":   word_entry["end"],
                "img":   img_path,
                "pos":   pos,
            })

    # Pre-load and cache fitted images to avoid re-opening repeatedly
    img_cache = {}
    def get_base_img(path):
        if path not in img_cache:
            img_cache[path] = fit_image_to_reel(Image.open(path))
        return img_cache[path]

    total_frames_needed = math.ceil(total_audio_dur * fps)

    for fi in range(total_frames_needed):
        t = fi / fps  # current time in seconds

        # Find which word is active at time t
        active = None
        for w in flat_words:
            if w["start"] <= t < w["end"]:
                active = w
                break

        if active is not None:
            base_img = get_base_img(active["img"])
            frame_img = draw_subtitle_frame(
                base_img, active["word"], active["pos"], font, FONT_SIZE
            )
        else:
            # Gap between words — find the nearest word for background image
            # Use the last word before t, or first word if t is before everything
            last_before = None
            for w in flat_words:
                if w["start"] <= t:
                    last_before = w
            
            ref = last_before if last_before else flat_words[0]
            base_img = get_base_img(ref["img"])
            # Draw frame with empty subtitle (no text)
            frame_img = draw_subtitle_frame(
                base_img, "", ref["pos"], font, FONT_SIZE
            )

        out_path = frames_dir / f"frame_{frame_idx:06d}.png"
        frame_img.save(out_path)
        frame_idx += 1

    print(f"\n[render] Total frames: {frame_idx} ({frame_idx/fps:.1f}s) — audio: {total_audio_dur:.1f}s")

    # Assemble with ffmpeg
    output_video = WORK_DIR / "output" / "reel_final.mp4"
    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-i", str(frames_dir / "frame_%06d.png"),
        "-i", str(audio_path),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_video)
    ]
    print(f"\n[ffmpeg] Assembling video…")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("[ffmpeg] STDERR:", result.stderr[-2000:])
        raise RuntimeError("ffmpeg failed. See error above.")

    print(f"\n✅ Done! Output: {output_video}")
    return output_video


def get_audio_duration(audio_path: Path) -> float:
    """Get audio duration in seconds using ffprobe."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        capture_output=True, text=True
    )
    try:
        return float(result.stdout.strip())
    except Exception:
        return 60.0


# ─── MAIN ────────────────────────────────────────────────────────────────────

def main():
    os.chdir(WORK_DIR)
    Path("output").mkdir(exist_ok=True)

    print("=" * 60)
    print("  🎬  REEL MAKER")
    print("=" * 60)

    # ── Gather inputs ──────────────────────────────────────────
    images     = sorted_images("images")
    audio_path = find_audio("audios")
    gt_text    = find_transcript("transcript")
    font_path  = find_font()

    print(f"\n  Images found   : {len(images)}")
    print(f"  Audio          : {audio_path.name}")
    print(f"  Transcript     : {len(gt_text.split())} words")
    print(f"  Font           : {font_path}")

    if not images:
        raise FileNotFoundError("No images found in images/ folder.")

    # ── Step 1: Mark subtitle positions ──────────────────────────
    saved_positions_path = Path(DATA_FILE)
    if saved_positions_path.exists():
        print(f"\n[step 1] Found saved positions at {DATA_FILE}")
        print("  Use saved positions? (y/n, default=y): ", end="")
        ans = input().strip().lower()
        if ans != "n":
            positions = json.loads(saved_positions_path.read_text())
            print(f"  Loaded {len(positions)} positions.")
        else:
            positions = run_gui_marker(images)
            saved_positions_path.write_text(json.dumps(positions, indent=2))
    else:
        print("\n[step 1] Opening images for subtitle position marking…")
        positions = run_gui_marker(images)
        saved_positions_path.write_text(json.dumps(positions, indent=2))
        print(f"\n[step 1] Positions saved to {DATA_FILE}")

    # ── Step 2: Transcribe audio ──────────────────────────────────
    whisper_cache = Path("output/whisper_words.json")
    if whisper_cache.exists():
        print(f"\n[step 2] Found cached whisper transcription.")
        print("  Use cached? (y/n, default=y): ", end="")
        ans = input().strip().lower()
        if ans != "n":
            whisper_words = json.loads(whisper_cache.read_text())
        else:
            whisper_words = transcribe_audio(audio_path)
            whisper_cache.write_text(json.dumps(whisper_words, indent=2))
    else:
        print("\n[step 2] Transcribing audio with Whisper…")
        whisper_words = transcribe_audio(audio_path)
        whisper_cache.write_text(json.dumps(whisper_words, indent=2))
        print(f"[step 2] {len(whisper_words)} words transcribed.")

    # ── Step 3: Align with ground truth ──────────────────────────
    print("\n[step 3] Aligning Whisper output with your transcript…")
    aligned = align_transcripts(whisper_words, gt_text)
    Path("output/aligned_words.json").write_text(json.dumps(aligned, indent=2))
    print(f"[step 3] Aligned {len(aligned)} words.")

    # ── Step 4: Split into slides ─────────────────────────────────
    print("\n[step 4] Splitting into slides on . and , …")
    slides = split_into_slides(aligned)
    print(f"[step 4] {len(slides)} slides created.")
    for i, s in enumerate(slides):
        print(f"         Slide {i+1:3d}: «{' '.join(w['word'] for w in s)}»")

    # ── Step 5: Render video ──────────────────────────────────────
    print("\n[step 5] Rendering video…")
    output = build_video(slides, positions, images, audio_path, font_path)

    print("\n" + "=" * 60)
    print(f"  ✅  Reel saved to:  {output}")
    print("=" * 60)


if __name__ == "__main__":
    main()