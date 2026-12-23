#!/usr/bin/env bash
# jetson_einrichten.sh – Momo-Jetson nach dem ersten Start einrichten (Netz, SSH, Tailscale, Firewall, Notfall-WLAN)
#
# Ablauf (Doku: 09_code/inbetriebnahme/README.md, Zeile „Jetson einrichten“):
#   1. JetPack aufspielen, ersten Start durchklicken (Benutzer anlegen), Netzwerkkabel stecken
#   2. Am Mac:  ssh-copy-id <benutzer>@<ip-des-jetson>        (einmal mit Passwort)
#               scp jetson_einrichten.sh <benutzer>@<ip>:~
#   3. Am Jetson (per SSH):  sudo bash ~/jetson_einrichten.sh
#   4. Den Tailscale-Link, den das Skript zeigt, im Browser öffnen und Momo freigeben
#   5. Danach:  ssh <benutzer>@momo.local   (im selben Netz)   oder   ssh <benutzer>@momo   (über Tailscale)
#
# Fragt WLAN-Namen und Passwörter ab, nichts davon steht in dieser Datei.
# Mehrfach ausführbar: vorhandene Profile mit gleichem Namen werden ersetzt.
# Getestet gegen Ubuntu 22.04 (JetPack 6) / 24.04 (JetPack 7) mit NetworkManager.

set -euo pipefail

NAME="momo"                      # Rechnername im Netz und in Tailscale
HOTSPOT_SSID="Momo-Setup"        # eigenes WLAN, wenn kein bekanntes Netz da ist
NOTFALL_WARTEN=90                # Sekunden nach dem Start, bevor das Notfall-WLAN aufgeht

