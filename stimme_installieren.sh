#!/usr/bin/env bash
# stimme_installieren.sh – Momos Stimme (Qwen3-TTS-12Hz-0.6B-Base, Stimme geklont aus momo_de_ref_v3.wav) auf dem Jetson.
#
# Doku: 06_dev_handoff/04_Software_Gehirn.md, Abschnitt „Momos Stimme“.
# Weg zu PyTorch: Unter JetPack 7.2 nutzt der Orin die SBSA-Pakete, die offiziellen PyTorch-Wheels
# für CUDA 13.2 laufen (NVIDIA-Forum „How do I correctly install PyTorch on Jetpack 7.2?“, torch 2.12 + cu132).
# Alles in eine eigene Umgebung /opt/momo/venv (System-Python bleibt sauber), Modelle unter /opt/momo/modelle.
#
# Ablauf am Mac:
#   scp -r …/09_code/inbetriebnahme momo@<ip>:~/
#   scp …/05_mockups/animation/stimmprobe/momo_de_ref_v3.wav momo@<ip>:~/
#   am Jetson:  bash ~/inbetriebnahme/stimme_installieren.sh
# Wiederholbar: fertige Schritte werden erkannt und übersprungen.
set -euo pipefail

MOMO=/opt/momo
VENV=$MOMO/venv
P=$VENV/bin/python
IDX=https://download.pytorch.org/whl/cu132
TTS_DIR=$MOMO/modelle/Qwen3-TTS-12Hz-0.6B-Base
REF=$MOMO/modelle/momo_de_ref_v3.wav
export HF_HOME=$MOMO/hf

schritt() { printf '\n\033[1;36m=== %s\033[0m\n' "$*"; }
ok()      { printf '  \033[32m✓ %s\033[0m\n' "$*"; }

[ "$(id -u)" -ne 0 ] || { echo "Nicht als root starten, sondern als momo."; exit 1; }
export PATH=/usr/local/cuda/bin:$PATH

schritt "1/6 Systempakete"
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv python3-dev libsndfile1 sox libsox-fmt-all
ok "da"

schritt "2/6 Python-Umgebung $VENV"
[ -x "$P" ] || python3 -m venv "$VENV" --system-site-packages
"$P" -m pip install -q -U pip wheel
ok "$("$P" --version)"

schritt "3/6 PyTorch mit CUDA 13.2 (offizielles Wheel, SBSA)"
if ! "$P" -c "import torch,sys; sys.exit(0 if torch.cuda.is_available() and '+cu13' in torch.__version__ else 1)" 2>/dev/null; then
  "$P" -m pip install --pre torch --extra-index-url "$IDX"
fi
"$P" - <<'EOF'
import warnings; warnings.filterwarnings("ignore", message=".*compute capability.*")
import torch
x = torch.randn(1024, 1024, device="cuda", dtype=torch.float16)
y = (x @ x).float().sum().item()
print(f"  torch {torch.__version__}, GPU {torch.cuda.get_device_name(0)}, CC {torch.cuda.get_device_capability(0)}, Matmul ok")
EOF
TV=$("$P" -c "import torch;print(torch.__version__.split('+')[0])")
TFULL=$("$P" -c "import torch;print(torch.__version__)")
ok "PyTorch $TFULL rechnet auf der GPU"

schritt "4/6 torchaudio passend zu torch $TV, qwen-tts ohne gradio"
# torchaudio ist eingefroren.
# qwen-tts braucht davon nur torchaudio.compliance.kaldi (reines Python, nur für den 25-Hz-Tokenizer, Momo nutzt 12 Hz).
# Darum torchaudio 2.11.1 ohne Abhängigkeiten neben das neue torch legen und den Import prüfen.
if ! "$P" -c "import torchaudio.compliance.kaldi" 2>/dev/null; then
  "$P" -m pip install --no-deps "torchaudio==2.11.1+cu132" --index-url "$IDX" || true
fi
# Lässt sich torchaudio 2.11 neben torch 2.15 nicht laden: Platzhalter. qwen-tts ruft daraus nur kaldi.fbank auf,
# und das nur im 25-Hz-Tokenizer, den Momos 12-Hz-Modell nie benutzt (geprüft im Quelltext qwen-tts 0.1.1).
if ! "$P" -c "import torchaudio.compliance.kaldi" 2>/dev/null; then
  "$P" -m pip uninstall -y torchaudio >/dev/null 2>&1 || true
  SP=$("$P" -c "import site;print(site.getsitepackages()[0])")
  mkdir -p "$SP/torchaudio/compliance"
  printf '__version__ = "0-platzhalter-momo"\n' > "$SP/torchaudio/__init__.py"
  : > "$SP/torchaudio/compliance/__init__.py"
  printf 'def fbank(*a, **k):\n    raise NotImplementedError("torchaudio-Platzhalter (Momo): nur der 25-Hz-Tokenizer braucht das")\n' > "$SP/torchaudio/compliance/kaldi.py"
  echo "  torchaudio als Platzhalter angelegt (wird von Momos Stimme nicht benutzt)"
