#!/usr/bin/env python3
"""CLIPFORGE-Helfer für den Mac – erledigt alles in einem Rutsch:

  1. Prüft den Mac (macOS, Python, Homebrew, FFmpeg, Claude-App/CLI, wo CLIPFORGE liegt)
  2. Holt den neuesten CLIPFORGE-Stand von GitHub nach ~/CLIPFORGE (venv, .env und output bleiben)
  3. Installiert fehlende Pakete (yt-dlp, Whisper, Pillow, OpenCV, NudeNet)
  4. Macht Clips (Standard: Marlon-Kampagne aus dem Whop-Video)
  5. Schreibt einen Bericht auf den Schreibtisch: ~/Desktop/clipforge_bericht.txt  -> an Claude schicken

Start (Terminal):
  curl -fsSL https://raw.githubusercontent.com/mom1627/CLIPFORGE/main/scripts/mac_helper.py -o ~/Desktop/clipforge_mac.py
  python3 ~/Desktop/clipforge_mac.py

Andere Kampagne/Video:  python3 ~/Desktop/clipforge_mac.py --campaign foltyn --url "https://www.youtube.com/watch?v=..."
Nur prüfen:              python3 ~/Desktop/clipforge_mac.py --check
Keine Schlüssel werden gelesen oder verschickt; der Bericht enthält nur Versionsnummern und Pfade.
"""
from __future__ import annotations
import argparse, io, os, platform, plistlib, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path

HOME = Path.home()
TARGET = HOME / "CLIPFORGE"
REPO_ZIP = "https://codeload.github.com/mom1627/CLIPFORGE/zip/refs/heads/main"
KEEP = {"venv", ".env", "output", ".git"}  # beim Aktualisieren nie überschreiben
PKGS = ["yt-dlp", "faster-whisper", "Pillow>=10", "opencv-python-headless<5", "nudenet>=3.4,<4", "streamlink>=8,<9"]
REPORT = HOME / "Desktop" / "clipforge_bericht.txt"
LINES: list[str] = []


def say(msg: str = "") -> None:
    print(msg, flush=True)
    LINES.append(msg)


def sh(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)


def which(name: str) -> str:
    extra = ["/opt/homebrew/bin", "/usr/local/bin", str(HOME / ".local/bin"), str(HOME / ".claude/local")]
    return shutil.which(name, path=os.pathsep.join([os.environ.get("PATH", "")] + extra)) or ""


def app_version(app: str) -> str:
    p = Path("/Applications") / app / "Contents/Info.plist"
    try:
        return plistlib.loads(p.read_bytes()).get("CFBundleShortVersionString", "?")
    except OSError:
        return "nicht installiert"


def find_clipforge() -> list[Path]:
    found = []
    for base in [HOME, HOME / "Downloads", HOME / "Desktop", HOME / "Documents"]:
        for depth in ("*", "*/*"):
            for p in base.glob(f"{depth}/scripts/vod_clips.py"):
                root = p.parent.parent
                if root not in found and "Library" not in root.parts:
                    found.append(root)
    return found


def check() -> dict:
    say("== CLIPFORGE Mac-Bericht ==")
    say(f"Zeit: {time.strftime('%Y-%m-%d %H:%M')}")
    say(f"macOS: {platform.mac_ver()[0] or platform.platform()}  ({platform.machine()})")
    say(f"Python (dieses Skript): {sys.version.split()[0]}  {sys.executable}")
    info = {}
    for name in ("brew", "ffmpeg", "python3.12", "claude", "node", "git"):
        path = which(name)
        ver = ""
        if path:
            flag = "-version" if name == "ffmpeg" else "--version"
            ver = sh([path, flag], 20)[1].splitlines()[0][:80] if sh([path, flag], 20)[1] else ""
        info[name] = path
        say(f"{name:11s}: {'FEHLT' if not path else path}  {ver}")
    say(f"Claude-App: {app_version('Claude.app')}")
    roots = find_clipforge()
    say("CLIPFORGE-Ordner gefunden: " + (", ".join(str(r) for r in roots) or "keiner"))
    for r in roots:
        hidden = any(part.startswith(".") for part in r.relative_to(HOME).parts) if r.is_relative_to(HOME) else False
        say(f"  {r}: {'VERSTECKT (Remote Control kann ihn nicht freigeben)' if hidden else 'ok'}"
            f", venv={'ja' if (r / 'venv').exists() else 'nein'}")
    say(f"~/CLIPFORGE/venv: {'ja' if (TARGET / 'venv/bin/python').exists() else 'nein'}")
    if not info["claude"]:
        say("-> Claude Code (Terminal) fehlt. Installieren:  curl -fsSL https://claude.ai/install.sh | bash")
    return info


