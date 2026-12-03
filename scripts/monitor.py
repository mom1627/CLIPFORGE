#!/usr/bin/env python3
"""CLIPFORGE Monitor: watches approved public Twitch streams for up to MONITOR_MINUTES,
records continuously in short segments, detects loud/exciting moments (audio spikes versus
a rolling baseline) WHILE the stream is live, renders each as a vertical 9:16 MP4 and
publishes it as a GitHub Release asset (downloadable on the iPhone).

Only Streamlink (public streams) + FFmpeg. No Twitch clip API, no private streams.
"""
from __future__ import annotations
import array, json, os, shutil, statistics, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_capture as lc
import post_best
import captions  # reuse channel allowlist, availability check, game check, renderer

SEG = 30  # seconds per recorded segment


def env_f(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


class Detector:
    """Per-second loudness (dB) -> highlight end-times. Pure logic, unit-testable."""
    def __init__(self, spike_db=7.0, floor_db=-38.0, window=8, min_gap=120, baseline_s=300, warmup=60):
        self.db, self.spike, self.floor, self.w = [], spike_db, floor_db, window
        self.gap, self.base_s, self.warm, self.last = min_gap, baseline_s, warmup, -10**9
        self.strength = {}  # Treffer-Sekunde -> dB über dem normalen Pegel (für "beste Clips")

    def feed(self, values):
        """Append per-second dB values; return list of window-end seconds that are highlights."""
        hits = []
        for v in values:
            self.db.append(v)
            n = len(self.db)
            if n < self.warm or n < self.w:
                continue
            base = statistics.median(self.db[max(0, n - self.base_s - self.w):n - self.w])
            mean = sum(self.db[n - self.w:n]) / self.w
            if mean > base + self.spike and mean > self.floor and n - self.last >= self.gap:
                # extend to the loudest point of this burst: wait until it stops rising
                self.last = n
                self.strength[n] = round(mean - base, 2)
                hits.append(n)
        return hits


def per_second_db(path: Path) -> list[float]:
    """RMS dB for each second of a segment, via 8 kHz mono PCM piped from FFmpeg."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn",
                        "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, timeout=60)
    a = array.array("h"); a.frombytes(p.stdout[: len(p.stdout) // 2 * 2])
    out = []
    for i in range(0, len(a) - 7999, 8000):
        chunk = a[i:i + 8000]
        rms = (sum(x * x for x in chunk) / len(chunk)) ** 0.5
        out.append(20 * __import__("math").log10(max(rms, 1.0) / 32768))
    return out


KICK_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
KICK_URLS: dict = {}  # Kick-Kanal -> aktueller HLS-Link (playback_url) des Livestreams


def kick_channels() -> list[str]:
    """Kick-Streamer (z. B. TJR) – der Agent prüft sie zusätzlich zu Twitch."""
    return [c.strip().lower() for c in os.getenv("KICK_CHANNELS", "tjr").split(",") if c.strip()]


def kick_live(slugs: list[str]) -> dict:
    """Wer davon ist gerade auf Kick live? -> {kanal: {viewers, game, kick: True}} (offizielle Kick-Web-API)."""
    import urllib.request
    out = {}
    for slug in slugs:
        try:
            req = urllib.request.Request(f"https://kick.com/api/v2/channels/{slug}",
                                         headers={"User-Agent": KICK_UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.load(r)
        except Exception as exc:  # Kick nicht erreichbar: Twitch läuft normal weiter
            print(f"Kick {slug}: nicht abrufbar ({exc})", flush=True)
            continue
        ls = d.get("livestream") or {}
        url = d.get("playback_url") or ""
        if ls and ls.get("is_live", True) and url:
            cats = ls.get("categories") or []
            game = (cats[0].get("name") if cats and isinstance(cats[0], dict) else "") or "Just Chatting"
            out[slug] = {"viewers": int(ls.get("viewer_count") or 0), "game": game, "kick": True}
            KICK_URLS[slug] = url
    return out


def start_recorder(channel: str, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    if channel in KICK_URLS:  # Kick: HLS-Livestream direkt mit FFmpeg mitschneiden
        ff = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-user_agent", KICK_UA,
                               "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
                               "-i", KICK_URLS[channel], "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
                               "-f", "segment", "-segment_time", str(SEG), "-reset_timestamps", "1",
                               str(folder / "seg_%05d.ts")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return ff, ff
    src = subprocess.Popen(["streamlink", "--stdout", "--retry-open", "1", "--twitch-disable-ads",
                            f"https://www.twitch.tv/{channel}", "best"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    ff = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", "pipe:0",
                           "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-f", "segment",
                           "-segment_time", str(SEG), "-reset_timestamps", "1",
                           str(folder / "seg_%05d.ts")],
                          stdin=src.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    src.stdout.close()
    return src, ff


def stop(*procs):
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(timeout=8)
        except subprocess.TimeoutExpired:
            p.kill()


CLIP_LEN = 60  # Clips sind immer genau 60 s lang


def clip_range(end_s: int, pre: int):
    """Genau CLIP_LEN Sekunden: 'pre' s vor Beginn des Highlight-Fensters, Rest danach."""
    start = max(0, end_s - int(env_f("WINDOW_SECONDS", 8)) - pre)
    return start, start + CLIP_LEN


def clip_offset(dur: float, off: float):
    """Start im zusammengefuegten Material, damit der Clip immer volle CLIP_LEN Sekunden hat.
    Fehlt hinten Material (Luecke), wird der Start nach vorn verschoben; reicht es gar nicht: None."""
    if dur < CLIP_LEN - 0.5:
        return None
    return float(min(off, max(0.0, dur - CLIP_LEN)))


def build_clip(folder: Path, end_s: int, pre: int, post: int, dest_dir: Path, channel: str,
               cam_box: list | None = None, fit: str | None = None, irl: bool = False):
    """Cut exactly 60 s from consecutive segments and render 9:16."""
    start_abs, stop_abs = clip_range(end_s, pre)
    first, last = start_abs // SEG, (stop_abs - 1) // SEG
    segs = [folder / f"seg_{i:05d}.ts" for i in range(first, last + 1)]
    if not all(s.exists() for s in segs):
        return None
    # Vorheriges Material mitnehmen (falls noch im Puffer), damit bei einer Luecke hinten
    # der Start nach vorn rutschen kann und der Clip trotzdem volle 60 s hat.
    for _ in range(CLIP_LEN // SEG):
        prev = folder / f"seg_{first - 1:05d}.ts"
        if first == 0 or not prev.exists():
            break
        first -= 1
        segs.insert(0, prev)
    lst = folder / "concat.txt"
    lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segs))
    joined = folder / f"joined_{end_s}.ts"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", str(lst), "-c", "copy", str(joined)], capture_output=True, text=True, timeout=120)
    if r.returncode:
        return None
    dur = lc.probe_duration(joined)
    off = start_abs - first * SEG
    off = clip_offset(dur, off)
    if off is None:  # Aufnahme zu kurz/Luecke -> kein Clip statt kuerzerem Clip
        joined.unlink(missing_ok=True)
        return None
    length = CLIP_LEN
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest = dest_dir / f"clipforge_{channel}_{stamp}.mp4"
    if irl:  # IRL: keine Webcam-Box, ganzes Bild als Hochformat
        try:  # Ausschnitt auf den Streamer schieben (sonst nur halb im Bild)
            import facecam
            path = facecam.fill_crop_path(joined, float(off), length)
            os.environ["CROP_X"] = str(path[0][1] if path else 0.5)
            os.environ["CROP_PATH"] = facecam.crop_path_env(path) if path and len(path) > 1 else ""
        except Exception:
            os.environ["CROP_X"] = "0.5"; os.environ["CROP_PATH"] = ""
        lc.render_vertical(joined, dest, float(off), length, off + length + 5, fit="fill")
        joined.unlink(missing_ok=True)
        return dest
    cams = json.loads(Path(__file__).resolve().parent.parent.joinpath('config/cams.json').read_text())
    box = cam_box
    if box is None:  # live zuerst automatisch suchen (Stream-Layouts ändern sich), gespeicherte Box nur als Ersatz
        import facecam
        box = facecam.find(joined, float(off), length) or cams.get(channel)
        print("FACECAM", channel, box, flush=True)
    if box is None and os.getenv("REQUIRE_FACECAM", "0") == "1":
        print("Keine Webcam gefunden – kein Clip", channel, flush=True)
        joined.unlink(missing_ok=True)
        return None
    box = box or cams['default']
    lc.render_vertical(joined, dest, float(off), length, off + length + 5, cam_box=box, fit=fit)
    joined.unlink(missing_ok=True)
    return dest


def write_report(out: Path, report: dict) -> None:
    (out / "monitor_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))


def publish(mp4: Path) -> bool:
    repo, tag = os.getenv("GITHUB_REPOSITORY", ""), os.getenv("RELEASE_TAG", "clips")
    if not repo or not shutil.which("gh"):
        return False
    r = subprocess.run(["gh", "release", "upload", tag, str(mp4), "--clobber", "-R", repo],
                       capture_output=True, text=True, timeout=180)
    if r.returncode:
        print("Release-Upload fehlgeschlagen:", r.stderr[-300:], file=sys.stderr)
    return r.returncode == 0


GTA = "grand theft auto vi"
# Kategorien ohne Spiel: die Kamera IST das Bild -> Vollbild-Hochformat statt Webcam oben / Gameplay unten
IRL = {"irl", "travel & outdoors", "food & drink", "sports", "music", "talk shows & podcasts",
       "special events", "art", "makers & crafting", "asmr", "fitness & health"}


def is_irl(game: str | None) -> bool:
    return (game or "").strip().lower() in IRL


def campaign_for(channel: str, game: str | None, mode: str) -> str:
    """CAMPAIGN=auto: Lacy -> lacy (eigene Kampagne, kein Logo); andere Streamer in GTA VI -> clipup (Logo);
    sonst keine Kampagne. Feste Kampagne (z. B. clipup) bleibt fest."""
    if mode != "auto":
        return mode
    ch = channel.lower()
    import campaign
    if ch == "lacy" and campaign.is_active("lacy"):
        return "lacy"  # nur solange die Lacy-Kampagne läuft (beendet am 02.12.2026)
    if ch != "clipup" and campaign.is_active(ch) and not campaign.raw(ch).get("game"):
        return ch  # Creator mit eigener laufender Kampagne (z. B. TJR auf Kick) -> deren Hashtags/Regeln
    if (game or "").strip().lower() == GTA and campaign.is_active("clipup"):
        return "clipup"  # nur solange die ClipUp-Kampagne läuft (beendet am 29.11.2026)
    return ""


def game_ok(game: str | None, allowed: list[str]) -> bool:
    """Wie lc.game_allowed, aber bei festem Spiel (STRICT_GAME) zählt unbekannt (None) als NEIN."""
    if os.getenv("STRICT_GAME", "").strip() and not game:
        return False
    return lc.game_allowed(game, allowed)


def still_in_game(channel: str, allowed: list[str], free: set | None = None) -> bool:
    """Direkt vor dem Schnitt: spielt der Streamer noch das erlaubte Spiel? (Kategorie-Wechsel abfangen)"""
    if channel in (free or set()) or channel in KICK_URLS:
        return True
    info = lc.live_streams([channel])
    if info is None:  # API nicht erreichbar: nur ohne festes Spiel weitermachen
        return not os.getenv("STRICT_GAME", "").strip()
    v = info.get(channel)
    return bool(v) and game_ok(v.get("game") or None, allowed)


def quality_ok(mp4: Path, irl: bool = False) -> tuple[bool, str]:
    """Pflicht-Prüfungen am fertigen Clip: Gameplay unten, Streamer oben in der Webcam, keine Nacktheit.
    IRL (Vollbild): nur Nacktheits-Filter – dort gibt es kein Gameplay und keine Webcam-Box."""
    if os.getenv("GAMEPLAY_CHECK", "1") == "1" and not irl:
        import gameplay_check
        ok, why = gameplay_check.full_check(mp4)
        if not ok:
            return False, why
    if os.getenv("NSFW_CHECK", "1") == "1":
        try:
            import safety
            ok, why = safety.check(mp4)
            if not ok:
                return False, "Nacktheits-Filter: " + why
        except ImportError:
            pass
    return True, "ok"


_last_vod = [0.0]


def kick_vod_search(now: float) -> bool:
    """Alle VOD_EVERY_MIN Minuten die Suche in alten GTA-Streams starten (auto-campaigns.yml).
    GitHubs Zeitplan lässt Läufe oft aus – der 24/7-Monitor läuft dagegen sicher."""
    every = env_f("VOD_EVERY_MIN", 180) * 60
    if every <= 0 or now - _last_vod[0] < every or os.getenv("GITHUB_ACTIONS") != "true" or not shutil.which("gh"):
        return False
    _last_vod[0] = now
    r = subprocess.run(["gh", "workflow", "run", "auto-campaigns.yml", "-R", os.getenv("GITHUB_REPOSITORY", ""),
                        "--ref", os.getenv("GITHUB_REF_NAME", "main")], capture_output=True, text=True, timeout=60)
    print("Suche in alten Streams gestartet" if r.returncode == 0 else "VOD-Start fehlgeschlagen: " + r.stderr[-200:], flush=True)
    return r.returncode == 0


def free_channels(channels: list[str]) -> set:
    """Creator mit eigener aktiver Kampagne OHNE Spiel-Pflicht (z. B. Lacy-Pool): jedes Spiel/IRL erlaubt."""
    import campaign
    return {c for c in channels if campaign.is_active(c) and not campaign.raw(c).get("game")}


def pick_live(live: dict, allowed: list[str], last_seen: dict, now: float, cooldown: float,
              free: set | None = None) -> str | None:
    """Bester Live-Streamer: meiste Zuschauer, passendes Spiel; wer gerade dran war, pausiert 'cooldown'
    Sekunden, damit nacheinander alle Live-Streamer bewertet werden (außer es ist sonst keiner live)."""
    prio = {c.strip().lower() for c in os.getenv("PRIORITY_CHANNELS", "kaicenat,ishowspeed,xqc,jynxzi,ohnepixel,trymacs").split(",") if c.strip()}
    # Bevorzugte Streamer (laut TikTok-Auswertung die meisten Aufrufe) zählen dreifach
    ok = [(v["viewers"] * (3 if c in prio else 1), c) for c, v in live.items()
          if c in (free or set()) or game_ok(v.get("game") or None, allowed)]
    if not ok:
        return None
    fresh = [x for x in ok if now - last_seen.get(x[1], 0) >= cooldown]
    return max(fresh or ok)[1]


def main() -> int:
    out = Path(os.getenv("CLIPFORGE_OUTPUT", "output")); out.mkdir(parents=True, exist_ok=True)
    budget = time.time() + env_f("MONITOR_MINUTES", 330) * 60
    session_s = env_f("SESSION_MINUTES", 40) * 60
    cooldown = env_f("COOLDOWN_MINUTES", 60) * 60
    pre, post = int(env_f("PRE_SECONDS", 38)), 0
    max_clips = int(env_f("MAX_CLIPS", 12))
    allowed = [g.strip().lower() for g in os.getenv("ALLOWED_GAMES", "*").split(",") if g.strip()]
    strict = os.getenv("STRICT_GAME", "").strip().lower()
    if strict:  # nur dieses Spiel (z. B. GTA VI) – kein Just Chatting/IRL/anderes Spiel
        allowed = [strict]
    import campaign
    mode = os.getenv("CAMPAIGN", "").strip().lower()
    if mode == "auto":
        channels = list(dict.fromkeys(lc.channels() + ["lacy"]))
        try:
            os.environ["CAMPAIGN"] = "clipup"
            channels = list(dict.fromkeys(channels + [str(c).lower() for c in campaign.raw("clipup").get("channels", [])]))
        finally:
            os.environ["CAMPAIGN"] = "auto"
    else:
        if campaign.game():  # aktive Kampagne verlangt ein bestimmtes Spiel (z. B. GTA VI)
            allowed = [campaign.game().lower()]
        camp = campaign.channels()  # Kampagnen-Creator zuerst (bei Kampagne mit festen Creatorn nur diese)
        channels = [c for c in (camp or lc.channels()) if c not in campaign.excluded()]
    free = free_channels(channels) | set(kick_channels())  # Kick-Streamer (TJR): jede Kategorie
    print("Überwache:", ", ".join(channels), "| jedes Spiel:", ", ".join(sorted(free)) or "-", flush=True)
    last_seen: dict = {}
    report = {"started": datetime.now(timezone.utc).isoformat(), "sessions": [], "clips": []}
    clips = 0
    while time.time() < budget and clips < max_clips:
        kick_vod_search(time.time())
        live, game = None, None
        info = lc.live_streams(channels)
        kick = kick_live(kick_channels())
        if kick:
            info = {**(info or {}), **kick}
        if info is not None:
            print("Live jetzt:", ", ".join(f"{c} ({v['viewers']}, {v['game']})" for c, v in
                                         sorted(info.items(), key=lambda x: -x[1]["viewers"])) or "keiner", flush=True)
            live = pick_live(info, allowed, last_seen, time.time(), cooldown, free)
            game = info[live]["game"] if live else None
        else:
            for c in channels:
                if lc.available(c):
                    g = lc.twitch_game(c)
                    if not game_ok(g, allowed):
                        continue
                    live, game = c, g; break
        if live and live not in kick and not lc.available(live):  # Helix sagt live, Stream aber nicht abrufbar -> nächsten nehmen
            last_seen[live] = time.time(); live = None
        if not live:
            print("Kein freigegebener Streamer live/passend. Warte 60 s.", flush=True)
            time.sleep(60); continue
        camp_name = campaign_for(live, game, mode)
        os.environ["CAMPAIGN"] = camp_name
        last_seen[live] = time.time()
        session_end = min(budget, time.time() + session_s)
        print(f"Live: {live} ({game}). Kampagne: {camp_name or '-'}. Starte Überwachung.", flush=True)
        folder = out / f"rec_{live}"
        if folder.exists():
            shutil.rmtree(folder)
        src, ff = start_recorder(live, folder)
        det, done, pending, session = Detector(spike_db=env_f("SPIKE_DB", 7), min_gap=int(env_f("MIN_GAP", 120))), 0, [], {"channel": live, "clips": 0}
        try:
            while time.time() < session_end and clips < max_clips:
                time.sleep(5)
                kick_vod_search(time.time())
                if ff.poll() is not None:
                    print("Stream beendet/Aufnahme gestoppt.", flush=True); break
                segs = sorted(folder.glob("seg_*.ts"))
                complete = segs[:-1]  # newest file is still being written
                while done < len(complete):
                    vals = per_second_db(complete[done]); done += 1
                    for end in det.feed(vals):
                        pending.append(end)
                        print(f"Highlight erkannt bei {end}s.", flush=True)
                recorded = done * SEG
                for end in list(pending):
                    if recorded >= clip_range(end, pre)[1]:
                        pending.remove(end)
                        if not still_in_game(live, allowed, free):
                            print(f"{live} spielt nicht mehr {strict or 'ein erlaubtes Spiel'} – kein Clip, Wechsel.", flush=True)
                            session_end = 0
                            break
                        irl = is_irl(game) or live in kick  # Kick (TJR, Trading): Vollbild, keine Gameplay-Prüfung
                        mp4 = build_clip(folder, end, pre, post, out, live, irl=irl)
                        if mp4:
                            if os.getenv("CAPTIONS", "1") == "1":
                                captions.LAST_WORDS, captions.LAST_HOOK = [], ""
                                mp4 = captions.add_captions(mp4, live, str(end), split=not irl)
                                fun = captions.reaction_score(captions.LAST_WORDS)
                                if fun < float(os.getenv("MIN_FUN", "1.8")):
                                    print(f"Zu langweilig (Reaktion {fun}) – kein Clip: {mp4.name}", flush=True)
                                    mp4.unlink(missing_ok=True)
                                    continue
                            else:
                                fun = 0.0
                            good, why = quality_ok(mp4, irl=irl)
                            print(f"PRÜFUNG {mp4.name}: {why}", flush=True)
                            if not good:
                                mp4.unlink(missing_ok=True)
                                continue
                            clips += 1; session["clips"] += 1
                            ok = publish(mp4)
                            report["clips"].append({"file": mp4.name, "channel": live, "second": end,
                                                    "score": det.strength.get(end, 0.0),
                                                    "bytes": mp4.stat().st_size, "published": ok, "posted": "",
                                                    "campaign": camp_name, "hook": captions.LAST_HOOK,
                                                    "quality": fun, "game": game or ""})
                            if os.getenv("POST_MODE", "end") == "now":
                                status = post_best.post_now(report["clips"][-1], out, report)
                                print(f"Sofort-Post {mp4.name}: {status}", flush=True)
                            write_report(out, report)  # laufend, damit "Beste Clips posten" auch nach Abbruch arbeitet
                            print(f"MP4 fertig: {mp4.name} (veröffentlicht={ok})", flush=True)
                            if ok:  # sofort in der Handy-App zeigen, nicht erst am Ende des Laufs
                                import app_sync
                                try:
                                    app_sync.sync()
                                except Exception as exc:  # App-Liste darf den Monitor nie stoppen
                                    print("App-Aktualisierung fehlgeschlagen:", exc, flush=True)
                for old in segs[:max(0, done - 12)]:  # rolling buffer ~6 min
                    old.unlink(missing_ok=True)
        finally:
            stop(ff, src)
            shutil.rmtree(folder, ignore_errors=True)
        report["sessions"].append(session)
        if mode == "auto":
            os.environ["CAMPAIGN"] = "auto"
        time.sleep(20)
    report["finished"] = datetime.now(timezone.utc).isoformat()
    write_report(out, report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
