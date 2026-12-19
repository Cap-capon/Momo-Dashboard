#!/usr/bin/env bash
# gehirn_installieren.sh – Momos Gehirn (dialog) und Voice-in (stt) auf dem Jetson bauen.
#
# Baut llama.cpp und whisper.cpp mit CUDA aus dem Quelltext (kein fragiles Jetson-Wheel nötig)
# und lädt die Modelle auf die NVMe. Doku: 06_dev_handoff/04_Software_Gehirn.md
#
# Ablauf am Mac:
#   scp gehirn_installieren.sh momo@<ip>:~
#   ssh -t momo@<ip> "bash ~/gehirn_installieren.sh"
#
# Wiederholbar: fertige Schritte werden erkannt und übersprungen. Bricht bei Fehler sofort ab.
# Getestet gegen: Jetson Orin Nano Super, JetPack 7.2.1 (Ubuntu 24.04, CUDA 13), 8 GB.

set -euo pipefail

MOMO=/opt/momo                 # alles auf der NVMe, spätere systemd-Dienste finden es hier
CUDA_ARCH=87                   # Orin = Ampere, Compute Capability 8.7
JOBS=4                         # Build-Parallelität (CUDA-Compile frisst RAM; 4 statt 6 gegen OOM)
QWEN_URL="https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf"

schritt() { printf '\n\033[1;36m=== %s\033[0m\n' "$*"; }
ok()      { printf '  \033[32m✓ %s\033[0m\n' "$*"; }
warn()    { printf '  \033[33m! %s\033[0m\n' "$*"; }

[ "$(id -u)" -ne 0 ] || { echo "Nicht als root starten, sondern als momo (das Skript ruft sudo selbst)."; exit 1; }

# ---------------------------------------------------------------- 0. CUDA prüfen
schritt "0/7 CUDA und Compiler prüfen"
if [ -x /usr/local/cuda/bin/nvcc ]; then
  export PATH=/usr/local/cuda/bin:$PATH
  nvcc --version | grep -i release || true
  ok "nvcc gefunden: $(/usr/local/cuda/bin/nvcc --version | sed -n 's/.*release \([0-9.]*\).*/\1/p' | tail -1)"
else
  echo "FEHLER: /usr/local/cuda/bin/nvcc nicht gefunden. CUDA-Toolkit aus JetPack fehlt."
  echo "        Prüfen: sudo apt install nvidia-jetpack   (oder cuda-toolkit)"
  exit 1
fi

# ---------------------------------------------------------------- 1. Leistung: Super Mode
schritt "1/7 Super Mode (volle Leistung) und Takt festnageln"
sudo nvpmodel -m 0 || warn "nvpmodel -m 0 nicht gesetzt – Modus-Nummer prüfen mit: sudo nvpmodel -q"
sudo jetson_clocks || true
ok "Leistungsmodus gesetzt (prüfen: sudo nvpmodel -q)"

# ---------------------------------------------------------------- 2. Headless: RAM sparen
schritt "2/7 Grafische Oberfläche aus (headless, spart ~0,8 GB RAM – Momo läuft über SSH/Tailscale)"
if [ "$(systemctl get-default)" != "multi-user.target" ]; then
  sudo systemctl set-default multi-user.target
  ok "Standard auf multi-user.target gesetzt (wirkt nach Neustart; zurück mit graphical.target)"
else
  ok "ist schon headless"
fi

# ---------------------------------------------------------------- 3. Swap als Sicherheitsnetz
schritt "3/7 16 GB Swap auf der NVMe (gegen OOM beim Bauen und Modell-Laden)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 16G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
  ok "16 GB Swap aktiv und in /etc/fstab eingetragen"
else
  ok "Swap läuft schon"
fi

# ---------------------------------------------------------------- 4. Build-Pakete
schritt "4/7 Build-Werkzeuge und Bibliotheken"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
  build-essential cmake git git-lfs ccache pkg-config \
  libcurl4-openssl-dev libsndfile1 ffmpeg
ok "Pakete da"

# ---------------------------------------------------------------- 5. Verzeichnisse auf der NVMe
schritt "5/7 Arbeitsverzeichnis $MOMO"
sudo mkdir -p "$MOMO"
sudo chown "$USER:$USER" "$MOMO"
mkdir -p "$MOMO/modelle"
ok "$MOMO liegt bereit"

# ---------------------------------------------------------------- 6. llama.cpp (dialog) mit CUDA
schritt "6/7 llama.cpp mit CUDA bauen (dauert ~10–20 min)"
cd "$MOMO"
if [ ! -d llama.cpp ]; then
  git clone https://github.com/ggml-org/llama.cpp
fi
cd llama.cpp
git pull --ff-only || true
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=$CUDA_ARCH -DLLAMA_CURL=ON
cmake --build build --config Release -j"$JOBS"
[ -x build/bin/llama-cli ] && ok "llama-cli gebaut" || { echo "FEHLER: llama-cli nicht gebaut"; exit 1; }

#  Qwen3 4B Q4 laden
if [ ! -s "$MOMO/modelle/Qwen3-4B-Q4_K_M.gguf" ]; then
  schritt "    Qwen3 4B Q4 laden (2,5 GB)"
  curl -L --fail -o "$MOMO/modelle/Qwen3-4B-Q4_K_M.gguf" "$QWEN_URL"
  ok "Modell liegt in $MOMO/modelle/"
else
  ok "Qwen3-4B-Q4_K_M.gguf ist schon da"
fi

# ---------------------------------------------------------------- 7. whisper.cpp (stt) mit CUDA
schritt "7/7 whisper.cpp mit CUDA bauen + large-v3-turbo laden"
cd "$MOMO"
if [ ! -d whisper.cpp ]; then
  git clone https://github.com/ggml-org/whisper.cpp
fi
cd whisper.cpp
git pull --ff-only || true
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=$CUDA_ARCH
cmake --build build --config Release -j"$JOBS"
[ -x build/bin/whisper-cli ] && ok "whisper-cli gebaut" || { echo "FEHLER: whisper-cli nicht gebaut"; exit 1; }
if [ ! -s models/ggml-large-v3-turbo.bin ]; then
  sh ./models/download-ggml-model.sh large-v3-turbo
fi
ln -sf "$MOMO/whisper.cpp/models/ggml-large-v3-turbo.bin" "$MOMO/modelle/ggml-large-v3-turbo.bin"
ok "whisper-Modell verlinkt in $MOMO/modelle/"

schritt "Fertig"
echo "Gehirn:    $MOMO/llama.cpp/build/bin/llama-cli"
echo "Modell:    $MOMO/modelle/Qwen3-4B-Q4_K_M.gguf"
echo "Voice-in:  $MOMO/whisper.cpp/build/bin/whisper-cli"
echo "Modell:    $MOMO/modelle/ggml-large-v3-turbo.bin"
echo
echo "Schnelltest Gehirn (läuft auf GPU, -ngl 99 = alle Schichten auf die GPU):"
echo "  $MOMO/llama.cpp/build/bin/llama-cli -m $MOMO/modelle/Qwen3-4B-Q4_K_M.gguf -ngl 99 -p \"Sag einen Satz auf Deutsch.\" -no-cnv"
echo
echo "Tokens/s und GPU-Last nebenbei beobachten:  sudo tegrastats"
