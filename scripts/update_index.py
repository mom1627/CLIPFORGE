#!/usr/bin/env python3
"""Clip-Übersicht für die Handy-App (docs/clips.json, GitHub Pages).

Führt zusammen: bisherige docs/clips.json + Berichte dieses Laufs (output/vod_report.json,
output/monitor_report.json) + alle MP4s im Release "clips". Pro Clip: Link, Streamer, Punktzahl,
Kampagne und fertige Beschreibung (Pflicht-Hashtags der Kampagne inklusive).
"""
from __future__ import annotations
import json, os, re, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import publisher, campaign  # noqa: E402

INDEX = ROOT / "docs/clips.json"
OUT = Path(os.getenv("CLIPFORGE_OUTPUT", "output"))
REPO = os.getenv("GITHUB_REPOSITORY", "mom1627/CLIPFORGE")
TAG = os.getenv("RELEASE_TAG", "clips")


def streamer_of(name: str) -> str:
    m = re.match(r"(?:clipforge_)?(.+?)_\d{8}_\d{6}\.mp4$", name)
    return m.group(1) if m else ""


def release_assets() -> list[dict] | None:
    """Dateien im Release; None = nicht abrufbar (dann nichts aus der Liste entfernen)."""
    try:
        r = subprocess.run(["gh", "api", f"repos/{REPO}/releases/tags/{TAG}"], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout).get("assets", []) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def merge(index: dict, rows: list[dict], assets: dict, camp_name: str) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for r in rows:
        f = r.get("file")
        if not f:
            continue
        ch = r.get("streamer") or r.get("channel") or streamer_of(f)
        hook = (r.get("hook") or "").split(" | ")[0]
        e = index.get(f, {})
        if hook:
            e["hook"] = hook
        for k in ("quality", "game"):
            if r.get(k) not in (None, ""):
                e[k] = r[k]
        e.update({"file": f, "streamer": ch, "score": float(r.get("score") or e.get("score") or 0),
                  "campaign": r.get("campaign", camp_name if camp_name != "auto" else "") or e.get("campaign", ""),
                  "caption": publisher.build_caption(ch, hook, tags=os.getenv("CAPTION_TAGS") or None),
                  "source": r.get("vod_link") or e.get("source", ""),
                  "added": e.get("added") or (assets.get(f) or {}).get("created_at") or now})
        if f in assets:
            e["url"], e["bytes"] = assets[f]["browser_download_url"], assets[f]["size"]
        index[f] = e


def campaign_of_channel(streamer: str) -> str:
    """Aktive Kampagne, deren "channels" diesen Streamer enthält (z. B. marcopenge -> apn)."""
    st = streamer.lower()
    if not st:
        return ""
    for f in sorted((ROOT / "config/campaigns").glob("*.json")):
        if campaign.is_active(f.stem) and st in {str(x).lower() for x in campaign.raw(f.stem).get("channels") or []}:
            return f.stem
    return ""


def fix_captions(index: dict) -> None:
    """Beschreibung immer passend zur Kampagne (Pflicht-Hashtags); Lacy-Clips gehören zur Lacy-Kampagne."""
    old = os.environ.get("CAMPAIGN")
    over_file = ROOT / "docs/caption_overrides.json"
    overrides = json.loads(over_file.read_text(encoding="utf-8")) if over_file.exists() else {}
    try:
        for c in index.values():
            st = str(c.get("streamer", ""))
            # Clip eines Kampagnen-Creators (z. B. marlon_…mp4 vom Mac) gehört zu dessen Kampagne
            camp = c.get("campaign") or (st if st and campaign.is_active(st) else "") or campaign_of_channel(st)
            if camp and not campaign.is_active(camp):  # beendete Kampagne (z. B. ClipUp): keine Pflicht-Tags mehr
                camp = ""
            c["campaign"] = camp
            os.environ["CAMPAIGN"] = camp
            head = (c.get("caption") or "").split("\n\n")[0]
            if "rastet" in head or not head.strip():
                head = ""
            if c.get("hook"):  # Beschreibung beginnt mit dem Hook, der im Video steht
                head = str(c["hook"]).split(" | ")[0]
            elif camp:
                import captions
                head = captions.pick_hook(c.get("streamer", ""), c["file"], "en", fresh=False)
            c["caption"] = publisher.build_caption(c.get("streamer", ""), head)
            if c.get("file") in overrides:  # von Hand geschriebene Beschreibung passend zur Story
                c["caption"] = overrides[c["file"]]
    finally:
        if old is None:
            os.environ.pop("CAMPAIGN", None)
        else:
            os.environ["CAMPAIGN"] = old


