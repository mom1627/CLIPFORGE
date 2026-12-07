"""Hook title + burned-in subtitles for CLIPFORGE clips (9:16, any width/height)."""
from __future__ import annotations
import os, subprocess, zlib
from pathlib import Path

HOOKS = {  # nur Fallback, wenn kein starker Satz fällt: Schock/Neugier, damit man bis zum Ende schaut; keine Wiederholung
    "de": ["Das hat keiner kommen sehen", "Warte bis zum Ende", "{s} hat das wirklich gemacht",
           "Der Chat konnte es nicht glauben", "Das ist komplett eskaliert", "Wie kann das passieren",
           "{s} war nicht bereit", "Das Ende ist unglaublich", "Niemand hat damit gerechnet",
           "Diese Reaktion von {s}", "Das darf nicht wahr sein", "{s} hat es übertrieben",
           "Das ging komplett schief", "Er hat es wirklich gesagt", "Damit hat {s} alles zerstört"],
    "en": ["Nobody saw this coming", "Wait for the ending", "{s} actually did this",
           "This went way too far", "He was NOT ready", "The way he reacted",
           "This can't be real", "Watch till the end", "{s} crossed the line",
           "How did this even happen", "This escalated fast", "{s} had no idea",
           "Chat could not believe it", "The ending is insane", "{s} was NOT ready",
           "He really said that", "This is why we watch {s}", "Instant regret",
           "This got out of hand FAST", "{s} just ruined everything", "I can't believe he did this",
           "Things went wrong so fast", "Chat went silent after this", "{s} should NOT have done that",
           "He did NOT just say that", "Everyone is talking about this", "This changed everything",
           "Should {s} get banned for this?", "Is this even allowed on stream?", "Did {s} go too far?",
           "Why did nobody stop him?", "Was this planned?", "Would you forgive {s}?",
           "Is {s} wrong for this?", "How is this not illegal?", "Did he really mean that?"],
}
# Metricool volta_ro (bis 30.11.): diese Hooks holten die meisten Aufrufe/Likes -> bevorzugt, wenn nicht kürzlich benutzt
PROVEN = ["Watch till the end", "The way he reacted", "{s} was NOT ready", "Nobody saw this coming",
          "Did {s} go too far?", "Should {s} get banned for this?", "Is this even allowed on stream?",
          "Warte bis zum Ende", "Diese Reaktion von {s}"]
DISPLAY = {  # Twitch-Login -> Name, den Zuschauer kennen
    "montanablack88": "Monte", "kaicenat": "Kai Cenat", "xqc": "xQc", "trymacs": "Trymacs",
    "papaplatte": "Papaplatte", "eliasn97": "Eli", "knossi": "Knossi", "revedtv": "Reved",
    "jynxzi": "Jynxzi", "lacy": "Lacy", "stableronaldo": "StableRonaldo", "summit1g": "summit1g", "dylanpage": "Dylan Page", "bendadonnn": "BenDaDonnn", "caseoh_": "CaseOh", "ohnepixel": "ohnePixel", "hasanabi": "Hasan", "foltyn": "Foltyn", "marlon": "Marlon", "tjr": "TJR", "marcopenge": "Marco Penge", "behzinga": "Behzinga", "jinnytty": "Jinny", "39daph": "Daph", "peter": "Peter", "sneakylol": "Sneaky", "loya": "Loya", "singsing": "SingSing", "kelo": "Kelo",
}


def display_name(channel: str) -> str:
    return DISPLAY.get(channel.lower(), channel)


_USED: set = set()


def recent_hooks(limit: int = 40) -> set:
    """Zuletzt benutzte Hooks (App-Liste + dieser Lauf), damit sich keiner ständig wiederholt."""
    import json
    try:
        data = json.loads((Path(__file__).resolve().parent.parent / "docs/clips.json").read_text())
        clips = sorted(data.get("clips", []), key=lambda c: str(c.get("added", "")), reverse=True)[:limit]
        return {str(c.get("hook", "")).lower() for c in clips if c.get("hook")} | _USED
    except (OSError, ValueError):
        return set(_USED)


def pick_hook(channel: str, seed: str, lang: str, fresh: bool = True) -> str:
    """fresh=True: kürzlich benutzte Hooks meiden (neuer Clip). fresh=False: stabil je seed (App-Beschreibung)."""
    import campaign
    if campaign.title():  # Kampagne verlangt sachlichen Titel (keine Übertreibung)
        return campaign.title()
    titles = campaign.load().get("titles") or []
    if titles:  # Kampagne gibt neutrale Titel vor (z. B. nicht negativ darstellen)
        pool = [str(t).format(s=display_name(channel)) for t in titles]
        k = zlib.crc32(seed.encode())
        if not fresh:
            return pool[k % len(pool)]
        used = recent_hooks()  # jeder Clip ein eigener Hook, solange die Liste reicht
        avail = [t for t in pool if t.lower() not in used] or pool
        hook = avail[k % len(avail)]
        _USED.add(hook.lower())
        return hook
    custom = [h.strip() for h in os.getenv("HOOKS", "").split("|") if h.strip()]
    pool = [h.format(s=display_name(channel)) for h in (custom or HOOKS.get(lang[:2], HOOKS["en"]))]
    if not fresh:
        return pool[zlib.crc32(seed.encode()) % len(pool)]
    used = recent_hooks()
    avail = [h for h in pool if h.lower() not in used] or pool
    proven = [p.format(s=display_name(channel)) for p in PROVEN]
    best = [h for h in avail if h in proven]
    h32 = zlib.crc32(seed.encode())
    if best and not custom and h32 % 10 < 6:  # in 6 von 10 Fällen ein bewährter Hook (Daten: bis 3x mehr Aufrufe)
        hook = best[h32 % len(best)]
    else:
        hook = avail[h32 % len(avail)]
    _USED.add(hook.lower())
    return hook


