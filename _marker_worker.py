#!/usr/bin/env python3
"""
_marker_worker.py
─────────────────
Invoked by main.py via xvfb-run for each image.
Opens a full-screen OpenCV window:
  • Left-click  → set subtitle position (shown as a crosshair)
  • Right-click → trigger terminal colour entry (stdin)
  • ENTER / SPACE → confirm and exit

Writes result JSON to the path given as argv[2].
"""

import sys
import json
import cv2
import numpy as np
from pathlib import Path

REEL_W, REEL_H = 1080, 1920
PREVIEW_W = 405   # display at 405×720 (same ratio, fits on most screens)
PREVIEW_H = 720


def fit_to_reel(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    target_ratio = REEL_W / REEL_H
    current_ratio = w / h
    if current_ratio > target_ratio:
        new_w = int(h * target_ratio)
        x0 = (w - new_w) // 2
        img = img[0:h, x0:x0 + new_w]
    elif current_ratio < target_ratio:
        new_h = int(w / target_ratio)
        y0 = (h - new_h) // 2
        img = img[y0:y0 + new_h, 0:w]
    return cv2.resize(img, (PREVIEW_W, PREVIEW_H))


def main():
    if len(sys.argv) < 3:
        sys.exit("Usage: _marker_worker.py <image_path> <out_json_path>")

    img_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])

    img = cv2.imread(str(img_path))
    if img is None:
        sys.exit(f"Cannot read image: {img_path}")

    display = fit_to_reel(img.copy())

    # State
    pos_x, pos_y = PREVIEW_W // 2, int(PREVIEW_H * 0.85)
    color_bgr     = (255, 255, 255)   # white default
    confirmed     = False

    WINDOW = f"MARK SUBTITLE  —  {img_path.name}"

    def draw_overlay(frame, px, py, bgr):
        overlay = frame.copy()
        # Crosshair
        cv2.line(overlay, (px - 20, py), (px + 20, py), bgr, 2)
        cv2.line(overlay, (px, py - 20), (px, py + 20), bgr, 2)
        cv2.circle(overlay, (px, py), 6, bgr, -1)
        # Instructions
        cv2.putText(overlay, "LEFT-CLICK: set position", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1)
        cv2.putText(overlay, "RIGHT-CLICK: change color (enter in terminal)", (10, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1)
        cv2.putText(overlay, "ENTER / SPACE: confirm", (10, 75),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1)
        # Sample subtitle text in chosen color
        cv2.putText(overlay, "Sample Subtitle", (px - 80, py + 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, bgr, 2)
        return overlay

    def mouse_cb(event, x, y, flags, param):
        nonlocal pos_x, pos_y, color_bgr, confirmed

        if event == cv2.EVENT_LBUTTONDOWN:
            pos_x, pos_y = x, y
        elif event == cv2.EVENT_RBUTTONDOWN:
            # Prompt in terminal (window stays open)
            print(f"\n  [COLOR PICKER for {img_path.name}]")
            print("  Enter subtitle color as R,G,B  (0-255 each) or press Enter for white:")
            raw = input("  Color > ").strip()
            if raw:
                try:
                    parts = [int(v.strip()) for v in raw.replace(" ", ",").split(",") if v.strip()]
                    if len(parts) == 3:
                        r, g, b = [max(0, min(255, v)) for v in parts]
                        color_bgr = (b, g, r)  # OpenCV uses BGR
                        print(f"  ✓ Color set to RGB({r}, {g}, {b})")
                except Exception:
                    print("  Invalid input – keeping previous color.")
            else:
                color_bgr = (255, 255, 255)

    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, PREVIEW_W, PREVIEW_H)
    cv2.setMouseCallback(WINDOW, mouse_cb)

    while True:
        frame = draw_overlay(display.copy(), pos_x, pos_y, color_bgr)
        cv2.imshow(WINDOW, frame)
        key = cv2.waitKey(30) & 0xFF
        if key in (13, 32):   # ENTER or SPACE
            confirmed = True
            break
        if key == 27:          # ESC → use defaults
            break
        if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
            break

    cv2.destroyAllWindows()

    # Convert BGR → RGB for storage
    b, g, r = color_bgr
    result = {
        "x_frac": pos_x / PREVIEW_W,
        "y_frac": pos_y / PREVIEW_H,
        "color":  [r, g, b],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2))
    print(f"  Saved: {result}")


if __name__ == "__main__":
    main()