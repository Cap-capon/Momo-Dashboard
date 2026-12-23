# Inbetriebnahme: ein Skript je Modul

Jedes Skript beantwortet eine Frage: „Ist das Modul so angeschlossen wie im Kabelplan, und antwortet es?“
Pins und Kartennummern (S = Strom, D = Daten) stehen im Kopf jedes Skripts und im Doc „Momo – Kabel- und Anschlussplan“.
Kein Framework, keine Abhängigkeit zur späteren Robotersoftware.

## Reihenfolge

| Nr. | Was | Rechner | Skript | Vorher |
|---|---|---|---|---|
| 1 | Not-Aus, Hauptschalter, Wandler messen | Multimeter | `notaus_test.md` | Akku, Verteilung verdrahtet, noch KEIN Rechner, KEIN Servo |
| 2 | Jeden Servo einzeln: ID, Einstellungen laut `servos_momo.json`, Mitte fahren | Laptop oder Pi | `servo_konfig.py PORT --id N` (Handbetrieb: `servo_ping.py --set-id`, `--mitte`) | Bus-Adapter per USB, 12 V (STS3215) bzw. 6 V (STS3032) an der Klemme |
| 3 | Ganze Kette je Bus: alle IDs da, keine doppelt | Pi (Beine), Jetson (Arme) | `servo_ping.py` | alle Servos eines Busses eingebaut und gekettet |
| 4 | Drehrichtung je Gelenk | wie 3 | `servo_wackeln.py` | Gelenk frei beweglich |
| 5 | IMU | Pi | `bno055_test.py` | QT-Kabel Pi → BNO055 |
| 6 | Strommesser | Pi | `ina226_test.py` | QT-Kabel BNO055 → INA226, Leistungsklemmen am Akku |
| 7 | Fußschalter | Pi | `fussschalter_test.py` | Dupont an Pin 13/15/39 |
| 8 | UART Pi ↔ Jetson | beide | `uart_pi_jetson.py` | 3 Dupont-Leitungen, Konsole auf dem Port aus |
| 9 | Front-Sensorik | Jetson | `esp32_front/` flashen, dann `esp32_lesen.py` | ESP32 am USB-A 4 |
| 10 | Gesicht CrowPanel: Bild, Licht, Touch, UART1-Schleife | Mac | Sketch `crowpanel_test/` mit der Arduino IDE (Board „ESP32S3 Dev Module“, Flash 16 MB QIO, PSRAM OPI) | USB-C am Mac, Funktionsschalter S1 = 0, S0 = 1 |
| 11 | Gesicht Momo (49 Ausdrücke, Sprechen, Touch) | Jetson | `gesicht_aufspielen.sh`: einmal, bevor das Display in den Kopf kommt (fragt auch `jetson_einrichten.sh` am Ende); spätere Fassungen spielt Momo selbst auf | Nr. 10 bestanden |
| 12 | ReSpeaker Lite: XIAO stilllegen, XMOS auf USB-Firmware | Mac oder Jetson | `xiao_schlaf/` über die USB-C-Buchse am XIAO flashen (`-b esp32:esp32:XIAO_ESP32S3`); XMOS: `dfu-util -l`, `arecord -l` | Antenne am XIAO abgezogen |
| 13 | Ganzer Kopf am Jetson: USB, Gesicht (ping/Touch), Antennen, Kamerabild, Mikrofonpegel, Testton, Whisper, Sprachmodell; Bericht ✓/✗ mit nächstem Schritt | Jetson | `kopf_check.py` (Ergebnis in `~/momo_check/`) | D5 am Jetson USB-A 1, Mini560 an, `gehirn_installieren.sh` durchgelaufen |
| 14 | Erster Sprachbefehl „wackel mit den Antennen“ | Jetson | `sprachbefehl_test.py` (Stufen `--nur-antennen`, `--text`, Mikro) | Nr. 13 bestanden |
| 15 | Kamerabild live im Browser (Ausrichtung, Schärfe, Licht) | Jetson | `kamera_live.py`, am Mac `http://<tailscale-ip>:8080` | v4l-utils, Kamera an Hub USB3 |
| 16 | Momos Stimme: PyTorch (cu132), Qwen3-TTS 0.6B Base, Referenz v3 | Jetson | `stimme_installieren.sh`; für eine eigene geklonte Stimme vorher eine Aufnahme als `~/momo_de_ref_v3.wav` ablegen | `gehirn_installieren.sh` durchgelaufen |
| 17 | Stimme hören, Mund synchron, Echtzeitfaktor messen | Jetson | `/opt/momo/venv/bin/python stimme_test.py ["Satz"]` | Nr. 16, Gesicht (Nr. 13) |
| 18 | Gespräch: Momo hört, denkt (Qwen3 mit Identität und Werkzeugen gesicht/antennen/merken), antwortet mit Stimme und Mund; Gedächtnis `/opt/momo/gedaechtnis/momo.db`, `--gast` speichert nichts | Jetson | `/opt/momo/venv/bin/python gespraech.py` (`--text "…"`, `--ohne-stimme`, `--immer`) | Nr. 13, 16, 17 |
| 19 | Live-Ansicht: was Momo sieht (Kamera) und denkt (Gehörtes, Antwort, Gesicht, Werkzeuge) | Jetson + Browser am Mac | startet mit `gespraech.py`, `http://<tailscale-ip>:8080` (`momo_blick.py`, nur Arbeitsspeicher, nichts gespeichert); Anmeldung: Benutzer `momo`, Passwort wie SSH (PAM, `anmeldung.py`), nach 5 Fehlversuchen 60 s gesperrt; Anmeldeseite mit Momos Gesicht (`gen_anmeldung_gesichter.py` nach Änderungen an gen_faces.py) | Nr. 18 |
| 20 | Sehen: Gesicht finden (YuNet), Blick folgt Gesicht und Bewegung, Antwort ohne Weckwort wenn jemand vor ihm steht; Menschen kennenlernen und wiedererkennen am Gesicht (SFace) und an der Stimme (WeSpeaker, `stimmerkennung.py`), alles CPU, nur mit Einwilligung | Jetson | startet mit `gespraech.py` (`--ohne-sehen` schaltet ab); Modelle lädt er beim ersten Start selbst | Nr. 18, 19 |
| 21 | Antennen zeigen Gefühle: jede Mimik → Antennen-Geste aus `gesten.py` (über `gen_antennen_gesten.py` → `antennen_gesten.json`), Haltung beim Zuhören, Wippen beim Sprechen | Jetson | `antennen.py --richtung` (einmal), `--geste Freuen`, `--alle`; läuft in `gespraech.py` mit | Antennen-IDs 40/41, Bus-Adapter an Hub USB1 |
| 22 | Autostart: Momo läuft nach dem Einschalten von selbst (systemd `momo.service`, Neustart nach Absturz, Vorbereitung `momo-vorbereiten.service`: Takt, Speicher, CH340-Treiber) | Jetson | `dienst_einrichten.sh` (nach jeder Änderung erneut), Protokoll `journalctl -u momo -f`, Test von Hand vorher `sudo systemctl stop momo` | Nr. 18–21 laufen von Hand |
| 23 | Speicher für alles auf 8 GB: Desktop-Oberfläche aus, Auslagerung auf NVMe, Qwen3 4k, Stimme sparsam (int8-Embedding, Encoder frei); Startfortschritt an Gesicht und Antennen | Jetson | macht `dienst_einrichten.sh`; Protokoll zeigt „Speicher frei nach …“ je Schritt | Nr. 22 |
| 24 | Großes Gehirn und Internetsuche (optional): weitere Sprachmodelle per API (Workstation vLLM/Ollama, OpenAI-kompatibel, Anthropic), Suche über SearXNG oder Brave; nur Frage/Suchbegriff gehen hinaus, Namen ersetzt; Konsole in der Live-Ansicht (schreiben, Recherche) | Jetson | `grosshirn_einrichten.sh` (Menü: Sprachmodell, Suche, anzeigen, entfernen); SearXNG auf der Workstation: `docker run -d --name searxng --restart unless-stopped -p 8888:8080 -v ~/searxng:/etc/searxng searxng/searxng`, dann in `~/searxng/settings.yml` unter `search:` → `formats: [html, json]` und `docker restart searxng` | Workstation im Tailnet |
| 25 | Leistungsmodus MAXN_SUPER (Orin Nano Super, Speicher 102 GB/s): prüft und setzt `dienst_einrichten.sh`; fehlt der Modus (JetPack-7.2-Image), laut NVIDIA vom x86-Rechner neu flashen mit `BOARD=jetson-orin-nano-devkit-super` | Jetson / x86-Rechner | `sudo nvpmodel -q`, `cat /etc/nv_boot_control.conf` (muss `…devkit-super…` zeigen) | – |
| 26 | Lebendig: schläft nach 5 min Ruhe ein, wacht durch Gesicht/Berührung ganz auf (begrüßt mit Namen oder fragt, wer das ist), durch Bewegung/Geräusch halb; Leerlauf mit Antennen; Streicheln/Tippen mit Antennen und Stimme | Jetson | läuft in `gespraech.py`; sichtbar in der Live-Ansicht (Zustand) | Nr. 20, 21 |
| 27 | Prüfen: Prüfsuite (Attrappen, echte Fotos und Aufnahmen) und Messwerte am Gerät gegen die Zielwerte (Antwortbeginn ≤ 3 s, erster Ton < 0,8 s, RTF < 1) | Mac oder Jetson | `python3 tests/pruefen.py` (Mac: `pip3 install numpy opencv-python-headless onnxruntime soundfile`; Jetson: `/opt/momo/venv/bin/python ~/inbetriebnahme/tests/pruefen.py`), am Jetson nach dem Gespräch `python3 ~/inbetriebnahme/messwerte.py` | – |