PUNCH = ("no way", "what the", "oh my god", "oh my gosh", "are you serious", "you're joking", "let's go", "holy",
         "bro", "dude", "wtf", "why", "how", "never", "nobody", "insane", "crazy", "wait", "stop", "shut up",
         "i can't", "what?", "what!", "are you kidding", "help", "run", "oh no", "yo", "dead", "kill", "caught",
         "scared", "screaming", "lying", "worst", "best", "can't believe", "look at", "did you see", "hell",
         "what the fuck", "oh hell no", "i'm done", "no shot", "bruh", "i'm shaking", "that's crazy", "fight",
         "police", "banned", "crying", "he did not", "she did not", "get out", "are you crazy", "ruined",
         # Deutsch (Trymacs, Papaplatte, Monte …): sonst galten deutsche Clips immer als „langweilig“
         "alter", "digga", "junge", "krass", "boah", "nein", "was zur", "was geht", "oh mein gott", "bruder",
         "safe", "ehrlich", "hä", "warum", "wieso", "abgefahren", "geisteskrank", "unfassbar", "scheiße",
         "lass mich", "hör auf", "auf keinen fall", "niemals", "ich kann nicht", "was machst du", "lol", "hilfe")
FILLER = {"yeah", "yes", "okay", "ok", "um", "uh", "like", "so", "and", "the", "a", "i", "you", "it", "is", "that"}


def punch(text: str) -> float:
    """Wie stark zieht ein Satz Aufmerksamkeit? Reaktions-/Drama-Wörter, Frage/Ausruf zählen; Füllwörter und
    Wiederholungen ('yeah, yeah') nicht."""
    t = text.lower()
    ws = [w.strip(" .,!?'") for w in t.split()]
    if not ws:
        return 0.0
    import re as _re
    score = 3.0 * sum(bool(_re.search(r"(?<![a-z'])" + _re.escape(p) + r"(?![a-z'])", t)) for p in PUNCH)
    score += 1.5 * ("?" in t) + 1.5 * ("!" in t)
    score -= 3.0 * (sum(w in FILLER for w in ws) / len(ws) > 0.6)
    score -= 3.0 * (len(set(ws)) < len(ws) * 0.7)
    return score


DANGLING = {"a", "an", "the", "in", "on", "at", "to", "of", "for", "with", "and", "or", "but", "so", "if", "is",
            "are", "was", "my", "your", "his", "her", "their", "our", "i", "he", "she", "we", "they", "just",
            "from", "by", "as", "than", "when", "because", "about", "into", "gonna", "wanna"}


PROBS: dict = {}  # (start, wort) -> Whisper-Sicherheit; unsicher erkannte Wörter nie als Hook
HOOK_MIN_PROB = float(os.getenv("HOOK_MIN_PROB", "0.6"))
BANAL = ("how you doing", "how are you", "what's up", "whats up", "hello", "good morning", "good night",
         "thank you", "thanks", "see you", "bye", "let's go chat", "hi chat", "i don't know", "i'll do my best")


def confident(chunk) -> bool:
    """Alle Wörter sicher erkannt? (z. B. 'HOLY POCKET' statt 'hole in my pocket' fällt raus)"""
    ps = [PROBS.get((round(w[0], 2), w[2])) for w in chunk]
    ps = [p for p in ps if p is not None]
    return not ps or min(ps) >= HOOK_MIN_PROB


def banal(text: str) -> bool:
    t = " ".join(text.lower().replace("?", " ").replace("!", " ").replace(".", " ").replace(",", " ").split())
    return any(t == b or t.startswith(b + " ") and len(t.split()) <= len(b.split()) + 1 for b in BANAL)


def complete(text: str) -> bool:
    """Ganzer Satz: endet nicht auf ein Bindewort/Artikel ('... IN A'), keine Wort-Wiederholung, kein Abbruch."""
    ws = [w.strip(" .,!?'\"-").lower() for w in text.split() if w.strip(" .,!?'\"-")]
    if len(ws) < 3 or ws[-1] in DANGLING or ws[0] in {"and", "or", "but", "of", "to", "in"}:
        return False
    if "..." in text or "-" in text.strip()[-1:] or len(set(ws)) < len(ws) * 0.75:
        return False
    return True