def rank_key(c: dict) -> tuple:
    """Bester Clip zuerst: Reaktion/Drama im Clip (quality), dann Chat-/Ton-Spitze, dann neuer."""
    return (float(c.get("quality") or 0), float(c.get("score") or 0), str(c.get("added", "")))


def keep_channels() -> set[str]:
    """Kanäle aller Kampagnen mit "keep": true (z. B. APN/marcopenge): deren Clips bleiben immer in der App."""
    out = set()
    for f in (ROOT / "config/campaigns").glob("*.json"):
        d = campaign.raw(f.stem)
        if d.get("keep"):
            out |= {str(x).lower() for x in d.get("channels") or []}
    return out


def best_only(index: dict, keep: int, hours: float, now: datetime | None = None) -> tuple[dict, list[str]]:
    """Nur die besten 'keep' Clips behalten: aus den letzten 'hours' Stunden die besten; reicht das nicht,
    mit den neuesten auffüllen. Rückgabe: (behaltene Clips, zu löschende Dateinamen)."""
    if keep <= 0 or len(index) <= keep:
        return index, []
    now = now or datetime.now(timezone.utc)

    def age_h(c):
        try:
            t = datetime.fromisoformat(str(c.get("added", "")).replace("Z", "+00:00"))
            return (now - t).total_seconds() / 3600
        except ValueError:
            return 10**9
    def protected(c):  # nie automatisch löschen: Edits und Mac-Kampagnen (YouTube, "keep": true)
        camp = str(c.get("campaign") or c.get("streamer") or "")
        return (c.get("kind") == "edit" or str(c.get("file", "")).startswith("edit_") or bool(campaign.raw(camp).get("keep"))
                or (c.get("streamer") or streamer_of(str(c.get("file", "")))) in keep_channels())
    safe = {k: v for k, v in index.items() if protected(v)}
    index = {k: v for k, v in index.items() if k not in safe}
    if len(index) <= keep:
        return {**index, **safe}, []
    recent = sorted((c for c in index.values() if age_h(c) <= hours), key=rank_key, reverse=True)
    rest = sorted((c for c in index.values() if age_h(c) > hours), key=lambda c: str(c.get("added", "")), reverse=True)
    kept = (recent + rest)[:keep]
    names = {c["file"] for c in kept}
    return {**{k: v for k, v in index.items() if k in names}, **safe}, [k for k in index if k not in names]


def delete_assets(names: list[str]) -> None:
    for n in names:
        r = subprocess.run(["gh", "release", "delete-asset", TAG, n, "-R", REPO, "-y"],
                           capture_output=True, text=True, timeout=60)
        print("Gelöscht (nicht unter den besten):" if r.returncode == 0 else "Löschen fehlgeschlagen:", n)


