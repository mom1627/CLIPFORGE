# Handoff für Claude im Mac-Terminal (CLIPFORGE)

Hallo Claude am Mac. Die Cloud-Sitzung hat das hier vorbereitet. Du machst die Teile, die nur am Mac gehen.
**Zuerst:** `CLAUDE.md` lesen und den XMemo-Stand `clipforge_active_task` laden. Darüber tauschen wir uns aus: Speichere am Ende dort deinen Stand.

## Regeln (Kurzfassung)
- Antworte auf Deutsch, kurz, und nimm immer den günstigsten Weg.
- Clips nur mit `python3 scripts/mac_helper.py --only-clips ...` machen. Logs nur mit `tail -n 40 output/lauf.log`.
- Keine Schlüssel oder Tokens in Code, Chat oder Logs. Keine Sperren umgehen. Keine Browser-Automation auf tiktok.com.
- Nichts als fertig melden ohne Prüfung am echten Clip (ffprobe und Standbilder).

## Aufgabe: 3 TJR-Clips aus YouTube (die Cloud wird von YouTube als Bot gesperrt)
Video: TJR „Boot Camp Day 1: Take Action“, https://www.youtube.com/watch?v=Xq6-oO2n6-U
(Prüfe kurz, ob das wirklich TJRs Original mit ca. 5,8 Mio. Aufrufen ist. Falls nicht: richtigen Link vom Kanal @TJRTrades nehmen.)

| Clip | Zeit | Start (s) | Inhalt |
|---|---|---|---|
| 1 | 05:45–06:45 | 345 | „Schnell reich“ gegen 1–2 Jahre realistisch |
| 2 | 12:45–13:45 | 765 | Erfahrung lässt sich nicht abkürzen, selber üben |
| 3 | 19:25–20:25 | 1165 | Haus für 2 Mio. $ mit 21 |

```
cd ~/CLIPFORGE && git pull
VOD_STARTS=345,765,1165 MIN_FUN=0 python3 scripts/mac_helper.py --only-clips --campaign tjr --clips 3 --url "https://www.youtube.com/watch?v=Xq6-oO2n6-U"
tail -n 40 output/lauf.log
```

**Was die Pipeline automatisch macht** (Kampagne `config/campaigns/tjr.json`):
- **Genau 60 s**, 1080×1920, Vollbild-Ausschnitt auf das Gesicht. Bei mehreren Personen springt das Bild auf die, die gerade redet.
- Untertitel-Stil `word`: **ein großes rotes Wort oben** (Schrift `fonts/Anton-Regular.ttf`), kein Hook-Kasten, Schimpfwörter als F**K.
  Vorbild ist ein viraler TJR-Clip: TJR sitzt allein ruhig im Interview und sagt eine ehrliche Wahrheit für Anfänger.
- Die Clips landen automatisch in der ClipForge-App, außer du startest mit `--no-upload`.

## Prüfen (Pflicht)
```
for f in output/tjr_*.mp4; do ffprobe -v error -show_entries format=duration:stream=width,height -of csv=p=0 "$f"; done
```
Erwartet ist 60.0 s und 1080×1920. Nimm aus jedem Clip 3 Standbilder (3 s, 20 s, 40 s) und schau sie an:
- TJR ist im Bild und nicht abgeschnitten.
- Das rote Wort steht oben und verdeckt das Gesicht nicht.
- Kein Logo, kein Glücksspiel.

## Wenn etwas schiefgeht
- **yt-dlp-Fehler:** `python3 scripts/mac_helper.py --check` ausführen. yt-dlp aktualisieren mit `pip install -U yt-dlp` im CLIPFORGE-venv.
- **„Zu langweilig“:** `MIN_FUN=0` ist schon gesetzt. Kommt die Meldung trotzdem, die Zeile im Log zeigen.
- **Gesicht falsch ausgeschnitten:** Melde die Datei. Die Cloud-Sitzung kann sie über das Workflow-Feld `redo_files` neu schneiden.

## Danach
1. XMemo `update_state`, Schlüssel `clipforge_active_task`: welche Clips fertig sind, ffprobe-Werte, Auffälligkeiten.
2. Dem Nutzer kurz melden. Musik fügt er in der TikTok-App hinzu, etwa 10–15 % Lautstärke, zum Beispiel „Snowfall“ (øneheart & reidenshi), „Experience“ (Einaudi) oder „Time“ (Hans Zimmer).
3. Nach dem Posten: Link innerhalb von 30 min bei Content Rewards einreichen, Kampagne TJR, Hashtag #TJR.
