#!/usr/bin/env python3
"""Cinematic GTA-6-Edit (Stil wie Fan-Edits: schnelle Schnitte, Blitz-/Wisch-Übergänge, leichter Zoom und
Kipp-Winkel, Film-Look, steigende Wanted-Sterne, Polizeilicht-Streifen, GTA-Text, End-Karte).

Material: eigene Auswahl aus öffentlichen Twitch-Aufzeichnungen (GTA-VI-Kapitel, Chat-Spitzen), nur
Gameplay-Mitte (9:16), kein fremder Edit. Ergebnis: output/edit_<streamer>_<zeit>.mp4 (1080x1920).

Umgebung: STREAMERS, HOURS, EDIT_SECONDS (20), SHOTS (10), END_CARD (VOLTA), EDIT_TEXTS ("A|B"),
MUSIC_URL (optionale MP3/M4A mit Nutzungsrecht; sonst Spielton), GAME (Grand Theft Auto VI).
"""
from __future__ import annotations
import json, os, re, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.getenv("CLIPFORGE_OUTPUT", "output"))
W, H, FPS = 1080, 1920, 30
FONT = ROOT / "config/fonts/Anton-Regular.ttf"
# Stream-Einblendungen (Spendenziel oben, Untertitel/Chat unten) abschneiden, dann 9:16-Mitte
CROP = "crop=iw:ih*0.76:0:ih*0.12"
TEXTS = ["WANTED", "NO WAY OUT", "VICE CITY", "TIME TO RUN", "LEONIDA", "NO MERCY"]


def run(args, timeout=600):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, args[:3])) + ": " + r.stderr[-400:])
    return r


def shot_lengths(total: float, n: int) -> list[float]:
    """Rhythmus wie im Beispiel: kurz-kurz-lang, zusammen genau 'total' Sekunden (auf Frames gerundet)."""
    pattern = [1.0, 1.5, 2.5]
    raw = [pattern[i % 3] for i in range(n)]
    k = total / sum(raw)
    out = [round(x * k * FPS) / FPS for x in raw]
    out[-1] = round((total - sum(out[:-1])) * FPS) / FPS
    return out


