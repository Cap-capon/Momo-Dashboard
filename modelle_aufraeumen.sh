#!/usr/bin/env bash
# modelle_aufraeumen.sh – am JETSON ausführen: Modelle von der NVMe löschen, die Momo nicht mehr braucht.
#   bash ~/inbetriebnahme/modelle_aufraeumen.sh
# Zeigt jede Datei mit Größe und fragt einzeln (j/N). Ohne „j“ wird nichts gelöscht. Gelöschtes ist weg
# (kein Papierkorb); alles lässt sich mit dienst_einrichten.sh / gehirn_installieren.sh wieder laden.
# Regel: Solange das Bild-Gehirn (Qwen3-VL-4B) nicht nachweislich läuft, bleiben Qwen3-4B und Qwen3-1.7B als Ersatz liegen.
M=/opt/momo/modelle
AKTIV="$(sed -n 1p $M/gehirn_aktiv.txt 2>/dev/null)"
WECHSEL="$(sed -n 2p $M/gehirn_aktiv.txt 2>/dev/null)"
echo "Gehirn beim letzten Start: ${AKTIV:-unbekannt} ${WECHSEL:+(Wechsel-Betrieb: zum Hinsehen zusätzlich Qwen3-VL-4B)}"
frage() {   # $1 = Pfad, $2 = Begründung
  [ -e "$1" ] || return 0
  printf '\n%s\n  Größe: %s\n  Warum entbehrlich: %s\n  Löschen? (j/N) ' "$1" "$(du -shL "$1" 2>/dev/null | cut -f1)" "$2"
  read -r a
  if [ "$a" = "j" ] || [ "$a" = "J" ]; then rm -rf -- "$1" && echo "  gelöscht"; else echo "  bleibt"; fi
}
if [ "$AKTIV" = "Qwen3VL-4B-Instruct-Q4_K_M.gguf" ]; then
  frage "$M/Qwen3-4B-Q4_K_M.gguf" "das Bild-Gehirn Qwen3-VL-4B ersetzt es (ohne diese Datei gibt es keinen Ersatz, falls das Bild-Gehirn einmal nicht startet)"
  frage "$M/Qwen3-1.7B-Q4_K_M.gguf" "kleines Ersatz-Gehirn, wird mit dem Bild-Gehirn nicht mehr gebraucht"
elif [ "$WECHSEL" = "wechsel" ]; then
  echo "Wechsel-Betrieb: Qwen3-4B (Reden) und Qwen3-VL-4B (Hinsehen) werden beide gebraucht und bleiben liegen."
  frage "$M/Qwen3-1.7B-Q4_K_M.gguf" "kleines Ersatz-Gehirn von gestern; wird nur noch genommen, wenn Qwen3-4B nicht in den Speicher passt"
else
  echo "Das Bild-Gehirn lief beim letzten Start nicht: Qwen3-4B und Qwen3-1.7B bleiben liegen."
fi
for d in "$HOME"/.cache/huggingface/hub/models--Qwen--Qwen3-TTS* /root/.cache/huggingface/hub/models--Qwen--Qwen3-TTS*; do
  frage "$d" "Qwen3-TTS (alte Stimme, 4 GB im Speicher); Momo spricht mit Pocket TTS. MOMO_STIMME=qwen ginge danach erst nach neuem Download"
done
if [ -s "$M/ggml-large-v3-turbo-q5_0.bin" ]; then
  frage "$(readlink -f $M/ggml-large-v3-turbo.bin 2>/dev/null)" "Whisper in voller Größe; Momo nutzt die q5_0-Fassung"
fi
echo; df -h /opt/momo | tail -1
# Was sonst noch im Modell-Ordner liegt und im Programm nirgends genannt ist (alte Downloads): nur anzeigen.
# Löschen: python3 ~/inbetriebnahme/modelle_aufraeumen.py --loeschen (fragt nach).
echo; python3 "$(dirname "$0")/modelle_aufraeumen.py" || true
