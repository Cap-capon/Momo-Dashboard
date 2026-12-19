#!/usr/bin/env bash
# modultausch_nx.sh – Wechsel Orin Nano 8 GB → Orin NX 16 GB (Plan A: nur Boot-Firmware im QSPI flashen, NVMe bleiben unverändert).
#
# Schritte und Aufrufe:
#   1. am MAC:                bash modultausch_nx.sh sichern   Gedächtnis + Systemteile nach 10_backups, Bootloader-Updates sperren, Jetson aus
#   1b. am MAC, Stick dran:   bash modultausch_nx.sh stick     Skript + Jetson Linux R39.2.1 (BSP, Rootfs, ~2 GB) auf den USB-Stick
#   2. am x86-Laptop, Ubuntu 22.04 als Live-System vom zweiten Stick („Ubuntu ausprobieren“, nichts installiert, ≥ 16 GB RAM):
#                             bash /media/$USER/<STICK>/modultausch_nx.sh flashen
#                             alles vom Stick;
#                             NX im Recovery-Modus prüfen, NUR QSPI flashen, Ergebnis-Dateien zurück auf den Stick (momo_nx/)
#   3. am MAC, Stick dran:    bash modultausch_nx.sh nachher   Dateien vom Stick auf den Jetson, Sperre lösen, momo_update.sh --voll
# Zwischen 1 und 2: Strom trennen, BEIDE NVMe ausbauen, Modul tauschen (Kühler umsetzen, neue Wärmeleitpaste).
# Zwischen 2 und 3: Recovery-Brücke ab, Strom aus, erster Start nur mit WD (System), NX prüfen, aus, Samsung (/opt/momo) dazu, starten.
#
# Warum NVMe raus: Ohne Platte im Gerät kann kein Flash-Befehl Momos System oder Gedächtnis treffen; das QSPI-Flashen braucht sie nicht.
# Version: Der Jetson läuft mit L4T R39.2.1. Die Boot-Firmware muss dazu passen, also nicht 39.2.2.
# Rückweg: Nano-Modul samt Kühler wieder einsetzen – dessen Firmware bleibt unberührt, Momo läuft wie vorher.
set -u
L4T=39.2.1
URL_BSP="https://developer.nvidia.com/downloads/embedded/L4T/r39_Release_v2.1/release/Jetson_Linux_R${L4T}_aarch64.tbz2"
URL_ROOTFS="https://developer.nvidia.com/downloads/embedded/L4T/r39_Release_v2.1/release/Tegra_Linux_Sample-Root-Filesystem_R${L4T}_aarch64.tbz2"
BOARD=jetson-orin-nano-devkit-super
DTB="kernel_tegra234-p3768-0000+p3767-0000-nv-super.dtb"
JETSON="${MOMO_JETSON:-momo@momo.local}"
ZIEL="${MOMO_SICHERUNG_MAC:-$HOME/Momo_Sicherungen}" #
HIER="$(cd "$(dirname "$0")" && pwd)"
PAKETE="nvidia-l4t-bootloader nvidia-l4t-kernel nvidia-l4t-kernel-dtbs"
SYSTEM_TEILE="/etc/NetworkManager/system-connections /var/lib/tailscale /etc/fstab /boot/extlinux /etc/nv_boot_control.conf /etc/nvpmodel.conf /etc/systemd/system/momo* /home/momo/.ssh"

halt() { echo; echo "!! $*"; exit 1; }
ok()   { echo "  ✓ $*"; }

