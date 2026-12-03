"""Automatische Facecam-Erkennung: Wo im Stream sitzt die Webcam des Streamers?

Zieht mehrere Standbilder aus dem Quellvideo, sucht Gesichter (NudeNet FACE_*), und nimmt die Stelle,
an der in mehreren Bildern ein Gesicht an (fast) derselben Position ist – das ist die Facecam.
Gesichter von Spielfiguren bewegen sich und fallen dadurch heraus. Ergebnis: [x, y, w, h] als
Anteile des Bildes (wie config/cams.json) oder None, wenn keine Facecam gefunden wurde.
"""
from __future__ import annotations
import os, subprocess, tempfile
from pathlib import Path

SAMPLES = int(os.getenv("FACECAM_SAMPLES", "8"))
MIN_HITS = int(os.getenv("FACECAM_MIN_HITS", "4"))  # Hälfte der Bilder: sonst Fehltreffer (Spielfiguren, Overlays)
TOL = float(os.getenv("FACECAM_TOL", "0.06"))          # max. Abstand der Gesichtsmitten (Anteil der Bildbreite)
MAX_FACE = float(os.getenv("FACECAM_MAX_FACE", "0.12"))  # größere Gesichter = Vollbild-Kamera, keine Facecam


def frames(src: Path, outdir: Path, start: float = 0.0, length: float = 60.0) -> list[Path]:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(start), "-t", str(length),
                    "-i", str(src), "-vf", f"fps={SAMPLES}/{max(1.0, length)},scale=1280:-2",
                    str(outdir / "f_%02d.jpg")], check=False, timeout=180)
    return sorted(outdir.glob("f_*.jpg"))


def faces(images: list[Path], detect) -> list[list[tuple[float, float, float, float]]]:
    from PIL import Image
    out = []
    for p in images:
        W, H = Image.open(p).size
        boxes = []
        for d in detect(p):
            if str(d.get("class", "")).startswith("FACE") and float(d.get("score", 0)) >= 0.45:
                x, y, w, h = (d.get("box") or [0, 0, 0, 0])[:4]
                if w > 0 and h > 0:
                    boxes.append((x / W, y / H, w / W, h / H))
        out.append(boxes)
    return out


def cam_from_faces(per_frame, aspect: float = 16 / 9 * 1.06) -> list[float] | None:
    """Stabilste Gesichtsposition über die Bilder -> Facecam-Ausschnitt (Anteile)."""
    flat = [b for boxes in per_frame for b in boxes if b[2] <= MAX_FACE]
    best, best_hits, best_size = None, 0, 0.0
    for cx0, cy0, w0, h0 in flat:
        c0 = (cx0 + w0 / 2, cy0 + h0 / 2)
        group = [b for b in flat if abs(b[0] + b[2] / 2 - c0[0]) < TOL and abs(b[1] + b[3] / 2 - c0[1]) < TOL * 1.78]
        frames_hit = sum(1 for boxes in per_frame if any(b in group for b in boxes))
        size = sum(b[2] for b in group) / len(group)
        if (frames_hit, size) > (best_hits, best_size):  # öfter gefunden, bei Gleichstand größer (Chat-Emojis sind klein)
            best, best_hits, best_size = group, frames_hit, size
    if not best or best_hits < MIN_HITS:
        return None
    fx = sum(b[0] + b[2] / 2 for b in best) / len(best)
    fy = sum(b[1] + b[3] / 2 for b in best) / len(best)
    fw = sum(b[2] for b in best) / len(best)
    # Facecam = Gesicht mit Kopf und Schultern: etwa 4,5x Gesichtsbreite, Seitenverhältnis wie oberer Bildteil
    cw = min(0.6, max(0.12, fw * 4.5))
    ch = min(0.6, cw * (16 / 9) / aspect)
    x = min(max(0.0, fx - cw / 2), 1 - cw)
    y = min(max(0.0, fy - ch * 0.42), 1 - ch)
    return [round(x, 4), round(y, 4), round(cw, 4), round(ch, 4)]


_cascades = None


