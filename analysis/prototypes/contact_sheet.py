"""
Tile labelled thumbnails (t_<seconds>.jpg, from sample_frames.py) into contact sheets.

Usage
  python3 contact_sheet.py SRC_DIR OUT_PREFIX [COLS ROWS]      (default 5 x 6)
Writes OUT_PREFIX_00.jpg, OUT_PREFIX_01.jpg, ... with the video timestamp burned into each tile.
"""
import glob, os, re, sys
import cv2
import numpy as np


def label(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}" if t % 1 else \
           f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}"


def main():
    src, prefix = sys.argv[1], sys.argv[2]
    cols, rows = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (5, 6)
    key = lambda p: float(re.search(r't_([\d.]+)\.jpg', p).group(1))
    files = sorted(glob.glob(os.path.join(src, 't_*.jpg')), key=key)
    per = cols * rows
    for si in range(0, len(files), per):
        tiles = []
        for f in files[si:si + per]:
            im = cv2.imread(f)
            cv2.rectangle(im, (0, 0), (118, 20), (0, 0, 0), -1)
            cv2.putText(im, label(key(f)), (3, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)
            tiles.append(im)
        h, w = tiles[0].shape[:2]
        tiles = [cv2.resize(t, (w, h)) for t in tiles]
        while len(tiles) < per:
            tiles.append(np.zeros_like(tiles[0]))
        grid = np.vstack([np.hstack(tiles[r * cols:(r + 1) * cols]) for r in range(rows)])
        out = f"{prefix}_{si // per:02d}.jpg"
        cv2.imwrite(out, grid, [cv2.IMWRITE_JPEG_QUALITY, 80]); print(out)


if __name__ == "__main__":
    main()
