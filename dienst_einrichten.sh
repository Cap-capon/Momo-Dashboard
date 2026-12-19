#!/usr/bin/env bash
# dienst_einrichten.sh – Momo startet nach dem Einschalten von selbst und bleibt am Leben (systemd).
#
# Richtet zwei Dienste ein:
#   momo-vorbereiten.service  (einmal beim Start, als root): voller Takt (jetson_clocks), Datei-Zwischenspeicher frei,
#                             CH340-Treiber laden
#   momo.service              (dauerhaft, als momo): gespraech.py = Hören, Denken, Stimme, Gesicht, Antennen, Sehen,
#                             Live-Ansicht auf Port 8080. Stürzt er ab oder fehlt ein Gerät, startet systemd ihn nach 10 s neu.
# Programm liegt danach unter /opt/momo/app (Kopie von ~/inbetriebnahme). Nach jeder Änderung: neue Dateien per scp,
# dann dieses Skript erneut ausführen (kopiert und startet neu).
#
# Aufruf auf dem Jetson:  bash ~/inbetriebnahme/dienst_einrichten.sh
# Bedienen:
#   journalctl -u momo -f            was Momo gerade tut (Live-Protokoll, Strg+C beendet nur die Anzeige)
#   sudo systemctl restart momo      neu starten          sudo systemctl stop momo    anhalten (für Tests von Hand)
#   sudo systemctl disable momo      Autostart aus        sudo systemctl enable momo  Autostart an
set -euo pipefail

QUELLE="$(cd "$(dirname "$0")" && pwd)"
APP=/opt/momo/app
NUTZER="${SUDO_USER:-$USER}"
[ "$NUTZER" != root ] || { echo "Als momo starten (das Skript ruft sudo selbst)."; exit 1; }

echo "=== 1/4 Programm nach $APP kopieren"
sudo mkdir -p "$APP"
if command -v rsync >/dev/null; then sudo rsync -a --delete --exclude "__pycache__" --exclude "ergebnisse" --exclude .git "$QUELLE/" "$APP/"; else sudo cp -a "$QUELLE/." "$APP/"; fi
sudo chown -R "$NUTZER:$NUTZER" "$APP"

echo "=== 2/4 Vorbereitung beim Start (root), Speicher-Helfer, Anmeldung Live-Ansicht"
# Live-Ansicht nur mit Anmeldung: Benutzer momo, Passwort wie SSH. PAM-Dienst momo-blick = derselbe Weg wie SSH (common-auth)
printf '# Anmeldung Live-Ansicht Momo (anmeldung.py): gleiches Passwort wie SSH\n@include common-auth\n@include common-account\n' \
  | sudo tee /etc/pam.d/momo-blick >/dev/null
# python-pam braucht six, nennt es aber nicht als Abhängigkeit; ohne six lehnt das Dashboard jedes Passwort ab
/opt/momo/venv/bin/python -c "import pam" 2>/dev/null || /opt/momo/venv/bin/python -m pip install -q "python-pam==2.0.2" six
/opt/momo/venv/bin/python -c "import pam" && echo "  Anmeldung Live-Ansicht: PAM (momo-blick) bereit"
# Helfer: Datei-Zwischenspeicher freigeben, darf momo ohne Passwort (gespraech.py vor jedem großen Laden)
# momo-cache-frei [sekunden]: einmal freigeben; mit Zahl zusätzlich jede Sekunde, solange ein Modell geladen wird
sudo tee /usr/local/bin/momo-cache-frei >/dev/null <<'EOF2'
#!/bin/sh
n="${1:-0}"; case "$n" in ''|*[!0-9]*) n=0;; esac; [ "$n" -le 300 ] || n=300
sync; echo 3 > /proc/sys/vm/drop_caches
i=0; while [ "$i" -lt "$n" ]; do sleep 1; echo 1 > /proc/sys/vm/drop_caches; i=$((i+1)); done
EOF2
sudo chmod 755 /usr/local/bin/momo-cache-frei
echo "$NUTZER ALL=(root) NOPASSWD: /usr/local/bin/momo-cache-frei" | sudo tee /etc/sudoers.d/momo-cache-frei >/dev/null
sudo chmod 440 /etc/sudoers.d/momo-cache-frei
sudo visudo -cf /etc/sudoers.d/momo-cache-frei >/dev/null
# Helfer: kalte Speicherseiten des Dienstes auf die Auslagerung (NVMe) schieben. Geht für die CPU-Seite der Programme (Python, Bibliotheken, Ladereste);
# GPU-Speicher der Modelle lässt der Jetson nicht auslagern. Was gebraucht wird, holt der Kernel von selbst zurück.
sudo tee /usr/local/bin/momo-auslagern >/dev/null <<'EOF2'
#!/bin/sh
n="${1:-3000}"; case "$n" in ''|*[!0-9]*) n=3000;; esac; [ "$n" -le 6000 ] || n=6000
cg=/sys/fs/cgroup/system.slice/momo.service
[ -e "$cg/memory.reclaim" ] || { echo "memory.reclaim fehlt"; exit 1; }
echo "${n}M" > "$cg/memory.reclaim" 2>/dev/null || true
awk '/^anon |^file |^swapcached /{printf "%s %d MB  ", $1, $2/1048576}' "$cg/memory.stat"; echo "swap $(( $(cat "$cg/memory.swap.current") / 1048576 )) MB"
EOF2
sudo chmod 755 /usr/local/bin/momo-auslagern
echo "$NUTZER ALL=(root) NOPASSWD: /usr/local/bin/momo-auslagern" | sudo tee /etc/sudoers.d/momo-auslagern >/dev/null
sudo chmod 440 /etc/sudoers.d/momo-auslagern
sudo visudo -cf /etc/sudoers.d/momo-auslagern >/dev/null
# momo-netz-neu: Netz und Tailscale neu starten, wenn der Wächter (verbindung.py) länger als 30 s kein Netz oder keinen
# Tunnel sieht. Das Programm
# nimmt keine Angaben entgegen; die sudo-Regel erlaubt nur genau diesen Aufruf.
sudo tee /usr/local/bin/momo-netz-neu >/dev/null <<'EOF2'
#!/bin/sh
if command -v nmcli >/dev/null 2>&1; then nmcli networking off; sleep 3; nmcli networking on; sleep 8; fi
if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files tailscaled.service >/dev/null 2>&1; then systemctl restart tailscaled; fi
EOF2
sudo chmod 755 /usr/local/bin/momo-netz-neu
echo "$NUTZER ALL=(root) NOPASSWD: /usr/local/bin/momo-netz-neu" | sudo tee /etc/sudoers.d/momo-netz-neu >/dev/null
sudo chmod 440 /etc/sudoers.d/momo-netz-neu
sudo visudo -cf /etc/sudoers.d/momo-netz-neu >/dev/null
# momo-spuren-leeren: nach dem restlosen Löschen des Gedächtnisses (loeschen.py, Einstellungen → Erweitert) auch das Systemprotokoll
# leeren, denn darin steht, was Momo gehört hat; danach TRIM, damit die SSD die freigegebenen Blöcke verwirft. Keine Angaben von außen.
sudo tee /usr/local/bin/momo-spuren-leeren >/dev/null <<'EOF2'
#!/bin/sh
journalctl --rotate >/dev/null 2>&1
journalctl --vacuum-time=1s >/dev/null 2>&1
rm -rf /var/log/journal/*/*.journal~ 2>/dev/null
fstrim -a >/dev/null 2>&1
exit 0
EOF2
sudo chmod 755 /usr/local/bin/momo-spuren-leeren
echo "$NUTZER ALL=(root) NOPASSWD: /usr/local/bin/momo-spuren-leeren" | sudo tee /etc/sudoers.d/momo-spuren-leeren >/dev/null
sudo chmod 440 /etc/sudoers.d/momo-spuren-leeren
sudo visudo -cf /etc/sudoers.d/momo-spuren-leeren >/dev/null || sudo rm -f /etc/sudoers.d/momo-spuren-leeren
# Ohne Desktop-Oberfläche: Qwen3 + Whisper + Stimme brauchen zusammen mehr als nach dem Start frei ist;
# die Oberfläche (Anmeldebildschirm, GNOME) belegt Speicher, den Momo nicht braucht (Gesicht läuft über USB am CrowPanel,
# Bedienung per SSH). Zurück:  sudo systemctl set-default graphical.target && sudo reboot
if [ "$(systemctl get-default)" = graphical.target ]; then
  vorher=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
  sudo systemctl set-default multi-user.target >/dev/null
  sudo systemctl isolate multi-user.target || true
  sleep 3
  nachher=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
  echo "  Desktop-Oberfläche aus (bleibt aus): verfügbar $vorher → $nachher MB"
  echo "  zurück: sudo systemctl set-default graphical.target && sudo reboot"
else
  echo "  Desktop-Oberfläche ist schon aus"
fi
# Auslagerungsdatei auf der NVMe statt zram (NVIDIA Jetson AI Lab, „RAM optimization“): selten benutzte Seiten der
# Programme wandern auf die NVMe, der Arbeitsspeicher bleibt für die Modelle. zram würde dafür selbst RAM belegen.
if ! swapon --show=NAME --noheadings | grep -q '^/swapfile$'; then
  frei_gb=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
  if [ "${frei_gb:-0}" -ge 20 ]; then
    sudo systemctl disable --now nvzramconfig 2>/dev/null || true
    [ -f /swapfile ] || sudo fallocate -l 8G /swapfile
    sudo chmod 600 /swapfile; sudo mkswap /swapfile >/dev/null; sudo swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
    echo "  Auslagerung: 8 GB /swapfile auf der NVMe an, zram aus"
  else
    echo "  Auslagerung: nur ${frei_gb} GB frei auf /, keine Auslagerungsdatei angelegt"
  fi
fi
swapon --show --noheadings | sed 's/^/  Auslagerung aktiv: /' || true
# CSI-Kamera-Dienst aus (Jetson AI Lab „RAM Optimization“): Momos Kamera hängt an USB (V4L2), nvargus wird nicht gebraucht
sudo systemctl disable --now nvargus-daemon.service >/dev/null 2>&1 && echo "  nvargus-daemon aus (CSI-Kamera-Dienst, nicht gebraucht)" || true
# Leistungsmodus: Orin Nano Super braucht MAXN_SUPER (Speicher 102 statt 68 GB/s – davon hängt die Geschwindigkeit von
# Qwen3 und der Stimme ab). NVIDIA-Forum 2026 („25W and MAXN SUPER not seen in JetPack 7.2“): Das JetPack-7.2-Image
# lässt das Board im Nicht-Super-Modus (nur 7 W/15 W); Abhilfe laut NVIDIA: vom x86-Rechner neu flashen mit
# BOARD=jetson-orin-nano-devkit-super. Hier nur prüfen und, wenn vorhanden, MAXN_SUPER setzen (bleibt nach Neustart).
# Orin NX 16 GB (Modultausch): MAXN_SUPER wäre dort 40 W – laut NVIDIA-Forum muss Träger und Kühlung dafür ausgelegt sein
# (beim Dev-Kit nicht bestätigt), dazu Akku-Laufzeit. Darum beim NX der 25-W-Modus (Wärme und Strom wie heute beim
# Orin Nano Super). MOMO_LEISTUNG=max setzt trotzdem MAXN_SUPER.
# Darum bleibt der
# 25-W-Modus (CPU, Kerne, Grenzen wie bisher), nur die GPU darf höher takten: MOMO_GPU_MHZ, Vorgabe 816 (MESSEN: Whisper-Zeit und Watt
# im Dashboard; gerechnet 1,3 s × 1173 / 816 ≈ 1,9 s je Satz). MOMO_GPU_MHZ=0 lässt die Grenze des Modus, MOMO_LEISTUNG=max setzt
# MAXN_SUPER. Gesetzt wird beim Start vom Dienst momo-vorbereiten (/opt/momo/takt_setzen.sh) und hier sofort.
if command -v nvpmodel >/dev/null; then
  modul=$(tr -d '\0' </proc/device-tree/model 2>/dev/null || echo "?")
  ziel=MAXN_SUPER
  if echo "$modul" | grep -qi "orin nx" && [ "${MOMO_LEISTUNG:-}" != max ]; then ziel=25W; fi
  # Modi direkt aus der NVIDIA-Konfiguration lesen.
  # /etc/nvpmodel.conf ist normal ein Verweis auf /etc/nvpmodel/nvpmodel_p3767_<SKU>[_super].conf; fehlt er, passende suchen.
  # Modultausch Nano → NX: Der Verweis bleibt nach dem Tausch auf der Nano-Konfiguration (p3767_0003) stehen,
  # das NX (p3767-0000) liefe dann mit falschen Leistungsmodi. Darum prüfen, ob der Verweis zum eingesteckten Modul passt.
  # Das Dev-Kit-Modul p3767-0005 nutzt die Konfiguration von 0003.
  sku=$(tr '\0' '\n' </proc/device-tree/compatible 2>/dev/null | grep -oE 'p3767-[0-9]{4}' | head -1 | tr - _) || true
  [ "$sku" = p3767_0005 ] && sku=p3767_0003
  # NX auch an der Modulnummer erkennen (0000 = NX 16 GB, 0001 = NX 8 GB), falls der Modellname „Orin NX“ nicht enthält
  case "$sku" in p3767_0000|p3767_0001) [ "${MOMO_LEISTUNG:-}" != max ] && ziel=25W ;; esac
  conf=$(readlink -f /etc/nvpmodel.conf 2>/dev/null) || true
  # neu verweisen, wenn die Datei fehlt, nicht zum Modul passt oder (bei Super-Board) nicht die Super-Datei ist
  super_soll=""; grep -q super /etc/nv_boot_control.conf 2>/dev/null && [ -f "/etc/nvpmodel/nvpmodel_${sku}_super.conf" ] && super_soll=1
  if [ ! -f "$conf" ] || { [ -n "$sku" ] && ! echo "$conf" | grep -q "nvpmodel_${sku}[._]"; } || { [ -n "$super_soll" ] && ! echo "$conf" | grep -q "_super\.conf$"; }; then
    # Super-Konfiguration zuerst
    passend=$(ls /etc/nvpmodel/nvpmodel_${sku:-p3767}_super.conf 2>/dev/null | head -1) || true
    [ -n "$passend" ] || passend=$(ls /etc/nvpmodel/nvpmodel_${sku:-p3767}*.conf 2>/dev/null | head -1) || true
    if [ -n "$passend" ]; then
      sudo ln -sf "$passend" /etc/nvpmodel.conf && echo "  /etc/nvpmodel.conf: ${conf:-fehlte} → $passend (passend zu ${sku:-?})"
      [ -f "$conf" ] && sudo rm -f /var/lib/nvpmodel/status   # Modus-Nummer der alten Konfiguration gilt nicht mehr
      conf="$passend"
    fi
  fi
  ziel_id=$(grep -oE "POWER_MODEL ID=[0-9]+ NAME=$ziel( |>|$)" "$conf" 2>/dev/null | grep -oE "ID=[0-9]+" | head -1 | cut -d= -f2) || true
  modus=$(sudo nvpmodel -q 2>/dev/null | head -1 | sed 's/.*: //') || true
  grep -q "super" /etc/nv_boot_control.conf 2>/dev/null && board="Super" || board="NICHT Super"
  if [ -n "$ziel_id" ] && [ "$modus" != "$ziel" ]; then
    echo no | sudo timeout 30 nvpmodel -f "$conf" -m "$ziel_id" >/tmp/nvpmodel.log 2>&1 || true
    modus=$(sudo nvpmodel -q 2>/dev/null | head -1 | sed 's/.*: //') || true
    if [ "$modus" != "$ziel" ]; then                 # zweiter Weg: über /etc/nvpmodel.conf, wie in der NVIDIA-Doku
      echo no | sudo timeout 30 nvpmodel -m "$ziel_id" >>/tmp/nvpmodel.log 2>&1 || true
      modus=$(sudo nvpmodel -q 2>/dev/null | head -1 | sed 's/.*: //') || true
    fi
    grep -qi reboot /tmp/nvpmodel.log && echo "  !! $ziel gesetzt, wirkt nach Neustart: sudo reboot"
    if [ "$modus" != "$ziel" ]; then
      echo " nvpmodel meldet:"; sed 's/^/ | /' /tmp/nvpmodel.log | tail -6
      echo "    | nvpmodel -q: $(sudo nvpmodel -q 2>&1 | tr '\n' ' ')"
      echo "    | Dienst nvpmodel: $(systemctl is-enabled nvpmodel 2>&1) / $(systemctl is-active nvpmodel 2>&1); Status-Datei: $(ls /var/lib/nvpmodel/ 2>&1 | tr '\n' ' ')"
    fi
  fi
  echo "  Modul: $modul, $(awk '/MemTotal/{print int($2/1048576+0.5)}' /proc/meminfo) GB; Leistungsmodus: $modus (Ziel $ziel, ID ${ziel_id:-?})"
  echo "  Konfiguration: ${conf:-keine gefunden}; Boot: $board; Modi: $(grep -oE 'POWER_MODEL ID=[0-9]+ NAME=[A-Za-z0-9_]+' "$conf" 2>/dev/null | sed 's/POWER_MODEL ID=\([0-9]*\) NAME=/\1=/' | tr '\n' ' ')"
  if [ "$modus" != "$ziel" ] && [ "$ziel" = MAXN_SUPER ]; then
    if [ -z "$ziel_id" ]; then
      echo "  !! MAXN_SUPER fehlt in der Konfiguration → laut NVIDIA vom x86-Rechner neu flashen"
      echo "     (BOARD=jetson-orin-nano-devkit-super), siehe README Zeile 25."
    else
      echo "  !! MAXN_SUPER ist vorhanden, aber nicht aktiv. Einmal neu starten (sudo reboot), danach dieses Skript erneut;"
      echo " bleibt es so: die Zeilen „nvpmodel meldet“ für die Fehlersuche aufheben."
    fi
  fi
fi
# Mittelweg beim Orin NX: GPU-Grenze im 25-W-Modus anheben. Das Skript nimmt den höchsten Takt der Hardware, der nicht
# über dem Wunsch liegt; ohne Datei /opt/momo/gpu_max_mhz ändert es nichts.
sudo mkdir -p /opt/momo
sudo tee /opt/momo/takt_setzen.sh >/dev/null <<'TAKT_EOF'
#!/bin/sh
# von dienst_einrichten.sh erzeugt; läuft als root beim Start (momo-vorbereiten) nach nvpmodel und jetson_clocks
[ -s /opt/momo/gpu_max_mhz ] || exit 0
soll=$(( $(cat /opt/momo/gpu_max_mhz) * 1000000 ))
for g in /sys/class/devfreq/*gpu*; do
  [ -w "$g/max_freq" ] || continue
  best=""
  for f in $(cat "$g/available_frequencies" 2>/dev/null); do [ "$f" -le "$soll" ] && best=$f; done
  [ -n "$best" ] && echo "$best" > "$g/max_freq" && echo "GPU höchstens jetzt $best Hz (Wunsch $soll)"
done
exit 0
TAKT_EOF
sudo chmod 755 /opt/momo/takt_setzen.sh
gpu_wunsch="${MOMO_GPU_MHZ:-}"
[ -z "$gpu_wunsch" ] && [ "${ziel:-}" = 25W ] && gpu_wunsch=816
if [ -n "$gpu_wunsch" ] && [ "$gpu_wunsch" != 0 ] && [ "${ziel:-}" = 25W ]; then
  echo "$gpu_wunsch" | sudo tee /opt/momo/gpu_max_mhz >/dev/null
  echo "  Mittelweg: $(sudo sh /opt/momo/takt_setzen.sh 2>&1 | tail -1)"
else
  sudo rm -f /opt/momo/gpu_max_mhz
fi
# Takte, die wirklich gelten (nur lesen). MAXN_SUPER laut NVIDIA: CPU 1728 MHz, GPU 1020 MHz; 25 W: 1344 / 918; 15 W: 1498 / 612.
# Scheitert nvpmodel, setzt es oft gar keine Grenze – dann läuft das Board schon mit den vollen Takten.
cpu_max=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq 2>/dev/null) || true
cpu_hw=$(cat /sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq 2>/dev/null) || true
gpu=$(ls -d /sys/class/devfreq/*gpu* 2>/dev/null | head -1) || true
gpu_max=$(cat "$gpu/max_freq" 2>/dev/null) || true
gpu_hw=$(awk '{print $NF}' "$gpu/available_frequencies" 2>/dev/null) || true
echo "  Takte jetzt: CPU höchstens ${cpu_max:-?} kHz (Hardware ${cpu_hw:-?}), Kerne $(cat /sys/devices/system/cpu/online 2>/dev/null || echo '?'), GPU höchstens ${gpu_max:-?} Hz (Hardware ${gpu_hw:-?}); devfreq: $(ls /sys/class/devfreq 2>/dev/null | tr '\n' ' ')"
if [ "$ziel" = 25W ]; then
  echo "  (Orin NX im 25-W-Modus mit angehobener GPU-Grenze: gilt sofort und nach jedem Neustart; prüfen mit: cat /sys/class/devfreq/*gpu*/max_freq)"
elif [ "${cpu_max:-0}" -ge 1728000 ] 2>/dev/null && [ "${gpu_max:-0}" -ge 1020000000 ] 2>/dev/null; then
  echo "  → volle Takte (wie MAXN_SUPER): der nvpmodel-Fehler bremst Momo nicht."
elif [ "${cpu_hw:-0}" -gt 0 ] 2>/dev/null && [ "${cpu_hw:-0}" -lt 1700000 ] 2>/dev/null; then
  echo "  !! Hardware-Grenze unter 1728 MHz: Firmware ist nicht „Super“ (Abhilfe laut NVIDIA: Host-Flash jetson-orin-nano-devkit-super)."
else
  echo " !! Takte unter MAXN_SUPER – diese Zeile für die Fehlersuche aufheben."
fi
# Kleines Gehirn für das 8-GB-Modul: Qwen3-1.7B Q4_K_M
if [ "$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)" -lt 12000 ] && [ ! -s /opt/momo/modelle/Qwen3-1.7B-Q4_K_M.gguf ]; then
  echo "  lade Qwen3-1.7B (1,1 GB, einmalig) …"
  curl -L --fail -s -o /opt/momo/modelle/Qwen3-1.7B-Q4_K_M.gguf.tmp \
    "https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf" \
    && mv /opt/momo/modelle/Qwen3-1.7B-Q4_K_M.gguf.tmp /opt/momo/modelle/Qwen3-1.7B-Q4_K_M.gguf \
    && echo "  Qwen3-1.7B da" || echo "  !! Download Qwen3-1.7B fehlgeschlagen – Momo nimmt dann 4B (Stimme evtl. ohne Platz)"
fi
# Pocket TTS (Kyutai, MIT): kleine Stimme für das 8-GB-Modul. --no-deps, damit pip das CUDA-PyTorch des Jetson nicht ersetzt.
if ! /opt/momo/venv/bin/python -c "import pocket_tts" 2>/dev/null; then
  echo "  installiere Pocket TTS …"
  /opt/momo/venv/bin/python -m pip install -q --no-deps "pocket-tts==4.0.1" \
    && /opt/momo/venv/bin/python -m pip install -q einops sentencepiece safetensors scipy typer tokenizers pydantic requests fastapi uvicorn python-multipart \
    && /opt/momo/venv/bin/python -c "import pocket_tts, torch; print('  Pocket TTS da, torch', torch.__version__, 'CUDA', torch.cuda.is_available())" \
    || echo "  !! Pocket TTS nicht installiert – Momo nimmt weiter Qwen3-TTS"
fi
# Rede-Gehirn Gemma 4 E2B. Liegt die Datei da,
# redet Momo damit; sonst weiter mit Qwen3-4B. Zurück zu Qwen: MOMO_REDEGEHIRN=qwen.
if [ ! -s /opt/momo/modelle/gemma-4-E2B_q4_0-it.gguf ]; then
  if [ "$(df -m --output=avail /opt/momo/modelle | tail -1)" -lt 6000 ]; then
    echo "  !! weniger als 6 GB frei auf der NVMe – Gemma 4 E2B nicht geladen, Momo redet weiter mit Qwen3-4B"
  else
    echo "  lade Gemma 4 E2B (3,1 GiB, einmalig, dauert ein paar Minuten) …"
    curl -L --fail -s -o /opt/momo/modelle/gemma-4-E2B_q4_0-it.gguf.tmp \
      "https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf/resolve/main/gemma-4-E2B_q4_0-it.gguf" \
      && mv /opt/momo/modelle/gemma-4-E2B_q4_0-it.gguf.tmp /opt/momo/modelle/gemma-4-E2B_q4_0-it.gguf && echo "  Gemma 4 E2B da" \
      || { rm -f /opt/momo/modelle/gemma-4-E2B_q4_0-it.gguf.tmp; echo "  !! Download Gemma 4 E2B fehlgeschlagen – Momo redet weiter mit Qwen3-4B"; }
  fi
fi
# Gehirn, das Bilder versteht: Qwen3-VL-4B (Apache 2.0) + „Auge“ (mmproj). Liegen beide Dateien da und passt es in den
# Speicher, nimmt Momo dieses Gehirn (sonst Qwen3-4B wie bisher). Zusammen ≈ 3 GB auf der NVMe.
for f in Qwen3VL-4B-Instruct-Q4_K_M.gguf mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf; do
  if [ ! -s "/opt/momo/modelle/$f" ]; then
    echo "  lade $f (einmalig) …"
    curl -L --fail -s -o "/opt/momo/modelle/$f.tmp" "https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/$f" \
      && mv "/opt/momo/modelle/$f.tmp" "/opt/momo/modelle/$f" && echo "  $f da" \
      || { rm -f "/opt/momo/modelle/$f.tmp"; echo "  !! Download $f fehlgeschlagen – Momo nimmt weiter Qwen3-4B ohne Bildverstehen"; }
  fi
done
# Vietnamesische Stimme: VieNeu-TTS v3 Turbo (Apache 2.0), klont Momos Stimme, läuft ohne PyTorch über ONNX Runtime.
# Eigene Python-Umgebung, damit ihre Pakete (numpy, onnxruntime) die Umgebung von Momo nicht anfassen. Die Modelle
# (≈ 270 MB) lädt sie beim ersten vietnamesischen Satz. Fehlt die Umgebung, antwortet Momo auf Vietnamesisch gehörtes Deutsch.
if ! /opt/momo/venv_vi/bin/python -c "import vieneu" 2>/dev/null; then
  echo "  installiere die vietnamesische Stimme (VieNeu, eigene Umgebung /opt/momo/venv_vi) …"
  python3 -m venv /opt/momo/venv_vi \
    && /opt/momo/venv_vi/bin/python -m pip install -q --upgrade pip \
    && /opt/momo/venv_vi/bin/python -m pip install -q "vieneu==3.8.4" \
    && /opt/momo/venv_vi/bin/python -c "import vieneu, onnxruntime; print('  vietnamesische Stimme da, onnxruntime', onnxruntime.__version__)" \
    || echo " !! vietnamesische Stimme nicht installiert – diese Zeilen für die Fehlersuche aufheben; Momo spricht weiter nur Deutsch"
fi
mkdir -p /opt/momo/modelle/vi
# Internetsuche: eigene SearXNG-Instanz auf dem Roboter. Ohne Docker, in eigener Python-Umgebung (/opt/momo/venv_suche, ≈ 135 MB), als Dienst momo-suche, nur auf
# 127.0.0.1:8888 erreichbar. SearXNG fragt mehrere Suchmaschinen ab und gibt die Treffer ohne Konto und ohne Schlüssel zurück.
# Momo schickt nur den Suchbegriff (Namen werden vorher geschwärzt). Fester Stand des Quelltexts: SEARX_STAND.
# Abschalten: sudo systemctl disable --now momo-suche
SEARX_STAND=219b63b
if [ "${MOMO_SUCHE:-1}" = "1" ]; then
  if ! /opt/momo/venv_suche/bin/python -c "import searx" 2>/dev/null; then
    echo "  installiere die Internetsuche (SearXNG, eigene Umgebung /opt/momo/venv_suche, dauert ein paar Minuten) …"
    sudo mkdir -p /opt/momo/suche && sudo chown -R "$NUTZER" /opt/momo/suche
    { [ -d /opt/momo/suche/src/.git ] || git clone -q https://github.com/searxng/searxng.git /opt/momo/suche/src; } \
      && git -C /opt/momo/suche/src checkout -q "$SEARX_STAND" \
      && python3 -m venv /opt/momo/venv_suche \
      && /opt/momo/venv_suche/bin/python -m pip install -q --upgrade pip setuptools wheel \
      && /opt/momo/venv_suche/bin/python -m pip install -q -r /opt/momo/suche/src/requirements.txt \
      && ( cd /opt/momo/suche/src && /opt/momo/venv_suche/bin/python -m pip install -q --use-pep517 --no-build-isolation -e . ) \
      && /opt/momo/venv_suche/bin/python -c "import searx; print('  SearXNG installiert')" \
      || echo " !! Internetsuche nicht installiert – diese Zeilen für die Fehlersuche aufheben; Momo läuft ohne Suche weiter"
  fi
  if /opt/momo/venv_suche/bin/python -c "import searx" 2>/dev/null; then
    # Stand 2: Der erste Lauf am Jetson brachte 0 Treffer; in den Voreinstellungen sind nur Brave,
    # DuckDuckGo und „google cse“ (braucht einen Schlüssel) aktiv, Bing, Google und Qwant sind ausgeschaltet. Jetzt mehr
    # Suchmaschinen und längere Wartezeit. Die Datei wird neu geschrieben, wenn der Stand nicht passt.
    # Stand 3: beide wieder aus.
    if ! grep -q "momo-stand: 3" /opt/momo/suche/settings.yml 2>/dev/null; then
      cat > /opt/momo/suche/settings.yml <<EOS
use_default_settings: true
general:
  instance_name: "Momo-Suche"
  enable_metrics: false
search:
  safe_search: 1
  default_lang: "de"
  formats:
    - html
    - json
server:
  bind_address: "127.0.0.1"
  port: 8888
  secret_key: "$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  limiter: false
  public_instance: false
  image_proxy: false
ui:
  default_locale: "de"
outgoing:
  request_timeout: 8.0
  max_request_timeout: 12.0
engines:
  - name: bing
    disabled: false
  - name: wikipedia
    disabled: false
  - name: google cse
    disabled: true
# momo-stand: 3
EOS
      chmod 600 /opt/momo/suche/settings.yml
    fi
    sudo tee /etc/systemd/system/momo-suche.service >/dev/null <<EOS
[Unit]
Description=Momo Internetsuche (SearXNG, nur lokal)
After=network-online.target
Wants=network-online.target
[Service]
User=$NUTZER
Environment=SEARXNG_SETTINGS_PATH=/opt/momo/suche/settings.yml
WorkingDirectory=/opt/momo/suche/src
ExecStart=/opt/momo/venv_suche/bin/python -m searx.webapp
Restart=always
RestartSec=5
MemoryMax=350M
Nice=10
[Install]
WantedBy=multi-user.target
EOS
    sudo systemctl daemon-reload && sudo systemctl enable -q momo-suche.service && sudo systemctl restart momo-suche.service
    sudo mkdir -p /opt/momo/wissen && sudo chown -R "$NUTZER" /opt/momo/wissen
    [ -s /opt/momo/wissen/suche.env ] || printf 'TYP=searxng\nURL=http://127.0.0.1:8888\nTIMEOUT=12\n' > /opt/momo/wissen/suche.env
    for i in $(seq 1 60); do curl -s -o /dev/null -m 2 http://127.0.0.1:8888/ && break; sleep 1; done
    sleep 3
    n=$(curl -s -m 30 "http://127.0.0.1:8888/search?q=wetter+magdeburg&format=json&language=de" | python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d.get('results',[])), 'Treffer; ohne Antwort:', '; '.join(' '.join(str(y) for y in x) for x in d.get('unresponsive_engines',[])) or 'keine')" 2>/dev/null) || n=""
    [ "${n%% *}" = "0" ] && journalctl -u momo-suche -n 15 --no-pager 2>/dev/null | cut -c1-220 | sed 's/^/    suche: /'
    echo " Internetsuche: ${n:-antwortet nicht – journalctl -u momo-suche -n 30 für die Fehlersuche aufheben}"
  fi
fi
# Musik: ffmpeg wandelt Radio, Dateien und Lieder in Ton für den Lautsprecher; yt-dlp sucht Lieder bei
# SoundCloud (MOMO_MUSIK_QUELLE=aus in der Dienst-Umgebung schaltet das ab, dann bleiben Radio und eigene Dateien).
# Jetzt zählt, ob
# ein ffmpeg MP3 lesen kann: sonst das Paket der Distribution nach /usr/bin, und wenn das auch nicht reicht, das Python-Paket
# imageio-ffmpeg (bringt ein vollständiges ffmpeg mit). musik.py nimmt von allen das, das am meisten kann.
ff_kann_mp3() { grep -qE '^ *D[ E]? +mp3 ' <<<"$("$1" -hide_banner -demuxers 2>/dev/null)"; }   # ohne Pipe: grep -q beendet ffmpeg vorzeitig, pipefail hielte das für „kann kein MP3“
if ! ff_kann_mp3 ffmpeg && ! ff_kann_mp3 /usr/bin/ffmpeg; then
  echo "  das ffmpeg im Suchpfad ($(command -v ffmpeg || echo keins)) kann kein MP3 – installiere das vollständige (für Musik) …"
  sudo apt-get install -y -q --reinstall ffmpeg >/dev/null 2>&1 || true
fi
if ! ff_kann_mp3 ffmpeg && ! ff_kann_mp3 /usr/bin/ffmpeg; then
  /opt/momo/venv/bin/python -c "import imageio_ffmpeg" 2>/dev/null || /opt/momo/venv/bin/python -m pip install -q imageio-ffmpeg \
    || echo " !! kein vollständiges ffmpeg zu bekommen – Musik bleibt stumm (Ausgabe von: ffmpeg -version für die Fehlersuche aufheben)"
fi
# yt-dlp immer auf den neuesten Stand: YouTube und SoundCloud ändern ihre Seiten laufend, ein altes yt-dlp findet dann nichts
/opt/momo/venv/bin/python -m pip install -q -U yt-dlp \
  && echo "  yt-dlp da (Lieder suchen)" || echo "  !! yt-dlp nicht installiert oder nicht aktualisiert – Lieder nach Titel gehen vielleicht nicht, Radio schon"
sudo mkdir -p /opt/momo/musik && sudo chown "$NUTZER" /opt/momo/musik
( cd "$(dirname "$0")" && /opt/momo/venv/bin/python -c "import musik; musik.ffmpeg_wahl()" 2>/dev/null ) || true
echo "  Musik: ffmpeg $(command -v ffmpeg >/dev/null && echo ja || echo nein), yt-dlp $(/opt/momo/venv/bin/python -c 'import yt_dlp; print(yt_dlp.version.__version__)' 2>/dev/null || echo nein), eigene Dateien: $(ls /opt/momo/musik 2>/dev/null | wc -l)"
# Silero VAD (2,2 MB, MIT): trennt Sprache von Geräuschen, bevor Whisper rät
if [ ! -s /opt/momo/modelle/silero_vad.onnx ]; then
  curl -L --fail -s -o /opt/momo/modelle/silero_vad.onnx.tmp \
    "https://huggingface.co/onnx-community/silero-vad/resolve/main/onnx/model.onnx" \
    && mv /opt/momo/modelle/silero_vad.onnx.tmp /opt/momo/modelle/silero_vad.onnx \
    && echo "  Silero VAD da (Sprache von Geräuschen trennen)" || echo "  !! Download Silero VAD fehlgeschlagen – Momo hört weiter Geräusche als Sätze"
fi
sudo tee /etc/systemd/system/momo-vorbereiten.service >/dev/null <<'EOF'
[Unit]
Description=Momo: Takt, Speicher, Treiber vorbereiten
After=nvpmodel.service
Before=momo.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=-/usr/bin/jetson_clocks
ExecStart=-/bin/sh /opt/momo/takt_setzen.sh
ExecStart=/bin/sh -c 'sync; echo 3 > /proc/sys/vm/drop_caches'
ExecStart=-/sbin/modprobe ch341

[Install]
WantedBy=multi-user.target
EOF

echo "=== 3/4 Momo als Dienst ($NUTZER)"
sudo tee /etc/systemd/system/momo.service >/dev/null <<EOF
[Unit]
Description=Momo – hört, denkt, spricht, schaut (gespraech.py)
Wants=network-online.target momo-vorbereiten.service
After=network-online.target sound.target momo-vorbereiten.service

[Service]
User=$NUTZER
SupplementaryGroups=dialout audio video
WorkingDirectory=$APP
Environment=PYTHONUNBUFFERED=1
Environment=HF_HOME=/opt/momo/hf
# /run/momo: Spiegel des Gelenke-Assistenten fürs Studio (gelenke_live.json), lesbar für alle
RuntimeDirectory=momo
RuntimeDirectoryMode=0755
ExecStartPre=-/usr/bin/pkill -f llama-server
ExecStartPre=-/usr/bin/pkill -f whisper-server
ExecStartPre=/bin/sleep 5
ExecStart=/opt/momo/venv/bin/python $APP/gespraech.py
Restart=always
RestartSec=10
KillMode=control-group
TimeoutStopSec=20

[Install]
WantedBy=multi-user.target
EOF

echo "=== 4/4 Einschalten und starten"
pkill -f gespraech.py 2>/dev/null || true; pkill -f stimme_test 2>/dev/null || true; pkill -f llama-server 2>/dev/null || true; pkill -f whisper-server 2>/dev/null || true
sleep 2; sudo sh -c 'sync; echo 3 > /proc/sys/vm/drop_caches'; free -m | head -2
# Einschalt-Dienst:
# läuft immer; ist Momo aus, zeigt er unter der Adresse des Dashboards „Momo ist aus – Einschalten“ (momo_schalter.py).
sudo tee /etc/systemd/system/momo-schalter.service >/dev/null <<EOF
[Unit]
Description=Momo – Einschalt-Seite, wenn Momo aus ist (momo_schalter.py)
After=network-online.target
Wants=network-online.target

[Service]
User=$NUTZER
WorkingDirectory=$APP
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/momo/venv/bin/python $APP/momo_schalter.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable momo-vorbereiten.service momo.service momo-schalter.service
sudo systemctl restart momo-vorbereiten.service
sudo systemctl restart momo.service
sudo systemctl restart momo-schalter.service
sleep 3
systemctl --no-pager --lines=0 status momo.service | head -5 || true
echo
# Schnelles Update ohne Passwort (momo_schnell.sh): momo darf genau diese Neustarts ohne Passwort, sonst nichts.
# Dazu Momo beenden und starten: „Momo, schalt dich aus“ + Ja beendet das Programm, der Einschalt-Dienst startet es wieder.
# Der Merker hält fest, mit welchem Stand dieser Datei eingerichtet wurde; ändert sie sich, nimmt momo_update.sh den vollen Weg.
echo "$NUTZER ALL=(root) NOPASSWD: /usr/bin/systemctl restart momo, /usr/bin/systemctl restart momo-suche, /usr/bin/systemctl restart momo-schalter, /usr/bin/systemctl stop momo, /usr/bin/systemctl start momo" | sudo tee /etc/sudoers.d/momo-neustart >/dev/null
sudo chmod 440 /etc/sudoers.d/momo-neustart
sudo visudo -cf /etc/sudoers.d/momo-neustart >/dev/null || sudo rm -f /etc/sudoers.d/momo-neustart
# Einstellungen der Live-Ansicht: WLAN wechseln, Bluetooth-Controller, sichere Adresse.
# - WLAN: momo darf ohne Passwort genau das Hilfsskript momo-wlan-verbinden (Seite Einstellungen, Feld Netz). Es prüft Netzname
#   und Passwort selbst und ruft nur „nmcli device wifi connect <Netz> [password <Passwort>]“ auf; das Passwort kommt über
#   stdin, nicht über die Befehlszeile.
# - Bluetooth-Controller: Gruppe bluetooth (koppeln mit bluetoothctl) und input (Tasten lesen, /dev/input/js0).
sudo tee /usr/local/sbin/momo-wlan-verbinden >/dev/null <<'WLAN'
#!/usr/bin/env bash
# Momo: mit einem WLAN verbinden (Dashboard, Seite Einstellungen). Aufruf: momo-wlan-verbinden <Netzname>, Passwort auf stdin.
set -euo pipefail
[ "$#" -eq 1 ] || { echo "genau ein Netzname erwartet" >&2; exit 2; }
ssid="$1"
n=$(printf %s "$ssid" | wc -c)
[ "$n" -ge 1 ] && [ "$n" -le 32 ] && [ "${ssid#-}" = "$ssid" ] || { echo "Netzname ungültig" >&2; exit 2; }
pw=""
IFS= read -r pw || true
if [ -n "$pw" ]; then
  [ "${#pw}" -ge 8 ] && [ "${#pw}" -le 63 ] || { echo "Passwort hat 8 bis 63 Zeichen" >&2; exit 2; }
  exec /usr/bin/nmcli device wifi connect "$ssid" password "$pw"
