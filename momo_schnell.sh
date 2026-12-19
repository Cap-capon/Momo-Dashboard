#!/usr/bin/env bash
set -e
QUELLE="$(cd "$(dirname "$0")" && pwd)"; APP=/opt/momo/app
SOLL=$(md5sum "$QUELLE/dienst_einrichten.sh" | cut -d' ' -f1)
IST=$(cat /opt/momo/.einrichtung_md5 2>/dev/null || true)
darf() { sudo -n -l /usr/bin/systemctl restart momo >/dev/null 2>&1; }
if [ "$1" = "--pruefen" ]; then
  [ "$SOLL" = "$IST" ] && [ -w "$APP" ] && darf; exit $?
fi
[ "$SOLL" = "$IST" ] || { echo "Die Einrichtung hat sich geändert: bitte den vollen Weg nehmen (dienst_einrichten.sh)."; exit 3; }
echo "=== Programm nach $APP kopieren (ohne Passwort)"
if command -v rsync >/dev/null; then rsync -a --delete --exclude "__pycache__" --exclude "ergebnisse" --exclude .git "$QUELLE/" "$APP/"; else cp -a "$QUELLE/." "$APP/"; fi
echo "=== Momo neu starten"
sudo -n /usr/bin/systemctl restart momo
sudo -n /usr/bin/systemctl restart momo-schalter 2>/dev/null || true
echo "Fertig. Momo startet (ca. 1–2 min, bis er zuhört)."
