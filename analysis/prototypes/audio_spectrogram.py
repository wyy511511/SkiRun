"""
Render 0-5 kHz spectrograms of one or more audio windows, stacked, with 1-second ticks.

Used to find the start-clock countdown tones (short ~1.5 kHz dashes once per second, then a
~1 kHz tone) in the start-hut natural sound. Those tones locate a start to within ~1-2 s;
they are NOT the timing trigger (racers may leave the gate before/after the final tone).
A naive "tonality" threshold detector was tried first and was useless (wind noise is tonal too) -
look at the picture, or match the 1 Hz dash pattern explicitly.

Usage
  python3 audio_spectrogram.py VIDEO OUT.jpg START:DUR [START:DUR ...]
  e.g. python3 audio_spectrogram.py race.mp4 spec.jpg 728:20 629:18
"""
import subprocess, sys
import cv2
import numpy as np


def main():
    video, out = sys.argv[1], sys.argv[2]
    wins = [tuple(map(float, w.split(':'))) for w in sys.argv[3:]]
    rows = []
    for s, d in wins:
        raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(s), "-t", str(d), "-i", video,
                              "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        sr, win, hop = 16000, 1024, 160
        nf = (len(x) - win) // hop
        S = np.abs(np.fft.rfft(np.stack([x[i * hop:i * hop + win] * np.hanning(win) for i in range(nf)]), axis=1))
        f = np.fft.rfftfreq(win, 1 / sr); S = S[:, f <= 5000]
        D = 20 * np.log10(S + 1e-7)
        D = np.clip((D - np.percentile(D, 5)) / (np.percentile(D, 99.7) - np.percentile(D, 5)), 0, 1)
        img = cv2.applyColorMap((D.T[::-1] * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        img = cv2.resize(img, (1800, 320), interpolation=cv2.INTER_AREA)
        for k in range(int(d) + 1):
            xk = int(k / d * 1799); cv2.line(img, (xk, 0), (xk, 10), (255, 255, 255), 1)
            if k % 2 == 0:
                t = s + k
                cv2.putText(img, f"{int(t // 60)}:{int(t % 60):02d}", (xk + 2, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
        for fq in (1000, 2000, 3000, 4000):
            y = int(320 - fq / 5000 * 320)
            cv2.putText(img, f"{fq // 1000}k", (2, y), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
            cv2.line(img, (25, y), (40, y), (0, 255, 0), 1)
        rows += [img, np.zeros((8, 1800, 3), np.uint8)]
    cv2.imwrite(out, np.vstack(rows)); print(out)


if __name__ == "__main__":
    main()