sichern() {
  [ "$(uname)" = Darwin ] || halt "Schritt 1 läuft am Mac."
  echo "== 1/4 Verbindung zu $JETSON"
  ssh -o ConnectTimeout=8 "$JETSON" true || halt "Jetson nicht erreichbar (Tailscale an?)."
  comp=$(ssh "$JETSON" 'tr -d "\0" </proc/device-tree/compatible')
  echo "$comp" | grep -q p3767-0005 && ok "Nano-Modul läuft ($comp)" || echo "  Hinweis: erwartet war das Nano (p3767-0005), gefunden: $comp"

  echo "== 2/4 Gedächtnis sichern und auf den Mac holen"
  ssh "$JETSON" 'python3 ~/inbetriebnahme/sicherung.py' || halt "Sicherung auf dem Jetson fehlgeschlagen."
  bash "$HIER/momo_sicherung_holen.sh" || halt "Sicherung nicht auf den Mac geholt."
  heute=$(ls -1t "$ZIEL"/momo_sicherung_"$(date +%F)"_*.tar.gz 2>/dev/null | head -1)
  [ -n "$heute" ] && gzip -t "$heute" || halt "Keine geprüfte Sicherung von heute in $ZIEL."
  ok "Gedächtnis: $heute"

  echo "== 3/4 Bootloader-Updates sperren, Systemteile sichern (fragt nach dem sudo-Passwort von momo)"
  ssh -t "$JETSON" "sudo apt-mark hold $PAKETE >/dev/null && sudo tar czf /opt/momo/system_vor_nx.tar.gz --ignore-failed-read $SYSTEM_TEILE 2>/dev/null; sudo chown momo /opt/momo/system_vor_nx.tar.gz && chmod 600 /opt/momo/system_vor_nx.tar.gz" \
    || halt "Systemsicherung auf dem Jetson fehlgeschlagen."
  gesperrt=" $(ssh "$JETSON" 'apt-mark showhold' | tr '\n' ' ') "
  for p in $PAKETE; do echo "$gesperrt" | grep -q " $p " || halt "$p ist nicht gesperrt."; done
  ok "Updates gesperrt:$gesperrt"
  SYS="$ZIEL/system_vor_nx_$(date +%F).tar.gz"
  scp -q "$JETSON:/opt/momo/system_vor_nx.tar.gz" "$SYS" && chmod 600 "$SYS" && gzip -t "$SYS" || halt "Systemsicherung nicht auf den Mac geholt."
  inhalt=$(tar tzf "$SYS")
  for t in etc/fstab var/lib/tailscale etc/NetworkManager/system-connections etc/nv_boot_control.conf boot/extlinux home/momo/.ssh; do
    echo "$inhalt" | grep -q "^$t" || halt "In der Systemsicherung fehlt /$t."
  done
  ok "System: $SYS ($(echo "$inhalt" | wc -l | tr -d ' ') Einträge, alle Pflichtteile drin)"

  echo "== 4/4 Jetson herunterfahren"
  read -r -p "  Jetzt herunterfahren? [j/N] " a
  [ "$a" = j ] && { ssh -t "$JETSON" 'sudo shutdown -h now' || true; ok "Herunterfahren ausgelöst"; }
  cat <<'TXT'

Weiter:
  1. Warten, bis der Lüfter steht. Not-Aus-Brücke ziehen, Strom komplett trennen, geerdetes Metall anfassen.
  2. BEIDE NVMe ausbauen (System-SSD WD und Samsung /opt/momo) und beschriften.
  3. Modul tauschen: Kühler vom Nano ab, alte Paste mit Isopropanol weg, neue Paste dünn auf das NX, Kühler über Kreuz fest,
     NX schräg einsetzen, flach drücken, zwei Schrauben, Lüfterkabel an.
  4. USB-Stick an den Mac (mind. 4 GB frei), dann:  bash modultausch_nx.sh stick
TXT
}

