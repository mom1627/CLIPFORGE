#!/usr/bin/env python3
"""Quit It (Content Rewards) – 15–40-s-Hochkantvideo auf Englisch im Story-Stil.

Regeln der Kampagne (vom Nutzer, 30.11.2026):
- "free to download" sagen, NICHT "all of this is free"
- kein Premium-Label / keine Krone in App-Bildern
- keine versprochenen Ergebnisse, keine Gesundheitsversprechen
- Rauchen/Dampfen nie reizvoll zeigen (hier: gar nicht), niemand unter 18
Inhalt: Verlangen, das ohne Zigarette vorbeigeht · Erinnerung im richtigen Moment · Geld, das wieder deins ist ·
Fortschritt, auf den man stolz ist.

App-Bilder (Screenshots/Bildschirmaufnahmen ohne Premium-Krone) optional: APP_SHOTS=pfad1.png,pfad2.png …
Ausgabe: output/quitit_<zeit>.mp4 (1080x1920, 30 fps)
"""
from __future__ import annotations
import os, subprocess, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.getenv("CLIPFORGE_OUTPUT", "output"))
W, H, FPS = 1080, 1920, 30
BOLD = ROOT / "config/fonts/Anton-Regular.ttf"
ICON = ROOT / "config/quitit/icon.png"  # offizielles App-Symbol aus den Kampagnen-Referenzen
MINT, DARK, ORANGE = (82, 214, 160), (14, 30, 26), (240, 162, 60)  # App-Farben

# (Sekunden, Hauptzeile, Unterzeile, Akzent) – nur Gefühle/Alltag/Geld, keine Gesundheitsversprechen
SCENES = [
    (2.6, "3:12 PM.", "The craving hits.", ORANGE),
    (2.8, "I open Quit It", "instead of the pack.", MINT),
    (3.0, "Breathe.", "Wait it out.", MINT),
    (2.6, "It passed.", "No cigarette.", (255, 255, 255)),
    (3.0, "A nudge", "right when I needed it.", ORANGE),
    (3.0, "Day 12", "and counting.", MINT),
    (3.2, "$84", "back in my pocket.", MINT),
    (3.0, "Proud of", "every single day.", (255, 255, 255)),
    (3.4, "Quit It", "free to download", MINT),
]


def font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(BOLD), size)
    except OSError:
        return ImageFont.load_default()


def frame(main: str, sub: str, accent, t: float, dur: float, shot: Path | None):
    """Ein Bild: dunkler Verlauf, große Zeile mit Einblende-Bewegung, Unterzeile, optional App-Bild als Handy."""
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.new("RGB", (W, H), DARK)
    d = ImageDraw.Draw(img)
    for y in range(0, H, 8):  # sanfter Verlauf in Akzentfarbe
        k = y / H
        c = tuple(int(14 + (a - 14) * 0.18 * (1 - k)) for a in accent)
        d.rectangle([0, y, W, y + 8], fill=c)
    p = min(1.0, t / 0.35)  # 0,35 s Einblenden
    ease = 1 - (1 - p) ** 3
    if shot and shot.exists():
        ph = Image.open(shot).convert("RGB")
        pw = int(W * 0.56); phh = int(ph.height * pw / ph.width)
        phh = min(phh, int(H * 0.52)); ph = ph.resize((pw, phh))
        frame_img = Image.new("RGB", (pw + 24, phh + 24), (30, 30, 34))
        frame_img.paste(ph, (12, 12))
        y0 = int(H * 0.40 + (1 - ease) * 80)
        img.paste(frame_img, ((W - frame_img.width) // 2, y0))
        ty = int(H * 0.16)
    else:
        ty = int(H * (0.46 if main == "Quit It" else 0.38))  # Endkarte: Text unter dem großen App-Symbol
    f1, f2 = font(150 if len(main) < 10 else 118), font(70)
    dy = int((1 - ease) * 60)
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    w1 = d.textlength(main, font=f1)
    gd.text(((W - w1) // 2, ty + dy), main, font=f1, fill=accent)
    img = Image.blend(img, Image.composite(glow.filter(ImageFilter.GaussianBlur(22)), img,
                                           glow.convert("L").point(lambda v: 255 if v else 0)), 0.35 * ease)
    d = ImageDraw.Draw(img)
    d.text(((W - w1) // 2, ty + dy), main, font=f1, fill=(255, 255, 255))
    w2 = d.textlength(sub, font=f2)
    d.text(((W - w2) // 2, ty + 200 + dy), sub, font=f2, fill=(220, 224, 232))
    last = main == "Quit It"
    if ICON.exists():  # App-Symbol: klein oben, auf der Endkarte groß über dem Namen
        ic = Image.open(ICON).convert("RGBA")
        size = int(W * (0.36 if last else 0.11))
        ic = ic.resize((size, size))
        pos = ((W - size) // 2, int(H * (0.18 if last else 0.06)) - (0 if last else 0))
        img.paste(ic, pos, ic)
    # Fortschrittsbalken unten (Story-Gefühl)
    d.rounded_rectangle([90, H - 170, W - 90, H - 150], radius=10, fill=(40, 44, 54))
    return img, ease


def build(dest: Path, shots: list[Path]) -> Path:
    import shutil, tempfile
    total = sum(s[0] for s in SCENES)
    with tempfile.TemporaryDirectory() as td:
        n = 0
        elapsed = 0.0
        for i, (dur, main, sub, acc) in enumerate(SCENES):
            shot = shots[i % len(shots)] if shots and 1 <= i <= 7 else None
            for k in range(int(dur * FPS)):
                t = k / FPS
                img, _ = frame(main, sub, acc, t, dur, shot)
                from PIL import ImageDraw
                d = ImageDraw.Draw(img)
                prog = (elapsed + t) / total
                d.rounded_rectangle([90, H - 170, 90 + int((W - 180) * prog), H - 150], radius=10, fill=acc)
                img.save(Path(td) / f"f{n:05d}.png"); n += 1
            elapsed += dur
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(FPS),
                        "-i", str(Path(td) / "f%05d.png"), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                        "-shortest", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dest)], check=True, timeout=900)
    return dest


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    shots = [Path(x.strip()).expanduser() for x in os.getenv("APP_SHOTS", "").split(",") if x.strip()]
    dest = OUT / f"quitit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
    build(dest, shots)
    print("QUITIT_OK", dest, f"{sum(s[0] for s in SCENES):.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
