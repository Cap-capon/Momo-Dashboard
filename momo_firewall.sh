#!/bin/sh
set -eu
NFT=/usr/sbin/nft
TABELLE="inet momo_schutz"
REGELN=/etc/momo/firewall.nft
RUECKWEG_S=300

regeln() {
  # Erst anlegen, dann löschen, dann neu: nft -f lädt das als eine Einheit, ohne Lücke dazwischen und auch ohne vorhandene Tabelle.
  cat <<'EOF'
table inet momo_schutz {}
delete table inet momo_schutz
table inet momo_schutz {
  chain eingang {
    type filter hook input priority filter + 10; policy drop;
    iif "lo" accept
    ct state established,related accept
    ct state invalid drop
    iifname "tailscale0" accept
    iifname "docker0" accept
    iifname "br-*" accept
    meta l4proto { icmp, ipv6-icmp } accept
    tcp dport { 22, 8080, 8443 } accept
    udp dport 41641 accept
    udp dport 5353 accept
    udp sport 67 udp dport 68 accept
    udp sport 547 udp dport 546 accept
    limit rate 6/minute log prefix "momo-schutz verworfen: " level info
  }
}
EOF
}

laden() {
  [ -x "$NFT" ] || { echo "momo-firewall: nft fehlt, nichts geändert"; exit 0; }
  mkdir -p /etc/momo
  regeln > "$REGELN.neu"
  if ! "$NFT" -c -f "$REGELN.neu"; then rm -f "$REGELN.neu"; echo "momo-firewall: Regeln vom System abgelehnt, nichts geändert"; exit 1; fi
  mv "$REGELN.neu" "$REGELN"
  "$NFT" -f "$REGELN"
}

case "${1:-stand}" in
  an)
    # Erst der Rückweg, dann die Regeln: ohne laufenden Rückweg wird nichts eingeschaltet.
    systemctl stop momo-firewall-rueckweg.timer momo-firewall-rueckweg.service >/dev/null 2>&1 || true
    systemctl reset-failed momo-firewall-rueckweg.timer momo-firewall-rueckweg.service >/dev/null 2>&1 || true
    if ! systemd-run --quiet --unit=momo-firewall-rueckweg --on-active=$RUECKWEG_S /usr/local/bin/momo-firewall aus; then
      echo "  Firewall: Rückweg ließ sich nicht stellen, darum nicht eingeschaltet"; exit 1
    fi
    if ! ( laden ); then
      systemctl stop momo-firewall-rueckweg.timer >/dev/null 2>&1 || true; echo "  Firewall: nicht eingeschaltet"; exit 1
    fi
    echo "  Firewall: eingeschaltet zur Probe. Ohne Bestätigung ist sie in $((RUECKWEG_S / 60)) Minuten von selbst wieder aus."
    ;;
  bestaetigen)
    "$NFT" list table $TABELLE >/dev/null 2>&1 || { echo "  Firewall: nicht geladen, nichts zu bestätigen"; exit 1; }
    systemctl stop momo-firewall-rueckweg.timer momo-firewall-rueckweg.service >/dev/null 2>&1 || true
    systemctl enable --quiet momo-firewall.service
    echo "  Firewall: bestätigt, gilt ab jetzt auch nach jedem Neustart."
    ;;
  laden) laden ;;
  aus)
    "$NFT" list table $TABELLE >/dev/null 2>&1 && "$NFT" delete table $TABELLE
    systemctl disable --quiet momo-firewall.service >/dev/null 2>&1 || true
    echo "  Firewall: aus."
    ;;
  stand)
    if "$NFT" list table $TABELLE >/dev/null 2>&1; then echo "an"; else echo "aus"; fi
    systemctl is-enabled momo-firewall.service 2>/dev/null || true
    systemctl is-active momo-firewall-rueckweg.timer 2>/dev/null | sed 's/^active$/Rückweg läuft/' || true
    ;;
  *) echo "momo-firewall an | bestaetigen | laden | aus | stand"; exit 2 ;;
esac