> **Antennen-Servos (STS3032, ID 40/41) idiotensicher einrichten:** `Antennen-Servos_konfigurieren.md` in diesem Ordner. Enthält Jumper auf B, 5 V an die Klemme, einzeln ID setzen, Ping.

## Installation

Pi Zero 2 W (Raspberry Pi OS Lite, 64 bit):
```
sudo raspi-config        # Interface Options: I2C → an; Serial Port: Login-Shell → nein, Hardware → ja
sudo apt update && sudo apt install -y python3-pip python3-smbus python3-gpiozero i2c-tools
pip3 install --break-system-packages pyserial smbus2
sudo usermod -aG dialout,i2c,gpio $USER      # dann abmelden und neu anmelden
i2cdetect -y 1                                # muss 28 und 40 zeigen
```
Jetson Orin Nano oder Orin NX (JetPack 7), zuerst Netz und Zugang (Name `momo`, SSH nur mit Schlüssel, WLAN-Profile, Notfall-WLAN „Momo-Setup“, Tailscale, Firewall):
```
# am Mac, Jetson per Netzwerkkabel im selben Netz, Benutzer beim ersten Start angelegt
ls ~/.ssh/id_ed25519.pub || ssh-keygen -t ed25519
ssh-copy-id <benutzer>@<ip>
scp jetson_einrichten.sh <benutzer>@<ip>:~
ssh <benutzer>@<ip> sudo bash jetson_einrichten.sh    # fragt WLANs und Hotspot-Passwort ab, zeigt den Tailscale-Link
# danach: ssh <benutzer>@momo.local (gleiches Netz) oder ssh <benutzer>@momo (Tailscale)
```
Dann Pakete für die Tests:
```
sudo apt update && sudo apt install -y python3-pip
pip3 install pyserial
sudo usermod -aG dialout $USER               # neu anmelden
sudo systemctl stop nvgetty && sudo systemctl disable nvgetty    # gibt /dev/ttyTHS1 frei
ls -l /dev/serial/by-id/                      # zeigt, welcher ttyACM welcher Adapter ist
```
ESP32-S3-Zero: Arduino IDE 2, Boardpaket „esp32“ (Espressif), Board „ESP32S3 Dev Module“, USB CDC On Boot: Enabled,
Bibliotheken „VL53L1X“ (Pololu) und „SparkFun VL53L5CX“. Beim ersten Flashen BOOT halten, RESET drücken, BOOT loslassen.