[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo starten: sudo bash $0"; exit 1; }
NUTZER="${SUDO_USER:-}"
[ -n "$NUTZER" ] && [ "$NUTZER" != root ] || { echo "Mit sudo aus dem normalen Benutzer starten, nicht als root."; exit 1; }
HEIM=$(getent passwd "$NUTZER" | cut -d: -f6)

schritt() { printf '\n=== %s\n' "$*"; }

# ---------------------------------------------------------------- 1. Name
schritt "1/9 Rechnername: $NAME"
hostnamectl set-hostname "$NAME"
if grep -q '^127\.0\.1\.1' /etc/hosts; then
  sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$NAME/" /etc/hosts
else
  printf '127.0.1.1\t%s\n' "$NAME" >> /etc/hosts
fi

# ---------------------------------------------------------------- 2. Pakete
schritt "2/9 Pakete (openssh-server, avahi für momo.local, ufw, curl)"
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q openssh-server avahi-daemon ufw curl
systemctl enable --now ssh avahi-daemon

# ---------------------------------------------------------------- 3. SSH nur mit Schlüssel
schritt "3/9 SSH: Anmeldung nur mit Schlüssel"
AK="$HEIM/.ssh/authorized_keys"
if [ -s "$AK" ] && grep -qE '^(ssh-ed25519|ssh-rsa|ecdsa-sha2)' "$AK"; then
  cat > /etc/ssh/sshd_config.d/10-momo.conf <<'EOF'
# Momo: nur Schlüssel, kein root (jetson_einrichten.sh)
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
  sshd -t
  systemctl reload ssh
  echo "Passwort-Anmeldung aus. Schlüssel in $AK: $(grep -cE '^(ssh-|ecdsa-)' "$AK")"
else
  echo "WARNUNG: kein Schlüssel in $AK gefunden. Passwort-Anmeldung bleibt AN."
  echo "         Am Mac: ssh-copy-id $NUTZER@<ip>, dann dieses Skript noch einmal starten."
fi

# ---------------------------------------------------------------- 4. WLAN
schritt "4/9 WLAN-Profile"
WLAN=$(nmcli -t -f DEVICE,TYPE device | awk -F: '$2=="wifi"{print $1; exit}')
[ -n "$WLAN" ] || { echo "Keine WLAN-Karte gefunden (nmcli device). Karte und Antennen prüfen."; exit 1; }
echo "WLAN-Karte: $WLAN"

# Energiesparen aus, sonst hängt SSH und die Antwortzeit schwankt
cat > /etc/NetworkManager/conf.d/10-momo-wifi-powersave.conf <<'EOF'
[connection]
wifi.powersave = 2
EOF

prio=100
while true; do
  read -r -p "WLAN-Name (leer = fertig, erstes = höchste Priorität): " ssid
  [ -z "$ssid" ] && break
  read -r -s -p "Passwort für \"$ssid\": " psk; echo
  nmcli connection delete "$ssid" >/dev/null 2>&1 || true
  nmcli connection add type wifi ifname "$WLAN" con-name "$ssid" ssid "$ssid" \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$psk" \
    connection.autoconnect yes connection.autoconnect-priority "$prio" >/dev/null
  echo "  gespeichert: $ssid (Priorität $prio)"
  prio=$((prio - 10))
done
unset psk
echo "Hinweis: Firmen-WLAN mit Benutzer + Passwort (WPA2-Enterprise) bei Bedarf mit nmcli von Hand anlegen."

# ---------------------------------------------------------------- 5. Notfall-WLAN
schritt "5/9 Notfall-WLAN \"$HOTSPOT_SSID\" (nur wenn nach ${NOTFALL_WARTEN}s kein Netz da ist)"
while true; do
  read -r -s -p "Passwort für $HOTSPOT_SSID (mind. 8 Zeichen): " hpsk; echo
  [ "${#hpsk}" -ge 8 ] && break
  echo "  zu kurz"
done
nmcli connection delete "$HOTSPOT_SSID" >/dev/null 2>&1 || true
nmcli connection add type wifi ifname "$WLAN" con-name "$HOTSPOT_SSID" ssid "$HOTSPOT_SSID" \
  802-11-wireless.mode ap 802-11-wireless.band bg \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$hpsk" \
  ipv4.method shared ipv6.method ignore connection.autoconnect no >/dev/null
unset hpsk

cat > /usr/local/sbin/momo-netz-notfall <<EOF
#!/usr/bin/env bash
# Startet das Notfall-WLAN, wenn weder WLAN noch Kabel verbunden sind (jetson_einrichten.sh)
sleep $NOTFALL_WARTEN
if ! nmcli -t -f TYPE,STATE device | grep -qE '^(wifi|ethernet):connected\$'; then
  logger -t momo-netz "kein Netz, starte $HOTSPOT_SSID"
  nmcli connection up "$HOTSPOT_SSID"
fi
EOF
chmod 755 /usr/local/sbin/momo-netz-notfall
cat > /etc/systemd/system/momo-netz-notfall.service <<'EOF'
[Unit]
Description=Momo: Notfall-WLAN, wenn kein bekanntes Netz da ist
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/momo-netz-notfall

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable momo-netz-notfall.service
echo "Im Notfall-WLAN: ssh $NUTZER@10.42.0.1"

# ---------------------------------------------------------------- 6. Tailscale
schritt "6/9 Tailscale"
if ! command -v tailscale >/dev/null; then
  # Paketquelle von Tailscale mit Signaturschlüssel statt „curl … | sh“: apt prüft jedes Paket.
  . /etc/os-release
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q tailscale
fi
systemctl enable --now tailscaled
if tailscale status >/dev/null 2>&1; then
  echo "Tailscale ist schon angemeldet:"; tailscale status | head -3
else
  echo "Gleich erscheint ein Link: im Browser öffnen und mit deinem Tailscale-Konto anmelden."
  tailscale up --hostname="$NAME"
fi

# ---------------------------------------------------------------- 7. Firewall
schritt "7/9 Firewall (ufw): rein nur SSH und Dashboard, aus privaten Netzen und über Tailscale"
# Über Tailscale nur, was Momo anbietet: SSH, Dashboard (8080) und die sichere Adresse von Tailscale Serve (443).
# Wie früher alles über Tailscale erlauben: sudo MOMO_TAILNET_ALLES=1 bash jetson_einrichten.sh
TAILNET_PORTS="${MOMO_TAILNET_PORTS:-22 443 8080}"
ufw --force reset >/dev/null
ufw default deny incoming
ufw default allow outgoing
if [ "${MOMO_TAILNET_ALLES:-0}" = 1 ]; then
  ufw allow in on tailscale0
else
  for p in $TAILNET_PORTS; do ufw allow in on tailscale0 to any port "$p" proto tcp; done
fi
for netz in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
  # 8080 leitet im WLAN nur auf HTTPS (8443) um (netzschutz.py); ohne beide wäre das Dashboard ohne Tailscale nicht erreichbar
  for p in 22 8080 8443; do ufw allow from "$netz" to any port "$p" proto tcp; done
done
ufw allow 5353/udp comment 'mDNS momo.local'
ufw allow in on "$WLAN" to any port 67 proto udp comment 'DHCP Notfall-WLAN'
ufw allow in on "$WLAN" to any port 53 comment 'DNS Notfall-WLAN'
ufw --force enable
ufw status verbose

# ---------------------------------------------------------------- 7b. Hilfen für Momo Studio
# Die Studio-App (verbinden.py) ruft genau diese drei Befehle per SSH auf; momo darf die beiden ersten ohne Passwort.
cat > /usr/local/sbin/momo-ssh-haerten <<'HAERTEN'
#!/usr/bin/env bash
# Momo: SSH nur noch mit Schlüssel (aus Momo Studio, nachdem die App ihren Schlüssel abgelegt hat). Bricht ab, wenn kein Schlüssel da ist.
set -euo pipefail
nutzer="${SUDO_USER:-momo}"; heim=$(getent passwd "$nutzer" | cut -d: -f6)
grep -qE '^(ssh-ed25519|ssh-rsa|ecdsa-sha2)' "$heim/.ssh/authorized_keys" 2>/dev/null || { echo "Kein Schlüssel hinterlegt, Passwort-Login bleibt an." >&2; exit 1; }
printf '%s\n' "# Momo: nur Schlüssel, kein root (momo-ssh-haerten)" "PasswordAuthentication no" "KbdInteractiveAuthentication no" \
  "PermitRootLogin no" "MaxAuthTries 4" > /etc/ssh/sshd_config.d/10-momo.conf
sshd -t
systemctl reload ssh
echo "Passwort-Login ist aus. Momo nimmt nur noch Schlüssel an."
HAERTEN
cat > /usr/local/sbin/momo-tailscale-anmelden <<'TSANMELDEN'
#!/usr/bin/env bash
# Momo: bei Tailscale anmelden (aus Momo Studio). Gibt die Anmelde-Adresse aus, die der Nutzer im Browser öffnet.
set -uo pipefail
if tailscale status >/dev/null 2>&1; then echo "Tailscale ist schon angemeldet."; exit 0; fi
timeout 30 tailscale up --hostname="$(hostname)" --timeout=25s 2>&1 | grep -o 'https://login.tailscale.com/[^ ]*' | head -1
exit 0
TSANMELDEN
cat > /usr/local/bin/momo-info <<'INFO'
#!/usr/bin/env bash
# Momo: kurze Auskunft für Momo Studio (JSON, ohne Geheimnisse).
v=$(cat /opt/momo/version.txt 2>/dev/null || true)
printf '{"name":"%s","version":"%s"}\n' "$(hostname)" "$v"
INFO
chmod 755 /usr/local/sbin/momo-ssh-haerten /usr/local/sbin/momo-tailscale-anmelden /usr/local/bin/momo-info
echo "$NUTZER ALL=(root) NOPASSWD: /usr/local/sbin/momo-ssh-haerten, /usr/local/sbin/momo-tailscale-anmelden" > /etc/sudoers.d/momo-studio
chmod 440 /etc/sudoers.d/momo-studio
visudo -cf /etc/sudoers.d/momo-studio >/dev/null || rm -f /etc/sudoers.d/momo-studio

# ---------------------------------------------------------------- 8. Kopf: Treiber und Rechte
schritt "8/9 Kopf: Pakete, Rechte (dialout, audio), Treiber CH340 (Gesicht)"
DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-serial alsa-utils v4l-utils dfu-util ffmpeg
usermod -aG dialout,audio "${SUDO_USER:-momo}"
# JetPack 7 hat ch341 nicht im Kernel: selbst bauen, nach jedem Kernel-Update erneut
bash "$(dirname "$0")/ch341_bauen.sh" || echo "  !! CH340-Treiber nicht gebaut (Grund steht darüber), das Gesicht bleibt dunkel. Später erneut: sudo bash $(dirname "$0")/ch341_bauen.sh"

# ---------------------------------------------------------------- 9. Gesicht aufs Display
# Ein fabrikneues Display kennt Momos Ausdrücke nicht. Es steckt dafür einmal per USB-C am Jetson, bevor es in den Kopf kommt.
schritt "9/9 Gesicht aufs Display spielen (einmalig)"
GESICHT="$(dirname "$0")/gesicht_aufspielen.sh"
if [ -f "$GESICHT" ]; then
  bash "$GESICHT" || echo "  Gesicht nicht aufgespielt. Vor dem Einbau des Displays nachholen: bash ~/inbetriebnahme/gesicht_aufspielen.sh"
else
  echo "  gesicht_aufspielen.sh liegt nicht neben diesem Skript. Vor dem Einbau des Displays nachholen (README, Installation)."
fi

schritt "Fertig"
echo "Name:        $NAME   (momo.local im selben Netz, momo über Tailscale)"
echo "Tailscale:   $(tailscale ip -4 2>/dev/null | head -1)"
echo "WLAN-Karte:  $WLAN, Profile: $(nmcli -t -f NAME,TYPE connection show | awk -F: '$2 ~ /wireless/{print $1}' | paste -sd, -)"
echo "Tipp: In der Tailscale-Verwaltung bei momo „Disable key expiry“ setzen, sonst fliegt er nach 180 Tagen raus."
