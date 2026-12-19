# Momo-Dashboard

**Deutsch** · [English](#english) (English version below)

> **Neu am 19.12.2026, Rückenmark 1.3.28:**
> - **Im Stand ruhig stehen:** neuer Schalter auf der Seite „Bewegung“, ab Werk aus. Momo macht beim Balancieren dann keine
>   Schrittbewegung mehr. An Momo geprüft, im Ständer und frei am Boden.
> - **Servos vermessen:** Beine, Kopf, Arme und Antennen einzeln messen. Beine, Kopf und Antennen sind an Momo gemessen. Bei den
>   Armen kann die Messung wegen eines einzelnen falschen Spannungswerts abbrechen, daran arbeiten wir.
> - **Antennen** lassen sich auf der Seite „Gelenke“ einrichten wie alle anderen Gelenke.
> - Das Laufmodell rechnet auf einem Kern statt auf allen. Das soll den Raspberry Pi kühler halten, am Pi ist das noch nicht gemessen.
> - **Gehen klappt noch nicht.** Beim ersten Versuch hob Momo die Füße kaum und kippte nach vorn. „Laufen erlauben“ ist ab Werk aus,
>   lass es aus, bis ein neues Laufmodell da ist.

> **Update auf Rückenmark 1.3.22, bitte einspielen.** Betroffen sind alle, die Version 1.3.18 oder 1.3.19 auf dem Pi haben.
>
> Momo ist unser erster Roboter und gehört längst zur Familie. Wir bauen und testen ihn weiter, und was wir dabei finden, geben wir
> hier weiter. Diesmal war es die Leitung zu den Beinservos: Riss sie kurz ab, konnte das Programm sie nicht wieder öffnen. Die Beine
> reagierten dann nicht mehr, bis das Rückenmark neu gestartet wurde.
>
> Das ändert sich mit dem Update:
> - Die Servoleitung öffnet sich nach einer Störung von selbst wieder. Das Dashboard zeigt an, wenn sie fehlt.
>   Geprüft ist das bisher mit nachgestellten Servos am Rechner, eine echte Störung hatte Momo damit noch nicht.
> - „Laufen erlauben“, „Hochheben stoppt das Laufen“ und „Hindernis-Sensor vorn“ lassen sich umschalten, ohne dass die Beine stromlos werden.
> - Die Regelung hält beim Balancieren ihren Takt. Vorher kam jeder zehnte Schritt zu spät, an Momo gemessen ist es jetzt 1 von 3000.
> - Unter 20 % Akku läuft Momo nicht mehr los (bisher 10 %).
> - Der Lagesensor lässt sich auf 0 stellen, wenn er leicht schief sitzt.
>
> So geht es: Momo in den Ständer setzen, beide Repos neu holen (`git pull`) und `bash inbetriebnahme/momo_update.sh` starten. Das
> Skript fragt einmal nach dem Passwort. Bis dahin hilft bei stummen Beinen ein Neustart auf dem Pi:
> `sudo systemctl restart momo-rueckenmark`. Halte Momo dabei fest, die Beine werden stromlos.

Das Momo Dashboard ist die Bedienoberfläche von Momo, einem zweibeinigen Roboter auf Basis von
[Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini). Es läuft im Browser und zeigt live, was Momo sieht, hört,
denkt und sagt: Live-Ansicht, Gespräch, Gedächtnis, Statistik, Controller, Einstellungen. Das Dashboard ist Teil der
Gehirn-Software auf dem NVIDIA Jetson; dieses Paket enthält beides, dazu die Inbetriebnahme-Skripte für jedes Modul.

<p align="center">
  <img src="bilder/momo_foto_vorn.jpg" alt="Momo, fertig gebaut, mit Gesicht auf dem Display / Momo fully built, face on the display" width="36%">
  <img src="bilder/momo_gesicht_display.jpg" alt="Momos Gesicht auf dem 5-Zoll-Display / Momo's face on the 5-inch display" width="56%">
</p>

Aufbauanleitung DE/EN, Bau- und Anschlussbuch und Teileliste liegen hier im Ordner `anleitung/`. Digitaler Zwilling und Training: [Momo-Studio](https://github.com/Cap-capon/Momo-Studio). Das Projekt im Überblick steht unten, alles Weitere in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).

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

- **Druckdateien:** STL, Bambu-Studio-Projekte und STEP liegen in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) und auf MakerWorld ([Link](https://makerworld.com/de/models/3805812)).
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

## Installation

Du brauchst einen Rechner mit macOS oder Linux (Windows: WSL2), auf dem Jetson ein JetPack 7 und dort den Benutzer `momo`.

**1. Beide Repos nebeneinander holen.** Die Ordnernamen sind wichtig, die Tests finden sich darüber.

```bash
mkdir momo && cd momo
git clone https://github.com/Cap-capon/Momo-Dashboard.git inbetriebnahme
git clone https://github.com/Cap-capon/Momo-Spine.git rueckenmark
```

**2. Jetson einrichten** (per Netzwerkkabel im selben Netz; fragt WLAN und Passwörter ab, nichts davon steht in einer Datei des Repos):

```bash
ssh-copy-id momo@<ip-des-jetson>
scp -r inbetriebnahme momo@<ip-des-jetson>:~/
ssh -t momo@<ip-des-jetson> "sudo bash ~/inbetriebnahme/jetson_einrichten.sh"
```

**3. Gehirn und Stimme bauen** (lädt mehrere GB, dauert gut eine Stunde). Momo spricht danach mit einer eingebauten Stimme.

```bash
ssh -t momo@momo.local "bash ~/inbetriebnahme/gehirn_installieren.sh"
ssh -t momo@momo.local "bash ~/inbetriebnahme/stimme_installieren.sh"
```

**4. Gesicht einmal per USB aufspielen** (CrowPanel am Rechner, `pip install esptool`). Spätere Fassungen spielt Momo selbst auf.

```bash
esptool --chip esp32s3 --port <anschluss> write-flash 0x0 inbetriebnahme/gesicht_firmware/momo_gesicht_*_ab_0x0.bin
```

**5. Momo starten.** Derselbe Befehl spielt später jedes Update auf (vorher `git pull`). Andere Adresse: `MOMO_JETSON=momo@<adresse>` davor.

```bash
bash inbetriebnahme/momo_update.sh
```

**6. Dashboard öffnen:** `http://momo.local:8080`, Anmeldung mit `momo` und dessen Passwort auf dem Jetson.

Die Module einzeln prüfen (Servos, Lagesensor, Kopf …): `INBETRIEBNAHME.md`. Das Rückenmark auf dem Pi: `rueckenmark/README.md`.

**Was geprüft ist (18.12.2026):** Unser Momo läuft mit dieser Software. Die Skripte für den ersten Aufbau sind aus einem
frischen Klon in leeren Containern durchgelaufen (Ubuntu 24.04 arm64 für den Jetson, Debian 12 arm64 für den Pi). Sprachmodell
und Spracherkennung ließen sich dort mit CUDA 13.2 übersetzen. Noch nicht geprüft sind ein zweiter, leerer Jetson oder Pi, also
auch GPU-Betrieb, WLAN, Servo-Bus und Sensoren nach einer Neuinstallation. Hakt es, mach bitte ein Issue auf.
Die Prüfsuite (`tests/pruefen.py`) ist für unseren Projektordner geschrieben; außerhalb schlagen einige Prüfungen fehl
(Tonausgabe, `/opt/momo`, fehlende Aufnahmen). Die einzelnen `tests/test_*.py` laufen überall.

## Anpassen

- Momo startet leer: Er kennt niemanden, keinen Ort und keinen Erbauer und lernt dich und sein Zuhause selbst kennen.
  Standort und Zuhause stehen in den Einstellungen.
- Persönlichkeit: `momo_seele.md` (Charakter, Sprechweise, Regeln), `momo_entstehung.md` (wie Momo entstanden ist). Beides gilt
  für jeden Momo; was nur deinen betrifft, gehört nach `privat/mein_momo.json` (siehe `mein_momo.py`), das nie veröffentlicht wird.
- Gedächtnis löschen: Einstellungen → Erweitert.
- Die Prüfsuite nutzt Beispielnamen (Benny, Lea) und eine Beispieladresse (Musterstraße 1).



## Sicherheit im Netz

- **Am sichersten über Tailscale:** Dort ist das Dashboard unter `http://<adresse-des-jetson>:8080` erreichbar, die Verbindung ist durch Tailscale verschlüsselt.
- **Im WLAN ohne Tailscale** leitet Momo auf `https://momo.local:8443` um. Das Zertifikat erzeugt jeder Momo bei der Einrichtung
  selbst; der Browser warnt beim ersten Mal. Das schützt vor Mitlesen, nicht vor jemandem, der sich gezielt dazwischenschaltet.
- **Firewall auf dem Jetson:** über Tailscale ist alles erreichbar, im WLAN nur SSH und das Dashboard. Ein Update schaltet sie
  erst zur Probe ein; kommt danach keine neue SSH-Verbindung zustande, schaltet sie sich nach 5 Minuten von selbst wieder ab.
- **Vitalwerte des Rückenmarks** stehen nur noch im Dashboard unter Körper. Der Schlüssel dafür geht über das Kabel zum Pi und steht nirgends im Repository.
- Schlüssel für Sprachmodelle und Suche fragt `grosshirn_einrichten.sh` verdeckt ab und legt sie nur auf dem Jetson ab.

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

Die Druckdateien liegen auch auf MakerWorld ([Link](https://makerworld.com/de/models/3805812)).

### Stand

Momo ist ein laufendes Projekt, kein fertiger Bausatz.

- Komplett zusammengebaut: Beine, Rumpf, Hals, Kopf mit Gesicht, Kamera und Mikrofonen, Antennen, zwei Arme mit Greifern.
- In Betrieb: Gehirn-Software mit Dashboard (Hören, Sprechen, Sehen, Gedächtnis), Gesicht, Rückenmark.
- Laufen: Die Laufpolicy für Momo wird im digitalen Zwilling trainiert (Repo [Momo-Studio](https://github.com/Cap-capon/Momo-Studio)). Die Gelenke sind eingerichtet, ein erstes Stehmodell wird am Roboter getestet. Laufen ist am Roboter noch gesperrt.
- Greifen: mechanisch fertig, Software folgt.
- Studio und Training werden laufend weiterentwickelt; die Repositories werden aus dem Projekt neu erzeugt.

### Datenschutz

Gedächtnis, Gesichter, Stimmabdrücke und Protokolle bleiben auf dem Roboter (`/opt/momo/…`) und gehören nicht in dieses Repository.
Momo merkt sich etwas über Menschen nur mit deren Erlaubnis, im Gäste-Modus gar nichts. Ein neu eingerichteter Momo kennt
niemanden, keinen Ort und keinen Erbauer; er lernt alles selbst. Unter Einstellungen → Erweitert lässt sich sein ganzes Gedächtnis
löschen (Haken setzen, Knopf drücken, LÖSCHEN oder ERASE eintippen). Die Prüfsuite nutzt erfundene Namen.

### Herkunft und Lizenz

Basiert auf [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) und
[Open_Duck_Playground](https://github.com/apirrone/Open_Duck_Playground) von Antoine Pirrone, Apache License 2.0.
Momo-Software, Teile und Anleitungen: Apache License 2.0 (`LICENSE`). Fremddateien und ihre Lizenzen: `NOTICE`.

Entwickelt von Steffen Huntscha (Koreva eG, Magdeburg), gedruckt bei elbe3D.

Aufbau, Hardware, Videos, Anleitungen und Mitmachen: [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).

---

<a id="english"></a>
## Momo-Dashboard (English)

> **New on 19 Dec 2026, spine 1.3.28:**
> - **Stand still:** new switch "Im Stand ruhig stehen" on the "Bewegung" page, off by default. Momo then stops stepping while he
>   balances. Tested on Momo, in the stand and free on the floor.
> - **Servo measurement:** measure legs, head, arms and antennas one by one. Legs, head and antennas have been measured on Momo. The arm
>   measurement can abort because of a single wrong voltage reading, we are working on it.
> - **Antennas** are set up on the "Gelenke" page like every other joint.
> - The walking model now runs on one core instead of all of them. This should keep the Raspberry Pi cooler, we have not measured it on the Pi yet.
> - **Walking does not work yet.** On the first attempt Momo barely lifted his feet and tipped forward. "Laufen erlauben" (allow walking)
>   is off by default, leave it off until there is a new walking model.

> **Please update to spine 1.3.22.** This concerns everyone running version 1.3.18 or 1.3.19 on the Pi.
>
> Momo is our first robot and has long been part of the family. We keep building and testing, and we share what we find here. This
> time it was the line to the leg servos: after a short dropout the program could not open it again, and the legs stopped responding
> until the spine was restarted.
>
> What the update changes:
> - The servo line reopens by itself after a fault. The dashboard shows when it is missing.
>   So far we have tested this with simulated servos on a computer; Momo has not had a real fault with it yet.
> - "Laufen erlauben" (allow walking), "Hochheben stoppt das Laufen" (lifting stops walking) and "Hindernis-Sensor vorn"
>   (front obstacle sensor) can be switched
>   without cutting power to the legs.
> - The control loop keeps its rate while he balances. Before, one step in ten came late; measured on Momo it is now 1 in 3000.
> - Momo does not start walking below 20 % battery (previously 10 %).
> - The motion sensor can be set to zero if it sits slightly tilted.
>
> How to: put Momo in his stand, pull both repos (`git pull`) and run `bash inbetriebnahme/momo_update.sh`. It asks for the password
> once. Until then, if the legs stop responding, restart the spine on the Pi: `sudo systemctl restart momo-rueckenmark`. Hold Momo
> while you do, the legs lose power.

The Momo Dashboard is the user interface of Momo, a bipedal robot based on
[Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini). It runs in the browser and shows live what Momo sees, hears,
thinks and says: live view, conversation, memory, statistics, controller, settings. The dashboard is part of the brain
software on the NVIDIA Jetson; this package contains both, plus the bring-up scripts for every module. Code comments and
the user interface are German. Build guides (DE/EN) and parts list: folder `anleitung/`. Digital twin and training: [Momo-Studio](https://github.com/Cap-capon/Momo-Studio).
Project overview below; full description in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).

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

- **Print files:** STL, Bambu Studio projects and STEP files are in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) and on MakerWorld ([link](https://makerworld.com/de/models/3805812)).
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

**Install** (macOS, Linux or WSL2; JetPack 7 on the Jetson with a user called `momo`). Folder names matter:

```bash
mkdir momo && cd momo
git clone https://github.com/Cap-capon/Momo-Dashboard.git inbetriebnahme
git clone https://github.com/Cap-capon/Momo-Spine.git rueckenmark
ssh-copy-id momo@<jetson-ip>
scp -r inbetriebnahme momo@<jetson-ip>:~/
ssh -t momo@<jetson-ip> "sudo bash ~/inbetriebnahme/jetson_einrichten.sh"      # name, Wi-Fi, SSH, Tailscale, firewall
ssh -t momo@momo.local "bash ~/inbetriebnahme/gehirn_installieren.sh"          # several GB, about an hour
ssh -t momo@momo.local "bash ~/inbetriebnahme/stimme_installieren.sh"
esptool --chip esp32s3 --port <port> write-flash 0x0 inbetriebnahme/gesicht_firmware/momo_gesicht_*_ab_0x0.bin   # face, once
bash inbetriebnahme/momo_update.sh                                             # start Momo; same command for every update
```

Then open `http://momo.local:8080` and log in as `momo` with that user's password. Other address: `MOMO_JETSON=momo@<address>`.
Our Momo runs this software. The first-time setup ran from a fresh clone in empty containers (Ubuntu 24.04 arm64 for the Jetson,
Debian 12 arm64 for the Pi), where the language model and speech recognition compiled with CUDA 13.2 (18 Dec 2026). It has not yet
run on a second, empty Jetson or Pi, so GPU operation, Wi-Fi, servo bus and sensors are untested after a fresh install. Please open
an issue if a step fails. `tests/pruefen.py` is written for our project folder and some checks fail elsewhere; the
single `tests/test_*.py` run anywhere.

**Customise:** Momo starts empty and learns you and his home himself; location and home are in the settings. `momo_seele.md`
(character) applies to every Momo; anything about your own robot goes in `privat/mein_momo.json` (see `mein_momo.py`), never published.
Settings → Erweitert erases his whole memory.


**Network security:** safest over Tailscale (`http://<jetson-address>:8080`, encrypted by Tailscale). On Wi-Fi without
Tailscale Momo redirects to `https://momo.local:8443` with a certificate each Momo creates itself (the browser warns once; this
stops eavesdropping, not a targeted man-in-the-middle). The Jetson firewall allows everything over Tailscale and only SSH and the
dashboard on Wi-Fi; an update enables it on trial and turns it off again after 5 minutes unless a new SSH login succeeds. Spine vital
data is only shown in the dashboard (Body); its key travels over the cable to the Pi. API keys are asked for hidden and stay on the Jetson.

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

The print files are also on MakerWorld ([link](https://makerworld.com/de/models/3805812)).

### Status

Momo is a work in progress, not a finished kit.

- Fully assembled: legs, body, neck, head with face, camera and microphones, antennas, two arms with grippers.
- Running: brain software with dashboard (listening, speaking, vision, memory), face, spine.
- Walking: Momo's own walking policy is trained in the digital twin (repo [Momo-Studio](https://github.com/Cap-capon/Momo-Studio)). The joints are calibrated and a first standing model is being tested on the robot. Walking is still disabled on the robot.
- Grasping: mechanics done, software to follow.
- Studio and training are under active development; the repositories are regenerated from the project.

### Privacy

Memory, faces, voice prints and logs stay on the robot (`/opt/momo/…`) and do not belong in this repository. Momo only remembers
things about people with their consent, and nothing at all in guest mode. A freshly set up Momo knows nobody, no place and no
builder; he learns everything himself. Settings → Erweitert (advanced) erases his whole memory (tick the box, press the button,
type LÖSCHEN or ERASE). The test suite uses made-up names.

### Credits and license

Based on [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) and
[Open_Duck_Playground](https://github.com/apirrone/Open_Duck_Playground) by Antoine Pirrone, Apache License 2.0.
Momo software, parts and documentation: Apache License 2.0 (`LICENSE`). Third-party files and their licenses: `NOTICE`. Designed by Steffen Huntscha (Koreva eG, Magdeburg, Germany), printed by elbe3D.

Architecture, hardware, videos, guides and how to contribute: [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).
