# CLIPFORGE – Übergabe (Stand 30.11.2026)

Lies diese Datei ganz, bevor du etwas änderst. Danach `CLAUDE.md` (Regeln) und `config/campaigns/*.json`.
**Neue Sitzung? Zuerst Abschnitt 10 (Nutzer, Vorlieben, letzter Stand) lesen.**

## 1. Ziel

Twitch-/YouTube-Streamer überwachen, Highlights als **genau 60-s-Clips 9:16 (1080×1920)** schneiden:
oben **Webcam des Streamers**, unten Gameplay, weißer **Titel-Kasten** + roter **Zitat-Kasten** (echtes Zitat)
an der Naht, Untertitel. Clips werden für **Clipping-Kampagnen** (Content Rewards / Reach Clipping) gepostet;
der Nutzer lädt sie meist selbst hoch (TikTok `volta_ro`, Reels, Shorts, X) und reicht sie ein.
Nutzer spricht Deutsch, will kurze klare Schritte, günstigsten Weg, keine Schlüssel im Chat/Repo.

## 2. Wo läuft was

| Teil | Ort | Zweck |
|---|---|---|
| Cloud-Clips aus Aufzeichnungen | `.github/workflows/vod-clips.yml` → `scripts/vod_clips.py` | Hauptweg. Nur manuell starten. |
| Live-Monitor **24/7** | `.github/workflows/monitor.yml` → `scripts/monitor.py` | startet sich am Ende selbst neu (Kette, Warteschlange `clipforge-live`, nur nach ≥30 min + grünen Tests); bewertet alle freigegebenen Live-Streamer per Helix (meiste Zuschauer, `PRIORITY_CHANNELS` ohnepixel,trymacs ×3, 40-min-Sitzungen); `CAMPAIGN=auto` (Lacy→lacy, sonst keine); IRL als Vollbild; postet nur mit `AUTO_PUBLISH=1` |
| Kampagnen-Automatik | `.github/workflows/auto-campaigns.yml` | alle 3 h: vod-clips ohne Kampagne (GTA, 72 h) + lacy |
| Cinematic-Edit | `.github/workflows/edit.yml` → `scripts/cinematic_edit.py` | Fan-Edit-Stil (Schnitte, Blitze, Wanted-Sterne, Polizeilicht, „MADE BY VOLTA“) aus meistgesehenen GTA-VI-Twitch-Clips der Woche; `SOURCE=` eigene Dateien am Mac |
| Gesperrte Seiten lesen | `.github/workflows/read-page.yml` → `scripts/read_page.py` | Kampagnen-Seiten (reachclipping.com, Google Docs öffentlich) im Runner-Browser: Text ins Log, Screenshot → Release `debug`. YouTube-Infos nur teilweise (Bot-Check) |
| Mac-Helfer | `scripts/mac_helper.py`, `Claude_auf_Mac.command` | Bericht, Update nach `~/CLIPFORGE`, Pakete, Clips; Doppelklick-Starter für Claude am Mac (repariert Umleitung/Modell „auto“) |
| Handy-/Mac-App | `docs/` (GitHub Pages) → https://mom1627.github.io/CLIPFORGE/ | Clips ansehen, herunterladen (1080p), Beschreibung kopieren, „Heruntergeladen“-Markierung, lokal löschen |
| App-Pflege | `.github/workflows/app-update.yml` → `scripts/update_index.py` | Liste `docs/clips.json`, 540p-Vorschauen (Cloudinary), Clips löschen (`delete_files`, `delete_before`) |
| Mac-App (lokal) | `app/`, `./start.command` → http://127.0.0.1:8787 | alte lokale Oberfläche; Mac-Kopie ist ZIP ohne git |
| Clips (Dateien) | GitHub Release `clips` | MP4 + `clips.json` (Quell-Metadaten je VOD-Clip) |
| Debug-Standbilder | Release `debug` | 16:9-Vollbilder je Clip (Facecam-Position prüfen) |