fi
"$P" - <<'PYEOF'
import warnings; warnings.filterwarnings("ignore")
import torch, torchaudio, torchaudio.compliance.kaldi
x = torch.randn(512, 512, device="cuda", dtype=torch.float16); (x @ x).sum().item()
print(f"  torch {torch.__version__} + torchaudio {torchaudio.__version__}, GPU-Matmul ok")
PYEOF
TFULL=$("$P" -c "import torch;print(torch.__version__)")
echo "torch==$TFULL" > /tmp/momo_torch_pin.txt          # verhindert, dass pip torch gegen eine CPU-Version tauscht
"$P" -m pip install -q --no-deps "qwen-tts==0.1.1"
"$P" -m pip install -q --ignore-installed pandas   # eigenes pandas für numpy 2, das System-pandas (numpy 1) bleibt außen vor
# pandas/scikit-learn in die venv: sonst greift das System-pandas (für numpy 1.x gebaut) neben numpy 2 → „numpy.dtype size changed“
"$P" -m pip install -q -c /tmp/momo_torch_pin.txt "transformers==4.57.3" "accelerate==1.12.0" \
  librosa soundfile sox onnxruntime einops huggingface_hub pyserial numpy pandas scikit-learn opencv-python-headless
"$P" -c "import torch, torchaudio, qwen_tts; print('  torch', torch.__version__, '| torchaudio', torchaudio.__version__, '| qwen_tts ok')"
ok "Pakete da"

schritt "4b/6 Schnelle Stimme: faster-qwen3-tts (CUDA-Graphen + Streaming)"
# Ersetzt qwen-tts durch qwen-tts-hf (gleiches Paket qwen_tts, neuere transformers). gradio (Web-Demo) wird nicht gebraucht.
# transformers fest auf 5.15.1: ab 5.22 ist MimiModel.upsample eine Property → qwen-tts-hf bricht beim Laden ab
if ! "$P" -c "import faster_qwen3_tts, transformers; assert transformers.__version__ == \"5.15.1\"" 2>/dev/null; then
  "$P" -m pip uninstall -y qwen-tts >/dev/null 2>&1 || true
  "$P" -m pip install -q --no-deps "faster-qwen3-tts==0.5.4" "qwen-tts-hf==0.1.1.post1"
  "$P" -m pip install -q -c /tmp/momo_torch_pin.txt "transformers==5.15.1" "huggingface-hub>=1.5.0,<2" "accelerate==1.12.0"
fi
"$P" -c "import faster_qwen3_tts, qwen_tts, transformers; print('  faster-qwen3-tts ok, transformers', transformers.__version__)"
ok "schnelle Stimme da"

schritt "5/6 Modell Qwen3-TTS-12Hz-0.6B-Base (2,5 GB) nach $TTS_DIR"
# Momo spricht ab Werk mit Pocket TTS (installiert dienst_einrichten.sh). Qwen3-TTS klont eine eigene Stimme und braucht dafür eine Aufnahme.
if [ ! -s "$REF" ] && [ ! -s "$HOME/momo_de_ref_v3.wav" ]; then
  echo "  keine eigene Stimmaufnahme: Modell nicht geladen, Momo nimmt die eingebaute Stimme von Pocket TTS"
  schritt "Fertig"; exit 0
fi
if [ ! -s "$TTS_DIR/model.safetensors" ] || [ ! -s "$TTS_DIR/speech_tokenizer/model.safetensors" ]; then
  "$P" -c "from huggingface_hub import snapshot_download as s; s('Qwen/Qwen3-TTS-12Hz-0.6B-Base', local_dir='$TTS_DIR')"
fi
ok "Modell liegt da"

schritt "6/6 Referenzstimme"
if [ ! -s "$REF" ]; then
  if [ -s "$HOME/momo_de_ref_v3.wav" ]; then cp "$HOME/momo_de_ref_v3.wav" "$REF"
  else echo "  FEHLT: $REF – am Mac: scp …/05_mockups/animation/stimmprobe/momo_de_ref_v3.wav momo@<ip>:~/ und Skript erneut starten"; exit 1; fi
fi
ok "Referenz: $REF"

schritt "Fertig"
echo "Test:  $P ~/inbetriebnahme/stimme_test.py \"Hallo, ich bin Momo.\""