def make_preview(src: Path, dest: Path) -> bool:
    """Kleine Abspiel-Version (540p) fürs Handy; die volle 1080p-Datei bleibt zum Herunterladen."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                        "-vf", "scale=540:-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "27",
                        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(dest)],
                       capture_output=True, timeout=300)
    return r.returncode == 0 and dest.exists() and dest.stat().st_size > 10_000


def ensure_previews(index: dict, limit: int) -> None:
    """Clips ohne Vorschau: (lokal oder aus dem Release) verkleinern und zu Cloudinary hochladen.
    GitHub liefert Release-Dateien als Download aus – Safari (iPhone) spielt sie nicht im Player ab."""
    import tempfile
    if not (os.getenv("CLOUDINARY_CLOUD_NAME") and os.getenv("CLOUDINARY_UPLOAD_PRESET")):
        print("Vorschau übersprungen: Cloudinary nicht eingerichtet")
        return
    todo = [c for c in sorted(index.values(), key=lambda c: c.get("added", ""), reverse=True) if not c.get("preview")][:limit]
    with tempfile.TemporaryDirectory(prefix="prev_") as td:
        for c in todo:
            src = OUT / c["file"]
            if not src.exists():
                dl = subprocess.run(["gh", "release", "download", TAG, "-R", REPO, "-p", c["file"], "-D", td, "--clobber"],
                                    capture_output=True, timeout=300)
                src = Path(td) / c["file"]
                if dl.returncode or not src.exists():
                    continue
            prev = Path(td) / ("prev_" + c["file"])
            try:
                if make_preview(src, prev):
                    c["preview"] = publisher.host_video(prev)
                    print("Vorschau:", c["file"])
            except (publisher.PublishError, OSError, subprocess.TimeoutExpired) as exc:
                print("Vorschau fehlgeschlagen:", c["file"], exc)
            finally:
                prev.unlink(missing_ok=True)
                if src.parent == Path(td):
                    src.unlink(missing_ok=True)


def latest_remote_index() -> dict:
    """docs/clips.json vom GitHub-Stand (origin): andere Läufe haben dort evtl. neuere Clips mit Bewertung."""
    branch = os.getenv("GITHUB_REF_NAME", "main")
    try:
        subprocess.run(["git", "fetch", "-q", "origin", branch], cwd=ROOT, capture_output=True, timeout=60)
        r = subprocess.run(["git", "show", f"origin/{branch}:docs/clips.json"], cwd=ROOT,
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            return {c["file"]: c for c in json.loads(r.stdout).get("clips", [])}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {}


def main() -> int:
    index = {}
    if INDEX.exists():
        index = {c["file"]: c for c in json.loads(INDEX.read_text(encoding="utf-8")).get("clips", [])}
    if os.getenv("KEEP_BEST") and os.getenv("GITHUB_ACTIONS") == "true":
        for k, v in latest_remote_index().items():  # Bewertungen neuerer Clips anderer Läufe übernehmen
            index.setdefault(k, v)
    known = set(index)
    if len(sys.argv) > 2 and sys.argv[1] == "--merge":  # eigene Einträge (z. B. nach Push-Konflikt) übernehmen
        for c in json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")).get("clips", []):
            old = dict(index.get(c["file"], {}))
            if str(old.get("asset_updated") or "") > str(c.get("asset_updated") or ""):
                continue  # anderer Lauf hat den Clip inzwischen neu geschnitten: veralteten Eintrag nicht zurückschreiben
            if c.get("asset_updated") and c.get("asset_updated") != old.get("asset_updated"):
                old.pop("preview", None)  # neu geschnittene Datei: alte Vorschau verwerfen
            index[c["file"]] = {**old, **{k: v for k, v in c.items() if v not in ("", None)}}
    listed = release_assets()
    assets = {a["name"]: a for a in (listed or []) if a["name"].endswith(".mp4")}
    camp = os.getenv("CAMPAIGN", "").strip().lower()
    rows = []
    for rep in ("vod_report.json", "monitor_report.json"):
        p = OUT / rep
        if p.exists():
            rows += json.loads(p.read_text(encoding="utf-8")).get("clips", [])
    merge(index, rows, assets, camp)
    for name, a in assets.items():  # ältere Clips ohne Bericht trotzdem zeigen
        if name not in index:
            index[name] = {"file": name, "streamer": streamer_of(name), "score": 0, "campaign": "",
                           "caption": publisher.build_caption(streamer_of(name)), "source": "",
                           "added": a.get("created_at", ""), "url": a["browser_download_url"], "bytes": a["size"]}
        else:
            index[name].setdefault("url", a["browser_download_url"])
        e = index[name]
        if e.get("asset_updated") and e["asset_updated"] != a.get("updated_at"):
            e.pop("preview", None)  # Datei wurde neu geschnitten -> neue Vorschau
        e["asset_updated"] = a.get("updated_at", "")
        e["bytes"] = a["size"]
    index = {k: v for k, v in index.items() if k in assets or listed is None}  # gelöschte Assets entfernen (auch alle)
    hidden_file = ROOT / "docs/hidden.json"  # nicht zum Hochladen geeignet (Nacktheit, 50 s, kaputte Facecam …)
    hidden = set(json.loads(hidden_file.read_text(encoding="utf-8"))) if hidden_file.exists() else set()
    index = {k: v for k, v in index.items() if k not in hidden}
    # ersetzte Live-Clips (neu geschnitten unter neuem Namen) aus der Liste nehmen
    for r in rows:
        if r.get("replaces") and r["replaces"] in index and r.get("file") in index:
            index.pop(r["replaces"], None)
    keep = int(os.getenv("KEEP_BEST", "0") or 0)  # z. B. 3: App zeigt nur die 3 besten, Rest wird gelöscht
    if keep and not (len(sys.argv) > 1 and sys.argv[1] == "--merge"):
        index, drop = best_only(index, keep, float(os.getenv("KEEP_HOURS", "24")))
        if drop and assets:  # nur Clips löschen, deren Bewertung bekannt ist (nie unbekannte neue Clips)
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=float(os.getenv("KEEP_HOURS", "24")))).isoformat()
            delete_assets([d for d in drop if d in assets and
                           (d in known or str(assets[d].get("created_at", "")) < cutoff)])  # Waisen erst nach 24 h
    elif keep:  # --merge nach Push-Konflikt: nur filtern, gelöscht wurde schon
        index, _ = best_only(index, keep, float(os.getenv("KEEP_HOURS", "24")))
    fix_captions(index)
    ensure_previews(index, int(os.getenv("PREVIEW_MAX", "25")))
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "repo": REPO, "clips": sorted(index.values(), key=lambda c: c.get("added", ""),
                                                               reverse=True)}, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    print(f"Index: {len(index)} Clips")
    return 0


if __name__ == "__main__":
    sys.exit(main())
