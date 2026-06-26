# 🎬 Reel Maker

Generate professional 9:16 reels with word-by-word subtitle sync from images, audio, and a transcript.

---

## Folder structure

```
reel_maker/
├── main.py                  ← run this
├── _marker_worker.py        ← helper (don't run directly)
├── images/
│   ├── 1.jpg
│   ├── 2.jpg
│   └── ...                  ← named 1, 2, 3 … (jpg/png/webp)
├── audios/
│   └── voiceover.mp3        ← one MP3/WAV/M4A file
├── transcript/
│   └── script.txt           ← plain text with commas and full stops
├── fonts/
│   └── Lemonada-Variable.ttf     ← place your font here (see below)
└── output/                  ← generated files land here
```

---

## Quick start

### 1. Install dependencies

```bash
pip install openai-whisper moviepy==1.0.3 Pillow numpy
```

Also ensure `ffmpeg` is installed:
```bash
# Ubuntu/Debian
sudo apt install ffmpeg xvfb

# macOS
brew install ffmpeg
```

### 2. Get the Lemonada font

- Download from: https://fonts.google.com/specimen/Lemonada
- Extract the ZIP and copy **`Lemonada[wght].ttf`** (or `Lemonada-Regular.ttf`) into the `fonts/` folder, renaming it to **`Lemonada-Variable.ttf`**.

> **Note:** Lemonada is a rounded, playful Google Font — great for reels.

### 3. Add your files

- Drop numbered images (`1.jpg`, `2.jpg` …) into `images/`
- Put your MP3 in `audios/`
- Put your plain-text transcript in `transcript/script.txt`

### 4. Run

```bash
python main.py
```

---

## How it works — step by step

### Step 1 – Subtitle position & color picker

A window opens for **each image** one at a time:

| Action | Effect |
|---|---|
| **Left-click** | Sets where the subtitle appears on that image |
| **Right-click** | Opens a color prompt in the terminal (enter `R,G,B`) |
| **Enter / Space** | Confirms and moves to the next image |

Both position and color must be set before pressing Enter.  
Positions are saved to `output/positions.json` — if you run again, you'll be asked whether to reuse them.

### Step 2 – Audio transcription (Whisper)

The audio is transcribed word-by-word with timestamps using OpenAI Whisper (`base` model).  
Results are cached in `output/whisper_words.json`.

### Step 3 – Alignment with your transcript

Your transcript file is treated as the **ground truth**:
- Wrong Whisper words are replaced with the correct ones from your file
- Commas and full stops from your transcript are copied into the aligned output

### Step 4 – Slide separation

Every `,` or `.` in your transcript triggers a **slide change** — the next image loads.

Example transcript:
```
Hello everyone, this is my first reel. I hope you enjoy watching it.
```
→ Slide 1: *Hello everyone* (image 1)  
→ Slide 2: *this is my first reel* (image 2)  
→ Slide 3: *I hope you enjoy watching it* (image 3)

### Step 5 – Video rendering

- Each word appears word-by-word, **highlighted** in your chosen color
- Previous words in the same slide appear slightly dimmed
- Audio is mixed in and synced precisely to the word timestamps
- Output: `output/reel_final.mp4` (1080×1920, H.264, AAC)

---

## Tips

- **More slides than images?** Images cycle: slide 4 reuses image 1, etc.
- **Re-run without re-marking?** Whisper transcription and positions are cached — just answer `y` when prompted.
- **Whisper model size:** Default is `base` (fast). For better accuracy edit `main.py` and change `"base"` to `"small"` or `"medium"`.
- **Font size:** Edit `FONT_SIZE = 72` in `main.py`.
- **Words per line:** Edit `MAX_WORDS_LINE = 6` in `main.py`.

---

## Output files

| File | Description |
|---|---|
| `output/reel_final.mp4` | 🎬 Final reel |
| `output/positions.json` | Saved subtitle positions & colors |
| `output/whisper_words.json` | Cached Whisper word timestamps |
| `output/aligned_words.json` | Final aligned+corrected word list |