def stars_for(i: int, n: int) -> int:
    """Wanted-Level steigt über den Edit von 1 auf 5 Sterne."""
    return min(5, 1 + (i * 5) // max(1, n))


def loudest_window(path: Path, length: float) -> float:
    """Start der lautesten Stelle (Explosion, Schüsse, Schreie) – Action statt Ruhe."""
    w = loud_windows(path, length, 1)
    return w[0] if w else 0.0


def loud_windows(path: Path, length: float, count: int = 5) -> list[float]:
    """Startzeiten der 'count' lautesten, nicht überlappenden Fenster (lauteste zuerst)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
                        "aresample=8000,asetnsamples=800,astats=metadata=1:reset=1,"
                        "ametadata=print:key=lavfi.astats.Overall.RMS_level", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=180)
    times = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    levels = [float(x) if x not in ("-inf", "inf") else -120.0
              for x in re.findall(r"RMS_level=(-?inf|-?[\d.]+)", r.stderr)]
    vals = list(zip(times, levels))
    if len(vals) < 3:
        return [0.0]
    step = vals[1][0] - vals[0][0] or 0.1
    win = max(1, int(length / step))
    end_t = vals[-1][0]
    scored = sorted(((sum(v for _, v in vals[i:i + win]) / win, vals[i][0])
                     for i in range(0, max(1, len(vals) - win)) if vals[i][0] + length <= end_t - 0.2), reverse=True)
    out = []
    for _, t in scored:
        if all(abs(t - o) >= length for o in out):
            out.append(t)
        if len(out) >= count:
            break
    return out


def shot_ok(src: Path, start: float, dur: float) -> tuple[bool, str]:
    """Echtes Gameplay? Bewegung, Helligkeit, keine einfarbigen Flächen (Menü/Browser/Handy-App/Dashboard)."""
    import tempfile, gameplay_check as gc
    with tempfile.TemporaryDirectory(prefix="sh_") as t:
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.2f}", "-i", str(src),
                        "-t", f"{dur:.2f}", "-vf", f"fps={6 / dur:.3f},{CROP},scale=480:-2",
                        str(Path(t) / "f_%02d.png")], timeout=120)
        imgs = sorted(Path(t).glob("f_*.png"))
        if len(imgs) < 3:
            return False, "keine Bilder"
        m, b, fl = gc.motion(imgs), gc.brightness(imgs), gc.flat_share(imgs)
    if m < float(os.getenv("SHOT_MIN_MOTION", "4")):
        return False, f"kaum Bewegung {m:.1f}"
    if b < gc.MIN_BRIGHT:
        return False, f"zu dunkel {b:.0f}"
    if fl > gc.MAX_FLAT:
        return False, f"Menü/Browser ({fl:.2f} einfarbig)"
    return True, f"ok (Bewegung {m:.1f}, einfarbig {fl:.2f})"


def render_shot(src: Path, start: float, dur: float, i: int, dest: Path) -> None:
    """Ein Schnitt: 9:16-Mitte, langsamer Zoom, leicht gekippt, Film-Look, Blitz rein, Wisch-Unschärfe raus."""
    tilt = 0.022 if i % 2 else -0.022
    vf = (f"{CROP},scale=-2:{int(H * 1.12)}:flags=lanczos,"
          f"crop={int(W * 1.12)}:{int(H * 1.12)},"
          f"rotate={tilt}:fillcolor=black,"
          f"scale=w='{W}*(1.04+0.06*t/{dur:.3f})':h=-2:eval=frame:flags=bicubic,crop={W}:{H},"
          "eq=contrast=1.18:brightness=-0.04:saturation=1.12,"
          "colorbalance=rs=0.05:gs=0.0:bs=-0.05:rh=0.06:bh=-0.04:rm=0.02:bm=0.03,"
          "vignette=PI/4.2,noise=alls=7:allf=t,"
          f"fade=t=in:st=0:d=0.10:color=white,"
          f"boxblur=18:1:enable='gt(t,{max(0.0, dur - 0.12):.3f})',"
          f"fps={FPS},setsar=1,format=yuv420p,setpts=PTS-STARTPTS")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.2f}", "-i", str(src),
         "-t", f"{dur:.3f}", "-vf", vf,
         "-af", f"asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={max(0, dur - 0.08):.3f}:d=0.08",
         "-avoid_negative_ts", "make_zero",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-c:a", "aac", "-ar", "48000", "-ac", "2",
         "-b:a", "160k", str(dest)])


def frame_count(mp4: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_frames", "-of", "csv=p=0", str(mp4)], capture_output=True, text=True, timeout=60)
    try:
        return int(r.stdout.strip().split(",")[0])
    except ValueError:
        return 0


def shot_valid(mp4: Path, dur: float) -> bool:
    """Gerenderter Schnitt hat genug Bilder (Clip nicht vorzeitig zu Ende)?"""
    return mp4.exists() and frame_count(mp4) >= int(dur * FPS * 0.8)


def _font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.load_default()


def _star(d, cx: float, cy: float, r: float, fill):
    import math
    pts = []
    for k in range(10):
        ang = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    d.polygon(pts, fill=fill, outline=(0, 0, 0, 255))


def overlay_png(stars: int, text: str, police: int, path: Path) -> None:
    """Transparentes Overlay: Polizeilicht-Streifen oben, Wanted-Sterne rechts oben, optional GTA-Text."""
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    band = Image.new("RGBA", (W, 220), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    left, right = ((200, 20, 30, 150), (20, 60, 220, 150)) if police % 2 else ((20, 60, 220, 150), (200, 20, 30, 150))
    bd.rectangle([0, 0, W // 2, 70], fill=left)
    bd.rectangle([W // 2, 0, W, 70], fill=right)
    band = band.filter(ImageFilter.GaussianBlur(45))
    img.alpha_composite(band)
    d = ImageDraw.Draw(img)
    r = 34
    for k in range(5):  # immer 5 Plätze, gefüllt = Wanted-Level
        cx = W - 60 - (4 - k) * (2 * r + 10)
        _star(d, cx, 120, r, (255, 255, 255, 240) if k < stars else (255, 255, 255, 60))
    if text:
        f = _font(150)
        tw = d.textlength(text, font=f)
        while tw > W * 0.86 and f.size > 70:
            f = _font(f.size - 8); tw = d.textlength(text, font=f)
        x, y = (W - tw) // 2, int(H * 0.40)
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glow).text((x, y), text, font=f, fill=(255, 140, 30, 200))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(18)))
        d.text((x, y), text, font=f, fill=(255, 255, 255, 255), stroke_width=6, stroke_fill=(0, 0, 0, 255))
    img.save(path)


def end_card(name: str, dest: Path, dur: float = 1.4) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(img)
    for txt, size, y in (("MADE BY", 70, H * 0.44), (name.upper(), 170, H * 0.48)):
        f = _font(size)
        d.text(((W - d.textlength(txt, font=f)) // 2, int(y)), txt, font=f, fill=(255, 255, 255))
    png = dest.with_suffix(".png"); img.save(png)
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-i", str(png),
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{dur}", "-vf",
         f"fade=t=in:d=0.25,fps={FPS},setsar=1,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
         "-c:a", "aac", "-b:a", "160k", "-shortest", str(dest)])


def assemble(shots: list[Path], lens: list[float], texts: dict, end: Path, music: Path | None, dest: Path) -> None:
    """Overlay (Sterne, Polizeilicht, Text) wird in JEDEN Schnitt einzeln eingebrannt und jeder Schnitt auf
    genau seine Länge gebracht; danach concat-Filter (neu kodiert). So kann nichts aus dem Takt laufen."""
    work = dest.parent / (dest.stem + "_work"); work.mkdir(exist_ok=True)
    n, parts, kept, audio_src = len(shots), [], [], []
    for i, (shot, L) in enumerate(zip(shots, lens)):
        png = work / f"ov{i:02d}.png"
        overlay_png(stars_for(i, n), texts.get(i, ""), i, png)
        part = work / f"part{i:02d}.mp4"
        try:
            run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(shot), "-loop", "1", "-i", str(png),
                 "-filter_complex",
                 f"[0:v]setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H},setsar=1,tpad=stop_mode=clone:stop_duration=1[b];"
                 f"[b][1:v]overlay=0:0:format=auto,trim=duration={L:.3f},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[v]",
                 "-map", "[v]", "-an", "-t", f"{L:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
                 str(part)])
        except RuntimeError as exc:
            print("Schnitt ausgelassen:", shot.name, str(exc)[:120], flush=True); continue
        audio_src.append(shot)
        parts.append(part); kept.append(L)
    if len(parts) < 4:
        raise RuntimeError("zu wenige gültige Schnitte")
    parts.append(end); kept.append(1.4); audio_src.append(end)
    total = sum(kept)
    # Bild: concat-Filter nur für Video
    vin = []
    for p in parts:
        vin += ["-i", str(p)]
    k = len(parts)
    video = work / "video.mp4"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *vin, "-filter_complex",
         "".join(f"[{i}:v]setsar=1[s{i}];" for i in range(k)) + "".join(f"[s{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0[v]", "-map", "[v]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS), str(video)],
        timeout=900)
    # Ton: jedes Teil als WAV mit exakter Länge (fehlender Ton = Stille), dann aneinanderhängen
    wavs = []
    for i, (p, L) in enumerate(zip(audio_src, kept)):
        wav = work / f"a{i:02d}.wav"
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(p), "-vn",
                            "-af", f"aresample=48000,apad,atrim=duration={L:.3f}", "-ac", "2", "-ar", "48000",
                            "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True, timeout=120)
        if r.returncode or not wav.exists() or wav.stat().st_size < 1000:
            run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                 "anullsrc=r=48000:cl=stereo", "-t", f"{L:.3f}", "-c:a", "pcm_s16le", str(wav)])
        wavs.append(wav)
    (work / "a.txt").write_text("".join(f"file '{w.resolve()}'\n" for w in wavs))
    game = work / "game.wav"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i",
         str(work / "a.txt"), "-c", "copy", str(game)])
    inputs = ["-i", str(video), "-i", str(game)]
    if music:
        inputs += ["-i", str(music)]
        fc = (f"[2:a]atrim=0:{total:.2f},afade=t=out:st={total - 1.2:.2f}:d=1.2[m];"
              "[1:a]volume=0.25[g];[m][g]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        fc = "[1:a]anull[a]"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", fc,
         "-map", "0:v", "-map", "[a]", "-t", f"{total:.3f}", "-c:v", "copy",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)], timeout=300)


def find_moments(streamers: list[str], hours: int, want: int) -> list[tuple[dict, int]]:
    """Chat-Spitzen im GTA-VI-Kapitel der neuesten Aufzeichnungen (rundum verteilt über die Streamer)."""
    import vod_clips, chat_probe
    token = vod_clips.helix_token()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    game = os.getenv("GAME", "Grand Theft Auto VI")
    per = []
    for ch in streamers:
        try:
            vods = vod_clips.list_recent_vods(ch, token, cutoff, 2, "")
        except Exception as exc:
            print("VOD-Liste fehlgeschlagen", ch, exc, flush=True); continue
        for v in vods:
            chapters = chat_probe.game_chapters(v["id"], v["duration"])
            peaks = chat_probe.chat_peaks(v["id"], v["duration"], count=want)
            ok = [(v, int(o)) for o, _ in peaks if o > 600 and (chat_probe.in_game(chapters, int(o), game) is True
                  or (not chapters and "gta" in v["title"].lower()))]
            print(f"{ch} {v['id']}: {len(ok)} GTA-Momente", flush=True)
            if ok:
                per.append(ok); break
    out = []
    while len(out) < want and any(per):  # abwechselnd je Streamer
        for lst in per:
            if lst and len(out) < want:
                out.append(lst.pop(0))
    return out


def top_clips(days: int, want: int) -> list[dict]:
    """Meistgesehene Twitch-Clips der Kategorie GTA VI (offizielle Helix-API), EN/DE, neueste 'days' Tage."""
    import vod_clips
    token = vod_clips.helix_token()
    game = os.getenv("GAME", "Grand Theft Auto VI")
    g = vod_clips.helix_get("games", {"name": game}, token).get("data", [])
    if not g:
        raise RuntimeError("Spiel bei Twitch nicht gefunden: " + game)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = vod_clips.helix_get("clips", {"game_id": g[0]["id"], "started_at": since, "first": 100}, token).get("data", [])
    langs = {x.strip() for x in os.getenv("CLIP_LANGS", "en,de").split(",") if x.strip()}
    rows = [r for r in rows if (r.get("language") or "")[:2] in langs and float(r.get("duration") or 0) >= 8]
    rows.sort(key=lambda r: -int(r.get("view_count") or 0))
    print(f"{len(rows)} Top-Clips GTA VI ({days} Tage)", flush=True)
    return rows[:want]


def shot_safe(mp4: Path) -> tuple[bool, str]:
    """Nacktheits-Filter (NudeNet, wie bei allen Clips); ohne NudeNet nicht prüfbar -> unsicher."""
    try:
        import safety
        return safety.check(mp4)
    except Exception as exc:
        return False, f"nicht prüfbar ({str(exc)[:60]})"


def webcam_in_frame(src: Path) -> bool:
    """Liegt eine Streamer-Webcam in der 9:16-Bildmitte (x 0,36..0,64)? Dann taugt der Clip nicht."""
    try:
        import facecam
        box = facecam.find(src, 0.0, min(20.0, 60.0))
    except Exception:
        return False
    if not box:
        return False
    x0, x1 = box[0], box[0] + box[2]
    return x1 > 0.36 and x0 < 0.64


def shots_from_clips(lens: list[float], work: Path) -> tuple[list[Path], list[str]]:
    """Ein starker Schnitt pro Top-Clip (lauteste Gameplay-Stelle), bis genug Schnitte da sind."""
    clips = top_clips(int(os.getenv("CLIP_DAYS", "7")), len(lens) * 4)
    shots, used = [], []
    for k, c in enumerate(clips):
        if len(shots) >= len(lens):
            break
        dest_src = work / f"clip{k:02d}.mp4"
        try:
            run(["yt-dlp", "--no-playlist", "--ignore-config", "--no-progress", "--no-warnings",
                 "-f", "best[height<=1080]/best", "-o", str(dest_src), c["url"]], timeout=240)
        except Exception as exc:
            print("Clip-Download fehlgeschlagen:", c["url"], str(exc)[:160], flush=True); continue
        if webcam_in_frame(dest_src):
            print(f"CLIP {c['broadcaster_name']}: Webcam in der Bildmitte – übersprungen", flush=True); continue
        for t in loud_windows(dest_src, 2.5, 3):
            L = lens[len(shots)]
            ok, why = shot_ok(dest_src, t, L)
            print(f"SHOT {c['broadcaster_name']} ({c['view_count']} Views) +{t:.1f}s: {why}", flush=True)
            if ok:
                dest = work / f"shot{len(shots):02d}.mp4"
                try:
                    render_shot(dest_src, t, L, len(shots), dest)
                except RuntimeError as exc:
                    print("SHOT Render-Fehler:", str(exc)[:120], flush=True); continue
                if not shot_valid(dest, L):
                    print(f"SHOT {c['broadcaster_name']}: Clip zu kurz an dieser Stelle", flush=True)
                    dest.unlink(missing_ok=True); continue
                safe, why_s = shot_safe(dest)
                if not safe:
                    print(f"SHOT {c['broadcaster_name']}: Nacktheits-Filter – {why_s}", flush=True)
                    dest.unlink(missing_ok=True); continue
                shots.append(dest); used.append(f"{c['broadcaster_name']}: {c['url']}")
                break
    return shots, used


def shots_from_files(files: list[Path], lens: list[float], work: Path) -> list[Path]:
    """Eigenes Material (SOURCE): die lautesten, bewegtesten Stellen aller Dateien, in Zeitfolge geschnitten."""
    cands = []
    for f in files:
        for t in loud_windows(f, 2.5, len(lens) * 3):
            cands.append((f, t))
    shots = []
    picked = []
    for f, t in cands:  # lauteste zuerst prüfen
        if len(picked) >= len(lens):
            break
        ok, why = shot_ok(f, t, 2.0)
        print(f"SHOT {f.name}+{t:.1f}s: {why}", flush=True)
        if ok:
            picked.append((f, t))
    picked.sort(key=lambda x: (files.index(x[0]), x[1]))  # Reihenfolge wie im Material
    for i, (f, t) in enumerate(picked):
        dest = work / f"shot{i:02d}.mp4"
        render_shot(f, t, lens[i], i, dest)
        shots.append(dest)
    return shots


def main() -> int:
    import vod_clips
    OUT.mkdir(parents=True, exist_ok=True)
    if os.getenv("SOURCE"):  # eigenes Material (z. B. eigene GTA-6-Aufnahme am Mac)
        files = [Path(x.strip()).expanduser() for x in os.environ["SOURCE"].split(",") if x.strip()]
        files = [f for f in files if f.is_file()]
        if not files:
            print("SOURCE: keine Datei gefunden.", flush=True)
            return 2
        n = int(os.getenv("SHOTS", "10"))
        lens = shot_lengths(float(os.getenv("EDIT_SECONDS", "20")), n)
        work = OUT / "edit_work"; work.mkdir(exist_ok=True)
        shots = shots_from_files(files, lens, work)
        if len(shots) < 4:
            print("Zu wenige gute Stellen im Material – kein Edit.", flush=True)
            return 2
        lens = lens[:len(shots)]
        texts_all = [t.strip().upper() for t in os.getenv("EDIT_TEXTS", "").split("|") if t.strip()] or TEXTS
        texts = {len(shots) // 3: texts_all[0], (2 * len(shots)) // 3: texts_all[1 % len(texts_all)]}
        end = work / "end.mp4"; end_card(os.getenv("END_CARD", "VOLTA"), end)
        music = Path(os.environ["MUSIC_FILE"]).expanduser() if os.getenv("MUSIC_FILE") else None
        dest = OUT / f"edit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
        assemble(shots, lens, texts, end, music, dest)
        print("EDIT_OK", dest, flush=True)
        return 0
    total = float(os.getenv("EDIT_SECONDS", "20"))
    n = int(os.getenv("SHOTS", "10"))
    if os.getenv("EDIT_SOURCE", "clips") == "clips":  # Standard: meistgesehene GTA-VI-Clips der Woche
        lens = shot_lengths(total, n)
        work = OUT / "edit_work"; work.mkdir(exist_ok=True)
        shots, used = shots_from_clips(lens, work)
        if len(shots) < 6:
            print(f"Nur {len(shots)} gute Schnitte – kein Edit.", flush=True)
            return 2
        lens = lens[:len(shots)]
        texts_all = [t.strip().upper() for t in os.getenv("EDIT_TEXTS", "").split("|") if t.strip()] or TEXTS
        seed = int(datetime.now().strftime("%j"))
        texts = {len(shots) // 3: texts_all[seed % len(texts_all)], (2 * len(shots)) // 3: texts_all[(seed + 1) % len(texts_all)]}
        end = work / "end.mp4"; end_card(os.getenv("END_CARD", "VOLTA"), end)
        music = None
        if os.getenv("MUSIC_URL"):
            music = work / "music.audio"
            run(["curl", "-sfL", "--max-time", "120", "-o", str(music), os.environ["MUSIC_URL"]])
        dest = OUT / f"edit_gta6_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.mp4"
        assemble(shots, lens, texts, end, music, dest)
        print("EDIT_OK", dest.name, flush=True)
        print("QUELLEN:", " | ".join(used), flush=True)
        rep = {"clips": [{"file": dest.name, "streamer": "gta6", "score": 10, "quality": 10, "campaign": "",
                          "hook": "GTA 6 edit", "kind": "edit", "vod_link": " | ".join(used)}]}
        (OUT / "vod_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0
    streamers = [s.strip().lower() for s in os.getenv("STREAMERS", "kaicenat,xqc,hasanabi,jynxzi,ohnepixel").split(",") if s.strip()]
    moments = find_moments(streamers, int(os.getenv("HOURS", "168")), n * 2)
    if len(moments) < 4:
        print("Zu wenige GTA-VI-Momente gefunden – kein Edit.", flush=True)
        return 2
    lens = shot_lengths(total, n)
    work = OUT / "edit_work"; work.mkdir(exist_ok=True)
    shots, used = [], 0
    for k, (vod, sec) in enumerate(moments):
        if len(shots) >= n:
            break
        L = lens[len(shots)]
        try:
            src = vod_clips.vod_section(vod, max(0, sec - 25), sec + 10, work, f"src{k:02d}", high_quality=True)
            took = 0
            for start in loud_windows(src, 2.5, 6):  # lauteste Stellen zuerst, bis zu 2 gute Schnitte je Moment
                if len(shots) >= n or took >= 2:
                    break
                Lc = lens[len(shots)]
                ok, why = shot_ok(src, start, Lc)
                print(f"SHOT {vod['channel']} {sec}+{start:.1f}s: {why}", flush=True)
                if not ok:
                    continue
                dest = work / f"shot{len(shots):02d}.mp4"
                render_shot(src, start, Lc, len(shots), dest)
                shots.append(dest); took += 1
            used += 1 if took else 0
        except Exception as exc:
            print("Moment übersprungen:", vod["channel"], sec, exc, flush=True)
    if len(shots) < n:
        lens = lens[:len(shots)]
    if len(shots) < 4:
        print("Zu wenige Schnitte – kein Edit.", flush=True)
        return 2
    texts_all = [t.strip().upper() for t in os.getenv("EDIT_TEXTS", "").split("|") if t.strip()] or TEXTS
    seed = int(datetime.now().strftime("%j"))
    texts = {len(shots) // 3: texts_all[seed % len(texts_all)], (2 * len(shots)) // 3: texts_all[(seed + 1) % len(texts_all)]}
    end = work / "end.mp4"; end_card(os.getenv("END_CARD", "VOLTA"), end)
    music = None
    if os.getenv("MUSIC_URL"):
        music = work / "music.audio"
        run(["curl", "-sfL", "--max-time", "120", "-o", str(music), os.environ["MUSIC_URL"]])
    main_ch = moments[0][0]["channel"]
    dest = OUT / f"edit_{main_ch}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.mp4"
    assemble(shots, lens, texts, end, music, dest)
    info = json.loads(run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
                           "-of", "json", str(dest)]).stdout)
    v = next(x for x in info["streams"] if x["codec_type"] == "video")
    if (v["width"], v["height"]) != (W, H):
        raise RuntimeError("Edit-Prüfung fehlgeschlagen: " + json.dumps(info))
    print("EDIT_OK", dest.name, json.dumps(info), flush=True)
    rep = {"clips": [{"file": dest.name, "streamer": main_ch, "score": 10, "quality": 10, "campaign": "",
                      "hook": "GTA 6 edit", "kind": "edit",
                      "vod_link": ", ".join(sorted({m[0]["url"] for m in moments[:used]}))}]}
    (OUT / "vod_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