stick() {
  [ "$(uname)" = Darwin ] || halt "Dieser Schritt läuft am Mac."
  S="${1:-}"
  if [ -z "$S" ]; then
    kand=$(for v in /Volumes/*; do [ -L "$v" ] && continue; case "$v" in */Macintosh*|*/Recovery|*/Preboot) continue ;; esac; [ -w "$v" ] && echo "$v"; done)
    [ "$(echo "$kand" | grep -c .)" = 1 ] || halt "Stick nicht eindeutig gefunden. Mit Pfad aufrufen: bash modultausch_nx.sh stick /Volumes/NAME   (gefunden: $(echo $kand))"
    S="$kand"
  fi
  [ -d "$S" ] && [ -w "$S" ] || halt "$S ist nicht beschreibbar."
  frei=$(df -Pk "$S" | awk 'NR==2{print int($4/1048576)}')
  fsart=$(mount | grep " on $S (" | sed 's/.*(\([a-z0-9]*\),.*/\1/')
  echo "== Stick: $S ($fsart, $frei GB frei)"
  case "$fsart" in
    exfat) [ "$frei" -ge 14 ] || echo "  Hinweis: Braucht das Live-Ubuntu den Arbeitsordner auf dem Stick, müssen nach dem Laden noch 11 GB frei sein (Stick mit 32 GB ist sicher)." ;;
    msdos) echo "  Hinweis: FAT32 – reicht nur für einen Laptop mit mindestens 16 GB RAM. Für weniger RAM den Stick als exFAT formatieren." ;;
  esac
  cp "$HIER/modultausch_nx.sh" "$S/" || halt "Skript nicht auf den Stick kopiert."
  ok "Skript kopiert"
  for u in "$URL_BSP" "$URL_ROOTFS"; do
    f=$(basename "$u")
    [ -e "$S/$f.fertig" ] && { ok "$f schon auf dem Stick"; continue; }
    [ "$frei" -ge 3 ] || halt "Zu wenig Platz auf dem Stick ($frei GB)."
    echo "  lade $f …"
    # Abbrüche setzt curl mit -C - an der abgebrochenen Stelle fort, bis zu 8 Versuche
    n=0; until curl -fL -C - --progress-bar -o "$S/$f" "$u"; do
      n=$((n+1)); [ "$n" -ge 8 ] && halt "Download $f nach 8 Versuchen abgebrochen. Nochmal starten setzt fort: bash modultausch_nx.sh stick"
      echo "  Verbindung abgebrochen, setze fort (Versuch $((n+1))/8) …"; sleep 3
    done
    echo "  prüfe $f …"
    bzip2 -t "$S/$f" || { rm -f "$S/$f"; halt "$f ist beschädigt – bitte nochmal: bash modultausch_nx.sh stick"; }
    touch "$S/$f.fertig"; ok "$f geladen und geprüft"
    frei=$(df -Pk "$S" | awk 'NR==2{print int($4/1048576)}')
  done
  sync
  name=$(basename "$S")
  diskutil eject "$S" >/dev/null 2>&1 && ok "Stick ausgeworfen" || echo "  Stick bitte selbst auswerfen."
  cat <<TXT

Stick ist fertig. Am x86-Ubuntu-Laptop (braucht nur Internet für die Ubuntu-Pakete, nicht für Jetson Linux):
  1. Jetson: beide NVMe raus, NX eingesetzt, FC REC auf GND, Strom an, USB-C an den Laptop.
  2. Stick in den Laptop, Terminal öffnen:
       bash "/media/\$USER/$name/modultausch_nx.sh" flashen
TXT
}

