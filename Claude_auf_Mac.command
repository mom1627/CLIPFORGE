#!/bin/bash
# Doppelklick: startet Claude direkt auf diesem Mac im CLIPFORGE-Ordner.
# Claude kann dann alles hier selbst erledigen (Clips machen, YouTube laden, aktualisieren).
# Über "remote-control" erscheint die Sitzung auch in der Claude-App auf dem Handy.
cd "$HOME/CLIPFORGE" || { echo "Ordner ~/CLIPFORGE fehlt – erst clipforge_mac.py ausführen."; read -r; exit 1; }
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/CLIPFORGE/venv/bin:$PATH"
if ! command -v claude >/dev/null 2>&1; then
  echo "Claude fehlt – wird installiert …"
  curl -fsSL https://claude.ai/install.sh | bash
  export PATH="$HOME/.local/bin:$PATH"
fi
echo "Claude startet im Ordner $(pwd)."
echo "Sobald es läuft, einfach auf Deutsch schreiben, z. B.:  Mach mir Marlon-Clips"
echo "Zum Steuern vom Handy: im Fenster unten den Link/QR-Code nutzen oder in der Claude-App unter Code nachsehen."
echo
claude remote-control || claude
