#!/usr/bin/env bash
# gesicht_aufspielen.sh – Momos Gesicht einmalig vom Jetson aus auf ein fabrikneues Display spielen, kein PC nötig.
#
# Aufruf auf dem Jetson:  bash ~/inbetriebnahme/gesicht_aufspielen.sh
# jetson_einrichten.sh ruft es am Ende selbst auf. Es darf beliebig oft laufen.
# esptool (Espressif) liegt in einer eigenen Umgebung und berührt Momos Python nicht. Ablauf und Schutz: gesicht_erstes_mal.py
set -euo pipefail
HIER="$(cd "$(dirname "$0")" && pwd)"
UMG=/usr/local/lib/momo-esptool
ESPTOOL=5.7.0
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO=sudo          # Anschluss öffnen: die Gruppe dialout gilt erst nach neuer Anmeldung

if [ "$($SUDO "$UMG/bin/python" -c 'from importlib.metadata import version; print(version("esptool"))' 2>/dev/null)" != "$ESPTOOL" ]; then
  echo "Hole esptool $ESPTOOL (einmalig) …"
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv >/dev/null
  $SUDO python3 -m venv --clear "$UMG"
  $SUDO "$UMG/bin/python" -m pip install -q --disable-pip-version-check "esptool==$ESPTOOL" pyserial
fi
$SUDO modprobe ch341 2>/dev/null || echo "Hinweis: CH340-Treiber nicht geladen. Falls das Display nicht gefunden wird: sudo bash $HIER/ch341_bauen.sh"
exec $SUDO env PYTHONDONTWRITEBYTECODE=1 "$UMG/bin/python" "$HIER/gesicht_erstes_mal.py" "$@"