def detect_cv(image: Path) -> list[dict]:
    """Gesichter in voller Auflösung (OpenCV Haar, frontal + Profil beidseitig).
    NudeNet verkleinert auf 320 px – kleine Webcam-Gesichter gehen dabei verloren."""
    global _cascades
    import cv2
    if _cascades is None:
        base = cv2.data.haarcascades
        _cascades = [cv2.CascadeClassifier(base + "haarcascade_frontalface_default.xml"),
                     cv2.CascadeClassifier(base + "haarcascade_profileface.xml")]
    img = cv2.imread(str(image))
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    W = g.shape[1]
    out = []
    for i, c in enumerate(_cascades):
        for flip in ((False, True) if i == 1 else (False,)):
            gg = cv2.flip(g, 1) if flip else g
            for (x, y, w, h) in c.detectMultiScale(gg, 1.1, 6, minSize=(40, 40)):
                x = W - x - w if flip else x
                out.append({"class": "FACE", "score": 0.9, "box": [int(x), int(y), int(w), int(h)]})
    return out


def find(src: Path, start: float = 0.0, length: float = 60.0, detect=None) -> list[float] | None:
    if detect is None:
        try:
            import cv2  # noqa: F401
            detect = detect_cv
        except ImportError:
            try:
                import safety
                detect = safety._detect
            except ImportError:
                return None
    with tempfile.TemporaryDirectory(prefix="fc_") as t:
        imgs = frames(src, Path(t), start, length)
        if len(imgs) < MIN_HITS:
            return None
        try:
            return cam_from_faces(faces(imgs, detect))
        except ImportError:
            return None


