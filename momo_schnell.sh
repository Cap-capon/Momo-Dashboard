#!/usr/bin/env bash
# momo_schnell.sh – auf dem JETSON: nur das Programm nach /opt/momo/app kopieren und Momo neu starten, OHNE Passwort.
# Wird von momo_update.sh (am Mac) aufgerufen, wenn sich an der Einrichtung (dienst_einrichten.sh) nichts geändert hat.
# Grund: Das Update blieb fünfmal an der Abfrage „[sudo] password for momo:“ stehen, der neue Stand lief dann
# stundenlang nicht. Möglich macht es eine einzige sudo-Regel, die dienst_einrichten.sh anlegt:
#   momo darf ohne Passwort genau „systemctl restart momo“ (und momo-suche) ausführen, sonst nichts.
#   bash momo_schnell.sh --pruefen   → Rückgabe 0, wenn der schnelle Weg geht
#   bash momo_schnell.sh             → kopieren und neu starten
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
