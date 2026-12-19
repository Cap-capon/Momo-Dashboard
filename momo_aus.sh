#!/usr/bin/env bash
# Das Display und die Antennen haben eigene 5-V-Wandler (Mini560, Karten S21/S22): sie bleiben nach dem Herunterfahren
# an. Darum zuerst Augen zu, Licht aus und Antennen nach unten, dann Pi und Jetson herunterfahren.
#
# Ablauf:
#   1. Jetson: Momo-Programm beenden (sudo-Regel aus dienst_einrichten.sh, ohne Passwort).
#   2. Jetson: Display „schlafend“, Eigenleben aus, Helligkeit 0; Antennen nach unten, dann Drehmoment aus; Kopf langsam
#      gerade, Drehmoment bleibt an, sonst fällt der Kopf.
#   3. Pi herunterfahren (fragt nach dem Passwort von momo auf dem Pi, falls sudo eins verlangt).
#   4. Jetson herunterfahren (fragt nach dem Passwort von momo auf dem Jetson).
#   5. Warten, bis beide nicht mehr antworten, dann „Strom kann getrennt werden“.
# D6 (UART Pi ↔ Jetson) bleibt gesteckt: Herunterfahren nimmt keinem Rechner den Strom, beide gehen zusammen aus,
# wenn danach Hauptschalter oder Not-Aus-Brücke den Strom trennen.
#
# Vorher: Momo liegt oder wird gehalten. Fährt der Pi herunter, endet das Rückenmark; steht Momo mit Kraft, fällt er.
# Adressen ändern: MOMO_JETSON=momo@… MOMO_PI=momo@… bash momo_aus.sh
set -u
JETSON="${MOMO_JETSON:-momo@momo.local}"
PI="${MOMO_PI:-momo@momo-pi.local}"
ANT_AUS="125 125"                 # wie ANT_AUS in gespraech.py: ganz unten (MESSEN; ohne bestätigte Richtung begrenzt antennen.py)

antwortet() {                     # ein Ping, 1 s warten (macOS: -t, Linux: -W)
  local host="${1#*@}"
  if [ "$(uname)" = "Darwin" ]; then ping -c1 -t1 "$host" >/dev/null 2>&1; else ping -c1 -W1 "$host" >/dev/null 2>&1; fi
}

echo "=== Momo ausschalten. Liegt Momo oder hältst du ihn? Weiter mit Enter, abbrechen mit Strg-C."
read -r _

echo "=== 1/5 Jetson: Momo-Programm beenden"
if ssh -o ConnectTimeout=8 "$JETSON" 'sudo -n systemctl stop momo'; then
  echo "    Momo-Programm aus"
else
  echo "    Jetson nicht erreichbar oder Programm nicht gestoppt: Display und Antennen bleiben, wie sie sind"
fi

echo "=== 2/5 Jetson: Augen zu, Licht aus, Antennen nach unten, Kopf gerade"
ssh -o ConnectTimeout=8 "$JETSON" "cd ~/inbetriebnahme && ANT_AUS='$ANT_AUS' /opt/momo/venv/bin/python -" <<'PY' || echo "    (Display/Antennen nicht erreicht, weiter)"
import json, os, time
import sprachbefehl_test as h

def zeile(s, d):
    s.write((json.dumps(d, separators=(",", ":")) + "\n").encode())
    time.sleep(0.05)

g_port, a_port = h.ports()
g = h.Gesicht(g_port) if g_port else None
if g and g.s and not g.antwortet:          # Öffnen des Ports kann das Display neu starten: bis 5 s auf pong warten
    t0 = time.time(); rx = b""
    while time.time() - t0 < 5 and b"pong" not in rx:
        g.s.write(b'{"t":"ping"}\n'); time.sleep(0.5); rx += g.s.read(256)
    print("    Display antwortet jetzt" if b"pong" in rx else "    Display antwortet nicht, sende trotzdem")
if g and g.s:
    zeile(g.s, {"t": "face", "expr": "schlafend", "fade": 300})
    zeile(g.s, {"t": "idle", "on": False})
if a_port:
    import antennen
    ant = antennen.Antennen(a_port)
    l, r = (float(x) for x in os.environ.get("ANT_AUS", "125 125").split())
    ant.haltung(l, r, dauer=1.2, vorrang=True)
    time.sleep(0.3)
    if ant.da:
        ant._drehmoment(False)            # Strom an den Antennen bleibt (eigener Wandler): ohne Drehmoment kein Halten, kein Zittern
    print(f"    Antennen unten, Drehmoment aus: {ant.da}")
else:
    print("    Antennen-Adapter nicht gefunden")
try:
    import hals
    hp = hals.port_finden()
    if hp:
        k_ = hals.Hals(hp); k_.einschalten(); k_.aus(warten=4.0)
        print("    Kopf gerade: " + ", ".join(f"{n} {k_.ist[n]:+.0f}°" for n in k_.ist))
    else:
        print("    Hals-Adapter nicht gefunden")
except Exception as e:
    print("    Hals:", repr(e)[:80])
if g and g.s:
    time.sleep(0.4)                       # Überblendung zu „schlafend“ abwarten, dann Licht aus
    zeile(g.s, {"t": "bright", "pct": 0})
    print("    Display dunkel")
else:
    print("    Display nicht gefunden")
PY

echo "=== 3/5 Pi herunterfahren ($PI)"
if antwortet "$PI"; then
  ssh -t -o ConnectTimeout=8 "$PI" 'sudo shutdown -h now' || true
else
  echo "    Pi antwortet nicht (schon aus?)"
fi

echo "=== 4/5 Jetson herunterfahren ($JETSON)"
if antwortet "$JETSON"; then
  ssh -t -o ConnectTimeout=8 "$JETSON" 'sudo shutdown -h now' || true
else
  echo "    Jetson antwortet nicht (schon aus?)"
fi

echo "=== 5/5 Warte, bis beide aus sind (höchstens 90 s)"
ende=$((SECONDS + 90)); melden=$((SECONDS + 10)); p=1; j=1
while [ $SECONDS -lt $ende ]; do
  p=0; j=0
  antwortet "$PI" && p=1
  antwortet "$JETSON" && j=1
  if [ $p -eq 0 ] && [ $j -eq 0 ]; then
    sleep 10                       # Netz ist schon weg, Rechner schreibt evtl. noch auf die Karte: Reserve
    echo "=== Pi und Jetson antworten nicht mehr. Strom kann getrennt werden (Hauptschalter aus oder Not-Aus-Brücke ziehen)."
    exit 0
  fi
  if [ $SECONDS -ge $melden ]; then
    echo "    noch an: $([ $p -eq 1 ] && echo Pi) $([ $j -eq 1 ] && echo Jetson)"; melden=$((SECONDS + 10))
  fi
  sleep 1
done
echo "=== Nach 90 s antwortet noch: $([ $p -eq 1 ] && echo Pi) $([ $j -eq 1 ] && echo Jetson). Nicht den Strom trennen; nachsehen (ssh) oder noch warten."
exit 1
