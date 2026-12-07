#!/bin/bash
# momo_sicherung_holen.sh – holt die neueste Sicherung von Momos Gedächtnis auf diesen Mac.
#
# Momo sichert einmal am Tag auf dem Jetson (sicherung.py). Dieses Skript kopiert die neueste Sicherung über SSH (Tailscale) nach
# 10_backups im Projektordner und behält dort die neuesten 14. momo_update.sh ruft es bei jedem Update auf.
#
# Ort: (vorher ~/Momo_Sicherungen).
# Die Sicherung enthält das Gedächtnis (Wissen, Gesichter, Stimmen) und die hinterlegten Zugänge. Der Projektordner wird mit
# Steffens eigener Koreva Cloud abgeglichen (eigener Server); Ordner 700, Dateien 600.
#
#   bash momo_sicherung_holen.sh              neueste Sicherung holen
#   MOMO_SICHERUNG_MAC=/Volumes/Stick/Momo bash momo_sicherung_holen.sh     anderes Ziel
JETSON="${MOMO_JETSON:-momo@100.64.0.10}"
ZIEL="${MOMO_SICHERUNG_MAC:-$(cd "$(dirname "$0")/../.." && pwd)/10_backups}"
BEHALTEN="${MOMO_SICHERUNG_MAC_BEHALTEN:-14}"
umask 077
mkdir -p "$ZIEL" && chmod 700 "$ZIEL" || { echo "Sicherung: Ziel $ZIEL lässt sich nicht anlegen"; exit 1; }
NEU=$(ssh -o ConnectTimeout=8 "$JETSON" 'ls -1t /opt/momo/sicherungen/momo_sicherung_*.tar.gz /opt/momo/gedaechtnis/sicherungen/momo_sicherung_*.tar.gz 2>/dev/null | head -1')
if [ -z "$NEU" ]; then echo "Sicherung: auf dem Roboter liegt keine Sicherung (oder er ist nicht erreichbar)"; exit 1; fi
NAME=$(basename "$NEU")
# Der Pfad kommt vom Roboter und geht in einen Befehl: nur Buchstaben, Ziffern, / . _ - sind erlaubt.
if ! [[ "$NEU" =~ ^/[A-Za-z0-9/._-]+$ && "$NAME" =~ ^momo_sicherung_[0-9_-]+\.tar\.gz$ ]]; then echo "Sicherung: unerwarteter Dateiname, nichts geholt"; exit 1; fi
if [ -s "$ZIEL/$NAME" ]; then
  echo "Sicherung: $NAME liegt schon auf dem Mac ($ZIEL)"
else
  GROESSE=$(ssh -o ConnectTimeout=8 "$JETSON" "wc -c < '$NEU'" | tr -d ' ')
  if scp -q "$JETSON:$NEU" "$ZIEL/$NAME.neu" && [ "$(wc -c < "$ZIEL/$NAME.neu" | tr -d ' ')" = "$GROESSE" ] && gzip -t "$ZIEL/$NAME.neu" 2>/dev/null; then
    mv "$ZIEL/$NAME.neu" "$ZIEL/$NAME" && chmod 600 "$ZIEL/$NAME"
    echo "Sicherung: $NAME geholt ($GROESSE Byte, geprüft) → $ZIEL"
  else
    rm -f "$ZIEL/$NAME.neu"; echo "Sicherung: Übertragung von $NAME fehlgeschlagen oder Datei beschädigt, nichts behalten"; exit 1
  fi
fi
# die ältesten über BEHALTEN hinaus entfernen (nach dem Datum im Namen, nicht nach dem Zeitpunkt des Holens)
ls -1 "$ZIEL"/momo_sicherung_*.tar.gz 2>/dev/null | sort -r | tail -n +$((BEHALTEN + 1)) | while read -r ALT; do rm -f "$ALT" && echo "Sicherung: alt entfernt $(basename "$ALT")"; done
exit 0