def sentences(words, lo: int = 3, hi: int = 7, strict: bool = False):
    """Ganze Sätze/Satzteile aus Whisper-Wörtern: Schnitt an . ? ! , und an Pausen > 0.6 s.
    Nur 3-7 Wörter – so entstehen keine Bruchstücke wie 'TO YOU WHAT THE FUCK DO'."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        t = str(w[2]).strip()
        gap = (words[i + 1][0] - w[1]) if i + 1 < len(words) else 9
        if t[-1:] in ".?!," or gap > 0.6:
            if t[-1:] != "," or len(cur) >= lo:
                out.append(cur); cur = []
    if cur:
        out.append(cur)
    res = []
    for c in out:
        text = " ".join(str(x[2]).strip() for x in c).strip(" ,-")
        if strict:  # nur echte Sätze: endet auf . ? ! und beginnt nach Satzende/Pause
            i0 = words.index(c[0]) if c[0] in words else 0
            prev = str(words[i0 - 1][2]).strip() if i0 > 0 else "."
            starts = prev[-1:] in ".?!"  # Satzanfang, nicht nur Pause (sonst 'IS SHE DOING, DUDE')
            if not (str(c[-1][2]).strip()[-1:] in ".?!" and starts and complete(text)
                    and confident(c) and not banal(text)):
                continue
        if lo <= len(text.split()) <= hi and 12 <= len(text) <= 38:
            res.append((c[0][0], c[-1][1], text.upper()))
    return res


def quote_hook(words, around: float | None = None) -> str:
    """Hook aus dem echten Gesagten (wie 'NOT EVEN A WARNING'): der stärkste ganze Satz (3-7 Wörter);
    nur wenn er wirklich zieht (punch >= 3), sonst lieber eine starke Vorlage."""
    if os.getenv("QUOTE_HOOKS", "1") == "0":
        return ""
    lines = [(a, b, t) for a, b, t in sentences(list(words), strict=True)
             if (not _clean_wanted() or is_clean(t)) and t.lower() not in recent_hooks()]
    if not lines:
        return ""
    if around is None:
        around = max(b for _, b, _ in lines) * 0.6
    best = max(lines, key=lambda x: (punch(x[2]), -abs((x[0] + x[1]) / 2 - around)))
    if punch(best[2]) < 3:
        return ""
    _USED.add(best[2].lower())
    return best[2].strip(" .,")


def reaction_score(words) -> float:
    """Wie lebendig ist der Clip? Sprechdichte (Wörter/Sek.) + Drama-/Reaktionswörter. Langweilig < 1.5."""
    if not words:
        return 0.0
    text = " ".join(w[2] for w in words).lower()
    dur = max(1.0, words[-1][1] - words[0][0])
    import re as _re
    hits = sum(len(_re.findall(r"(?<![a-z'])" + _re.escape(p) + r"(?![a-z'])", text)) for p in PUNCH)
    return round(len(words) / dur + 0.5 * hits, 2)


def make_hook(channel: str, seed: str, lang: str, words=(), around: float | None = None) -> str:
    """Kampagnen-Titel haben Vorrang (Regeln); sonst Zitat-Hook; sonst wechselnde Vorlage."""
    if os.getenv("HOOK_TEXT", "").strip():  # von Hand gesetzter Hook passend zur Story
        return os.getenv("HOOK_TEXT").strip()
    import campaign
    if campaign.load().get("quote_hooks"):  # Kampagne will echte Zitate (z. B. TJR): erst das Gesagte, sonst Titel
        return quote_hook(list(words), around) or pick_hook(channel, seed, lang)
    if campaign.title() or campaign.load().get("titles"):
        return pick_hook(channel, seed, lang)
    return quote_hook(list(words), around) or pick_hook(channel, seed, lang)


PROFANITY = {"fuck", "fucking", "fucked", "shit", "bitch", "pussy", "dick", "cock", "cunt", "nigga", "nigger",
             "whore", "slut", "porn", "sex", "penis", "vagina", "boobs", "tits", "ass", "faggot", "retard",
             "scheiße", "scheisse", "fotze", "hure", "wichser", "ficken", "fick", "schlampe", "hurensohn"}


def is_clean(text: str) -> bool:
    import re as _re
    return not any(w in PROFANITY for w in _re.findall(r"[\wäöüß]+", text.lower()))


def _clean_wanted() -> bool:
    """Schimpfwort-Filter nur, wenn die Kampagne ihn will ("clean_quotes": true) oder CLEAN_QUOTES=1."""
    import campaign
    return bool(campaign.load().get("clean_quotes")) or os.getenv("CLEAN_QUOTES") == "1"


def pick_quote(words, around: float | None = None, max_words: int = 5) -> str:
    """Echtes Zitat aus dem Clip (2-5 Wörter) für den roten Kasten, möglichst nahe am Highlight.
    Optional ohne Schimpfwörter (Kampagnen-Einstellung "clean_quotes")."""
    lines = [(a, b, t) for a, b, t in group_words(words, max_words=max_words, max_len=3.0)
             if len(t.split()) >= 2 and (not _clean_wanted() or is_clean(t))]
    if not lines:
        return ""
    if around is None:
        around = max(b for _, b, _ in lines) * 0.7
    a, b, t = min(lines, key=lambda x: abs((x[0] + x[1]) / 2 - around))
    return t.lower().strip(" .,!?")


def _t(sec: float) -> str:
    sec = max(0.0, sec); cs = int(round(sec * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def group_words(words, max_words=3, max_gap=0.7, max_len=2.4):
    """words: [(start,end,text)] -> [(start,end,text)] lines of 1..max_words words."""
    lines, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w[0] - cur[-1][1] > max_gap or w[1] - cur[0][0] > max_len):
            lines.append(cur); cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    out = []
    for i, ln in enumerate(lines):
        a = ln[0][0]; b = ln[-1][1]
        if i + 1 < len(lines):
            b = min(max(b, a + 0.5), lines[i + 1][0][0])
        else:
            b = max(b, a + 0.5)
        out.append((a, b, " ".join(x[2].strip() for x in ln).strip().upper()))
    return out


def wrap(text: str, width: int = 17) -> str:
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    out.append(cur)
    return "\\N".join(out[:3])


def build_ass(words, hook: str, width: int, height: int, duration: float, hook_seconds: float = 2.8, split: bool = False, hook_y_override: int | None = None, subtitle_y_override: int | None = None) -> str:
    fs, hs = round(width * 0.078), round(width * 0.092)
    sub_y = round(height * (0.80 if split else 0.735))      # unterhalb des 16:9-Spielfelds, oberhalb der TikTok-Bedienelemente
    hook_y = round(height * (0.40 - 0.07) if split else height * 0.22)      # im unscharfen Bereich ueber dem Spielfeld
    if hook_y_override is not None:
        hook_y = max(50, min(height - 50, int(hook_y_override)))
    if subtitle_y_override is not None:
        sub_y = max(50, min(height - 50, int(subtitle_y_override)))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Sub,DejaVu Sans,{fs},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,{max(3, fs // 12)},1,8,40,40,0,1
Style: Hook,DejaVu Sans,{hs},{'&H00FFFFFF' if split else '&H0000D2FF'},&H000000FF,&H00000000,&HA0000000,1,0,0,0,100,100,0,0,1,{max(4, hs // 10)},2,8,50,50,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    ev = [f"Dialogue: 1,{_t(0)},{_t(min(hook_seconds, duration))},Hook,,0,0,0,,{{\\an8\\pos({width // 2},{hook_y})\\fad(150,350)}}{wrap(_esc(hook.upper()), 16)}"]
    for a, b, t in group_words(words):
        ev.append(f"Dialogue: 0,{_t(a)},{_t(b)},Sub,,0,0,0,,{{\\an8\\pos({width // 2},{sub_y})}}{wrap(_esc(t), 14)}")
    return head + "\n".join(ev) + "\n"


def transcribe(path: Path):
    """Returns (words, language). Needs faster-whisper; returns ([], 'en') if unavailable."""
    try:
        from faster_whisper import WhisperModel
    except Exception as e:  # pragma: no cover
        print("Whisper nicht verfuegbar:", e); return [], os.getenv("CAPTION_LANG", "de")
    model = WhisperModel(os.getenv("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    lang = os.getenv("CAPTION_LANG") or None
    import numpy as np
    pcm = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], capture_output=True, timeout=120).stdout
    audio = np.frombuffer(pcm[: len(pcm) // 4 * 4], dtype=np.float32)   # kein PyAV noetig
    def run(**kw):
        segs, info = model.transcribe(audio, language=lang, word_timestamps=True, **kw)
        out = []
        for s in segs:
            for w in (s.words or []):
                out.append((w.start, w.end, w.word))
                PROBS[(round(w.start, 2), w.word)] = float(getattr(w, "probability", 1.0) or 0.0)
        return out, info.language
    words, language = run(vad_filter=True, beam_size=1)
    dur = len(audio) / 16000
    covered = (words[-1][1] - words[0][0]) if words else 0.0
    if dur > 20 and (not words or words[0][0] > 6 or covered < dur * 0.7):
        # Whisper hat Teile verschluckt (z. B. ganze erste 30 s leer): gründlicher zweiter Durchgang
        w2, l2 = run(vad_filter=False, beam_size=5, condition_on_previous_text=False)
        if len(w2) > len(words):
            print(f"Whisper 2. Durchgang: {len(words)} -> {len(w2)} Wörter", flush=True)
            words, language = w2, l2
    return words, language


def probe(path: Path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                        "-of", "csv=p=0:s=x", str(path)], capture_output=True, text=True)
    a, b = r.stdout.split()[0].split("x")[:2], r.stdout.split()[1] if len(r.stdout.split()) > 1 else "0"
    return int(a[0]), int(a[1]), float(b)


def has_ass_filter() -> bool:
    """Homebrew-ffmpeg auf dem Mac hat oft kein libass -> dann Pillow-Weg."""
    if os.getenv("CAPTION_RENDERER", "").lower() == "pillow":
        return False
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20)
        return any(ln.split()[1:2] == ["ass"] for ln in r.stdout.splitlines() if ln.strip())
    except Exception:
        return False


FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",            # macOS
    "/System/Library/Fonts/Supplemental/Arial Black.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",          # Linux / GitHub
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def _font(size: int):
    from PIL import ImageFont
    for f in [os.getenv("CAPTION_FONT", "")] + FONT_CANDIDATES:
        if f and Path(f).is_file():
            try:
                return ImageFont.truetype(f, size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size)
    except TypeError:  # sehr altes Pillow
        return ImageFont.load_default()


def _draw_block(draw, text: str, font, cx: int, top: int, fill, stroke: int, shadow: int):
    """Zentrierte, umrandete Zeilen ab y=top (wie ASS \\an8\\pos)."""
    y = top
    for line in text.split("\\N"):
        box = draw.textbbox((0, 0), line, font=font, stroke_width=stroke)
        w, h = box[2] - box[0], box[3] - box[1]
        x = cx - w // 2 - box[0]
        if shadow:
            draw.text((x + shadow, y + shadow - box[1]), line, font=font, fill=(0, 0, 0, 140),
                      stroke_width=stroke, stroke_fill=(0, 0, 0, 140))
        draw.text((x, y - box[1]), line, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        y += int(h * 1.18)


def _no_emoji(text: str) -> str:
    """Die Video-Schrift kann keine Emojis – sonst erscheinen Kästchen."""
    return " ".join("".join(ch for ch in text if ord(ch) < 0x2190 and ch not in "\ufe0f\u200d").split())


def _draw_box(draw, text: str, font, cx: int, top: int, bg, fg, pad: int, max_w: int) -> int:
    """Abgerundeter Kasten mit zentriertem Text (mehrzeilig umbrochen). Gibt die Unterkante zurück."""
    words, rows, cur = _no_emoji(text).split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if cur and draw.textlength(test, font=font) > max_w - 2 * pad:
            rows.append(cur); cur = w
        else:
            cur = test
    rows.append(cur)
    rows = rows[:3]
    asc, desc = font.getmetrics()
    lh = int((asc + desc) * 1.08)
    tw = max(int(draw.textlength(r, font=font)) for r in rows)
    w, h = tw + 2 * pad, lh * len(rows) + int(pad * 1.2)
    x0 = cx - w // 2
    draw.rounded_rectangle([x0, top, x0 + w, top + h], radius=max(8, pad // 2), fill=bg)
    y = top + int(pad * 0.6)
    for r in rows:
        draw.text((cx - int(draw.textlength(r, font=font)) // 2, y), r, font=font, fill=fg)
        y += lh
    return top + h


HOOK_FONT = Path(__file__).resolve().parent.parent / "config" / "fonts" / "LuckiestGuy-Regular.ttf"


def _hook_font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(HOOK_FONT), size)
    except OSError:
        return _font(size)


def draw_glow_hook(img, text: str, width: int, center_y: int):
    """Hook wie TikTok-Beispiel: gelbe Comic-Schrift, dicker schwarzer Rand, rotes Leuchten, ohne Kasten.
    Möglichst eine Zeile (Schrift wird verkleinert), höchstens zwei. Mittig um center_y."""
    from PIL import Image, ImageDraw, ImageFilter
    text = " ".join(_no_emoji(text).upper().replace("?!", "?").split())
    max_w = round(width * 0.9)
    d0 = ImageDraw.Draw(img)
    size, rows = round(width * 0.085), [text]
    while size > round(width * 0.05):
        f = _hook_font(size)
        if d0.textlength(text, font=f) <= max_w:
            rows = [text]; break
        words = text.split(); best = None
        for i in range(1, len(words)):
            a, b = " ".join(words[:i]), " ".join(words[i:])
            w = max(d0.textlength(a, font=f), d0.textlength(b, font=f))
            if w <= max_w and (best is None or w < best[0]):
                best = (w, [a, b])
        if best and size <= round(width * 0.07):
            rows = best[1]; break
        size -= 2
    f = _hook_font(size)
    stroke = max(4, size // 9)
    asc, desc = f.getmetrics()
    lh = int((asc + desc) * 0.98)
    top = center_y - lh * len(rows) // 2
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dl, dg = ImageDraw.Draw(layer), ImageDraw.Draw(glow)
    for i, r in enumerate(rows):
        x = width // 2 - int(d0.textlength(r, font=f)) // 2
        y = top + i * lh
        dg.text((x, y), r, font=f, fill=(255, 20, 0, 255), stroke_width=stroke * 4, stroke_fill=(255, 20, 0, 255))
        dl.text((x, y), r, font=f, fill=(255, 226, 40, 255), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=size * 0.45))
    a = glow.getchannel("A").point(lambda v: min(255, int(v * 1.6)))
    glow.putalpha(a)
    img.alpha_composite(glow)
    img.alpha_composite(layer)


def build_overlay_frames(words, hook: str, width: int, height: int, duration: float, outdir: Path,
                         hook_seconds: float = 2.8, split: bool = False, quote: str = "",
                         style: str | None = None, seam_y: int | None = None) -> Path:
    """Zeichnet Hook + Untertitel als transparente PNGs und schreibt eine concat-Liste (Bild + Dauer).
    style 'box' (Standard): weißer Kasten mit schwarzem Titel + roter Kasten mit Zitat an der Naht,
    den ganzen Clip lang sichtbar. style 'classic': weiße Schrift mit Rand, nur die ersten Sekunden."""
    from PIL import Image, ImageDraw
    style = style or os.getenv("CAPTION_STYLE", "glow")
    fs, hs = round(width * 0.078), round(width * 0.092)
    sub_y = round(height * (0.80 if split else 0.735))
    import campaign
    sub_y = campaign.subtitle_y(height, sub_y)
    hook_y = round(height * (0.40 - 0.07) if split else height * 0.22)
    f_sub, f_hook = _font(fs), _font(hs)
    f_box, f_quote = _font(round(width * 0.074)), _font(round(width * 0.066))
    hook_fill = (255, 255, 255, 255) if split else (255, 210, 0, 255)
    hook_end = duration if style in ("box", "glow") else min(hook_seconds, duration)
    if style == "word":
        return _phrase_frames(words, hook, width, height, duration, outdir)
    if style == "single":
        return _word_frames(words, width, height, duration, outdir)
    subs = [(a, min(b, duration), wrap(_esc(t), 14)) for a, b, t in group_words(words) if a < duration]
    cuts = sorted({0.0, hook_end, duration, *[x for a, b, _ in subs for x in (a, b)]})
    cuts = [c for c in cuts if 0 <= c <= duration]
    outdir.mkdir(parents=True, exist_ok=True)
    cache, lines = {}, ["ffconcat version 1.0"]
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 0.01:
            continue
        mid = (a + b) / 2
        hook_on = mid < hook_end
        sub = next((t for s, e, t in subs if s <= mid < e), "")
        key = (hook_on, sub)
        if key not in cache:
            img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            if hook_on and style == "glow":
                draw_glow_hook(img, hook, width, seam_y if seam_y else round(height * float(os.getenv("HOOK_Y_FILL", "0.60"))))
                d = ImageDraw.Draw(img)
            elif hook_on and style == "box":
                top = round(height * (0.31 if split else 0.18))
                bottom = _draw_box(d, _esc(hook), f_box, width // 2, top, (255, 255, 255, 255), (0, 0, 0, 255),
                                   pad=round(width * 0.035), max_w=round(width * 0.88))
                if quote:
                    _draw_box(d, _esc(quote), f_quote, width // 2, bottom - round(width * 0.012),
                              (232, 59, 59, 255), (255, 255, 255, 255), pad=round(width * 0.03), max_w=round(width * 0.78))
            elif hook_on:
                _draw_block(d, wrap(_esc(hook.upper()), 16), f_hook, width // 2, hook_y, hook_fill, max(4, hs // 10), 4)
            if sub:
                _draw_block(d, sub, f_sub, width // 2, sub_y, (255, 255, 255, 255), max(3, fs // 12), 2)
            import campaign
            campaign.paste_logo(img, width, height)  # Kampagnen-Logo (falls aktiv) in jedes Bild
            path = outdir / f"o{len(cache):03d}.png"
            img.save(path, optimize=True)
            cache[key] = path
        lines += [f"file '{cache[key].name}'", f"duration {b - a:.3f}"]
    if not cache:
        raise RuntimeError("Clip zu kurz fuer Untertitel")
    lines.append(lines[-2])  # concat-Demuxer braucht das letzte Bild nochmal, sonst fehlt dessen Dauer
    lst = outdir / "overlay.txt"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst


LAST_WORDS: list = []
LAST_HOOK = ""


def add_captions(mp4: Path, channel: str, seed: str = "", split: bool | None = None) -> Path:
    """Burn hook + subtitles into mp4 (in place on success). Falls back to the original on any error.
    Mit libass: ASS-Filter. Ohne libass (Homebrew auf dem Mac): Pillow-PNGs + overlay."""
    import shutil
    tmp = None
    try:
        w, h, d = probe(mp4)
        words, lang = transcribe(mp4)
        split = (os.getenv("VIDEO_FIT", "split") == "split") if split is None else split
        global LAST_WORDS, LAST_HOOK
        LAST_WORDS = words
        style = os.getenv("CAPTION_STYLE", "glow")
        hook = (make_hook(channel, seed or mp4.name, lang, words, float(os.getenv("HIGHLIGHT_AT", "42")))
                if style == "glow" else pick_hook(channel, seed or mp4.name, lang))
        LAST_HOOK = hook
        quote = pick_quote(words, around=float(os.getenv("HIGHLIGHT_AT", "42"))) if style == "box" else ""
        out = mp4.with_name(mp4.stem + "_cap.mp4")
        enc = ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
               "-c:a", "copy", "-movflags", "+faststart", out.name]
        import campaign
        if style == "classic" and has_ass_filter() and not campaign.logo_path():
            ass = mp4.with_suffix(".ass")
            ass.write_text(build_ass(words, hook, w, h, d, split=split), encoding="utf-8")
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", mp4.name, "-vf", f"ass={ass.name}"] + enc
            how = "ass"
        else:
            tmp = mp4.with_name(mp4.stem + "_ov")
            lst = build_overlay_frames(words, hook, w, h, d, tmp, split=split, quote=quote, style=style)
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", mp4.name,
                   "-f", "concat", "-safe", "0", "-i", str(lst.relative_to(mp4.parent)),
                   "-filter_complex", "[0:v][1:v]overlay=0:0:eof_action=repeat:format=auto[v]",
                   "-map", "[v]", "-map", "0:a?", "-t", f"{d:.3f}"] + enc
            how = "pillow"
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(mp4.parent), timeout=600)
        if r.returncode or not out.exists() or out.stat().st_size < 10_000:
            print("Untertitel-Rendern fehlgeschlagen:", r.stderr[-300:]); return mp4
        print(f"Untertitel ({how}): {len(words)} Woerter, Sprache {lang}")
        mp4.unlink(); out.rename(mp4)
        return mp4
    except Exception as e:
        print("Captions uebersprungen:", e); return mp4
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


WORD_FONT = Path(__file__).resolve().parent.parent / "fonts" / "Anton-Regular.ttf"


def censor(word: str) -> str:
    """Schimpfwort entschärfen (F*CK), damit TikTok die Reichweite nicht drosselt."""
    import re as _re
    core = _re.sub(r"[^\wäöüß]", "", word.lower())
    if core in PROFANITY and len(word) > 2:
        return word[0] + "*" * (len(word) - 2) + word[-1]
    return word


def word_cues(words, duration: float, max_len: float = 1.2) -> list[tuple[float, float, str]]:
    """Ein Wort pro Einblendung (wie virale Interview-Clips): von Wortbeginn bis zum nächsten Wort."""
    import re as _re
    ws = [(float(a), float(b), _re.sub(r"[^\w'$%äöüÄÖÜß-]", "", str(t)).upper()) for a, b, t in words]
    ws = [w for w in ws if w[2] and w[0] < duration]
    out = []
    for i, (a, b, t) in enumerate(ws):
        nxt = ws[i + 1][0] if i + 1 < len(ws) else duration
        end = min(duration, max(b, min(nxt, a + max_len)))
        if end - a >= 0.05:
            out.append((a, end, censor(t)))
    return out


EMPHASIS = {"never", "always", "million", "millions", "billion", "rich", "money", "years", "year", "free", "broke",
            "best", "worst", "secret", "truth", "honest", "lost", "losing", "win", "winning", "profit", "house",
            "insane", "crazy", "everything", "nothing", "nobody", "everyone", "quit", "fail", "failed", "dream",
            "thousand", "thousands", "hundred", "risk", "strategy", "lambo", "loss", "losses"}


def is_emphasis(word: str) -> bool:
    """Schlüsselwort (Zahl, Geld, starkes Wort) -> gelb und größer, wie in viralen Edits."""
    import re as _re
    w = word.lower().strip("'")
    return bool(_re.search(r"\d|\$|%", w)) or w in EMPHASIS


def _sentence_cuts(words, min_shot: float = 2.4) -> list[float]:
    """Schnittpunkte an Satzanfängen (Satzzeichen oder Pause > 0,45 s), mind. min_shot auseinander."""
    cuts, last = [], 0.0
    prev_end, prev_txt = None, "."
    for a, b, t in words:
        a = float(a)
        new_sentence = prev_end is None or str(prev_txt).strip()[-1:] in ".?!" or a - prev_end > 0.45
        if new_sentence and a - last >= min_shot and a > 0.5:
            cuts.append(round(a, 2)); last = a
        prev_end, prev_txt = float(b), t
    return cuts


def grade_filter() -> str:
    """Nur Farbe: Kontrast/Sättigung + Vignette, ohne Zoom (Nutzer: Reinzoomen sieht komisch aus)."""
    return ",eq=contrast=1.08:saturation=1.12:brightness=-0.01,vignette=angle=PI/5"


def pro_edit_filter(words, width: int, height: int, duration: float = 60.0, scale: float = 1.12,
                    drift: float = 0.04, min_shot: float = 2.4) -> str:
    """Schnitt nach dem Short-Form-Playbook (claude-video-editor, Regeln 1/3/5/7):
    - kein toter Frame: langsamer Ken-Burns-Push in jeder Einstellung,
    - Zoom-Sprung 100 % <-> 112 % an Satzanfängen,
    - wechselnde Übergänge: abwechselnd harter Schnitt und kurzer Weiß-Blitz,
    - Punch-Zoom auf Schlüsselwörtern (Zahl, Geld, starkes Wort), höchstens alle 3 s,
    - Gesicht graden (Kontrast/Sättigung) + Vignette.
    Liefert ein ffmpeg-Filterstück (beginnt mit Komma)."""
    import re as _re
    cuts = _sentence_cuts(words, min_shot)
    bounds = [0.0] + cuts + [float(duration)]
    seg = lambda i: (f"({scale if i % 2 else 1.0}+{drift}*(t-{bounds[i]})"
                     f"/{max(0.5, bounds[i + 1] - bounds[i]):.2f})")
    expr = seg(len(bounds) - 2)
    for i in range(len(bounds) - 3, -1, -1):
        expr = f"if(lt(t,{bounds[i + 1]}),{seg(i)},{expr})"
    punches, lastp = [], -9.0
    for a, _b, t in words:
        a = float(a)
        w = _re.sub(r"[^\w$%']", "", str(t))
        if w and is_emphasis(w) and a - lastp >= 3.0 and all(abs(a - c) > 0.4 for c in cuts) and a < duration - 0.5:
            punches.append(round(a, 2)); lastp = a
    for p in punches:
        expr += f"+0.07*gte(t,{p})*max(0,1-(t-{p})/0.35)"
    flash = "+".join(f"0.28*gte(t,{c})*max(0,1-(t-{c})/0.14)" for c in cuts[1::2]) or "0"
    zw = f"trunc({width}*({expr})/2)*2"
    zh = f"trunc({height}*({expr})/2)*2"
    return (f",scale=w='{zw}':h='{zh}':eval=frame:flags=lanczos,"
            f"crop={width}:{height}:'(iw-{width})/2':'(ih-{height})*0.05',"
            f"eq=contrast=1.08:saturation=1.12:brightness='-0.01+{flash}':eval=frame,"
            f"vignette=angle=PI/5")


def zoom_filter(words, width: int, height: int, scale: float = 1.12, min_shot: float = 2.4) -> str:
    """Harte Zoom-Sprünge (100 % <-> 112 %) an Satzanfängen – hält die Aufmerksamkeit wie ein Schnitt.
    Liefert ein Filter-Stück für ffmpeg (beginnt mit Komma) oder '' ohne passende Stellen."""
    cuts = _sentence_cuts(words, min_shot)
    if not cuts:
        return ""
    val = lambda i: scale if i % 2 else 1.0  # Abschnitt i: 1.0 bis zum ersten Schnitt, dann 1.12, dann 1.0 ...
    expr = str(val(len(cuts)))
    for i in range(len(cuts) - 1, -1, -1):
        expr = f"if(lt(t,{cuts[i]}),{val(i)},{expr})"
    zw = f"trunc({width}*({expr})/2)*2"
    zh = f"trunc({height}*({expr})/2)*2"
    return (f",scale=w='{zw}':h='{zh}':eval=frame:flags=lanczos,"
            f"crop={width}:{height}:'(iw-{width})/2':'(ih-{height})*0.3'")


def _word_frames(words, width: int, height: int, duration: float, outdir: Path) -> Path:
    """Stil 'word': ein großes rotes Wort oben (Anton), kein Hook-Kasten, nichts verdeckt das Gesicht."""
    from PIL import Image, ImageDraw, ImageFont
    outdir.mkdir(parents=True, exist_ok=True)
    color = tuple(int(os.getenv("WORD_COLOR", "E8262B")[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    y = round(height * float(os.getenv("WORD_Y", "0.10")))
    cues = word_cues(words, duration)
    empty = outdir / "w_empty.png"
    Image.new("RGBA", (width, height), (0, 0, 0, 0)).save(empty)
    lines, t, cache = ["ffconcat version 1.0"], 0.0, {}
    def render(w: str, pop: bool) -> Path:
        # Playbook-Regel 8: Wörter "poppen" (erst 118 %, dann normal), fester schwarzer Rand statt Kasten
        key = (w, pop)
        if key not in cache:
            emph = is_emphasis(w)
            size = round(width * (0.21 if emph else 0.17) * (1.18 if pop else 1.0))
            font = ImageFont.truetype(str(WORD_FONT), size) if WORD_FONT.is_file() else _font(size)
            d0 = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
            while size > 40 and d0.textlength(w, font=font) > width * (0.94 if pop else 0.9):
                size -= 6
                font = ImageFont.truetype(str(WORD_FONT), size) if WORD_FONT.is_file() else _font(size)
            img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.text((width // 2, y), w, font=font, fill=(255, 214, 0, 255) if emph else color, anchor="mt",
                   stroke_width=max(4, size // 20), stroke_fill=(0, 0, 0, 255))
            import campaign
            campaign.paste_logo(img, width, height)
            p = outdir / f"w{len(cache):03d}.png"
            img.save(p, optimize=True)
            cache[key] = p
        return cache[key]

    for a, b, w in cues:
        if a > t + 0.01:
            lines += [f"file '{empty.name}'", f"duration {a - t:.3f}"]
        pop = min(0.09, (b - a) / 2)
        if pop >= 0.04:
            lines += [f"file '{render(w, True).name}'", f"duration {pop:.3f}"]
            lines += [f"file '{render(w, False).name}'", f"duration {b - a - pop:.3f}"]
        else:
            lines += [f"file '{render(w, False).name}'", f"duration {b - a:.3f}"]
        t = b
    if duration > t + 0.01:
        lines += [f"file '{empty.name}'", f"duration {duration - t:.3f}"]
    if len(lines) < 3:
        raise RuntimeError("Clip zu kurz fuer Untertitel")
    lines.append(lines[-2])
    lst = outdir / "overlay.txt"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst


def phrase_chunks(words, duration: float, max_words: int = 3, max_gap: float = 0.35):
    """Untertitel als kurze Satzstücke (max. 3 Wörter, Bruch an Satzzeichen/Pause).
    Liefert [(start, ende, [wort, ...], [(wort_start, wort_ende), ...])]."""
    import re as _re
    ws = []
    for a, b, t in words:
        a, b = float(a), float(b)
        clean = _re.sub(r"[^\w'$%äöüÄÖÜß-]", "", str(t)).upper()
        if clean and a < duration:
            ws.append((a, min(b, duration), censor(clean), str(t).strip()[-1:] in ".?!,;:"))
    chunks, cur = [], []
    for i, w in enumerate(ws):
        if cur and (len(cur) >= max_words or w[0] - cur[-1][1] > max_gap or cur[-1][3]):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    out = []
    for i, c in enumerate(chunks):
        nxt = chunks[i + 1][0][0] if i + 1 < len(chunks) else duration
        end = min(duration, max(c[-1][1], min(nxt, c[-1][1] + 0.6)))
        times = [(w[0], c[j + 1][0] if j + 1 < len(c) else end) for j, w in enumerate(c)]
        out.append((c[0][0], end, [w[2] for w in c], times))
    return out


def _phrase_frames(words, hook: str, width: int, height: int, duration: float, outdir: Path,
                   hook_seconds: float = 3.0) -> Path:
    """Stil 'word': großer Hook-Titel in den ersten 3 s (stoppt das Scrollen) + Karaoke-Untertitel
    als Satzstücke unter dem Gesicht: weiß mit schwarzem Rand, aktives Wort gelb und größer,
    Schlüsselwörter (Zahl, Geld, starkes Wort) rot."""
    from PIL import Image, ImageDraw, ImageFont
    import textwrap
    import campaign
    outdir.mkdir(parents=True, exist_ok=True)
    font = lambda size: ImageFont.truetype(str(WORD_FONT), size) if WORD_FONT.is_file() else _font(size)
    cap_y = round(height * float(os.getenv("PHRASE_Y", "0.64")))
    base = round(width * 0.105)
    chunks = phrase_chunks(words, duration)
    cache = {}

    def draw_hook(img):
        text = (hook or "").upper().strip()
        if not text:
            return
        d = ImageDraw.Draw(img)
        size = round(width * 0.095)
        for _ in range(8):
            lines = textwrap.wrap(text, width=max(8, int(width * 0.9 / (size * 0.48))))
            if len(lines) <= 3 and all(d.textlength(l, font=font(size)) <= width * 0.9 for l in lines):
                break
            size -= 8
        f = font(size)
        y = round(height * 0.035)
        for l in lines:
            d.text((width // 2, y), l, font=f, fill=(255, 255, 255, 255), anchor="mt",
                   stroke_width=max(5, size // 12), stroke_fill=(0, 0, 0, 255))
            y += round(size * 1.08)

    def render(ci, active, pop, hook_on):
        key = (ci, active, pop, hook_on)
        if key in cache:
            return cache[key]
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        if hook_on:
            draw_hook(img)
        if ci is not None:
            d = ImageDraw.Draw(img)
            ws = chunks[ci][2]
            sizes = [round(base * (1.22 if (j == active and pop) else 1.12 if j == active else 1.0)) for j in range(len(ws))]
            total = lambda: sum(d.textlength(w, font=font(sz)) for w, sz in zip(ws, sizes)) + base * 0.28 * (len(ws) - 1)
            while total() > width * 0.92 and min(sizes) > 40:
                sizes = [round(sz * 0.92) for sz in sizes]
            x = (width - total()) / 2
            for j, (w, sz) in enumerate(zip(ws, sizes)):
                col = ((255, 214, 0, 255) if j == active else
                       (232, 38, 43, 255) if is_emphasis(w) else (255, 255, 255, 255))
                d.text((x, cap_y), w, font=font(sz), fill=col, anchor="ls",
                       stroke_width=max(5, sz // 11), stroke_fill=(0, 0, 0, 255))
                x += d.textlength(w, font=font(sz)) + base * 0.28
        campaign.paste_logo(img, width, height)
        p = outdir / f"p{len(cache):04d}.png"
        img.save(p, optimize=True)
        cache[key] = p
        return p

    # Zeitleiste: (start, ende, chunk, aktives Wort, pop)
    segs, t = [], 0.0
    for ci, (a, b, ws, times) in enumerate(chunks):
        if a > t + 0.01:
            segs.append((t, a, None, None, False))
        for j, (wa, wb) in enumerate(times):
            pop = min(0.08, (wb - wa) / 2)
            if pop >= 0.04:
                segs.append((wa, wa + pop, ci, j, True))
                segs.append((wa + pop, wb, ci, j, False))
            else:
                segs.append((wa, wb, ci, j, False))
        t = b
    if duration > t + 0.01:
        segs.append((t, duration, None, None, False))
    lines = ["ffconcat version 1.0"]
    for a, b, ci, j, pop in segs:
        parts = [(a, min(b, hook_seconds), True), (max(a, hook_seconds), b, False)] if a < hook_seconds < b \
            else [(a, b, a < hook_seconds)]
        for pa, pb, hook_on in parts:
            if pb - pa >= 0.005:
                lines += [f"file '{render(ci, j, pop, hook_on).name}'", f"duration {pb - pa:.3f}"]
    if len(lines) < 3:
        raise RuntimeError("Clip zu kurz fuer Untertitel")
    lines.append(lines[-2])
    lst = outdir / "overlay.txt"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst
