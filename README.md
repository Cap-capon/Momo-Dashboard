# Momo-Dashboard

**Deutsch** · [English](#english) (English version below)

Das Momo Dashboard ist die Bedienoberfläche von Momo, einem zweibeinigen Roboter auf Basis von
[Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini). Es läuft im Browser und zeigt live, was Momo sieht, hört,
denkt und sagt: Live-Ansicht, Gespräch, Gedächtnis, Statistik, Controller, Einstellungen. Das Dashboard ist Teil der
Gehirn-Software auf dem NVIDIA Jetson; dieses Paket enthält beides, dazu die Inbetriebnahme-Skripte für jedes Modul.

<p align="center">
  <img src="bilder/momo_foto_vorn.jpg" alt="Momo, fertig gebaut, mit Gesicht auf dem Display / Momo fully built, face on the display" width="36%">
  <img src="bilder/momo_gesicht_display.jpg" alt="Momos Gesicht auf dem 5-Zoll-Display / Momo's face on the 5-inch display" width="56%">
</p>

Aufbauanleitung DE/EN, Bau- und Anschlussbuch und Teileliste liegen hier im Ordner `anleitung/`. Digitaler Zwilling und Training: [Momo-Studio](https://github.com/Cap-capon/Momo-Studio). Die komplette Projektbeschreibung steht unten unter „Das Projekt Momo“.

## Was du bekommst

- **Die Gehirn-Software, die in unserem Momo läuft**, für ein NVIDIA Jetson: Hören (whisper.cpp), Denken mit einem lokalen
  Sprachmodell (llama.cpp), Sprechen mit eigener Stimme, Sehen (Gesichter, Gegenstände), Stimmerkennung, Weckwort „Momo“,
  Gedächtnis, Alltagsfunktionen (Wecker, Erinnerungen, Wetter, Musik) und Spiele. Alles rechnet auf dem Roboter, ohne Cloud.
- **Das Dashboard im Browser:** Live-Ansicht (was Momo sieht, hört, denkt und sagt), Gespräche, Gedächtnis, Statistik,
  Controller, Einstellungen.

  <img src="bilder/dashboard_anmeldung.jpg" alt="Anmeldeseite des Momo-Dashboards / Momo dashboard login page" width="70%">
- **Einrichtung und Inbetriebnahme:** Skripte, die den Jetson einrichten, und ein Prüfskript je Modul (Servos, Lagesensor,
  Strommesser, Fußschalter, Leitung zum Rückenmark, Sensorik, Kopf).
- **Firmware:** Gesicht für das ELECROW CrowPanel 5″ (fertige Binärdatei), Sensorik vorn (ESP32-S3), Mikrofon (ReSpeaker Lite).
- **Anleitungen:** Aufbauanleitung Deutsch und Englisch, Bau- und Anschlussbuch, Teileliste mit Links und Preisen.

Voraussetzungen: ein aufgebauter Momo oder ein Open Duck Mini v2 mit Kopf, ein Jetson Orin NX 16 GB (Orin Nano 8 GB geht, der
Speicher wird knapp) und Erfahrung mit Linux, SSH und Python. Oberfläche, Anleitungen und Code-Kommentare sind Deutsch.

## Was nicht dabei ist

- **Druckdateien:** STL, Bambu-Studio-Projekte und STEP liegen in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) und auf MakerWorld (Link folgt).
- **Hardware:** Alle Kaufteile stehen mit Shop-Link und Preis in der Teileliste (`anleitung/Momo_Teileliste_DE-EN.pdf`).
- **Support und Garantie:** Momo ist ein Hobby- und Forschungsprojekt. Die Software wird so weitergegeben, wie sie ist (Apache 2.0, ohne Gewährleistung). Fragen und Fehler gern als Issue.
- **Modelle:** Sprachmodell, Stimmen und Erkennungsmodelle laden die Einrichtungsskripte von ihren Anbietern; deren Lizenzen gelten.
- **Laufen:** Die Steuerung der Beine ist ein eigenes Repo, [Momo-Spine](https://github.com/Cap-capon/Momo-Spine).

## Was drin ist

| Bereich | Dateien |
|---|---|
| Dashboard (Web) | `momo_blick.py` (Server), `*_seite.py` (Seiten), `web/` (Aussehen, Momos Kopf in 3D, Schriften, Symbole) |
| Gehirn | `gespraech.py` (Hören, Denken, Sprechen), `stimme.py`, `sehen.py`, `stimmerkennung.py`, `weckwort.py`, `wissen.py`, `alltag.py`, `faehigkeiten/` … |
| Inbetriebnahme | ein Skript je Modul (Servos, IMU, Strommesser, Fußschalter, UART, Sensorik, Kopf), Reihenfolge in `INBETRIEBNAHME.md` |
| Einrichtung Jetson | `jetson_einrichten.sh`, `gehirn_installieren.sh`, `stimme_installieren.sh`, `dienst_einrichten.sh` |
| Firmware | `gesicht_firmware/` (Gesicht am ELECROW CrowPanel 5″), `esp32_front/` (Sensorik), `xiao_schlaf/` (ReSpeaker Lite) |
| Tests | `tests/pruefen.py` (Prüfsuite mit Attrappen), `tests/szenario.py` |

## Hardware

NVIDIA Jetson Orin Nano Super 8 GB oder Orin NX 16 GB (Momo: Orin NX 16 GB auf dem Dev-Kit-Träger), Raspberry Pi Zero 2 WH
(Laufen, separat), ELECROW CrowPanel Advance 5.0, Seeed ReSpeaker Lite, USB-Kamera, Waveshare Bus Servo Adapter (A),
Feetech STS3215/STS3032. Verkabelung: Kabel- und Anschlussplan im Bau-und-Anschlussbuch der Community Edition.

## Installation (kurz)

1. Jetson mit JetPack einrichten, dann `sudo bash jetson_einrichten.sh` (Name, SSH mit Schlüssel, WLAN, Tailscale, Firewall).
2. `gehirn_installieren.sh`, danach `stimme_installieren.sh` (lädt die Modelle von ihren Anbietern; deren Lizenzen gelten).
3. `dienst_einrichten.sh`: Momo startet nach dem Einschalten von selbst.
4. Dashboard im Browser: `http://<adresse-des-jetson>:8080`, Anmeldung mit dem Konto `momo`.

Schritt für Schritt: `INBETRIEBNAHME.md`.

## Anpassen

- Besitzer: Umgebungsvariable `MOMO_BESITZER` (Standard im Code: der Erbauer unseres Momo).
- Persönlichkeit und Herkunft: `momo_seele.md`, `momo_entstehung.md` beschreiben unseren Momo. Für deinen Roboter umschreiben.
- Die Prüfsuite nutzt Beispielnamen (Benny, Lea) und eine Beispieladresse (Musterstraße 1).



## Lizenz

Apache 2.0 (`LICENSE`). Fremddateien und ihre Lizenzen: `web/LIZENZEN.txt`, `yamnet_LIZENZ.txt`, `NOTICE`.

## Das Projekt Momo

![Momo im CAD, vorne](bilder/01_robot_front.jpg)

Momo ist ein etwa 49 cm großer, zweibeiniger Roboter auf Basis von [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini)
von Antoine Pirrone. Die Beine stammen vom Original. Dazu kommen zwei Arme mit Greifern, ein Würfelkopf mit
5″-Touchdisplay als Gesicht, Kamera, Mikrofone, Lautsprecher, zwei bewegliche Antennen und ein Rucksack für ein NVIDIA Jetson.
Hören, Verstehen, Sprechen, Sehen und Gedächtnis laufen auf dem Roboter, ohne Cloud.

### Software

| Repo | Inhalt |
|---|---|
| [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard) | Gehirn-Software für den Jetson mit dem Dashboard im Browser, Inbetriebnahme, Firmware, Prüfsuite, Anleitungen und Teileliste |
| [Momo-Studio](https://github.com/Cap-capon/Momo-Studio) | Digitaler Zwilling: Momo als MuJoCo-Modell, Studio im Browser, Training der Laufpolicy |
| [Momo-Spine](https://github.com/Cap-capon/Momo-Spine) | Rückenmark auf dem Raspberry Pi: Laufen, Gleichgewicht, Reflexe, Leitung zum Jetson |
| [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) | Druckdateien: STL, Bambu-Studio-Projekte und STEP-Dateien |

Die Druckdateien liegen auch auf MakerWorld (Link folgt).

### Videos

<p align="center">
  <a href="https://youtu.be/IfxdehQvkIY"><img src="bilder/video_laufen_lernen.jpg" alt="Video: My robot learns to walk in Unreal Engine first" width="70%"></a>
</p>
<p align="center">
  <a href="https://youtube.com/shorts/BzE-x8MvPJA"><img src="bilder/short_fusion.jpg" alt="Short: From sketch to real robot" width="22%"></a>
  <a href="https://youtube.com/shorts/3jip40DY8Pk"><img src="bilder/short_hinfallen.jpg" alt="Short: Falling doesn't count in Unreal Engine" width="22%"></a>
  <a href="https://youtube.com/shorts/EisUNX_PUuY"><img src="bilder/short_arme.jpg" alt="Short: My robot thinks he has no arms" width="22%"></a>
</p>

Bauen und Training: [BRAINCRAFT X](https://www.youtube.com/@BRAINCRAFT-X). Momos eigener Kanal: [Momo-Robot](https://www.youtube.com/@Momo-Robot).

### Stand

Momo ist ein laufendes Projekt, kein fertiger Bausatz.

- Komplett zusammengebaut: Beine, Rumpf, Hals, Kopf mit Gesicht, Kamera und Mikrofonen, Antennen, zwei Arme mit Greifern.
- In Betrieb: Gehirn-Software mit Dashboard (Hören, Sprechen, Sehen, Gedächtnis), Gesicht, Rückenmark.
- Laufen: Die Laufpolicy für Momo wird im digitalen Zwilling trainiert (Repo [Momo-Studio](https://github.com/Cap-capon/Momo-Studio)). Am Roboter läuft Momo noch nicht; die Gelenke werden gerade eingerichtet.
- Greifen: mechanisch fertig, Software folgt.
- Studio und Training werden laufend weiterentwickelt; die Repositories werden aus dem Projekt neu erzeugt.

### Warum er so gebaut ist und wo er schwächelt

Der Akku ist nach wie vor das schwächste Glied. Geplant waren zuerst zwei Packs im Bauch mit zusammen 97 Wh. Reingepasst hat am Ende
ein einziges 3S-Pack aus drei Molicel M65A, rund 70 Wh, direkt hinter der Front. Etwas Besseres bekommen wir dort nicht unter. Eine
vierte Zelle in Reihe geht nicht, weil die Servos nur 12,6 V vertragen. Die Laufzeit ist eine Rechnung vom Oktober, ein bis zwei
Stunden, je nachdem, wie viel er sich bewegt. Gemessen ist sie noch nicht, und auch nicht, wie weit die Spannung einbricht, wenn alle
Beinservos gleichzeitig ziehen. Zum Wechseln schraubt man die Front ab. Eine Akkuklappe gibt es nicht, weil Klappen bei Stürzen aufgehen.

Der Not-Aus schaltet alles ab, auch den Jetson. Schöner wäre es, nur die Motoren zu trennen, aber für Relais und zusätzliche Kabel war
kein Platz. Wenn es geht, den Jetson vorher herunterfahren.

Momo wiegt etwa 4,7 kg, das Original 2,1 kg. Die 12-V-Servos sind stärker (laut Datenblatt 30 statt 19,5 kg·cm), das gleicht es aber
nicht ganz aus. Der Laufalgorithmus des Originals ist für einen viel leichteren Roboter trainiert, deshalb braucht Momo einen eigenen.

Kopf und Hals wiegen mit Kabeln 1,3 kg, und der erste Hals-Bügel ist gebrochen. Version 5 ist kräftiger und lässt den Kabeln mehr Platz.
Die Halter für die Elektronik sind aus PETG-GF und nicht aus PETG-CF, weil Kohlefaser leitet.

Angefangen hat Momo mit einem Orin Nano mit 8 GB. Sprache, Sehen und Sprachmodell gleichzeitig waren dafür zu viel, jetzt ist es ein
Orin NX mit 16 GB. Das Laufen liegt auf einem eigenen Raspberry Pi, damit ein Absturz der KI nie bei den Beinen ankommt.

### Aufbau

```
                 ┌──────────── Kopf ─────────────┐
                 │ CrowPanel 5″ (Gesicht, Touch) │
                 │ USB-Kamera · ReSpeaker Lite   │
                 │ 2 Lautsprecher · 2 Antennen   │
                 └──────────────┬────────────────┘
                                │ USB
┌──────────── Gehirn ───────────┴───────┐   UART   ┌──────── Rückenmark ────────┐
│ NVIDIA Jetson Orin NX 16 GB           │◄────────►│ Raspberry Pi Zero 2 W      │
│ Hören (whisper.cpp), Denken           │          │ Laufen, Gleichgewicht,     │
│ (llama.cpp), Sprechen, Sehen,         │          │ Reflexe, Not-Halt          │
│ Gedächtnis, Dashboard (Port 8080)     │          │ BNO055 · Fußschalter       │
│ Arme 12 V über Bus-Adapter            │          │ INA226 · Beine und Hals    │
└───────────────────────────────────────┘          └────────────────────────────┘
```

- **Gehirn** (Repo [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard)): Spracherkennung, Sprachmodell, Stimme, Gesichts- und Stimmerkennung, Weckwort „Momo“,
  Gedächtnis als kleines Wiki, Alltagsfunktionen (Wecker, Erinnerungen, Wetter, Musik), Spiele, Controller-Steuerung.
  Optional darf Momo für schwierige Fragen ein eigenes großes Sprachmodell im Netz fragen (abschaltbar).
- **Rückenmark** (Pi Zero 2 W): Laufpolicy, Lage, Fußschalter, Akkustrom. Laufen und Reflexe hängen nie an der KI;
  hängt das Jetson, hält das Rückenmark den Roboter. Software im Repo [Momo-Spine](https://github.com/Cap-capon/Momo-Spine).
- **Gesicht**: ELECROW CrowPanel Advance 5.0 mit 49 Grundausdrücken, Firmware als Binärdatei in `gesicht_firmware/` im Repo Momo-Dashboard.
- **Sensorik vorn**: ESP32-S3 mit VL53L5CX, 4 × VL53L1X und Ultraschall (`esp32_front/` im Repo Momo-Dashboard).
- **Strom**: 3S Li-Ion (Molicel 21700) mit BMS, Hauptsicherung 15 A, Strommesser INA226, Not-Aus als XT60-Brücke im Rücken
  (trennt den ganzen Roboter vom Akku), Hauptschalter, Lötbaum mit Goldsteckern, Abgänge mit eigenen Sicherungen.

### Neu gegenüber dem Original

- **Arme**: je Arm 5 Servos (3 × STS3215 12 V, 2 × STS3032 5 V aus einem Step-down im Unterarm), Schulter im Schulterjoch gelagert,
  Kabel innen geführt, Greifer mit kugelgelagertem Finger und TPU-Pads.
- **Kopf**: Würfelkopf mit 5″-Touchdisplay als Gesicht, USB-Kamera 105°, ReSpeaker Lite (2 Mikrofone), 2 Lautsprecher 40 mm in
  eigenen Kammern, 2 Antennen auf STS3032.
- **Rumpf**: breitere Bauchwanne mit Hauptschalter, Akku vorn in der Front, Rucksack und Rückenhaube für das Jetson,
  Elektronikträger im Bauch.
- **Hals**: verstärkter Hals-Bügel für Köpfe über 1 kg, Kabelkanal zum Kopf.
- **Sicherheit**: Not-Aus im Rücken, Strommessung, getrennte Sicherungen je Abgang.

![Momo von hinten: Rucksack für das Jetson, Arme mit Greifern](bilder/02_robot_back.jpg)

### Hardware (Hauptteile)

| Bereich | Teile |
|---|---|
| Antrieb | 20 × Feetech STS3215 12 V (10 Beine, 4 Hals/Kopf, 6 Arme), 6 × Feetech STS3032 (4 Arme, 2 Antennen), 2 × Waveshare Bus Servo Adapter (A) |
| Gehirn | NVIDIA Jetson Orin NX 16 GB auf dem Träger des Orin Nano Super Developer Kit (Orin Nano 8 GB geht, der Speicher wird knapp), NVMe-SSD |
| Rückenmark | Raspberry Pi Zero 2 W, Adafruit BNO055, Fußschalter, INA226 |
| Kopf | ELECROW CrowPanel Advance 5.0, Seeed ReSpeaker Lite mit XIAO ESP32S3, USB-Kamera 105°, 2 Lautsprecher 40 mm 4 Ω |
| Strom | 3S Li-Ion aus Molicel INR21700-M65A, BMS 3S 40 A, Sicherungen 15 A / 5 A / 3 A, Step-down Mini560 5 V |
| Mechanik | Kugellager 6804ZZ, 6805ZZ, 6802ZZ, 623ZZ, 6701ZZ, Gewindeeinsätze M2/M2,5/M3, Zylinderschrauben |

Alle Kaufteile mit Menge, Zweck, Shop-Link und Preis: [`anleitung/Momo_Teileliste_DE-EN.pdf`](anleitung/) (auch als CSV).
Gedruckt wird in PETG-GF, PETG-CF, PETG und TPU auf einem Bambu Lab P1S (Bett 256 × 256 mm).

### Anleitungen

Ordner [`anleitung/`](anleitung/):

| Datei | Inhalt |
|---|---|
| `Momo_Aufbauanleitung_DE_v1.6.pdf` | 38 bebilderte Schritte, Schrauben, Einsätze, Werkzeug und Anschlüsse je Schritt, Prüfung vor dem ersten Einschalten |
| `Momo_Assembly_Guide_EN_v1.6.pdf` | dieselbe Anleitung auf Englisch |
| `Momo_Bau-und-Anschlussbuch_DE_v1.6.pdf` | zusätzlich Kabel- und Anschlussplan Pin für Pin, Software, Servo-Konfiguration, Inbetriebnahme |
| `Momo_Teileliste_DE-EN.pdf` / `.csv` | alle Kaufteile, Deutsch und Englisch |

Der Kabelplan ist der des ersten Momo und als Beispiel gedacht.

### Mitmachen

Fehler gefunden, ein Teil passt nicht oder ein Schritt in der Anleitung ist unverständlich? Mach ein Issue im passenden Repo auf. Pull
Requests sind auch willkommen, und manches lässt sich ohne Roboter ausprobieren. Am meisten Hilfe brauchen wir beim Akku und beim
Laufen auf dem echten Roboter. Wie es abläuft, steht in [`CONTRIBUTING.md`](CONTRIBUTING.md).

### Datenschutz

Gedächtnis, Gesichter, Stimmabdrücke und Protokolle bleiben auf dem Roboter (`/opt/momo/…`) und gehören nicht in dieses Repository.
Momo merkt sich etwas über Menschen nur mit deren Erlaubnis, im Gäste-Modus gar nichts. Die Prüfsuite nutzt erfundene Namen.

### Sicherheit

- Li-Ion-Akku nur mit BMS und Sicherung, Laden unter Aufsicht in einer LiPo-Tasche.
- Erste Tests am Labornetzteil mit Strombegrenzung, Roboter aufgehängt oder auf dem Prüfstand.
- Laufen und Reflexe nie an die KI hängen. Nichts in dieser Software darf den Not-Aus umgehen.

### Herkunft und Lizenz

Basiert auf [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) und
[Open_Duck_Playground](https://github.com/apirrone/Open_Duck_Playground) von Antoine Pirrone, Apache License 2.0.
Momo-Software, Teile und Anleitungen: Apache License 2.0 (`LICENSE`). Fremddateien und ihre Lizenzen: `NOTICE`.

Entwickelt von Steffen Huntscha (Koreva eG, Magdeburg), gedruckt bei elbe3D.

---

---

<a id="english"></a>
## Momo-Dashboard (English)

The Momo Dashboard is the user interface of Momo, a bipedal robot based on
[Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini). It runs in the browser and shows live what Momo sees, hears,
thinks and says: live view, conversation, memory, statistics, controller, settings. The dashboard is part of the brain
software on the NVIDIA Jetson; this package contains both, plus the bring-up scripts for every module. Code comments and
the user interface are German. Build guides (DE/EN) and parts list: folder `anleitung/`. Digital twin and training: [Momo-Studio](https://github.com/Cap-capon/Momo-Studio).
Full project description below under “The Momo project”.

### What you get

- **The brain software running in our Momo**, for an NVIDIA Jetson: listening (whisper.cpp), thinking with a local language
  model (llama.cpp), speaking with its own voice, vision (faces, objects), voice recognition, wake word “Momo”, memory,
  everyday functions (alarm, reminders, weather, music) and games. Everything runs on the robot, no cloud.
- **The browser dashboard:** live view (what Momo sees, hears, thinks and says), conversations, memory, statistics,
  controller, settings.
- **Setup and bring-up:** scripts that set up the Jetson, and one test script per module (servos, IMU, current sensor, foot
  switches, link to the spine, sensors, head).
- **Firmware:** face for the ELECROW CrowPanel 5″ (ready-made binary), front sensors (ESP32-S3), microphone (ReSpeaker Lite).
- **Guides:** assembly guide in German and English, build and wiring book, parts list with links and prices.

Requirements: an assembled Momo or an Open Duck Mini v2 with a head, a Jetson Orin NX 16 GB (Orin Nano 8 GB works, memory
gets tight) and experience with Linux, SSH and Python. User interface, guides and code comments are German.

### Not included

- **Print files:** STL, Bambu Studio projects and STEP files are in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) and on MakerWorld (link follows).
- **Hardware:** every purchased part with shop link and price is in the parts list (`anleitung/Momo_Teileliste_DE-EN.pdf`).
- **Support and warranty:** Momo is a hobby and research project. The software is provided as is (Apache 2.0, no warranty). Questions and bugs are welcome as issues.
- **Models:** language model, voices and recognition models are downloaded by the setup scripts from their providers under their own licenses.
- **Walking:** leg control is a separate repo, [Momo-Spine](https://github.com/Cap-capon/Momo-Spine).

**Contents:** `momo_blick.py` and `*_seite.py` (dashboard server and pages), `web/` (styles, 3D head, fonts, icons),
`gespraech.py` and friends (listening, thinking, speaking, vision, voice recognition, wake word, memory), bring-up scripts
per module (order in `INBETRIEBNAHME.md`), Jetson setup scripts, firmware for the CrowPanel face, the ESP32 sensor node and
the ReSpeaker Lite, and a test suite (`tests/pruefen.py`).

**Hardware:** NVIDIA Jetson Orin Nano Super 8 GB or Orin NX 16 GB, Raspberry Pi Zero 2 WH (walking, separate),
ELECROW CrowPanel Advance 5.0, Seeed ReSpeaker Lite, USB camera, Waveshare Bus Servo Adapter (A), Feetech STS3215/STS3032.

**Install:** `jetson_einrichten.sh` → `gehirn_installieren.sh` → `stimme_installieren.sh` → `dienst_einrichten.sh`;
open `http://<jetson-address>:8080`. Models are downloaded from their providers under their own licenses.

**Customise:** set `MOMO_BESITZER` (owner), rewrite `momo_seele.md` and `momo_entstehung.md` for your robot.


**License:** Apache 2.0. Third-party files: `web/LIZENZEN.txt`, `yamnet_LIZENZ.txt`, `NOTICE`.

## The Momo project

Momo is a bipedal robot, about 49 cm tall, based on [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) by Antoine Pirrone.
The legs come from the original. Added: two arms with grippers, a cube head with a 5″ touch display as face, camera,
microphones, speakers, two moving antennas and a backpack for an NVIDIA Jetson. Listening, understanding, speaking, vision and memory
run on the robot, without cloud.

### Software

| Repo | Contents |
|---|---|
| [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard) | Brain software for the Jetson with the browser dashboard, bring-up, firmware, test suite, build guides and parts list |
| [Momo-Studio](https://github.com/Cap-capon/Momo-Studio) | Digital twin: Momo as a MuJoCo model, browser studio, walking-policy training |
| [Momo-Spine](https://github.com/Cap-capon/Momo-Spine) | Spinal cord on the Raspberry Pi: walking, balance, reflexes, link to the Jetson |
| [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) | Print files: STL, Bambu Studio projects and STEP files |

The print files are also on MakerWorld (link follows).

### Videos

<p align="center">
  <a href="https://youtu.be/IfxdehQvkIY"><img src="bilder/video_laufen_lernen.jpg" alt="Video: My robot learns to walk in Unreal Engine first" width="70%"></a>
</p>
<p align="center">
  <a href="https://youtube.com/shorts/BzE-x8MvPJA"><img src="bilder/short_fusion.jpg" alt="Short: From sketch to real robot" width="22%"></a>
  <a href="https://youtube.com/shorts/3jip40DY8Pk"><img src="bilder/short_hinfallen.jpg" alt="Short: Falling doesn't count in Unreal Engine" width="22%"></a>
  <a href="https://youtube.com/shorts/EisUNX_PUuY"><img src="bilder/short_arme.jpg" alt="Short: My robot thinks he has no arms" width="22%"></a>
</p>

Building and training: [BRAINCRAFT X](https://www.youtube.com/@BRAINCRAFT-X). Momo's own channel: [Momo-Robot](https://www.youtube.com/@Momo-Robot).

### Status

Momo is a work in progress, not a finished kit.

- Fully assembled: legs, body, neck, head with face, camera and microphones, antennas, two arms with grippers.
- Running: brain software with dashboard (listening, speaking, vision, memory), face, spine.
- Walking: Momo's own walking policy is trained in the digital twin (repo [Momo-Studio](https://github.com/Cap-capon/Momo-Studio)). Momo does not walk on the real robot yet; the joints are being calibrated.
- Grasping: mechanics done, software to follow.
- Studio and training are under active development; the repositories are regenerated from the project.

### Why it is built this way, and where it is weak

The battery is the weakest part of Momo. The first plan had two packs in the belly with 97 Wh together. What fits now is a single
3S pack with three Molicel M65A cells, about 70 Wh, right behind the front. There is no room for anything better in there. A fourth
cell in series is out because the servos only take 12.6 V. The runtime is a calculation from October, between one and two hours
depending on how much he moves. It has not been measured yet, and neither has the voltage drop when all leg servos pull at once.
To swap the pack you unscrew the front. There is no battery door, because doors open when a robot falls over.

The e-stop cuts everything, including the Jetson. Cutting only the motors would be nicer, but the relay and the extra wiring did not
fit. Shut the Jetson down first if you can.

Momo weighs about 4.7 kg, the original 2.1 kg. The 12 V servos are stronger (30 instead of 19.5 kg·cm by the datasheet), which does
not make up for all of it. The original walking policy was trained for a much lighter robot, so Momo needs his own.

Head and neck with their cables come to 1.3 kg, and the first neck bracket broke. Version 5 is thicker and leaves more room for the
cables. The holders for the electronics are PETG-GF and not PETG-CF, because carbon fibre conducts.

The Jetson started as an Orin Nano with 8 GB. Speech, vision and a language model at the same time were too much for that, so it is
an Orin NX with 16 GB now. Walking runs on a separate Raspberry Pi, so a crash of the AI never reaches the legs.

### Architecture

- **Brain** (repo [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard), Jetson Orin NX 16 GB): speech recognition (whisper.cpp), language model (llama.cpp), voice, face and
  voice recognition, wake word “Momo”, memory as a small wiki, everyday functions (alarms, reminders, weather, music), games,
  gamepad control, dashboard on port 8080. Optionally Momo may ask your own large language model on the network (can be switched off).
- **Spinal cord** (Raspberry Pi Zero 2 W, UART to the Jetson): walking policy, IMU (BNO055), foot switches, battery current (INA226).
  Walking and reflexes never depend on the AI. Software in the repo [Momo-Spine](https://github.com/Cap-capon/Momo-Spine).
- **Face**: ELECROW CrowPanel Advance 5.0 with 49 basic expressions; firmware binary in `gesicht_firmware/` in the Momo-Dashboard repo.
- **Front sensors**: ESP32-S3 with VL53L5CX, 4 × VL53L1X and ultrasound (`esp32_front/` in the Momo-Dashboard repo).
- **Power**: 3S Li-ion pack (Molicel 21700) with BMS, 15 A main fuse, INA226 current sensor, e-stop as an XT60 bridge in the back
  (disconnects the whole robot from the battery), main switch, solder tree with gold connectors, separately fused branches.

### New compared to the original

- **Arms**: 5 servos per arm (3 × STS3215 12 V, 2 × STS3032 at 5 V from a step-down in the forearm), shoulder supported in a yoke,
  cables routed inside, gripper with ball-bearing finger and TPU pads.
- **Head**: cube head with a 5″ touch display as face, 105° USB camera, ReSpeaker Lite (2 mics), 2 × 40 mm speakers in separate
  chambers, 2 antennas on STS3032.
- **Body**: wider belly shell with main switch, battery in the front, backpack and back cover for the Jetson, electronics carriers.
- **Neck**: reinforced neck bracket for heads over 1 kg, cable channel to the head.
- **Safety**: e-stop in the back, current measurement, separate fuses per branch.

### Main hardware

20 × Feetech STS3215 12 V, 6 × Feetech STS3032, 2 × Waveshare Bus Servo Adapter (A), NVIDIA Jetson Orin NX 16 GB on the Orin Nano
Super Developer Kit carrier (Orin Nano 8 GB works, memory gets tight), Raspberry Pi Zero 2 W, BNO055, ELECROW CrowPanel Advance 5.0,
ReSpeaker Lite, 105° USB camera, 2 × 40 mm speakers, 3S Li-ion pack (Molicel INR21700-M65A) with 40 A BMS, fuses 15 A / 5 A / 3 A,
Mini560 5 V step-downs, bearings 6804ZZ, 6805ZZ, 6802ZZ, 623ZZ, 6701ZZ. Full list with quantities, shop links and prices:
[`anleitung/Momo_Teileliste_DE-EN.pdf`](anleitung/) (also CSV). Printed in PETG-GF, PETG-CF, PETG and TPU on a Bambu Lab P1S.

### Documentation

Folder [`anleitung/`](anleitung/): 
Assembly guide in English and German (38 steps with CAD images, screws, inserts, tools and connections per step, checks before the
first power-on). The full build and wiring book is German only; its wiring plan is that of the first Momo and meant as an example.

### Contribute

Found a bug, a part that does not fit or a step in the guide nobody understands? Open an issue in the matching repo. Pull requests are
welcome too, and some things can be tried without a robot. Where we could use help most: the battery, and walking on the real robot.
How it works is in [`CONTRIBUTING.md`](CONTRIBUTING.md).

### Privacy

Memory, faces, voice prints and logs stay on the robot (`/opt/momo/…`) and do not belong in this repository. Momo only remembers
things about people with their consent, and nothing at all in guest mode. The test suite uses made-up names.

### Safety

Only run the Li-ion pack with BMS and fuse, charge supervised in a LiPo bag. First tests on a current-limited bench supply with the
robot suspended. Never make walking or reflexes depend on the AI; nothing in this software may bypass the e-stop.

### Credits and license

Based on [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) and
[Open_Duck_Playground](https://github.com/apirrone/Open_Duck_Playground) by Antoine Pirrone, Apache License 2.0.
Momo software, parts and documentation: Apache License 2.0 (`LICENSE`). Third-party files and their licenses: `NOTICE`. Designed by Steffen Huntscha (Koreva eG, Magdeburg, Germany), printed by elbe3D.
