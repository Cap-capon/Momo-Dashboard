#!/usr/bin/env bash
# momo_update.sh – am MAC ausführen: neue Momo-Dateien auf den Jetson kopieren und Momo neu starten.
#   bash <projektordner>/09_code/inbetriebnahme/momo_update.sh
# Hat sich nur das Programm geändert, läuft das Update ohne Passwort (momo_schnell.sh). Hat sich die Einrichtung geändert
# (dienst_einrichten.sh) oder beim ersten Mal, fragt es einmal nach dem sudo-Passwort von momo. Erzwingen: momo_update.sh --voll
# Danach zeigt es das Live-Protokoll.
# Das Protokoll wird zusätzlich auf dem Mac mitgeschrieben: 09_code/protokolle/momo_JJJJ-MM-TT_hhmm.log
# (enthält, was Momo gehört und gesagt hat, auch Namen: bleibt auf dem Mac, nicht weitergeben, nicht ins Git).
set -e
JETSON="${MOMO_JETSON:-momo@momo.local}"
HIER="$(cd "$(dirname "$0")" && pwd)"
LOG="$HIER/../protokolle"; mkdir -p "$LOG"
DATEI="$LOG/momo_$(date +%Y-%m-%d_%H%M).log"
# Was seit dem letzten Mal passiert ist (auch wenn dieses Fenster zu war): die letzten 6 Stunden vom Jetson holen
ssh "$JETSON" "journalctl -u momo --since '-6 hours' --no-pager 2>/dev/null | grep -v 'sudo\['" > "$LOG/momo_vorher_$(date +%Y-%m-%d_%H%M).log" 2>/dev/null \
  && echo "=== Protokoll der letzten 6 Stunden gesichert" || echo "=== (Protokoll der letzten Stunden nicht lesbar, weiter)"
# Dazu, was WLAN und Tailscale in dieser Zeit gemeldet haben: daran lässt sich ablesen, warum Momo nicht erreichbar war. Braucht keine Rechte über die von momo hinaus; fehlt der Zugriff, bleibt die Datei leer.
ssh "$JETSON" "journalctl -u NetworkManager -u wpa_supplicant -u tailscaled --since '-6 hours' --no-pager 2>/dev/null | tail -n 400" > "$LOG/netz_vorher_$(date +%Y-%m-%d_%H%M).log" 2>/dev/null || true
# Neueste Sicherung von Momos Gedächtnis auf den Mac holen. Sie liegt in
# ~/Momo_Sicherungen, nicht im Projektordner, und ist nur für dich lesbar (enthält Gedächtnis und Zugänge).
bash "$HIER/momo_sicherung_holen.sh" || echo "=== (Sicherung nicht geholt, weiter)"
# Programmstand festhalten (md5 je Datei → stand.json, geht mit auf den Jetson): die Werkstatt im Momo-Studio vergleicht damit
# Mac und Momo („Update steht aus“). Plan_Werkstatt_im_Studio.md, Phase 0. Fehlt python3, läuft das Update trotzdem.
python3 "$HIER/stand.py" "$HIER" || echo "=== (stand.json nicht geschrieben, weiter)"
echo "=== Kopiere $HIER → $JETSON:~/inbetriebnahme"
# als Archiv statt scp: der Ordner darf heißen, wie er will, und .git bleibt hier
COPYFILE_DISABLE=1 tar -C "$HIER" --exclude .git --exclude __pycache__ -cf - . | ssh "$JETSON" "mkdir -p ~/inbetriebnahme && tar -C ~/inbetriebnahme -xf - 2>/dev/null"
# Schneller Weg ohne Passwort, wenn sich nur das Programm geändert hat (momo_schnell.sh). Sonst der volle Weg mit Passwort.
if [ "$1" != "--voll" ] && ssh "$JETSON" "bash ~/inbetriebnahme/momo_schnell.sh --pruefen" 2>/dev/null; then
  echo "=== Starte Momo neu, ohne Passwort (Protokoll auch in $DATEI)"
  ssh -t "$JETSON" "bash ~/inbetriebnahme/momo_schnell.sh && journalctl -u momo -f -n 0" | tee "$DATEI"
else
  echo "=== Die Einrichtung hat sich geändert (oder der schnelle Weg ist noch nicht eingerichtet)."
  echo "=== GLEICH KOMMT DIE PASSWORT-ABFRAGE: bitte das Passwort von momo eingeben, sonst läuft der alte Stand weiter."
  printf '\a'
  ssh -t "$JETSON" "bash ~/inbetriebnahme/dienst_einrichten.sh" | tee "$DATEI"; EINR=${PIPESTATUS[0]}
  # Firewall bestätigen: über eine NEUE Verbindung. Klappt sie, ist SSH erreichbar (über Tailscale; 22 ist auch im WLAN offen).
  # Klappt sie nicht, nimmt der Jetson die Firewall nach 5 Minuten von selbst zurück: niemand sperrt sich aus.
  # ControlMaster aus: sonst liefe die Probe über die alte Verbindung und bewiese nichts.
  if [ "$EINR" != "0" ]; then echo "=== Einrichtung nicht fertig (Rückgabe $EINR): Firewall nicht bestätigt. Ist sie an, geht sie in 5 Minuten von selbst aus." | tee -a "$DATEI"
  elif FW=$(ssh -o ConnectTimeout=15 -o ControlMaster=no -o ControlPath=none "$JETSON" "sudo -n /usr/local/bin/momo-firewall bestaetigen" 2>&1); then echo "$FW" | tee -a "$DATEI"
  else echo "$FW"; echo "=== Firewall nicht bestätigt: sie geht in 5 Minuten von selbst wieder aus. Bitte melden." | tee -a "$DATEI"; fi
  ssh -t "$JETSON" "journalctl -u momo -f -n 30" | tee -a "$DATEI"
fi
