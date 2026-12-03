#!/usr/bin/env python3
"""Öffentliche Seite im Browser (Chromium/Playwright) öffnen: Text + JSON-Antworten ins Log, Screenshot speichern.
Für Seiten, die aus der Claude-Sitzung nicht erreichbar sind (z. B. Kampagnen-Seiten). YouTube: Titel, Kanal,
Beschreibung, Kapitel über yt-dlp (ohne Download)."""
import json, os, re, subprocess, sys
from pathlib import Path

OUT = Path("page_out"); OUT.mkdir(exist_ok=True)


def youtube(url: str, n: int) -> None:
    r = subprocess.run(["yt-dlp", "--skip-download", "--dump-json", "--no-warnings", url],
                       capture_output=True, text=True, timeout=180)
    if r.returncode == 0:
        d = json.loads(r.stdout)
        keep = {k: d.get(k) for k in ("title", "channel", "channel_url", "uploader", "upload_date", "duration",
                                        "view_count", "like_count", "description", "chapters", "tags", "is_live",
                                        "was_live", "release_timestamp")}
        print(f"=== YOUTUBE {n} ===\n" + json.dumps(keep, ensure_ascii=False, indent=1)[:12000], flush=True)
        (OUT / f"youtube_{n}.json").write_text(json.dumps(keep, ensure_ascii=False, indent=1))
    else:
        print(f"=== YOUTUBE {n} yt-dlp FEHLER ===\n{r.stderr[-800:]}", flush=True)


def page(url: str, n: int) -> None:
    from playwright.sync_api import sync_playwright
    jsons, streams = [], []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 2000},
                        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36")

        def on_resp(resp):
            if ".m3u8" in resp.url and resp.url not in streams:  # Videolinks (z. B. Kick-Aufzeichnung)
                streams.append(resp.url)
            try:
                if "json" in (resp.headers.get("content-type") or "") and len(jsons) < 30:
                    jsons.append((resp.url, resp.text()[:6000]))
            except Exception:
                pass
        pg.on("response", on_resp)
        try:
            pg.goto(url, wait_until="networkidle", timeout=60000)
        except Exception:  # Videoseiten werden nie "still" – Inhalt ist trotzdem da
            pass
        pg.wait_for_timeout(4000)
        for sel in ("text=Requirements", "text=Rules", "text=Read more", "text=Show more"):
            try:
                pg.click(sel, timeout=1500); pg.wait_for_timeout(800)
            except Exception:
                pass
        text = pg.inner_text("body")
        links = pg.eval_on_selector_all("a[href]", "els => els.map(e => e.innerText.trim().slice(0,60) + ' -> ' + e.href)")
        pg.screenshot(path=str(OUT / f"page_{n}.png"), full_page=True)
        b.close()
    print(f"=== SEITE {n}: {url} ===\n{text[:15000]}", flush=True)
    print(f"=== LINKS {n} ===\n" + "\n".join(links[:80]), flush=True)
    for u in streams[:10]:
        print(f"=== STREAM {u}", flush=True)
    for u, t in jsons:
        print(f"=== JSON {u} ===\n{t}", flush=True)


MEDIA = (".webp", ".png", ".jpg", ".jpeg", ".gif", ".mp4", ".mov", ".webm", ".pdf")


def media(url: str, n: int) -> None:
    """Bild/Video/PDF direkt laden (z. B. Kampagnen-Referenzdateien) -> Release debug."""
    import urllib.request
    from urllib.parse import urlparse
    name = Path(urlparse(url).path).name or f"datei_{n}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=120).read()
    (OUT / f"ref_{n}_{name}").write_bytes(data)
    print(f"=== DATEI {n}: {name} ({len(data)} Bytes) ===", flush=True)


def main() -> int:
    urls = [u.strip() for u in re.split(r"[\s,]+", os.getenv("URLS", "")) if u.strip()]
    for i, u in enumerate(urls):
        try:
            if u.lower().split("?")[0].endswith(MEDIA):
                media(u, i); continue
            if "youtube.com" in u or "youtu.be" in u:
                youtube(u, i)
            page(u, i)
        except Exception as exc:
            print(f"=== FEHLER {u}: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