flashen() {
  [ "$(uname)" = Linux ] && [ "$(uname -m)" = x86_64 ] || halt "Schritt 2 läuft nur auf x86-64-Linux (Ubuntu 22.04/20.04), nicht auf dem Mac."
  . /etc/os-release 2>/dev/null || true
  echo "  System: ${PRETTY_NAME:-?}"
  case "${VERSION_ID:-}" in 22.04|20.04) ;; *) echo "  Hinweis: NVIDIA gibt Ubuntu 22.04/20.04 frei, hier ${VERSION_ID:-?}." ;; esac
  ARBEIT="${MOMO_FLASH_ORDNER:-$HOME/jetson_r$L4T}"
  # Laptop mit weniger als 16 GB RAM: Arbeitsordner als ext4-Abbild auf Stick B statt im RAM.
  # Der Laptop bleibt unberührt; das Abbild bleibt auf dem Stick und spart beim zweiten Lauf das Entpacken.
  ram=$(awk '/MemTotal/{print int($2/1048576+0.5)}' /proc/meminfo)
  IMG="$HIER/momo_arbeit.img"; MNT=/mnt/momo_arbeit
  case "$HIER" in /media/*|/run/media/*) auf_stick=1 ;; *) auf_stick=0 ;; esac
  # Entscheidung nach dem tatsächlich freien Platz im Live-System (bei 16 GB RAM gibt Ubuntu live oft nur rund die Hälfte frei)
  hfrei=$(df -Pk "$HOME" | awk 'NR==2{print int($4/1048576)}')
  if [ -z "${MOMO_FLASH_ORDNER:-}" ] && [ "$auf_stick" = 1 ] && { [ "$hfrei" -lt 12 ] || [ -e "$IMG" ]; }; then
    if [ ! -e "$IMG" ]; then
      sfrei=$(df -Pk "$HIER" | awk 'NR==2{print int($4/1048576)}')
      gr=$((sfrei - 1)); [ "$gr" -gt 20 ] && gr=20
      [ "$gr" -ge 13 ] || halt "Live-System hat nur $hfrei GB frei und Stick B nur $sfrei GB. Nötig sind 11 GB frei auf Stick B – größeren Stick (32 GB) nehmen."
      echo "  Live-System hat nur $hfrei GB frei ($ram GB RAM) → Arbeitsordner als ${gr}-GB-Abbild auf Stick B (einmalig, einige Minuten)"
      fallocate -l ${gr}G "$IMG" 2>/dev/null || dd if=/dev/zero of="$IMG" bs=4M count=$((gr * 256)) status=progress \
        || { rm -f "$IMG"; halt "Abbild auf Stick B lässt sich nicht anlegen (Stick muss exFAT sein, FAT32 kann keine Datei über 4 GB)."; }
      mkfs.ext4 -q -F "$IMG" || halt "mkfs.ext4 für das Abbild fehlgeschlagen."
    fi
    sudo mkdir -p "$MNT"
    mountpoint -q "$MNT" || sudo mount -o loop "$IMG" "$MNT" || halt "Abbild $IMG lässt sich nicht einhängen."
    trap 'sync; mountpoint -q /mnt/momo_arbeit && sudo umount /mnt/momo_arbeit' EXIT
    sudo chown "$(id -u):$(id -g)" "$MNT"
    ARBEIT="$MNT/jetson_r$L4T"
  fi
  mkdir -p "$ARBEIT" && cd "$ARBEIT" || halt "Ordner $ARBEIT lässt sich nicht anlegen."
  fs=$(stat -f -c %T "$ARBEIT")
  case "$fs" in ext2/ext3|xfs|btrfs|overlayfs|tmpfs) ;; *) halt "$ARBEIT liegt auf $fs – fürs Rootfs ist ein Linux-Dateisystem nötig (ext4). Anderen Ordner: MOMO_FLASH_ORDNER=/pfad" ;; esac
  frei=$(df -Pk "$ARBEIT" | awk 'NR==2{print int($4/1048576)}')
  # Live-Ubuntu vom Stick: Arbeitsordner liegt dann im RAM
  # (overlay/tmpfs). Entpackt brauchen BSP + Rootfs etwa 8 GB, die Pakete selbst bleiben auf dem Stick.
  case "$fs" in overlayfs|tmpfs) noetig=10; wo="im Arbeitsspeicher (Live-Ubuntu, $ram GB RAM)" ;; ext2/ext3) noetig=10; wo="in $ARBEIT" ;; *) noetig=20; wo="in $ARBEIT" ;; esac
  [ "$frei" -ge "$noetig" ] || [ -e "$ARBEIT/Linux_for_Tegra/.momo_vorbereitet" ] || halt "Nur $frei GB frei $wo, nötig $noetig GB."
  echo "  Arbeitsordner: $ARBEIT ($fs, $frei GB frei)"

  echo "== 1/5 Werkzeuge (Ubuntu-Pakete, braucht Internet)"
  sudo add-apt-repository -y universe >/dev/null 2>&1 || true
  sudo apt-get update -qq && sudo apt-get install -y -qq wget usbutils bzip2 >/dev/null || halt "apt geht nicht (Internet am Laptop?)."

  echo "== 2/5 Jetson Linux R$L4T (vom Stick, sonst Download)"
  datei() { if [ -s "$HIER/$1" ] && [ -e "$HIER/$1.fertig" ]; then echo "$HIER/$1"; else echo "$ARBEIT/$1"; fi; }
  for u in "$URL_BSP" "$URL_ROOTFS"; do
    f=$(basename "$u")
    if [ "$(datei "$f")" = "$HIER/$f" ] && [ "$HIER" != "$ARBEIT" ]; then ok "$f vom Stick"; continue; fi
    [ -e "$ARBEIT/$f.fertig" ] && { ok "$f schon geladen"; continue; }
    wget -c -q --show-progress -O "$ARBEIT/$f" "$u" && touch "$ARBEIT/$f.fertig" || halt "Download $f fehlgeschlagen."
  done

  echo "== 3/5 Entpacken und vorbereiten (einmalig, dauert ein paar Minuten)"
  if [ ! -e Linux_for_Tegra/.momo_vorbereitet ]; then
    sudo rm -rf Linux_for_Tegra
    echo "  entpacke BSP …"
    tar xf "$(datei "$(basename "$URL_BSP")")" || halt "BSP entpacken fehlgeschlagen."
    echo "  entpacke Rootfs …"
    sudo tar xpf "$(datei "$(basename "$URL_ROOTFS")")" -C Linux_for_Tegra/rootfs/ || halt "Rootfs entpacken fehlgeschlagen."
    ( cd Linux_for_Tegra && sudo ./tools/l4t_flash_prerequisites.sh && sudo ./apply_binaries.sh ) || halt "l4t_flash_prerequisites/apply_binaries fehlgeschlagen."
    sudo touch Linux_for_Tegra/.momo_vorbereitet
    rm -f "$ARBEIT"/*.tbz2   # Platz zurück; die .fertig-Merker bleiben, damit nichts neu geladen wird
  fi
  cd Linux_for_Tegra || halt "Linux_for_Tegra fehlt."
  [ -f "$BOARD.conf" ] || halt "$BOARD.conf fehlt im BSP."
  QSPI_XML=bootloader/generic/cfg/flash_t234_qspi.xml
  [ -f "$QSPI_XML" ] || QSPI_XML=bootloader/t186ref/cfg/flash_t234_qspi.xml
  [ -f "$QSPI_XML" ] || halt "flash_t234_qspi.xml nicht im BSP gefunden."
  # Im BSP heißt die Datei ohne „kernel_“ (tegra234-…dtb); den Präfix setzt erst flash.sh
  dtb=$(find kernel/dtb rootfs/boot -name "*p3768-0000+p3767-0000-nv-super.dtb" 2>/dev/null | head -1)
  [ -n "$dtb" ] || dtb=$(find kernel/dtb rootfs/boot -name "*p3768-0000+p3767-0000*.dtb" 2>/dev/null | head -1)
  [ -n "$dtb" ] || halt "$DTB nicht im BSP gefunden."
  ok "BSP bereit ($BOARD, $QSPI_XML)"

  echo "== 4/5 Jetson im Recovery-Modus?"
  cat <<'TXT'
  Vorher:  BEIDE NVMe AUSGEBAUT, NX-Modul mit Kühler eingesetzt,
           FC REC auf GND gebrückt (Button-Header unter dem Modul), Strom an,
           USB-C (Datenkabel) vom Jetson an diesen Laptop.
TXT
  read -r -p "  Alles so? [j/N] " a; [ "$a" = j ] || halt "Abgebrochen, nichts geflasht."
  id=""
  for i in $(seq 1 30); do id=$(lsusb | grep -oE '0955:7[0-9a-f]{3}' | head -1); [ -n "$id" ] && break; sleep 2; done
  case "$id" in
    0955:7323) ok "Orin NX 16 GB im Recovery-Modus ($id)" ;;
    0955:7423) halt "Orin NX 8 GB erkannt ($id) – nicht das bestellte Modul. Nichts geflasht." ;;
    0955:7523) halt "Orin Nano 8 GB erkannt ($id) – das alte Modul steckt noch. Nichts geflasht." ;;
    0955:7623) halt "Orin Nano 4 GB erkannt ($id). Nichts geflasht." ;;
    "")        halt "Kein Jetson im Recovery-Modus (lsusb ohne 0955:7xxx). Brücke, Strom und USB-C-Datenkabel prüfen." ;;
    *) [ "${MOMO_MODUL_OK:-}" = 1 ] || halt "Unbekannte Kennung $id – nichts geflasht. Ausgabe aufheben (Freigabe: MOMO_MODUL_OK=1)." ;;
  esac

  echo "== 5/5 NUR die Boot-Firmware (QSPI) flashen – einige Minuten, nicht abziehen"
  LOG="$ARBEIT/flash_$(date +%F_%H%M).log"
  # Gelingt der Bau, nur übertragen: bootloader/flashcmd.txt
  echo -1 | sudo tee /sys/module/usbcore/parameters/autosuspend >/dev/null 2>&1 || true
  sudo rm -f bootloader/system.img*
  sudo ./flash.sh --no-systemimg -c "$QSPI_XML" "$BOARD" internal 2>&1 | tee "$LOG"
  rc=${PIPESTATUS[0]}
  { [ "$rc" = 0 ] && grep -qE "flashed successfully|Flash is successful" "$LOG"; } || halt "Flashen fehlgeschlagen (Code $rc). Protokoll: $LOG –für die Fehlersuche aufheben. Rückweg: Nano-Modul wieder einsetzen."
  ok "Boot-Firmware geflasht"

  STICK=$(findmnt -rn -o TARGET,FSTYPE | awk '$1 ~ /^\/media\// && $2 ~ /vfat|exfat|ntfs|fuseblk|ext4/ {print $1; exit}' | sed 's/\\x20/ /g')
  case "$HIER" in /media/*|/run/media/*) STICK="$HIER" ;; esac   # Skript liegt auf dem Stick: Ergebnis dorthin
  AUS="${STICK:+$STICK/momo_nx}"; AUS="${AUS:-$HOME/momo_nx}"
  mkdir -p "$AUS" && cp "$dtb" "$AUS/$DTB" && cp "$LOG" "$AUS/" || halt "Kopieren nach $AUS fehlgeschlagen."
  nbc=rootfs/etc/nv_boot_control.conf
  if [ -f "$nbc" ] && grep -q -- "-0000-" "$nbc"; then
    cp "$nbc" "$AUS/nv_boot_control.conf"; ok "nv_boot_control.conf mit NX-Kennung"
  else
    echo "  Hinweis: nv_boot_control.conf ohne NX-Kennung – Schritt 3 stellt sie am Jetson selbst um."
  fi
  sync
  ok "Dateien für Schritt 3 in: $AUS"
  [ -z "$STICK" ] && echo "  (kein USB-Stick gefunden – Ordner $AUS bitte selbst auf einen Stick kopieren)"
  cat <<'TXT'

Weiter:
  1. USB-C ab, Recovery-Brücke ab, Strom aus.
  2. Erster Start nur mit der System-SSD (WD, 2280-Platz), Samsung /opt/momo bleibt draußen.
     Am Mac prüfen:  ssh momo@momo.local 'tr -d "\0" </proc/device-tree/compatible; echo; free -h | head -2'
     Erwartet: p3767-0000 und etwa 15 GiB. Dann: ssh -t momo@momo.local 'sudo shutdown -h now'
  3. Strom trennen, Samsung 2230 einbauen, Strom an.
  4. Stick an den Mac, am Mac:  bash modultausch_nx.sh nachher
TXT
}

nachher() {
  [ "$(uname)" = Darwin ] || halt "Schritt 3 läuft am Mac."
  QUELLE="${1:-$(ls -d /Volumes/*/momo_nx 2>/dev/null | head -1)}"
  QUELLE="${QUELLE:-$HOME/momo_nx}"
  [ -f "$QUELLE/$DTB" ] || halt "Dateien vom Flash-Laptop nicht gefunden ($QUELLE). Stick einstecken oder Pfad angeben: bash modultausch_nx.sh nachher /Volumes/STICK/momo_nx"

  echo "== 1/4 Warten auf den Jetson (bis 5 Minuten)"
  for i in $(seq 1 60); do ssh -o ConnectTimeout=5 -o BatchMode=yes "$JETSON" true 2>/dev/null && break; sleep 5; done
  ssh -o ConnectTimeout=5 "$JETSON" true || halt "Jetson nicht erreichbar. Lüfter/HDMI prüfen; Rückweg: Nano-Modul wieder einsetzen."

  echo "== 2/4 Modul und Speicher"
  comp=$(ssh "$JETSON" 'tr -d "\0" </proc/device-tree/compatible')
  gb=$(ssh "$JETSON" "awk '/MemTotal/{printf \"%.1f\", \$2/1048576}' /proc/meminfo")
  echo "  compatible: $comp"
  echo "  Arbeitsspeicher: $gb GiB"
  echo "$comp" | grep -q p3767-0000 || halt "Gerätebaum ist nicht der des NX 16 GB (p3767-0000). Hier anhalten, Ausgabe aufheben."
  ok "Orin NX 16 GB läuft"

  echo "== 3/4 Boot-Kennung und Gerätebaum auf den Jetson, Sperre lösen (sudo-Passwort von momo)"
  scp -q "$QUELLE/$DTB" "$JETSON:/tmp/" || halt "Kopieren fehlgeschlagen."
  if [ -f "$QUELLE/nv_boot_control.conf" ]; then
    scp -q "$QUELLE/nv_boot_control.conf" "$JETSON:/tmp/" || halt "Kopieren fehlgeschlagen."
    NBC="sudo cp /etc/nv_boot_control.conf /etc/nv_boot_control.conf.nano && sudo cp /tmp/nv_boot_control.conf /etc/nv_boot_control.conf"
  else
    NBC="sudo cp /etc/nv_boot_control.conf /etc/nv_boot_control.conf.nano && sudo sed -i 's/-0005-/-0000-/' /etc/nv_boot_control.conf"
  fi
  ssh -t "$JETSON" "$NBC && sudo cp '/tmp/$DTB' /boot/dtb/ && sudo apt-mark unhold $PAKETE >/dev/null && head -2 /etc/nv_boot_control.conf" \
    || halt "Umstellen fehlgeschlagen."
  ok "Boot-Kennung NX, Gerätebaum abgelegt, Updates wieder frei"

  echo "== 4/4 Momo einrichten (Leistungsprofil NX, 25 W, Seh- und Rede-Modell nebeneinander)"
  echo "   In der Ausgabe muss stehen: Modul: … Orin NX …, 16 GB; Leistungsmodus: 25W"
  bash "$HIER/momo_update.sh" --voll
}

case "${1:-}" in
  sichern) sichern ;;
  stick)   shift; stick "$@" ;;
  flashen) flashen ;;
  nachher) shift; nachher "$@" ;;
  *) sed -n 2,20p "$0" ;;
esac
