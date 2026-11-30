#!/bin/bash
# Doppelklick: startet Claude direkt auf diesem Mac im CLIPFORGE-Ordner und repariert typische Startprobleme selbst.
RAW="https://raw.githubusercontent.com/mom1627/CLIPFORGE/main/Claude_auf_Mac.command"
SELF="$HOME/Desktop/Claude auf Mac starten.command"

# 1) Sich selbst aktualisieren (neue Reparaturen kommen so automatisch an)
if [ -z "$CF_UPDATED" ] && curl -fsSL "$RAW" -o /tmp/cf_starter.command 2>/dev/null; then
  if ! cmp -s /tmp/cf_starter.command "$0"; then
    cp /tmp/cf_starter.command "$SELF"; chmod +x "$SELF"
    cp /tmp/cf_starter.command "$HOME/CLIPFORGE/Claude_auf_Mac.command" 2>/dev/null; chmod +x "$HOME/CLIPFORGE/Claude_auf_Mac.command" 2>/dev/null
    echo "Startknopf aktualisiert – starte neu …"; CF_UPDATED=1 exec bash "$SELF"
  fi
fi

cd "$HOME/CLIPFORGE" || { echo "Ordner ~/CLIPFORGE fehlt – erst clipforge_mac.py ausführen."; read -r; exit 1; }
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/CLIPFORGE/venv/bin:$PATH"

# 2) Umleitungen/Schlüssel abschalten, die "Connection refused" und "API Usage Billing" verursachen
#    (nur für diese Sitzung; Claude nutzt dann dein normales Claude-Konto)
unset ANTHROPIC_BASE_URL ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN HTTPS_PROXY HTTP_PROXY https_proxy http_proxy ALL_PROXY all_proxy
# Modell-Namen der alten Umleitung (z. B. "auto") gibt es im Abo nicht -> Claude-Standard benutzen
unset ANTHROPIC_MODEL ANTHROPIC_SMALL_FAST_MODEL ANTHROPIC_DEFAULT_OPUS_MODEL ANTHROPIC_DEFAULT_SONNET_MODEL ANTHROPIC_DEFAULT_HAIKU_MODEL
SET="$HOME/.claude/settings.json"
if [ -f "$SET" ] && grep -qiE 'ANTHROPIC_|HTTPS?_PROXY|apiKeyHelper|"model": *"auto"' "$SET"; then
  cp "$SET" "$SET.vor-clipforge-$(date +%Y%m%d%H%M%S)"
  /usr/bin/python3 - "$SET" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
env = d.get("env") or {}
gone = [k for k in list(env) if k.upper().startswith("ANTHROPIC_") or k.upper() in ("HTTPS_PROXY", "HTTP_PROXY")]
for k in gone:
    env.pop(k)
if "apiKeyHelper" in d:
    d.pop("apiKeyHelper"); gone.append("apiKeyHelper")
if str(d.get("model", "")).lower() in ("auto", ""):  # "auto" gibt es nur bei der Umleitung
    d.pop("model", None); gone.append("model=auto")
json.dump(d, open(p, "w"), indent=2)
print("Umleitung entfernt aus ~/.claude/settings.json:", ", ".join(gone) or "-", "(Sicherung daneben gespeichert)")
PY
fi

# 2b) Neuesten CLIPFORGE-Stand holen (Übergabe-Datei, Kampagnen, Skripte) – venv/.env/output bleiben
if [ -f "$HOME/CLIPFORGE/scripts/mac_helper.py" ]; then
  /usr/bin/python3 "$HOME/CLIPFORGE/scripts/mac_helper.py" --update | tail -1
fi

# 2c) Fehlende YouTube-Quellvideos der Kampagnen im Hintergrund für den GitHub-Agenten hochladen (einmalig je Video)
if [ -x "$HOME/CLIPFORGE/venv/bin/python" ] && command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  mkdir -p "$HOME/CLIPFORGE/output"; ( /usr/bin/python3 "$HOME/CLIPFORGE/scripts/mac_helper.py" --upload-source > "$HOME/CLIPFORGE/output/quellen_upload.log" 2>&1 & )
  echo "Quellvideos für die Cloud werden im Hintergrund geprüft/hochgeladen (Log: output/quellen_upload.log)."
fi

# 3) Claude installieren, falls es fehlt
if ! command -v claude >/dev/null 2>&1; then
  echo "Claude fehlt – wird installiert …"
  curl -fsSL https://claude.ai/install.sh | bash
  export PATH="$HOME/.local/bin:$PATH"
fi

# 4) Verbindung testen
if curl -s -o /dev/null -m 10 https://api.anthropic.com; then
  echo "Verbindung zu Claude: ok"
else
  echo "Verbindung zu Claude: BLOCKIERT – Firewall/VPN/Little Snitch prüfen oder WLAN wechseln."
fi
echo
echo "Claude startet im Ordner $(pwd)."
echo "Falls es nach Anmeldung fragt: /login eingeben und 'Claude-Konto (Abo)' wählen – NICHT API-Schlüssel."
echo "Dann einfach auf Deutsch schreiben, z. B.:  Mach mir Marlon-Clips"
echo
claude remote-control || claude