def crop_x_from_faces(per_frame, src_aspect: float = 16 / 9, out_aspect: float = 9 / 16) -> float | None:
    """CROP_X (0..1) für das Vollbild-Hochformat, damit das größte Gesicht (der Streamer) mittig sitzt.
    Median der Gesichtsmitten über alle Bilder; None, wenn kein Gesicht gefunden wurde."""
    xs = []
    for boxes in per_frame:
        if boxes:
            x, _y, w, _h = max(boxes, key=lambda b: b[2] * b[3])
            xs.append(x + w / 2)
    if not xs:
        return None
    xs.sort()
    fx = xs[len(xs) // 2]
    win = out_aspect / src_aspect  # sichtbarer Anteil der Bildbreite (16:9 -> 9:16 ≈ 0.316)
    if win >= 1:
        return 0.5
    return round(min(1.0, max(0.0, (fx - win / 2) / (1 - win))), 3)


def fill_crop_x(src: Path, start: float = 0.0, length: float = 60.0, detect=None) -> float | None:
    """Wie find(), aber für Layout 'fill': wohin der 9:16-Ausschnitt geschoben werden muss."""
    if detect is None:
        try:
            import cv2  # noqa: F401
            detect = detect_cv
        except ImportError:
            return None
    with tempfile.TemporaryDirectory(prefix="fx_") as t:
        imgs = frames(src, Path(t), start, length)
        if not imgs:
            return None
        try:
            from PIL import Image
            W, H = Image.open(imgs[0]).size
            return crop_x_from_faces(faces(imgs, detect), W / H)
        except ImportError:
            return None


# --- Sprecher-Schnitt: Ausschnitt springt zu der Person, die gerade redet (Mundbewegung) ---
SPK_FPS = float(os.getenv("SPEAKER_FPS", "4"))
SPK_MIN_SHOT = float(os.getenv("SPEAKER_MIN_SHOT", "1.5"))  # kürzere Einstellungen = Zappeln


def _tracks(per_frame, tol: float = 0.08) -> list[float]:
    """Feste Sitzpositionen (x-Mitte) der Personen: Gesichter, die in vielen Bildern an derselben Stelle sind."""
    centers = []
    for boxes in per_frame:
        for x, _y, w, _h in boxes:
            centers.append(x + w / 2)
    centers.sort()
    groups: list[list[float]] = []
    for c in centers:
        if groups and c - groups[-1][-1] <= tol:
            groups[-1].append(c)
        else:
            groups.append([c])
    need = max(2, len(per_frame) // 6)  # Person in mind. ~1/6 der Bilder
    return [sum(g) / len(g) for g in groups if len(g) >= need]


def speaker_segments(activity: list[list[float]], times: list[float], min_shot: float = SPK_MIN_SHOT) -> list[tuple[float, int]]:
    """activity[i][k] = Mundbewegung von Person k im Bild i. Liefert [(start_s, person)], geglättet."""
    if not activity:
        return []
    raw = []
    win = max(1, int(round(SPK_FPS)))  # 1-s-Fenster
    for i in range(0, len(activity), win):
        chunk = activity[i:i + win]
        sums = [sum(r[k] for r in chunk) for k in range(len(chunk[0]))]
        best = max(range(len(sums)), key=lambda k: sums[k])
        raw.append((times[i], best if sums[best] > 0 else None))
    segs: list[tuple[float, int]] = []
    for t, k in raw:
        if k is None:
            continue
        if not segs:
            segs.append((0.0, k))
        elif k != segs[-1][1]:
            segs.append((t, k))
    # zu kurze Einstellungen der vorherigen zuschlagen
    out: list[tuple[float, int]] = []
    end = times[-1] + 1 / SPK_FPS
    for i, (t, k) in enumerate(segs):
        nxt = segs[i + 1][0] if i + 1 < len(segs) else end
        if out and nxt - t < min_shot:
            continue
        if out and out[-1][1] == k:
            continue
        out.append((t, k))
    return out


def _mouth_motion(prev, cur, box, W, H) -> float:
    """Bewegung im Mundbereich minus Bewegung im Augenbereich (Kopfbewegung herausrechnen)."""
    import numpy as np
    x, y, w, h = box
    x0, x1 = int(x * W), int((x + w) * W)
    m0, m1 = int((y + h * 0.62) * H), int(min(1.0, y + h * 1.05) * H)
    e0, e1 = int((y + h * 0.2) * H), int((y + h * 0.45) * H)
    if x1 - x0 < 4 or m1 - m0 < 3 or e1 - e0 < 3:
        return 0.0
    d = np.abs(cur.astype(np.int16) - prev.astype(np.int16))
    return max(0.0, float(d[m0:m1, x0:x1].mean()) - float(d[e0:e1, x0:x1].mean()))


def fill_crop_path(src: Path, start: float = 0.0, length: float = 60.0) -> list[tuple[float, float]] | None:
    """[(start_s, crop_x)] für Layout 'fill'. Eine Person -> ein Eintrag; mehrere -> Schnitt auf den Sprecher."""
    try:
        import cv2
    except ImportError:
        return None
    with tempfile.TemporaryDirectory(prefix="sp_") as t:
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(start), "-t", str(length),
                        "-i", str(src), "-vf", f"fps={SPK_FPS},scale=960:-2", str(Path(t) / "s_%04d.jpg")],
                       check=False, timeout=300)
        imgs = sorted(Path(t).glob("s_*.jpg"))
        if not imgs:
            return None
        per = faces(imgs, detect_cv)
        gray = [cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2GRAY) for p in imgs]
    H, W = gray[0].shape
    tracks = _tracks(per)
    if len(tracks) <= 1:
        cx = crop_x_from_faces(per, W / H)
        return None if cx is None else [(0.0, cx)]
    win = (9 / 16) / (W / H)
    to_cx = lambda fx: round(min(1.0, max(0.0, (fx - win / 2) / (1 - win))), 3)
    activity, times = [], []
    last_box = [None] * len(tracks)
    for i in range(1, len(gray)):
        row = [0.0] * len(tracks)
        for b in per[i]:
            k = min(range(len(tracks)), key=lambda j: abs(tracks[j] - (b[0] + b[2] / 2)))
            if abs(tracks[k] - (b[0] + b[2] / 2)) <= 0.1:
                last_box[k] = b
        for k, b in enumerate(last_box):
            if b is not None:
                row[k] = _mouth_motion(gray[i - 1], gray[i], b, W, H)
        activity.append(row)
        times.append(i / SPK_FPS)
    segs = speaker_segments(activity, times)
    if not segs:
        return [(0.0, to_cx(tracks[0]))]
    return [(round(s, 2), to_cx(tracks[k])) for s, k in segs]


def crop_path_env(path) -> str:
    return ";".join(f"{s}:{x}" for s, x in path)