Repo ist **öffentlich** (unbegrenzte Actions-Minuten). Secrets/Variablen in GitHub: `TWITCH_CLIENT_ID/SECRET`,
`BUFFER_API_KEY` (Secret), `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_UPLOAD_PRESET` (= `clipforge`, unsigned), `AUTO_PUBLISH`,
`APPROVED_CHANNELS`, `ALLOWED_GAMES`. Niemals Werte ins Repo schreiben.

## 3. vod-clips.yml – Eingaben

- `campaign` – Name aus `config/campaigns/` (`clipup`, `lacy`, `dylanpage`, `bendadonnn`); leer = keine Kampagne
- `streamers` – Twitch-Logins (sonst Kampagnen-Kanäle bzw. Freigabeliste)
- `hours` (≤168), `max_clips` (≤12), `title_filter`
- `vod_url` – direkte Aufzeichnung (z. B. YouTube); **YouTube blockiert GitHub-Server** („Sign in to confirm you're not a bot“) → nur am Mac
- `redo_files` – vorhandene Clips aus dem Original-Stream **neu schneiden** (Quelle aus `clips.json`; Live-Clips `clipforge_<kanal>_<zeit>.mp4` werden über die Twitch-VOD-Zeit gefunden, ±20 s)
- Concurrency: eigene Warteschlange pro Kampagne und für `redo` (sonst ersetzt GitHub wartende Läufe).

Beispiel: `campaign=clipup, max_clips=8, hours=120, title_filter=""`.

## 4. Pipeline (vod_clips.produce) – Reihenfolge der Prüfungen

1. Kandidaten: Twitch-Chat-Spitzen (`chat_probe.py`, inoffizieller GQL-Endpunkt, vom Nutzer erlaubt) bzw. YouTube-„Meistgesehen“-Heatmap, sonst Audio-Spitzen. Stream-Anfang (15 min) übersprungen.
2. **Spiel-Kapitel**: Bei `game` in der Kampagne nur Momente im Twitch-Kapitel „Grand Theft Auto VI“; ohne Kapitel nur, wenn VOD-Titel „GTA“ enthält.
3. Schon vorhandene oder ausgeblendete Clips (`docs/hidden.json`) werden nicht erneut geschnitten.
4. **Webcam**: `config/cams.json` (von Hand: lacy, kaicenat, …) sonst **automatisch** `scripts/facecam.py` (OpenCV-Haar frontal+Profil in voller Auflösung, stabile Position in ≥2 von 8 Bildern). **Ohne Webcam kein Clip** (`REQUIRE_FACECAM=1` in beiden Workflows, `need_facecam` in Kampagnen). NudeNet ist dafür ungeeignet (verkleinert auf 320 px).
5. Layout (`live_capture.render_vertical`): Facecam max. 2× vergrößert, deblock+hqdn3d+cas, unscharfer Rand; Gameplay 4:5 unten (Kampagne `focus: creator` → Facecam 40 %).
6. Whisper-Untertitel; Kampagne `require_words` / `reject_words` prüfen (gesprochener Text).
7. Overlay (`captions.build_overlay_frames`, Pillow). **Standard-Stil `glow`** (Nutzerwunsch): gelbe Comic-Schrift (`config/fonts/LuckiestGuy`) mit schwarzem Rand + rotem Leuchten mittig an der Naht, **keine Kästen**. Hook = stärkster ganzer Satz aus dem Clip (`quote_hook`/`punch`), sonst wechselnde Vorlage ohne Wiederholung (`recent_hooks`); „loses his mind“/„Chat goes crazy“-Wiederholungen hat der Nutzer ausdrücklich bemängelt. Alter Stil `box`: Titel (`pick_hook`: Kampagnen-`title`/`titles` oder Vorlagen mit Anzeigenamen `DISPLAY`), Zitat (`pick_quote`, Schimpfwort-Filter nur mit `clean_quotes`), Logo (`campaign.paste_logo`), Untertitel über dem Logo. **Keine Emojis im Video** (Schrift kann sie nicht), in der Beschreibung schon.
8. Endkodierung CRF 17 (Zwischenschritt CRF 10), ffprobe-Prüfung 60,0 s / 1800 Frames.
9. **Gameplay-Prüfung** `scripts/gameplay_check.py` (Bewegung ≥ 6, kein großes Gesicht im Spielbereich), **Nacktheits-Filter** `scripts/safety.py` (NudeNet, an 17 echten Clips eingestellt).
10. Upload ins Release, `clips.json` ergänzen, App-Liste aktualisieren (Push mit fetch+reset+`--merge`, konfliktfrei).

## 5. Kampagnen (config/campaigns/*.json) – Regeln

**clipup** – **BEENDET am 29.11.2026** (`active: false`, kein Logo mehr, Monitor nimmt GTA-Streamer ohne Kampagne). War: ClipUp GTA VI, $0.30/1000 Views (nur US/UK/CA/AU; IG 30 %), ab 3.000 Views/Clip, max $150/Clip.
Offizielles Logo `config/campaign/logo.png` **unten rechts, 50 % Breite, ganzen Clip sichtbar, nie verdeckt/verändert**
(wie Beispiel im Google-Doc). `#gta6 #Clipup`. Nur GTA-Gameplay von Streamern, **Lacy ausgeschlossen** (eigene Kampagne),
Webcam Pflicht, Posts 60 Tage online, keine fremden Wasserzeichen. Regeln: Google-Doc in `rules`.

**lacy** – Reach Clipping, $12.5K Pool, Lacys GTA-Marathon ab 18.11.2026. **Kein Logo**, `#LACY` + Lacys Name,
Lacy im Fokus (Facecam 40 %, Webcam Pflicht), **nicht negativ** (neutrale `titles`), kein Hate-Farming,
Publikum ≥50 % englischsprachig, nur TikTok/Reels/Shorts/X, keine Collabs/Bots, eigene Thumbnails.
Jeder Clip ≥500 Views, insgesamt 750K für Auszahlung.

**dylanpage** – Dylan Page GTA-Marathon (YouTube `ylNDsCWeWGI`). Kein Logo, `#DylanPage`, alles Englisch,
Dylan immer im Fokus, keine irreführenden Titel (fester `title`), keine KI-Bilder/-Stimmen, eigene Edits.
**Nur am Mac möglich** (YouTube blockt Cloud): `CAMPAIGN=dylanpage CLIPFORGE_LOCAL=1 VOD_URL=… venv/bin/python scripts/vod_clips.py`.

**bendadonnn** – BenDaDonnn x Puffco GTA 6. Nur Bens Puffco-GTA-Stream; Puffco muss vorkommen (`require_words`),
**kein Glücksspiel** (`reject_words`), positiv, Webcam Pflicht. Twitch-Login `bendadonnn` **ungeprüft**.
Risiko: Cannabis-Inhalte verstoßen gegen TikTok/IG-Richtlinien → Nutzer gewarnt (eigenes Konto empfohlen).

**foltyn** – Foltyn GTA VI ($4.000). Nur NEUE GTA-6-Videos von youtube.com/@FoltynGaming3 (nur Mac). Pflicht-Tag in
**1. Zeile**: TikTok `@klfoltyn`, IG `@realfoltyn`, YT `@FoltynFamily` (`tag_line`). Kein Logo, nichts Negatives, Flüche-Filter,
≥0,75 % Engagement, T1-Publikum, keine Sponsor-Logos (Stake/Rainbet/Kalshi) im Clip.

**marlon** – siehe Abschnitt 9 (Whop-Video, nur Mac, `layout: blur`, `base_tags`).

Neue Kampagne = neue JSON-Datei; zusätzlich: `layout` (split/blur/fill), `base_tags` (statt #gta6), `tag_line`, `active`. Felder: `channels`, `exclude`, `logo`, `logo_pos`, `logo_width`, `hashtags`, `game`,
`language`, `need_facecam`, `focus`, `title`/`titles`, `require_words`, `reject_words`, `clean_quotes`, `rules`.

## 6. Handy-App (docs/)

`index.html` (ohne Build), `clips.json` (von `update_index.py`), `hidden.json` (ausgeblendet), `manifest.json`, `icon.png`.
Videos spielen über Cloudinary-Vorschauen (GitHub-Release-Dateien spielt Safari nicht ab). Beschreibung je Clip
wird passend zur Kampagne erzeugt (`fix_captions`, Lacy → `#LACY`). Echtes Löschen nur über `app-update.yml`.

## 7. Bekannte Grenzen / offene Punkte

- Facecam-Qualität hängt an der Quelle (Lacys Kamera filmt das Zimmer → Gesicht ~80 px). KI-Upscaling bewusst **nicht** eingebaut (Dylan-Regel verbietet KI-Material).
- Gameplay-Prüfung lässt scrollenden Abspann/Browser durch → manchmal von Hand ausblenden.
- Live-Monitor-Clips haben keine Quell-Metadaten (Neuschnitt nur über Zeit-Zuordnung).
- Buffer-Autoposting technisch fertig, aber `AUTO_PUBLISH` stand auf 0; nie mit echtem Konto bestätigt.
- BenDaDonnn-Kanalname prüfen; erster Lauf steht aus.
- Prüfe neue Clips immer per Standbild-Leiste (alle 10–12 s) auf: Webcam oben, GTA-Gameplay, Logo nur bei ClipUp.

## 7a. Qualitätsregeln (seit 26.11.2026, nach Nutzer-Beschwerde)

- **Seit 01.12.2026 wieder ALLE Spiele + IRL** (Nutzer will Kanal wachsen lassen): `STRICT_GAME` leer; IRL-Kategorien
  als Vollbild ohne Gameplay-/Webcam-Prüfung (nur Nacktheits-Filter), auch in VODs über Twitch-Kapitel. Hooks: Schock/
  Neugier-Vorlagen + mehr Drama-Wörter für Zitat-Hooks. (Alt: Nur GTA VI: Live-Monitor `STRICT_GAME=Grand Theft Auto VI` (unbekannte Kategorie = nein), Kategorie wird direkt
  vor jedem Schnitt erneut geprüft (Wechsel zu Just Chatting → kein Clip). VOD: ohne Twitch-Kapitel reicht der Titel
  nur noch bei Einzel-Kampagnen (Lacy, Dylan, Ben), nicht bei ClipUp (Hasan-Fall).
- **Platzierung**: Facecam braucht Gesicht in ≥4 von 8 Bildern; fertiger Clip muss oben in ≥40 % der Bilder ein
  Gesicht haben (`gameplay_check.cam_check`) und unten Gameplay ohne großes Gesicht (`full_check`), in beiden Pipelines.
- **Hooks**: Zitat-Hook nur als ganzer Satz (Satzanfang nach . ? !, Ende auf . ? !, kein Ende auf „in a“ usw.),
  sonst Vorlage. `QUOTE_HOOKS=0` schaltet Zitat-Hooks ganz ab.
- **App** (seit 28.11. gelockert, Nutzer bekam keine neuen Clips mehr): die besten `KEEP_BEST=10` Clips der letzten 48 h, `MIN_FUN=3` (Rang: Reaktion `quality`, dann Score); der Rest wird
  aus dem Release gelöscht. Live-Clips erscheinen **sofort** (`scripts/app_sync.py` nach jedem Upload).

## 8. Arbeitsweise (bitte einhalten)

- Branch → PR → mergen; Tests `python3 -m unittest discover -s tests` müssen grün sein (Stand: 78+).
- Workflow-Tests laufen mit `CAMPAIGN=` (leer).
- Nichts als fertig melden ohne echten Lauf + Sichtprüfung.
- Keine Browser-Automation/inoffiziellen Upload-APIs für TikTok; keine Umgehung von YouTube-Bot-Schutz.
- Nach größeren Änderungen Stand in XMemo `clipforge_active_task` speichern (siehe CLAUDE.md).

## 9. Am Mac (Claude läuft direkt auf dem Mac, Stand 30.11.2026)

- Ordner: `~/CLIPFORGE` (vom Mac-Helfer `scripts/mac_helper.py` angelegt/aktualisiert; venv in `~/CLIPFORGE/venv`).
  Der alte Ordner `~/Documents/CLIPFORGE` ist veraltet.
- Start per Doppelklick: „Claude auf Mac starten.command“ auf dem Schreibtisch.
- Der Nutzer kennt sich mit Terminal nicht aus: alles selbst ausführen, nur Ergebnis melden.
- **Clips am Mac IMMER so starten** (kurze Ausgabe; der direkte Aufruf von vod_clips.py schreibt Tausende Zeilen und
  füllt das Kontextfenster – „Kontextfenster war voll“):
  `python3 scripts/mac_helper.py --only-clips --campaign marlon --url "https://www.youtube.com/watch?v=MgXKzk8u6ng" --clips 6`
  Danach lädt der Helfer die Clips ins Release `clips` und startet `app-update.yml` → sie erscheinen in der App
  (braucht `gh` + einmal `gh auth login` durch den Nutzer; Kampagnen mit `"keep": true` werden nie automatisch gelöscht).
  Volles Protokoll steht in `output/lauf.log` – nur mit `tail -n 40` lesen, nie ganz. Keine großen Dateien komplett lesen.
- YouTube-Quellen (Marlon, Dylan Page, Foltyn) gehen NUR hier, nicht in der Cloud:
  `CAMPAIGN=<name> CLIPFORGE_LOCAL=1 VOD_URL="<link>" MAX_CLIPS=6 VIDEO_WIDTH=1080 venv/bin/python scripts/vod_clips.py`
  (PATH muss `~/CLIPFORGE/venv/bin` enthalten, sonst fehlt yt-dlp). Clips landen in `~/CLIPFORGE/output`.
- **marlon** – Reach, $0.75/1K, ab 10.000 Views, max $300/Clip. Nur Whop-Originals-Video
  https://www.youtube.com/watch?v=MgXKzk8u6ng. Marlon im Fokus (jeder Clip muss ihn zeigen), Name im Titel, #Marlon,
  keine Logos, nicht negativ, Englisch, Link ≤30 min nach Posten in Whop Content Rewards. Layout `blur` (Interview).
  Vor dem Melden jeden Clip per Standbild-Leiste prüfen.

## 10. Nutzer, Vorlieben, letzter Stand (für jede neue Sitzung)

- Nutzer: Deutsch, Handy-zuerst, kennt sich mit Terminal/Technik nicht aus → **alles selbst erledigen**, kurze klare
  Antworten, günstigster Weg. Will **viele neue, lustige/dramatische Clips** mit Reaktionen und Hooks, die Aufmerksamkeit ziehen.
- Immer: 1080p, genau 60 s, Webcam oben (Gameplay-Kampagnen), keine Logos außer Kampagne verlangt es, vor dem Senden
  Standbild-Leiste prüfen, schlechte Clips in `docs/hidden.json` (nicht nur löschen, sonst Neuschnitt).
- TikTok-Auswertung (Metricool, volta_ro, bis 22.11.): ohnePixel/Trymacs am besten (bis 1.439 Views), kurze Beschreibung
  + Kommentar-Frage + max. 6 Tags; ≥2 h zwischen Posts.
- Aktive Kampagnen: **lacy**, **marlon**, **foltyn**, dylanpage, bendadonnn. **ClipUp beendet** (kein Logo mehr).
- Cloud-Sitzung kann den Mac **nicht** per Remote Control nutzen (Ordner „not_available“, Grund unbekannt) → Arbeit,
  die YouTube braucht, macht die Claude-Sitzung **auf dem Mac** (Abschnitt 9).
- Offen (30.11.): erste Marlon-Clips am Mac machen und per Standbild prüfen (Marlon im Bild!); Cinematic-Edit: Schärfe-
  Prüfung und knappe Kleidung aussortieren; Gameplay-Prüfung gegen animierte Lade-/Browser-Bildschirme.

## 11. Marco Penge x APN (Vyro, Stand 30.11.2026)
- Quelle NUR diese zwei Videos vom Kanal @AthletePerformanceNutrition (keine fremden Shorts!):
  https://www.youtube.com/watch?v=onAoGZr6R4w („MARCO PENGE ON APN | How It Started & Why He Uses It“)
  https://www.youtube.com/watch?v=e7k-k0-qsHA („MEET MARCO PENGE | The Story Behind One of Golf's Rising Stars“)
- Am Mac: `python3 scripts/mac_helper.py --only-clips --campaign apn --clips 6 --url "https://www.youtube.com/watch?v=onAoGZr6R4w,https://www.youtube.com/watch?v=e7k-k0-qsHA"`
- Caption muss Marco Penge + APN nennen (Titel tun das), keine Produkt-Claims, Branding unverändert (layout blur).
- **Cloud (GitHub-Agent) für YouTube-Kampagnen:** Der Mac lädt die Quellvideos einmal hoch:
  `python3 scripts/mac_helper.py --upload-source --url "<link1>,<link2>"` → Release `sources` (`<id>.mp4` + `<id>.info.json`
  mit Heatmap). Kampagnen-Feld `cloud_sources` (Liste der Release-URLs) → `vod_clips` nutzt sie ohne `vod_url`.
  APN läuft danach alle 3 h in `auto-campaigns.yml` (max. 3 neue Clips, Duplikate werden übersprungen).
- Alle fehlenden Quellvideos aktiver Kampagnen (Feld `youtube_sources`) auf einmal: `python3 scripts/mac_helper.py --upload-source`
  (ohne --url). Der Startknopf macht das bei jedem Start automatisch im Hintergrund (braucht `gh auth login`).
  Marlon und APN laufen danach alle 3 h in der Cloud (`auto-campaigns.yml`).

## 12. TikTok-Auswertung 2 (Metricool bis 30.11.2026) → umgesetzt 02.12.
- Mit Hook im Bild ~700 Aufrufe, ohne ~220. Beste Hooks: „Watch till the end“ (Kai 1.360), „The way he reacted“ (Jynxzi,
  40 Likes) → `captions.PROVEN` werden in 6 von 10 Fällen bevorzugt.
- Marlon-Interview-Clips: höchste Like-Quote (8,8 %, 1.744 Aufrufe) → Business/Geld-Interviews lohnen.
- Kai Cenat/Jynxzi stark → `PRIORITY_CHANNELS` ohnepixel,trymacs,kaicenat,jynxzi.
- **Lacy-Clips: 0–49 Aufrufe (7 Posts)** – vermutlich „nicht original“ (viele Clipper, gleiche Szenen) + 3 Posts in 30 min nachts.
  Nutzer gewarnt; Lacy nur mit eigenem Schnitt/Hook, einzeln, ≥2 h Abstand.
- Kommentare weiter 0 → CTA auf Meinungs-Fragen umgestellt.

## 13. Stand 02.12.2026
- **APN und Marlon beendet** (Nutzer: weglassen) → `active: false`, nicht mehr in auto-campaigns.
- App behält bis zu **40 Clips aus 72 h** (vorher 10/48 h: neue Clips wurden sofort wieder gelöscht) und sortiert **„Neueste zuerst“**.
- Kampagnen mit `cloud_sources`: fehlende Quellvideos → Lauf endet ohne Fehler.
- **Lacy-Kampagne beendet (02.12.)** → `active: false`. Es läuft KEINE Kampagne mehr: Monitor (alle Spiele + IRL) und
  `auto-campaigns.yml` (alle 3 h, 8 Clips, ohne Kampagne) holen einfach die besten Streamer-Momente. Lacy bleibt als Streamer.
- **Ab 02.12.: KEINE Kampagne aktiv** (auch Foltyn, Dylan Page, BenDaDonnn aus). Ziel: Kanal wachsen, >1.000 Aufrufe.
  Streamer-Basisliste fest in monitor.yml/vod-clips.yml: kaicenat, ishowspeed, xqc, jynxzi, hasanabi, caseoh_, zackrawrr,
  stableronaldo, ohnepixel, trymacs, montanablack88, papaplatte, summit1g, shroud, tarik, sketch, lacy (+ Variable).
  Frage-Hooks („Did {s} go too far?“, „Should {s} get banned for this?“ …) – nur Fragen, keine falschen Behauptungen.