## Erwartete Ausgabe (Beispiel servo_ping.py, Bus Beine komplett)
```
Suche IDs 1…253 auf /dev/ttyACM0 …
  ID Modell       Pos    Grad  Volt  °C  Gruppe
  10 STS3215     2051    +0.3  12.1  31  Bein rechts
  11 STS3215     2044    -0.4  12.1  30  Bein rechts
  …
  24 STS3215     2049    +0.1  12.0  29  Bein links
```

## Typische Fehler

| Meldung / Bild | Ursache | Abhilfe |
|---|---|---|
| `Port … geht nicht auf` | falscher Port, keine Rechte, Kabel nur Ladekabel | `ls /dev/ttyACM*`, `dialout`-Gruppe, Datenkabel |
| `Kein Servo antwortet` | Adapter ohne Versorgung an der Klemme, Stecker verdreht, Jumper H4 nicht auf B | LED am Adapter, Nase am JST-Stecker, Jumper |
| nur ID 1 trotz mehrerer Servos | Servos nicht umbenannt → antworten alle gleichzeitig, Paket kaputt | jeden Servo EINZELN mit `--set-id` versehen |
| ID antwortet, Spannung 6,0 V bei STS3215 | Servo am falschen Bus | 12-V-Bus nur STS3215, 6-V-Bus nur STS3032 |
| Temperatur > 60 °C | Gelenk blockiert, Servo hält gegen Anschlag | sofort Drehmoment aus, Mechanik prüfen |
| `Kein Gerät auf 0x28` | QT-Kabel locker, SDA/SCL vertauscht (bei Dupont), 3,3 V fehlt | `i2cdetect -y 1` |
| BNO055 Lesefehler nach Sekunden | Clock-Stretching | `dtparam=i2c_arm_baudrate=10000` in `/boot/config.txt` |
| INA226 Strom negativ | IN+/IN− vertauscht | tauschen oder Vorzeichen in Software drehen |
| INA226 Bus 0 V | Leistungsklemmen hinter dem Hauptschalter statt davor | laut Stromlaufplan: INA direkt hinter dem BMS |
| Fußschalter dauernd 0 | NC statt NO benutzt | C/NO/NC am Schalter durchmessen |
| UART: nichts empfangen | TX/RX nicht gekreuzt, GND fehlt, Konsole belegt den Port | Pin 8↔10 tauschen, Pin 20↔6 Masse, raspi-config/nvgetty |
| ESP32: `init … FEHLT` | XSHUT-Leitung fehlt (Sensor bleibt auf 0x29 und kollidiert), QT-Kette unterbrochen | GP4–GP7, GP10 prüfen, Kette Stecker für Stecker |

Nach jedem Test das Ergebnis in `06_dev_handoff/09_Tests_Abnahme.md` eintragen.
