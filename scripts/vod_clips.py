#!/usr/bin/env python3
"""CLIPFORGE VOD batch. Reuses the live monitor's detector, renderer and captions.

Only public VOD archives of allowlisted channels. Does not bypass subscriber,
deleted or access-restricted recordings. Bounded sampling is explicitly reported.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import captions
import live_capture as lc
import chat_probe
import monitor

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.getenv("CLIPFORGE_OUTPUT", "output"))
RELEASE = os.getenv("RELEASE_TAG", "clips")


def bounded_int(key: str, default: int, low: int, high: int) -> int:
    try:
        n = int(os.getenv(key, str(default)))
    except ValueError:
        n = default
    return max(low, min(n, high))


def stamp_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_error(text: str) -> str:
    # Preserve the actionable error without leaking signed CDN URLs or tokens.
    value = (text or "").splitlines()
    value = value[-1] if value else "unbekannter Fehler"
    value = re.sub(r"https?://\S+", "[URL]", value)
    value = re.sub(r"(?i)(authorization|client_secret|access_token|refresh_token|token)\s*[:=]\s*\S+",
                   r"\1=[geschuetzt]", value)
    return value[:350]


def cmd(args: list[str], *, timeout: int = 180, check: bool = True) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Zeitlimit bei " + args[0]) from exc
    if result.returncode and check:
        raise RuntimeError(f"{args[0]} Exit {result.returncode}: {clean_error(result.stderr)}")
    return result


def allowed_channels(requested: str) -> list[str]:
    import campaign
    camp = campaign.channels()  # Kampagnen-Creator sind durch die Kampagne freigegeben
    try:
        approved = lc.channels()
    except RuntimeError:
        if not camp:
            raise
        approved = []
    approved = [c for c in camp + [c for c in approved if c not in camp] if c not in campaign.excluded()]
    if not requested.strip():
        return [c for c in camp if c not in campaign.excluded()] or approved
    names = []
    for raw in requested.split(","):
        name = raw.strip().lower().lstrip("@")
        if not re.fullmatch(r"[a-z0-9_]{3,25}", name):
            raise ValueError("Ungueltiger angeforderter Streamer: " + repr(name))
        if name not in approved:
            raise PermissionError("Streamer nicht in APPROVED_CHANNELS: " + name)
        if name not in names:
            names.append(name)
    return names


def seconds_from_duration(value: str) -> int:
    parts = re.findall(r"(\d+)([hms])", value or "")
    if not parts:
        return 0
    return sum(int(n) * {"h": 3600, "m": 60, "s": 1}[unit] for n, unit in parts)


def utc_time(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)


def helix_token() -> str:
    client = os.getenv("TWITCH_CLIENT_ID", "").strip()
    secret = os.getenv("TWITCH_CLIENT_SECRET", "").strip()
    if not client or not secret:
        raise RuntimeError("TWITCH_CLIENT_ID und TWITCH_CLIENT_SECRET fehlen als GitHub-Secrets")
    data = urllib.parse.urlencode({"client_id": client, "client_secret": secret,
                                   "grant_type": "client_credentials"}).encode()
    req = urllib.request.Request("https://id.twitch.tv/oauth2/token", data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError("Twitch OAuth HTTP " + str(exc.code)) from None
    if not payload.get("access_token"):
        raise RuntimeError("Twitch hat kein OAuth-Zugriffstoken geliefert")
    return payload["access_token"]


def helix_get(endpoint: str, params: dict, token: str) -> dict:
    query = urllib.parse.urlencode(params)
    url = "https://api.twitch.tv/helix/" + endpoint + "?" + query
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token,
        "Client-Id": os.environ["TWITCH_CLIENT_ID"]
    })
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Twitch Helix {endpoint} HTTP {exc.code}") from None


def list_recent_vods(channel: str, token: str, cutoff: datetime, limit: int,
                     title_filter: str) -> list[dict]:
    users = helix_get("users", {"login": channel}, token).get("data", [])
    if not users:
        raise RuntimeError("Streamer-Konto bei Twitch nicht gefunden")
    result = helix_get("videos", {"user_id": users[0]["id"], "type": "archive",
                                  "sort": "time", "first": 30}, token)
    vods = []
    for row in result.get("data", []):
        try:
            started = utc_time(row["created_at"])
            duration = seconds_from_duration(row.get("duration", ""))
            ended = started + timedelta(seconds=duration)
            title = row.get("title", "")
            vod_id = str(row["id"])
            if not vod_id.isdecimal() or duration < 61:
                continue
            if ended < cutoff:
                continue
            if title_filter and title_filter.lower() not in title.lower():
                continue
            vods.append({"channel": channel, "id": vod_id,
                         "url": "https://www.twitch.tv/videos/" + vod_id,
                         "created_at": started.isoformat(),
                         "duration": duration, "title": title,
                         "game_id": row.get("game_id", "")})
        except (KeyError, ValueError, TypeError):
            continue
    if not vods:  # Helix lieferte nichts: öffentliche Videoseite per yt-dlp als Ersatz
        vods = ytdlp_recent_vods(channel, cutoff, limit, title_filter)
    return vods[:limit]


def ytdlp_recent_vods(channel: str, cutoff: datetime, limit: int, title_filter: str) -> list[dict]:
    """Ersatzweg: neueste öffentliche Aufzeichnungen über die Twitch-Videoseite (yt-dlp)."""
    try:
        listing = cmd(["yt-dlp", "--ignore-config", "--no-warnings", "--flat-playlist",
                       "--playlist-end", str(max(2, limit)), "--print", "%(id)s",
                       f"https://www.twitch.tv/{channel}/videos?filter=archives&sort=time"]).stdout
    except Exception:
        return []
    vods = []
    for vid in [x.strip() for x in listing.splitlines() if x.strip()][:max(2, limit)]:
        try:
            v = url_vod("https://www.twitch.tv/videos/" + vid.lstrip("v"), channel)
        except Exception:
            continue
        started = utc_time(v["created_at"])
        if started + timedelta(seconds=v["duration"]) < cutoff or v["duration"] < 61:
            continue
        if title_filter and title_filter.lower() not in v.get("title", "").lower():
            continue
        vods.append(v)
    return vods


def scan_windows(length: int, seconds: int, count: int) -> list[tuple[int, int]]:
    """Bounded windows across the whole VOD; coverage is reported, not overstated."""
    if length <= 60:
        return []
    seconds = min(seconds, length)
    if length <= seconds:
        return [(0, length)]
    starts = [round((length - seconds) * i / (count - 1))
              for i in range(count)] if count > 1 else [0]
    unique = sorted(set(max(0, min(length - seconds, int(x))) for x in starts))
    return [(s, s + seconds) for s in unique]


def vod_section(vod: dict, begin: int, end: int, folder: Path,
                label: str, high_quality: bool = False) -> Path:
    if begin < 0 or end <= begin:
        raise ValueError("Ungueltiger VOD-Zeitbereich")
    if vod["url"].split("?")[0].lower().endswith(".mp4"):  # hochgeladene Quelldatei: direkt per ffmpeg ausschneiden
        dest = folder / (label + ".mp4")
        cache = Path(tempfile.gettempdir()) / "clipforge_sources" / Path(vod["url"].split("?")[0]).name
        if not cache.exists() or cache.stat().st_size < 10_000:  # einmal komplett laden, dann lokal schneiden
            cache.parent.mkdir(parents=True, exist_ok=True)
            part = cache.with_suffix(".part")
            with urllib.request.urlopen(vod["url"], timeout=120) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            part.rename(cache)
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(begin), "-i", str(cache),
                "-t", str(end - begin)]
        args += (["-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-c:a", "aac", "-b:a", "192k"]
                 if high_quality else ["-vf", "scale=-2:480", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30",
                                       "-c:a", "aac"])
        cmd(args + [str(dest)], timeout=900)
        return dest
    # Original-Tonspur erzwingen: YouTube liefert sonst KI-synchronisierte Spuren (Deutsch, Ukrainisch ...)
    mh = int(os.getenv("VOD_MAX_H", "1080"))  # 2160 = 4K-Quelle, 9:16-Ausschnitt bleibt dann echt scharf
    fmt = (f"bv*[height<={mh}]+ba[format_note!*=dubbed]/bv*[height<={mh}]+ba/b[height<={mh}]/b" if high_quality
           else "worst[height<=480][format_note!*=dubbed]/worst[height<=480]/worst")
    prefix = folder / label
    args = ["yt-dlp", "--no-playlist", "--ignore-config", "--no-progress",
            "--no-warnings", "--retries", "1", "--fragment-retries", "1",
            "--socket-timeout", "25", "-f", fmt, "-S", "lang",
            "--download-sections", f"*{begin}-{end}",
            "--merge-output-format", "mp4", "-o", str(prefix) + ".%(ext)s"]
    if high_quality:  # beste Bitrate bei 1080p (sonst nimmt yt-dlp oft AV1 mit sehr niedriger Bitrate)
        args += ["--force-keyframes-at-cuts", "-S", f"lang,res:{mh},tbr"]
    cmd(args + [vod["url"]], timeout=720 if high_quality else 480)
    matches = [p for p in folder.glob(label + ".*") if p.suffix in (".mp4", ".mkv", ".webm", ".ts")]
    if not matches:
        raise RuntimeError("yt-dlp beendete sich ohne auswertbare Videodatei")
    return sorted(matches, key=lambda p: p.stat().st_size, reverse=True)[0]


def score_event(db_levels: list[float], end: int, window: int = 8) -> float:
    if end < window or end > len(db_levels):
        return -1e6
    prior = db_levels[max(0, end - 300 - window):end-window]
    if not prior:
        return -1e6
    peak = statistics.mean(db_levels[end-window:end])
    baseline = statistics.median(prior)
    return round(peak - baseline, 2)


def kick_vods(slug: str, hours: int, limit: int) -> list[str]:
    """Neueste öffentliche Kick-Aufzeichnungen eines Kanals (offizielle Kick-Web-API) als yt-dlp-Links."""
    req = urllib.request.Request(f"https://kick.com/api/v2/channels/{slug}/videos",
                                 headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
                                                        "(KHTML, like Gecko) Chrome/126 Safari/537.36",
                                          "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.load(r)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out = []
    for v in rows:
        try:
            started = datetime.strptime(str(v.get("start_time") or v.get("created_at"))[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        uuid = (v.get("video") or {}).get("uuid") or v.get("uuid")
        if v.get("is_live") or not uuid or started < cutoff:
            continue
        src = str(v.get("source") or "")
        if not (src.startswith("http") and ".m3u8" in src):
            continue  # Aufzeichnung nicht öffentlich (Kick gibt keinen Videolink) -> öffentliche Clips nutzen
        out.append(src)
        if len(out) >= limit:
            break
    print(f"Kick {slug}: {len(out)} Aufzeichnungen", flush=True)
    return out


NO_GO = ("blackjack", "slots", "slot ", "casino", "stake", "gambl", "roulette", "n word", "n-word", "nword")


def kick_clips(slug: str, hours: int, limit: int, min_dur: int = 60) -> list[dict]:
    """Öffentliche Kick-Clips eines Kanals (offizielle Kick-Web-API), mind. 60 s lang, ohne Glücksspiel/Beleidigung.
    Zuschauer-Clips aus den letzten Streams = schon vorgefilterte Highlights; daraus schneiden wir genau 60 s."""
    req = urllib.request.Request(f"https://kick.com/api/v2/channels/{slug}/clips?sort=date&time=all",
                                 headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
                                                        "(KHTML, like Gecko) Chrome/126 Safari/537.36",
                                          "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.load(r).get("clips") or []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out, seen = [], set()
    for c in rows:
        try:
            made = datetime.fromisoformat(str(c.get("created_at"))[:19]).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        cat = str((c.get("category") or {}).get("name") or "")
        text = (str(c.get("title") or "") + " " + cat).lower()
        url = str(c.get("clip_url") or c.get("video_url") or "")
        dur = int(c.get("duration") or 0)
        if made < cutoff or dur < min_dur or ".m3u8" not in url or any(w in text for w in NO_GO) or url in seen:
            continue
        if any(abs((made - datetime.fromisoformat(o["created_at"])).total_seconds()) < 180 for o in out):
            continue  # gleicher Moment, von mehreren Zuschauern geclippt -> nur einmal
        seen.add(url)
        out.append({"id": str(c.get("id") or Path(url).parent.name), "url": url, "duration": dur,
                    "title": str(c.get("title") or slug), "channel": slug,
                    "created_at": made.isoformat(), "heatmap": [], "source_page": f"https://kick.com/{slug}",
                    "kick_clip": True, "views": int(c.get("view_count") or c.get("views") or 0)})
        if len(out) >= limit:
            break
    print(f"Kick {slug}: {len(out)} öffentliche Clips ab {min_dur} s", flush=True)
    return out


def file_vod(url: str, channel: str) -> dict:
    """Vom Mac hochgeladene Quelldatei (GitHub-Release 'sources'): Metadaten aus <name>.info.json daneben
    (YouTube-Titel, Dauer, Meistgesehen-Heatmap); Dauer notfalls per ffprobe."""
    meta = {}
    try:
        with urllib.request.urlopen(url[:-4] + ".info.json", timeout=60) as r:
            meta = json.load(r)
    except (urllib.error.URLError, ValueError, TimeoutError):
        pass
    dur = int(meta.get("duration") or 0)
    if not dur:
        out = cmd(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", url], timeout=120).stdout
        dur = int(float(out.strip() or 0))
    ts = meta.get("timestamp") or time.time()
    return {"id": str(meta.get("id") or Path(url).stem), "url": url, "duration": dur,
            "title": meta.get("title") or Path(url).stem, "channel": channel or "creator",
            "created_at": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
            "heatmap": meta.get("heatmap") or [], "source_page": meta.get("webpage_url") or ""}


def url_vod(url: str, channel: str) -> dict:
    """Beliebige VOD-URL (z. B. YouTube-Livestream-Aufzeichnung) per yt-dlp-Metadaten."""
    if url.split("?")[0].lower().endswith(".mp4"):
        return file_vod(url, channel)
    info = json.loads(cmd(["yt-dlp", "--no-playlist", "--ignore-config", "--no-warnings",
                           "--skip-download", "-J", url], timeout=180).stdout)
    if info.get("is_live"):
        raise RuntimeError("Stream läuft noch live – Clips erst aus der fertigen Aufzeichnung")
    ts = info.get("release_timestamp") or info.get("timestamp") or time.time()
    vid = str(info.get("id") or "vod")
    if "twitch.tv" in url and vid[:1] == "v" and vid[1:].isdigit():  # yt-dlp: 'v123' -> Twitch-ID '123' (Chat/Kapitel)
        vid = vid[1:]
    return {"id": vid, "url": info.get("webpage_url") or url,
            "duration": int(info.get("duration") or 0), "title": info.get("title") or "",
            "channel": channel or (info.get("channel") or "creator").lower(),
            "created_at": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
            "heatmap": info.get("heatmap") or []}


def heatmap_peaks(heatmap: list[dict], duration: int, count: int, min_gap: int = 120,
                  skip_start: int = 900) -> list[tuple[int, float]]:
    """YouTube „Meistgesehen“: die stärksten Stellen (Sekunde, Wert), mit Mindestabstand."""
    rows = sorted(((int((h["start_time"] + h["end_time"]) / 2), float(h.get("value", 0)))
                   for h in heatmap if h.get("end_time") is not None), key=lambda r: -r[1])
    out = []
    for at, val in rows:
        if at < skip_start or at > duration - 30:
            continue
        if all(abs(at - o) >= min_gap for o, _ in out):
            out.append((at, val))
        if len(out) >= count:
            break
    return out


def chat_offsets(path: Path) -> list[float]:
    """Optional imported VOD chat replay (Twitch has no standard public Helix replay API)."""
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        records = raw.get("comments", []) if isinstance(raw, dict) else raw
        if not isinstance(records, list):
            return []
        found = []
        for message in records:
            if not isinstance(message, dict):
                continue
            point = message.get("content_offset_seconds", message.get("offset_seconds"))
            if point is not None and isinstance(point, (int, float)) and point >= 0:
                found.append(float(point))
        return sorted(found)
    except (ValueError, OSError):
        return []


def chat_bonus(offsets: list[float], position: float) -> float:
    """Score an unusual 10-second chat peak compared with adjacent messages."""
    if not offsets:
        return 0.0
    from bisect import bisect_left, bisect_right
    burst = bisect_right(offsets, position + 5) - bisect_left(offsets, position - 5)
    before = bisect_right(offsets, position - 25) - bisect_left(offsets, position - 125)
    baseline = before / 10
    return round(min(8.0, max(0.0, (burst - baseline) * 0.25)), 2)


@dataclass
class Candidate:
    channel: str
    vod_id: str
    start_s: int
    peak_s: int
    score: float
    audio_peak_db: float
    chat_boost: float
    vod_title: str


def candidates_for_vod(vod: dict, work: Path, scan_count: int, scan_seconds: int,
                       spike: float, chat: list[float], reports: list[dict]) -> list[Candidate]:
    result = []
    windows = scan_windows(vod["duration"], scan_seconds, scan_count)
    for wi, (start, end) in enumerate(windows):
        try:
            source = vod_section(vod, start, end, work, f"scan_{vod['id']}_{wi}")
            levels = monitor.per_second_db(source)  # reuse tested 8 kHz RMS detector
            det = monitor.Detector(spike_db=spike, min_gap=120)
            hits = det.feed(levels)
            for hit in hits:
                at = start + hit
                offset = max(0, min(vod["duration"] - 60, at - 8 - 38))
                score = score_event(levels, hit)
                bonus = chat_bonus(chat, at)
                result.append(Candidate(vod["channel"], vod["id"], int(offset),
                                        int(at), round(score + bonus, 2), score, bonus,
                                        vod["title"]))
            reports.append({"vod": vod["url"], "window": [start, end],
                            "seconds_decoded": len(levels), "detected": len(hits)})
        except Exception as exc:
            reports.append({"vod": vod["url"], "window": [start, end],
                            "error": clean_error(str(exc))})
        finally:
            for file in work.glob(f"scan_{vod['id']}_{wi}.*"):
                file.unlink(missing_ok=True)
    return result


def top_candidates(all_candidates: list[Candidate], max_total: int,
                   min_gap: int = 120, per_vod: int = 2) -> list[Candidate]:
    ordered = sorted(all_candidates, key=lambda x: (-x.score, x.channel, x.vod_id, x.start_s))
    chosen = []
    for item in ordered:
        same = [x for x in chosen if x.vod_id == item.vod_id]
        if len(same) >= per_vod or any(abs(x.peak_s - item.peak_s) < min_gap for x in same):
            continue
        chosen.append(item)
        if len(chosen) >= max_total:
            break
    return chosen


def hook_from_speech(words: list[tuple[float, float, str]]) -> str:
    """Literal contiguous spoken words, at most eight. Never invent a reaction."""
    real = [(float(start), str(word).strip()) for start, end, word in words
            if word and str(word).strip() and 0 <= float(start) <= 50]
    if not real:
        raise RuntimeError("Keine verstaendliche Sprache: kein erfundener Hook")
    # A short real utterance early in the clip, ideally with natural emphasis.
    first = [word for at, word in real if at <= 15]
    if not first:
        first = [word for at, word in real[:8]]
    segments = []
    for offset in range(0, min(len(first), 20), 4):
        phrase = first[offset:offset+8]
        if phrase:
            punctuation = sum(3 for w in phrase if "!" in w or "?" in w)
            segments.append((punctuation + min(len(phrase), 8) / 10, phrase))
    if not segments:
        raise RuntimeError("Keine gesprochenen Woerter fuer den Hook")
    best = max(segments, key=lambda item: item[0])[1]
    return " ".join(best[:8]).strip()


def verify_mp4(video: Path, width: int, height: int) -> dict:
    info = json.loads(cmd(["ffprobe", "-v", "error", "-count_frames",
                           "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,nb_read_frames,avg_frame_rate",
                           "-of", "json", str(video)], timeout=90).stdout)
    duration = float(info.get("format", {}).get("duration", 0))
    streams = info.get("streams", [])
    v = next((x for x in streams if x.get("codec_type") == "video"), {})
    a = next((x for x in streams if x.get("codec_type") == "audio"), {})
    frames = int(v.get("nb_read_frames") or 0)
    result = {"duration": duration, "width": v.get("width"),
              "height": v.get("height"), "video_codec": v.get("codec_name"),
              "audio_codec": a.get("codec_name"), "frames": frames,
              "frame_rate": v.get("avg_frame_rate")}
    if not (59.95 <= duration <= 60.05 and frames == 1800
            and v.get("width") == width and v.get("height") == height
            and v.get("codec_name") == "h264" and a.get("codec_name") == "aac"
            and v.get("avg_frame_rate") == "30/1"):
        raise RuntimeError("ffprobe-Pruefung fehlgeschlagen: " + json.dumps(result))
    return result


def clip_filename(candidate: Candidate, vod: dict) -> str:
    dt = utc_time(vod["created_at"]) + timedelta(seconds=candidate.start_s)
    return f"{candidate.channel}_{dt:%Y%m%d}_{dt:%H%M%S}.mp4"


def existing_clip_names() -> set[str]:
    names = set()
    hidden = ROOT / "docs/hidden.json"
    if hidden.exists():
        names |= set(json.loads(hidden.read_text(encoding="utf-8")))
    if os.getenv("GITHUB_REPOSITORY") and os.getenv("GH_TOKEN"):
        r = cmd(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/releases/tags/{RELEASE}", "--jq", ".assets[].name"],
                timeout=60, check=False)
        names |= set(r.stdout.split())
    return names


def produce(candidate: Candidate, vod: dict, folder: Path, cams: dict) -> dict:
    dt = utc_time(vod["created_at"]) + timedelta(seconds=candidate.start_s)
    filename = clip_filename(candidate, vod)
    output = OUT / filename
    with tempfile.TemporaryDirectory(prefix="vod_render_") as td:
        tmp = Path(td)
        section_begin = max(0, candidate.start_s - 3)
        section_end = min(vod["duration"], candidate.start_s + 67)
        source = vod_section(vod, section_begin, section_end, tmp,
                             "source", high_quality=True)
        duration = lc.probe_duration(source)
        offset = candidate.start_s - section_begin
        if duration - offset < 59.5:
            raise RuntimeError(f"VOD-Teilstueck zu kurz ({duration-offset:.2f}s); kein verkuerztes Video")
        import campaign
        c = campaign.load()
        # Interview/YouTube-Video ohne Webcam (z. B. Marlon x Whop): ganzes Bild mittig, unscharfer Rand
        layout = str(c.get("layout") or "split")
        os.environ["VIDEO_FIT"] = layout
        if c.get("caption_style"):  # z. B. TJR: 'word' = ein rotes Wort oben (wie virale Interview-Clips)
            os.environ["CAPTION_STYLE"] = str(c["caption_style"])
        # Kampagnen mit "Creator muss im Fokus sein": größere Facecam (40 % statt 30 % der Höhe)
        os.environ["GAMEPLAY_ASPECT"] = "" if c.get("focus") == "creator" else "4:5"
        if c.get("language"):
            os.environ["CAPTION_LANG"] = c["language"]
        box = cams.get(candidate.channel)  # von Hand eingetragen hat Vorrang
        if layout == "split" and box is None and str(vod.get("url", "")).startswith("https://www.twitch.tv"):
            try:  # IRL-Teil des Streams (Twitch-Kapitel)? Dann ganzes Bild als Hochformat, keine Webcam nötig
                chs = chat_probe.game_chapters(vod["id"], vod["duration"]) or []
                here = next((g for a, b, g in chs if a <= candidate.start_s < b), "")
                if monitor.is_irl(here):
                    layout = "fill"; os.environ["VIDEO_FIT"] = "fill"
                    print("IRL-Kapitel:", here, "-> Vollbild", flush=True)
            except Exception:
                pass
        if layout == "fill" and not os.getenv("CROP_X_FIXED"):  # Streamer mittig statt fester Bildmitte
            import facecam
            try:
                path = facecam.fill_crop_path(source, offset, 60)
            except Exception as e:
                path = None; print("CROP_X Fehler:", e, flush=True)
            os.environ["CROP_X"] = str(path[0][1] if path else 0.5)
            os.environ["CROP_PATH"] = facecam.crop_path_env(path) if path and len(path) > 1 else ""
            print("CROP_X", filename, path, flush=True)
        if box is None and layout == "split":
            import facecam
            box = facecam.find(source, offset, 60)
            print("FACECAM", filename, box, flush=True)
            if box is None and (c.get("need_facecam") or os.getenv("REQUIRE_FACECAM", "0") == "1"):
                raise RuntimeError("Keine Facecam des Streamers gefunden (Kampagne verlangt Webcam)")
        os.environ["CAM_BOX"] = ",".join(str(x) for x in (box or cams["default"]))
        os.environ["VIDEO_WIDTH"] = str(bounded_int("VIDEO_WIDTH", 720, 720, 1080))
        if os.getenv("DEBUG_FRAMES") == "1":  # Vollbild (16:9) für die Facecam-Position
            frames = OUT / "frames"
            frames.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(offset + 5), "-i", str(source),
                            "-frames:v", "1", str(frames / (filename[:-4] + "_full.jpg"))], timeout=60)
        prelim = tmp / "layout.mp4"
        lc.render_vertical(source, prelim, offset, 60, duration)
        words, language = captions.transcribe(prelim)
        if not words:
            raise RuntimeError("Whisper fand keine echte Sprache: kein Clip mit erfundenen Untertiteln")
        fun = captions.reaction_score(words)
        print("REAKTION", filename, fun, flush=True)
        if fun < float(os.getenv("MIN_FUN", "1.8")):
            raise RuntimeError(f"Zu langweilig (kaum Reaktion/Drama, Wert {fun})")
        hook = hook_from_speech(words)
        import campaign as _cw
        spoken = " ".join(str(w[2]).lower() for w in words)
        need_w = [w.lower() for w in _cw.load().get("require_words", [])]
        bad_w = [w.lower() for w in _cw.load().get("reject_words", [])]
        if bad_w and any(re.search(r"\b" + re.escape(b) + r"\b", spoken) for b in bad_w):
            raise RuntimeError("Kampagnen-Ausschluss im Gesprochenen (z. B. Glücksspiel)")
        if need_w and not any(re.search(r"\b" + re.escape(n), spoken) for n in need_w):
            raise RuntimeError("Kampagnen-Thema kommt im Clip nicht vor")
        width = int(os.environ["VIDEO_WIDTH"])
        height = int(round(width * 16 / 9)) // 2 * 2
        seam = height - (width * 5 // 4 // 2 * 2)
        subtitle_y = min(height - 220, seam + max(100, int(height * 0.16)))
        if layout == "fill":  # Vollbild: Hook unter das Gesicht (Brusthöhe), nicht über den Kopf
            seam = round(height * float(os.getenv("HOOK_Y_FILL", "0.60")))
            subtitle_y = round(height * 0.78)
        master = ["-af", "apad,atrim=duration=60,asetpts=N/SR/TB",
                  "-frames:v", "1800", "-t", "60",
                  "-c:v", "libx264", "-preset", "medium", "-crf", os.getenv("CRF", "17"),
                  "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                  "-movflags", "+faststart", str(Path(output).resolve())]
        if os.getenv("CAPTION_STYLE", "glow") in ("box", "glow", "word"):
            # Weißer Titel-Kasten + roter Zitat-Kasten (echtes Zitat) an der Naht, wie Live-Clips
            if os.getenv("CAPTION_STYLE", "glow") == "glow":
                title = captions.make_hook(candidate.channel, filename, language, words,
                                           float(os.getenv("HIGHLIGHT_AT", "30")))
            else:
                title = captions.pick_hook(candidate.channel, filename, language)
            quote = captions.pick_quote(words, around=float(os.getenv("HIGHLIGHT_AT", "30")))
            lst = captions.build_overlay_frames(words, title, width, height, 60.0, tmp / "ov",
                                                split=True, quote=quote, style=os.getenv("CAPTION_STYLE", "glow"),
                                                seam_y=seam if layout == "split" else round(height * 0.12))
            hook = title + (" | " + quote if quote else "")
            subprocess_cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                 "-i", str(Path(prelim).resolve()),
                 "-f", "concat", "-safe", "0", "-i", str(lst.resolve()),
                 "-filter_complex", "[0:v]tpad=stop_mode=clone:stop_duration=1,fps=30"
                                    + ((captions.pro_edit_filter(words, width, height) if os.getenv("ZOOM_EDIT") == "1" else captions.grade_filter()) if os.getenv("CAPTION_STYLE") == "word" else "")
                                    + "[b];[b][1:v]overlay=0:0:eof_action=repeat:format=auto[v]",
                 "-map", "[v]", "-map", "0:a?"] + master
        else:
            ass = captions.build_ass(words, hook, width, height, 60, split=True,
                                     hook_y_override=seam, subtitle_y_override=subtitle_y)
            (tmp / "captions.ass").write_text(ass, encoding="utf-8")
            # Run in temp dir so the ASS filter has an unambiguous local filename.
            subprocess_cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                 "-i", str(Path(prelim).resolve()), "-vf",
                 "ass=captions.ass,tpad=stop_mode=clone:stop_duration=1,fps=30"] + master
        run = subprocess.run(subprocess_cmd, cwd=tmp, capture_output=True, text=True,
                             timeout=480)
        if run.returncode:
            raise RuntimeError("FFmpeg Untertitel/Hook-Render: " + clean_error(run.stderr))
        verified = verify_mp4(output, width, height)
        import campaign as _cmp
        if os.getenv("GAMEPLAY_CHECK", "1") == "1" and layout == "split":  # Gameplay unten, Streamer oben (Interviews: entfällt)
            import gameplay_check
            ok, why = gameplay_check.full_check(output)
            print("GAMEPLAY", filename, ok, why, flush=True)
            if not ok:
                output.unlink(missing_ok=True)
                raise RuntimeError("Gameplay-Prüfung: " + why)
        if os.getenv("NSFW_CHECK", "1") == "1":
            import safety
            safe, why = safety.check(output)
            if not safe:
                output.unlink(missing_ok=True)
                raise RuntimeError("Nacktheits-Filter: " + why)
        print("FFPROBE_OK", filename, json.dumps(verified), flush=True)
        return {"file": filename, "streamer": candidate.channel,
                "vod_link": vod["url"], "vod_id": candidate.vod_id,
                "vod_offset_seconds": candidate.start_s,
                "vod_timestamp": dt.isoformat(),
                "hook": hook, "spoken_language": language,
                "campaign": os.getenv("CAMPAIGN", "").strip().lower(),
                "score": candidate.score, "quality": fun,
                "audio_peak_db": candidate.audio_peak_db,
                "chat_boost": candidate.chat_boost,
                "ffprobe": verified}


def publish_results(records: list[dict]) -> None:
    if not records:
        return
    if os.getenv("CLIPFORGE_LOCAL") == "1":  # Mac-App: Clips bleiben lokal, kein GitHub-Upload
        return
    if not os.getenv("GITHUB_REPOSITORY") or not os.getenv("GH_TOKEN"):
        raise RuntimeError("GitHub-Release-Konfiguration fehlt")
    # Reuse monitor.publish for each verified file.
    for row in records:
        path = OUT / row["file"]
        if not monitor.publish(path):
            raise RuntimeError("Release-Upload fehlgeschlagen: " + path.name)
        row["published"] = True
    existing = []
    try:
        with tempfile.TemporaryDirectory() as td:
            result = cmd(["gh", "release", "download", RELEASE, "-R",
                          os.environ["GITHUB_REPOSITORY"], "-p", "clips.json",
                          "-D", td], timeout=90, check=False)
            old = Path(td) / "clips.json"
            if result.returncode == 0 and old.exists():
                loaded = json.loads(old.read_text(encoding="utf-8"))
                existing = loaded if isinstance(loaded, list) else []
    except (ValueError, OSError):
        existing = []
    index = {row.get("file"): row for row in existing if isinstance(row, dict) and row.get("file")}
    for row in records:
        index[row["file"]] = row
    manifest = OUT / "clips.json"
    manifest.write_text(json.dumps(list(index.values()), ensure_ascii=False, indent=2),
                        encoding="utf-8")
    cmd(["gh", "release", "upload", RELEASE, str(manifest), "--clobber",
         "-R", os.environ["GITHUB_REPOSITORY"]], timeout=120)


def release_meta() -> list[dict]:
    with tempfile.TemporaryDirectory() as td:
        r = cmd(["gh", "release", "download", RELEASE, "-R", os.environ.get("GITHUB_REPOSITORY", ""),
                 "-p", "clips.json", "-D", td], timeout=90, check=False)
        p = Path(td) / "clips.json"
        return json.loads(p.read_text(encoding="utf-8")) if r.returncode == 0 and p.exists() else []


def live_meta(name: str) -> dict | None:
    """Live-Clip (clipforge_<kanal>_<UTC-Zeit>.mp4) in der Twitch-Aufzeichnung wiederfinden.
    Der Zeitstempel ist der Moment des Schneidens; der Clip begann etwa 80 s davor (±20 s)."""
    m = re.fullmatch(r"clipforge_([a-z0-9_]+)_(\d{8})_(\d{6})\.mp4", name)
    if not m:
        return None
    ch = m.group(1)
    t = datetime.strptime(m.group(2) + m.group(3), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    try:
        vods = list_recent_vods(ch, helix_token(), t - timedelta(days=3), 10, "")
    except Exception:
        return None
    for v in vods:
        start = utc_time(v["created_at"])
        if start <= t <= start + timedelta(seconds=v["duration"] + 600):
            off = max(0, int((t - start).total_seconds()) - int(os.getenv("LIVE_REDO_LEAD", "80")))
            return {"file": name, "streamer": ch, "vod_link": v["url"], "vod_id": v["id"],
                    "vod_offset_seconds": off, "vod_timestamp": (start + timedelta(seconds=off)).isoformat(),
                    "score": 0, "replaces": name}
    return None


def redo_clips(files: list[str], report: dict) -> int:
    """Clips mit gleichem Namen neu erzeugen: Quelle und Startsekunde stehen in clips.json des Releases."""
    meta = {r.get("file"): r for r in release_meta() if isinstance(r, dict)}
    cams = json.loads((ROOT / "config/cams.json").read_text(encoding="utf-8"))
    try:
        with tempfile.TemporaryDirectory(prefix="redo_") as td:
            for f in files:
                m = meta.get(f) or live_meta(f)
                if not m or not m.get("vod_link") or m.get("vod_offset_seconds") is None:
                    report["skip_reasons"].append({"file": f, "reason": "keine Quelldaten"}); continue
                off = int(m["vod_offset_seconds"])
                start = utc_time(m["vod_timestamp"]) - timedelta(seconds=off)
                vod = {"id": str(m.get("vod_id") or "vod"), "url": m["vod_link"], "duration": off + 120,
                       "title": "", "channel": m.get("streamer") or f.split("_")[0], "created_at": start.isoformat()}
                cand = Candidate(vod["channel"], vod["id"], off, off + 40, float(m.get("score") or 0), 0.0, 0.0, "")
                try:
                    row = produce(cand, vod, Path(td), cams)
                    if m.get("replaces") and m["replaces"] != row["file"]:
                        row["replaces"] = m["replaces"]
                    report["clips"].append(row)
                except Exception as exc:
                    report["skip_reasons"].append({"file": f, "reason": clean_error(str(exc))})
        publish_results(report["clips"])
        return 0 if report["clips"] else 2
    finally:
        (OUT / "vod_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("REDO-REPORT", json.dumps({"done": [c["file"] for c in report["clips"]],
                                         "skipped": report["skip_reasons"]}, ensure_ascii=False), flush=True)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    hours = bounded_int("VOD_HOURS", 72, 1, 168)
    max_clips = bounded_int("MAX_CLIPS", 3, 1, 12)
    scan_count = bounded_int("SCAN_WINDOWS", 3, 1, 5)
    scan_seconds = bounded_int("SCAN_SECONDS", 420, 120, 900)
    vod_count = bounded_int("VODS_PER_STREAMER", 2, 1, 5)
    gap = bounded_int("MIN_GAP", 120, 120, 3600)
    title_filter = os.getenv("TITLE_FILTER", "").strip()
    report = {"started_at": stamp_now(), "requested_hours": hours,
              "max_clips": max_clips, "scan_window_seconds": scan_seconds,
              "scan_windows_per_vod": scan_count,
              "coverage_is_sampled": True, "warnings": [], "skip_reasons": [],
              "windows": [], "clips": []}
    success = False
    redo = [f.strip() for f in os.getenv("REDO_FILES", "").split(",") if f.strip()]
    if redo:  # vorhandene Clips aus dem Original-Stream neu schneiden (z. B. mit Facecam-Erkennung)
        return redo_clips(redo, report)
    try:
        channels = allowed_channels(os.getenv("VOD_STREAMERS", ""))
        if os.getenv("VOD_ROTATE") == "1" and channels:  # automatischer Lauf: jedes Mal andere Streamer zuerst
            k = (int(time.time()) // 10800) * 5 % len(channels)  # alle 3 h um 5 weiterdrehen
            channels = channels[k:] + channels[:k]
        report["channels"] = channels
        vods = []
        vod_urls = [u.strip() for u in os.getenv("VOD_URL", "").split(",") if u.strip()]
        if not vod_urls:  # Kampagne mit vom Mac hochgeladenen Quelldateien (YouTube blockt GitHub-Server)
            import campaign as _cs
            vod_urls = []
            for u in _cs.load().get("cloud_sources", []):  # nur Quellen, die der Mac schon hochgeladen hat
                try:
                    urllib.request.urlopen(urllib.request.Request(str(u), method="HEAD"), timeout=30)
                    vod_urls.append(str(u))
                except Exception:
                    print("Quellvideo noch nicht hochgeladen (Mac):", u, flush=True)
            if _cs.load().get("cloud_sources") and not vod_urls:
                report["warnings"].append("Quellvideos fehlen noch – einmal am Mac hochladen (mac_helper --upload-source)")
                print("VOD-REPORT", json.dumps({"vods_found": 0, "published": 0, "note": "Quellen fehlen"}), flush=True)
                return 0
        if not vod_urls:  # Kampagne mit Kick-Kanal (z. B. TJR): neueste Kick-Aufzeichnungen
            import campaign as _ck
            kick = ((_ck.load().get("sources") or {}).get("kick") or "").rstrip("/").split("/")[-1]
            if kick:
                try:
                    vod_urls = kick_vods(kick, hours, vod_count)
                    if not vod_urls:  # Aufzeichnungen nicht öffentlich: öffentliche Zuschauer-Clips nehmen
                        vods.extend(kick_clips(kick, hours, max(vod_count, max_clips * 2)))
                except Exception as exc:
                    report["warnings"].append("Kick nicht erreichbar: " + str(exc)[:120])
                    print("Kick nicht erreichbar:", exc, flush=True)
        for u in vod_urls:  # direkte Links (YouTube usw.), Creator = erster freigegebener Kanal
            vods.append(url_vod(u, channels[0] if channels else ""))
        token = helix_token() if not (vod_urls or vods) else ""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        for channel in ([] if (vod_urls or vods) else channels):
            try:
                recent = list_recent_vods(channel, token, cutoff, vod_count, title_filter)
                if not recent:
                    report["skip_reasons"].append({"streamer": channel,
                         "reason": f"Keine oeffentlichen VODs in den letzten {hours} Stunden"})
                vods.extend(recent)
            except Exception as exc:
                report["skip_reasons"].append({"streamer": channel,
                                               "reason": clean_error(str(exc))})
        report["vods_found"] = len(vods)
        cams = json.loads((ROOT / "config/cams.json").read_text(encoding="utf-8"))
        if "default" not in cams:
            raise RuntimeError("config/cams.json benoetigt default")
        candidates = []
        by_id = {vod["id"]: vod for vod in vods}
        with tempfile.TemporaryDirectory(prefix="clipforge_vods_") as td:
            tmp = Path(td)
            for vod in vods:
                if time.monotonic() - started > 30 * 60:
                    report["warnings"].append("Zeitbudget erreicht: weitere VODs ausgelassen")
                    break
                fixed = [int(x) for x in re.split(r"[ ,;]+", os.getenv("VOD_STARTS", "").strip()) if x.isdigit()]
                if fixed:  # vom Nutzer vorgegebene Startzeiten (Sekunden): genau diese Abschnitte schneiden
                    for i, st in enumerate(fixed):
                        if st + 60 <= vod["duration"]:
                            candidates.append(Candidate(vod["channel"], vod["id"], st, st + 30, 10.0 - i * 0.1, 0.0, 0.0, vod["title"]))
                    continue
                if vod.get("kick_clip"):  # Kick-Clip = schon ein Highlight; der Moment liegt meist am Ende
                    start = max(0, vod["duration"] - 60)
                    candidates.append(Candidate(vod["channel"], vod["id"], start, vod["duration"] - 3,
                                      round(5 + min(vod.get("views", 0), 50000) / 5000, 2), 0.0, 0.0, vod["title"]))
                    continue
                if vod.get("heatmap"):  # YouTube: Meistgesehen-Spitzen als Highlights
                    hp = heatmap_peaks(vod["heatmap"], vod["duration"], max(4, max_clips * 2), min_gap=gap,
                                       skip_start=bounded_int("VOD_SKIP_START", 900, 0, 7200))
                    report["warnings"].append(f"Meistgesehen-Spitzen fuer {vod['id']}: {len(hp)}")
                    for at, val in hp:
                        start = int(max(0, min(vod["duration"] - 60, at - 30)))
                        candidates.append(Candidate(vod["channel"], vod["id"], start, at,
                                          round(val * 10, 2), 0.0, 0.0, vod["title"]))
                    if hp:
                        continue
                chat_path = Path(os.getenv("CHAT_REPLAY_JSON_DIR", "data/chat")) / (vod["id"] + ".json")
                chat = chat_offsets(chat_path)
                if not chat:
                    report["warnings"].append("Chat-Replay nicht verfuegbar fuer VOD " + vod["id"])
                peaks = [] if chat or not vod["url"].startswith("https://www.twitch.tv") else chat_probe.chat_peaks(vod["id"], vod["duration"], count=max(8, max_clips * 3))
                if peaks:  # schnell: Chat-Spitzen, nur kurze Ausschnitte laden
                    report["warnings"].append(f"Chat-Spitzen fuer VOD {vod['id']}: {len(peaks)}")
                    for off, ratio in peaks:
                        at = max(8, off - 8)
                        start = int(max(0, min(vod["duration"] - 60, at - 8 - 38)))
                        candidates.append(Candidate(vod["channel"], vod["id"], start, int(at),
                                          round(ratio, 2), 0.0, round(ratio, 2), vod["title"]))
                    continue
                candidates.extend(candidates_for_vod(vod, tmp, scan_count,
                            scan_seconds, float(os.getenv("SPIKE_DB", "6")),
                            chat, report["windows"]))
            import campaign as _camp
            need_game = _camp.game()
            if need_game:  # Kampagne verlangt ein Spiel: nur Momente im passenden Twitch-Kapitel
                kept = []
                chapters = {}
                for c in candidates:
                    v = by_id[c.vod_id]
                    if not v["url"].startswith("https://www.twitch.tv"):
                        kept.append(c); continue
                    if c.vod_id not in chapters:
                        chapters[c.vod_id] = chat_probe.game_chapters(c.vod_id, v["duration"])
                        report["warnings"].append(f"Kapitel {c.vod_id}: {chapters[c.vod_id]}")
                    ok = chat_probe.in_game(chapters[c.vod_id], c.peak_s, need_game)
                    if ok is None:  # keine Kapitel / unbekannt: der Titel allein reicht nicht (Hasan: "GTA" im
                        # Titel, aber Just Chatting) -> nur mit STRICT_GAME=0 wie früher über den Titel
                        title = (v.get("title") or "").lower()
                        single = len(_camp.channels()) == 1  # Einzel-Kampagne (Lacy-Marathon): Titel reicht
                        ok = ((os.getenv("STRICT_GAME", "1") == "0" or single) and chapters[c.vod_id] == []
                              and ("gta" in title or need_game.lower() in title))
                    if ok is False:
                        report["skip_reasons"].append({"vod": v["url"], "offset": c.start_s,
                                                       "reason": f"nicht {need_game} an dieser Stelle"})
                        continue
                    kept.append(c)
                candidates = kept
            skip_start = bounded_int("VOD_SKIP_START", 900, 0, 7200)  # Stream-Anfang (Einrichtung, Dashboard) auslassen
            candidates = [c for c in candidates if c.start_s >= skip_start or by_id[c.vod_id].get("kick_clip") or os.getenv("VOD_STARTS")]
            existing = existing_clip_names()  # schon vorhandene/ausgeblendete Clips nicht erneut schneiden
            candidates = [c for c in candidates if clip_filename(c, by_id[c.vod_id]) not in existing]
            # Mehr Kandidaten als Ziel-Clips prüfen: viele fallen durch (Reaktion, Gameplay, Webcam);
            # aufhören, sobald genug gute Clips da sind oder das Zeitbudget (VOD_BUDGET_MIN) erreicht ist.
            selected = top_candidates(candidates, max_clips * bounded_int("CANDIDATE_FACTOR", 3, 1, 6),
                                      min_gap=gap, per_vod=bounded_int("PER_VOD", 2, 1, 12) * 2)
            report["candidate_count"] = len(candidates)
            report["selected_count"] = len(selected)
            budget = bounded_int("VOD_BUDGET_MIN", 50, 5, 300) * 60
            for chosen in selected:
                if len(report["clips"]) >= max_clips:
                    break
                if time.monotonic() - started > budget:
                    report["warnings"].append("Zeitbudget erreicht: weitere Kandidaten ausgelassen")
                    break
                try:
                    row = produce(chosen, by_id[chosen.vod_id], tmp, cams)
                    report["clips"].append(row)
                except Exception as exc:
                    report["skip_reasons"].append({"vod": by_id[chosen.vod_id]["url"],
                        "offset": chosen.start_s, "reason": clean_error(str(exc))})
        publish_results(report["clips"])
        report["finished_at"] = stamp_now()
        report["published_count"] = sum(bool(x.get("published")) for x in report["clips"])
        if os.getenv("CLIPFORGE_LOCAL") == "1":
            success = len(report["clips"]) > 0
        else:
            success = report["published_count"] >= min(3, max_clips)
        return 0 if success else 2
    except Exception as exc:
        report["fatal_error"] = clean_error(str(exc))
        print("VOD-FEHLER", report["fatal_error"], file=sys.stderr, flush=True)
        return 2
    finally:
        report["finished_at"] = stamp_now()
        (OUT / "vod_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
        print("VOD-REPORT", json.dumps({
            "vods_found": report.get("vods_found", 0),
            "selected": report.get("selected_count", 0),
            "published": sum(bool(x.get("published")) for x in report["clips"]),
            "fatal_error": report.get("fatal_error"),
            "skip_reasons": report["skip_reasons"][:8]}), flush=True)


if __name__ == "__main__":
    sys.exit(main())