def update_code() -> None:
    say("\n== Neuesten Stand holen ==")
    data = urllib.request.urlopen(REPO_ZIP, timeout=120).read()
    TARGET.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        prefix = z.namelist()[0].split("/")[0] + "/"
        n = 0
        for name in z.namelist():
            rel = name[len(prefix):]
            if not rel or rel.split("/")[0] in KEEP:
                continue
            dest = TARGET / rel
            if name.endswith("/"):
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(name))
            n += 1
    for f in ("start.command", "setup_mac.sh", "install_mac.command", "Claude_auf_Mac.command"):
        if (TARGET / f).exists():
            (TARGET / f).chmod(0o755)
    starter = TARGET / "Claude_auf_Mac.command"
    if starter.exists():  # Verknüpfung auf den Schreibtisch: Doppelklick startet Claude auf diesem Mac
        desk = HOME / "Desktop" / "Claude auf Mac starten.command"
        shutil.copy2(starter, desk); desk.chmod(0o755)
        say(f"Startknopf auf dem Schreibtisch: {desk}")
    say(f"{n} Dateien nach {TARGET} aktualisiert (venv, .env, output unverändert).")


def ensure_env(info: dict) -> Path:
    say("\n== Werkzeuge ==")
    if not info.get("ffmpeg"):
        if info.get("brew"):
            say("Installiere FFmpeg über Homebrew …")
            code, out = sh([info["brew"], "install", "ffmpeg"], 1800)
            say("FFmpeg " + ("installiert" if code == 0 else "FEHLER: " + out[-300:]))
        else:
            say("FFmpeg fehlt und Homebrew fehlt: erst https://brew.sh installieren, dann dieses Skript neu starten.")
            raise SystemExit(1)
    py = TARGET / "venv/bin/python"
    if not py.exists():
        base = info.get("python3.12") or sys.executable
        say(f"Erstelle venv mit {base} …")
        code, out = sh([base, "-m", "venv", str(TARGET / "venv")], 300)
        if code:
            say("venv FEHLER: " + out[-300:]); raise SystemExit(1)
    say("Installiere/aktualisiere Pakete (kann beim ersten Mal ein paar Minuten dauern) …")
    code, out = sh([str(py), "-m", "pip", "install", "-q", "--upgrade", "pip", *PKGS], 3600)
    say("Pakete " + ("ok" if code == 0 else "FEHLER: " + out[-400:]))
    ytdlp = py.parent / "yt-dlp"
    say(f"yt-dlp: {'ok ' + sh([str(ytdlp), '--version'], 30)[1] if ytdlp.exists() else 'FEHLT im venv'}")
    return py


