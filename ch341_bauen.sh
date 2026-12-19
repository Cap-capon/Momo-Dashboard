#!/usr/bin/env bash
set -euo pipefail
K=$(uname -r)                                  # z. B. 6.8.12-1021-tegra
V=${K%%-*}                                     # 6.8.12
MM=$(echo "$V" | cut -d. -f1,2)                # 6.8
DIR=$HOME/ch341
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO=sudo

if modinfo ch341 >/dev/null 2>&1; then
  echo "ch341 ist für $K schon vorhanden: $(modinfo -n ch341)"
else
  [ -d "/lib/modules/$K/build" ] || { echo "FEHLER: Kernel-Header fehlen (/lib/modules/$K/build)"; exit 1; }
  mkdir -p "$DIR" && cd "$DIR"
  curl -fsSLo ch341.c "https://raw.githubusercontent.com/gregkh/linux/v$V/drivers/usb/serial/ch341.c" \
    || curl -fsSLo ch341.c "https://raw.githubusercontent.com/torvalds/linux/v$MM/drivers/usb/serial/ch341.c"
  printf 'obj-m += ch341.o\n' > Makefile
  make -C "/lib/modules/$K/build" M="$PWD" modules
  $SUDO install -D -m644 ch341.ko "/lib/modules/$K/updates/ch341.ko"
  $SUDO depmod -a
fi
$SUDO modprobe ch341
ls /dev/ttyUSB* 2>/dev/null && echo "ok: CH340 als serieller Port da" || echo "Treiber geladen; Stick stecken, dann erscheint /dev/ttyUSB0"