fi
exec /usr/bin/nmcli device wifi connect "$ssid"
WLAN
sudo chmod 755 /usr/local/sbin/momo-wlan-verbinden
echo "$NUTZER ALL=(root) NOPASSWD: /usr/local/sbin/momo-wlan-verbinden" | sudo tee /etc/sudoers.d/momo-wlan >/dev/null
sudo chmod 440 /etc/sudoers.d/momo-wlan
sudo visudo -cf /etc/sudoers.d/momo-wlan >/dev/null || sudo rm -f /etc/sudoers.d/momo-wlan
for g in bluetooth input; do getent group "$g" >/dev/null && sudo usermod -aG "$g" "$NUTZER" || true; done
if command -v bluetoothctl >/dev/null; then echo "  Bluetooth: $(bluetoothctl show 2>/dev/null | grep -c Controller) Funkmodul(e) gefunden"   # MESSEN: 0 = Jetson hat kein Bluetooth an
else echo "  Bluetooth: bluetoothctl fehlt (sudo apt-get install -y bluez), Controller koppeln geht dann nicht"; fi
# - Xbox-Controller über Bluetooth LE. Zwei Dinge, beide nur für den Controller:
#   (1) Kernel-Bausteine uhid und joydev laden, jetzt und bei jedem Start. Ohne joydev gibt es kein /dev/input/js0. Fehlt ein
#       Baustein im Kernel, bleibt der Aufruf ohne Wirkung; die Seite „Controller“, Knopf „Diagnose“, zeigt es an.
#   (2) /etc/bluetooth/main.conf, Abschnitt [General]: Privacy = device, JustWorksRepairing = confirm, FastConnectable = true.
#       Quelle: xpadneo, docs/TROUBLESHOOTING.md (JustWorksRepairing = confirm) und xpadneo-Meldung 295 (Privacy = device bei
#       Controllern der Serie X|S). Nur Einträge, die noch nicht gesetzt sind; die Datei von vorher bleibt als main.conf.vor-momo
#       liegen.
for m in uhid joydev; do sudo modprobe "$m" 2>/dev/null || true; done
printf 'uhid\njoydev\n' | sudo tee /etc/modules-load.d/momo-controller.conf >/dev/null
if [ -f /etc/bluetooth/main.conf ]; then
  [ -f /etc/bluetooth/main.conf.vor-momo ] || sudo cp /etc/bluetooth/main.conf /etc/bluetooth/main.conf.vor-momo
  BT_VORHER="$(md5sum /etc/bluetooth/main.conf | cut -d' ' -f1)"
  sudo python3 - /etc/bluetooth/main.conf <<'PYEOF' || true
import re, sys
p = sys.argv[1]; s = open(p, encoding="utf-8", errors="replace").read()
soll = {"Privacy": "device", "JustWorksRepairing": "confirm", "FastConnectable": "true"}
m = re.search(r"^\[General\][^\n]*\n", s, re.M)
if not m:
    s = "[General]\n" + s; m = re.search(r"^\[General\][^\n]*\n", s, re.M)
rest = s[m.end():]; e = re.search(r"^\[", rest, re.M); bereich = rest[:e.start()] if e else rest
neu = "".join(f"{k} = {v}\n" for k, v in soll.items() if not re.search(rf"^[ \t]*{k}[ \t]*=", bereich, re.M))
if neu:
    open(p, "w", encoding="utf-8").write(s[:m.end()] + "# von Momo (dienst_einrichten.sh) für den Xbox-Controller über Bluetooth LE:\n" + neu + rest)
    print("  Bluetooth: main.conf ergänzt um " + ", ".join(z.split(" =")[0] for z in neu.splitlines()))
else:
    print("  Bluetooth: main.conf hat die Einträge für den Controller schon")
PYEOF
  if [ "$BT_VORHER" != "$(md5sum /etc/bluetooth/main.conf | cut -d' ' -f1)" ]; then sudo systemctl restart bluetooth || true; sleep 2; fi
fi
# - Sichere Adresse (https) über Tailscale Serve: nötig für die Spracheingabe am Handy (der Browser gibt das Mikrofon nur über
#   https frei). Tailscale stellt das Zertifikat aus, sobald im Tailnet „HTTPS Certificates“ eingeschaltet ist (Verwaltung, DNS).
#   Ist es das nicht, bricht der Versuch nach 20 s ab und es bleibt bei http://…:8080.
if command -v tailscale >/dev/null; then
  if sudo timeout 20 tailscale serve --bg --https=443 http://127.0.0.1:8080 >/tmp/momo_serve.txt 2>&1 </dev/null; then
    echo "  Sichere Adresse: $(tailscale serve status 2>/dev/null | grep -o 'https://[^ ]*ts\.net' | head -1)"
  else
    echo "  Sichere Adresse (https) noch nicht eingerichtet: in der Tailscale-Verwaltung unter DNS „HTTPS Certificates“ einschalten,"
    echo "  dann dieses Skript noch einmal (momo_update.sh --voll). Meldung: $(head -c 200 /tmp/momo_serve.txt | tr '\n' ' ')"
  fi
fi
# Schutz im Netz:
# - HTTPS für das Dashboard im WLAN (netzschutz.py): das Zertifikat erzeugt Momo beim ersten Start selbst in /opt/momo/tls.
sudo install -d -m 700 -o "$NUTZER" /opt/momo/tls
# - Firewall (momo_firewall.sh → /usr/local/bin/momo-firewall): erst zur Probe. momo_update.sh bestätigt sie über eine neue
#   SSH-Verbindung; kommt die nicht zustande, nimmt der Jetson sie nach 5 Minuten von selbst zurück. Von Hand: sudo momo-firewall aus
sudo install -m 755 -o root -g root "$QUELLE/momo_firewall.sh" /usr/local/bin/momo-firewall
sudo tee /etc/systemd/system/momo-firewall.service >/dev/null <<EOF
[Unit]
Description=Momo – Eingangsfilter (momo-firewall)
DefaultDependencies=no
After=sysinit.target
Before=network-pre.target shutdown.target
Wants=network-pre.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/bin/momo-firewall laden

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
SUD=$(mktemp); echo "$NUTZER ALL=(root) NOPASSWD: /usr/local/bin/momo-firewall bestaetigen, /usr/local/bin/momo-firewall stand" > "$SUD"
if sudo visudo -cf "$SUD" >/dev/null; then sudo install -m 440 -o root -g root "$SUD" /etc/sudoers.d/momo-firewall; fi; rm -f "$SUD"
# Auch bei schon bestätigter Firewall immer erst zur Probe: geänderte Regeln bekommen denselben Rückweg.
sudo /usr/local/bin/momo-firewall an || echo "  Firewall: nicht eingeschaltet (siehe Meldung), Momo läuft ohne weiter"
md5sum "$QUELLE/dienst_einrichten.sh" | cut -d' ' -f1 | sudo tee /opt/momo/.einrichtung_md5 >/dev/null
echo "  Schnelles Update eingerichtet: künftige Updates ohne Passwort, solange sich nur das Programm ändert"
echo "Fertig. Momo startet ab jetzt nach jedem Einschalten von selbst (ca. 1–2 min, bis er zuhört)."
echo "Live-Protokoll:  journalctl -u momo -f        Live-Ansicht:  http://$(tailscale ip -4 2>/dev/null | head -1):8080"