def make_clips(py: Path, campaign: str, url: str, count: int) -> list:
    say(f"\n== Clips machen: Kampagne {campaign} ==\nVideo: {url}")
    env = dict(os.environ, CAMPAIGN=campaign, CLIPFORGE_LOCAL="1", VOD_URL=url, MAX_CLIPS=str(count),
               VIDEO_WIDTH="1080", CAPTION_STYLE="glow",
               # yt-dlp & Co. liegen im CLIPFORGE-venv -> dieser Ordner muss zuerst im PATH stehen
               PATH=os.pathsep.join([str(py.parent), "/opt/homebrew/bin", "/usr/local/bin", os.environ.get("PATH", "")]))
    out = TARGET / "output"
    before = set(out.glob("*.mp4")) if out.exists() else set()
    out.mkdir(exist_ok=True)
    log = out / "lauf.log"  # volle Ausgabe nur in die Datei – sonst läuft Claudes Kontextfenster voll
    proc = subprocess.Popen([str(py), "-u", "scripts/vod_clips.py"], cwd=TARGET, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    keep = ("FFPROBE_OK", "UEBERSPRUNGEN", "Fehler", "ERROR", "Sign in", "Traceback", "Error")
    shown = 0
    with open(log, "w", encoding="utf-8") as lf:
        for line in proc.stdout:
            lf.write(line)
            if any(k in line for k in keep) and shown < 40:  # nur kurze, wichtige Zeilen anzeigen
                short = line.rstrip()[:220]
                print(short, flush=True); LINES.append(short); shown += 1
    proc.wait()
    say(f"Volles Protokoll: {log}")
    new = sorted(set(out.glob("*.mp4")) - before) if out.exists() else []
    say(f"\nFertig (Code {proc.returncode}). Neue Clips: {len(new)}")
    for f in new:
        say(f"  {f}")
    if new:
        sh(["open", str(out)])
    return new


REPO = "mom1627/CLIPFORGE"


def upload_to_app(files: list[Path]) -> None:
    """Fertige Clips ins GitHub-Release 'clips' laden und die Handy-App (ClipForge) aktualisieren.
    Braucht die GitHub-CLI 'gh' mit einmaliger Anmeldung (gh auth login) – kein Schlüssel im Skript."""
    if not files:
        return
    gh = which("gh")
    if not gh and which("brew"):
        say("Installiere GitHub-CLI (gh) …")
        sh([which("brew"), "install", "gh"], 900)
        gh = which("gh")
    if not gh:
        say("Hochladen übersprungen: GitHub-CLI fehlt (brew install gh).")
        return
    if sh([gh, "auth", "status"], 30)[0] != 0:
        say("Hochladen übersprungen: einmal im Terminal anmelden:  gh auth login   (GitHub.com → HTTPS → Browser)")
        return
    ok = []
    for f in files:
        code, out = sh([gh, "release", "upload", "clips", str(f), "--clobber", "-R", REPO], 900)
        say(("Hochgeladen: " if code == 0 else "Upload FEHLER: ") + f.name + ("" if code == 0 else " " + out[-200:]))
        if code == 0:
            ok.append(f)
    if ok:
        code, out = sh([gh, "workflow", "run", "app-update.yml", "-R", REPO], 60)
        say("App wird aktualisiert (ca. 3–5 min): https://mom1627.github.io/CLIPFORGE/" if code == 0
            else "App-Update FEHLER: " + out[-200:])


def campaign_sources() -> list[str]:
    """Alle YouTube-Quellvideos aktiver Kampagnen, die in der Cloud noch fehlen (Feld youtube_sources)."""
    import json as _j, re as _re, urllib.request as _u
    out = []
    for p in sorted((TARGET / "config/campaigns").glob("*.json")):
        try:
            d = _j.loads(p.read_text())
        except ValueError:
            continue
        if not d.get("active"):
            continue
        for u in d.get("youtube_sources", []):
            m = _re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", u)
            if not m:
                continue
            try:  # schon in der Cloud? dann überspringen
                _u.urlopen(_u.Request(f"https://github.com/{REPO}/releases/download/sources/{m.group(1)}.mp4",
                                      method="HEAD"), timeout=30)
                say(f"Schon in der Cloud: {p.stem} {m.group(1)}"); continue
            except Exception:
                out.append(u)
    say(f"Fehlende Quellvideos: {len(out)}")
    return out


def upload_sources(py: Path, urls: list[str]) -> None:
    """YouTube-Quellvideos einmal am Mac laden und ins GitHub-Release 'sources' legen (mit .info.json: Titel,
    Dauer, Meistgesehen-Heatmap). Danach kann der GitHub-Agent jederzeit Clips daraus machen."""
    gh = which("gh")
    if not gh or sh([gh, "auth", "status"], 30)[0] != 0:
        say("Quellen-Upload braucht die GitHub-CLI: brew install gh  und  gh auth login"); return
    src = TARGET / "sources"; src.mkdir(exist_ok=True)
    ytdlp = str(py.parent / "yt-dlp")
    if sh([gh, "release", "view", "sources", "-R", REPO], 30)[0] != 0:
        sh([gh, "release", "create", "sources", "-R", REPO, "--title", "Quellvideos (vom Mac)",
            "--notes", "Quellvideos für Kampagnen, die YouTube nutzen (GitHub-Server werden von YouTube blockiert).",
            "--latest=false"], 60)
    import json as _j
    for u in urls:
        say(f"Lade Quelle: {u}")
        code, out = sh([ytdlp, "--no-playlist", "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]",
                        "--merge-output-format", "mp4", "--write-info-json", "-o", str(src / "%(id)s.%(ext)s"), u], 3600)
        if code:
            say("Download FEHLER: " + out[-200:]); continue
        vid = sh([ytdlp, "--no-playlist", "--get-id", u], 120)[1].splitlines()[-1].strip()
        mp4, info = src / f"{vid}.mp4", src / f"{vid}.info.json"
        if info.exists():  # nur die nötigen Felder behalten
            d = _j.loads(info.read_text())
            keep = {k: d.get(k) for k in ("id", "title", "duration", "heatmap", "channel", "webpage_url", "timestamp")}
            info.write_text(_j.dumps(keep))
        for f in (mp4, info):
            if f.exists():
                code, out = sh([gh, "release", "upload", "sources", str(f), "--clobber", "-R", REPO], 3600)
                say(("Hochgeladen: " if code == 0 else "Upload FEHLER: ") + f.name)
        say(f"Cloud-Quelle: https://github.com/{REPO}/releases/download/sources/{vid}.mp4")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campaign", default="marlon")
    ap.add_argument("--url", default="https://www.youtube.com/watch?v=MgXKzk8u6ng")
    ap.add_argument("--clips", type=int, default=6)
    ap.add_argument("--check", action="store_true", help="nur prüfen, nichts ändern")
    ap.add_argument("--update", action="store_true", help="nur neuesten Stand holen (für den Startknopf)")
    ap.add_argument("--no-upload", action="store_true", help="Clips nur lokal behalten (nicht in die App)")
    ap.add_argument("--upload-source", action="store_true",
                    help="Quellvideo(s) aus --url (Komma getrennt) für den GitHub-Agenten hochladen")
    ap.add_argument("--only-clips", action="store_true",
                    help="nur Clips machen (für Claude am Mac): kurze Ausgabe, kein Update/keine Installation")
    a = ap.parse_args()
    a.url_given = any(x == "--url" or x.startswith("--url=") for x in sys.argv[1:])
    if a.update:
        try:
            update_code()
        except Exception as exc:
            print("Update übersprungen:", exc)
        return 0
    if a.upload_source:
        py = TARGET / "venv/bin/python"
        urls = [u.strip() for u in a.url.split(",") if u.strip()] if a.url_given else campaign_sources()
        upload_sources(py, urls)
        REPORT.write_text("\n".join(LINES) + "\n", encoding="utf-8")
        return 0
    if a.only_clips:
        py = TARGET / "venv/bin/python"
        if not py.exists():
            print("venv fehlt – erst ohne --only-clips ausführen."); return 1
        new = make_clips(py, a.campaign, a.url, a.clips)
        if not a.no_upload:
            upload_to_app(new)
        REPORT.write_text("\n".join(LINES) + "\n", encoding="utf-8")
        return 0
    try:
        info = check()
        if not a.check:
            update_code()
            py = ensure_env(info)
            new = make_clips(py, a.campaign, a.url, a.clips)
            if not a.no_upload:
                upload_to_app(new)
    except SystemExit:
        pass
    except Exception as exc:
        say(f"\nFEHLER: {type(exc).__name__}: {exc}")
    finally:
        try:
            REPORT.write_text("\n".join(LINES) + "\n", encoding="utf-8")
            print(f"\nBericht gespeichert: {REPORT}  -> diese Datei an Claude schicken.")
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
