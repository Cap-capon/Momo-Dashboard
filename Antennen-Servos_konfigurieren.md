# Antennen-Servos konfigurieren – Schritt für Schritt (idiotensicher)

Ziel: Die zwei Feetech **STS3032** (Antennen) bekommen feste IDs, damit sie am Bus unterscheidbar sind.
- **Antenne links  → ID 40** (Name `antenne_l`)
- **Antenne rechts → ID 41** (Name `antenne_r`)

Beide hängen am Ende an **einem** Bus (ein Bus-Adapter, zwei Buchsen = parallel). Zum **ID-Setzen** aber immer nur **einen** Servo anstecken, sonst haben beide Werks-ID 1 und sind nicht auseinanderzuhalten.

Material: Bus Servo Adapter (A), USB-C-Datenkabel, Labornetzteil (5 V), die zwei STS3032, Mac. Skripte liegen in diesem Ordner.

---

## WICHTIG – nie falsch machen
- **STS3032 = 5 V.** Nie 12 V an die Schraubklemme, solange ein STS3032 dranhängt. 12 V zerstört den Servo sofort.
- **Immer nur EIN Servo**, solange du die ID setzt.
- Netzteil **vor** dem Anstecken auf **5,0 V** stellen und ablesen, nicht raten.

---

## Schritt 1 – Adapter einstellen
1. Die **zwei gelben Jumper** auf **B (USB-SERVO)** stecken, die **untere** Reihe. (Stehen sie auf A/oben, läuft nichts über USB.) Beide gleich.
2. **USB-C-Kabel** in die USB-Buchse des Adapters, anderes Ende an den Mac.
   - *Jetzt zum Konfigurieren: direkt an den Mac. Im fertigen Kopf später an den Hub.*

## Schritt 2 – Strom
3. Netzteil auf **5,0 V**, Strombegrenzung ca. 1 A.
4. **5 V an die grüne Klemme (DC+/DC−)**, auf Polung achten (rot = DC+, schwarz = DC−).
5. Einschalten. Die rote **PWR-LED** am Adapter muss leuchten.

## Schritt 3 – Ersten Servo anstecken
6. **Nur den ersten** Servo in eine **D-V-G**-Buchse. Stecker richtig herum: D-V-G am Kabel = D-V-G auf der Platine.

## Schritt 4 – Port am Mac finden
7. Terminal öffnen, eingeben:
   ```
   ls /dev/cu.*
   ```
   Der Adapter erscheint meist als `/dev/cu.wchusbserial…` oder `/dev/cu.usbserial…`. Diesen Namen merken (unten `PORT`).

## Schritt 5 – ID 40 setzen
8. ```
   cd <projektordner>/09_code/inbetriebnahme
   python3 servo_konfig.py PORT --id 40
   ```
   (Fehlt `pyserial`: einmal `pip3 install pyserial`.)
9. Richtig, wenn am Ende steht: **„alle Werte zurückgelesen = Soll“** und der Servo auf **Mitte 2048** fährt.
10. Servo mit **„40 / antenne_l“** beschriften.

## Schritt 6 – Zweiten Servo auf 41
11. Ersten Servo **abziehen**, **zweiten allein** anstecken.
12. ```
    python3 servo_konfig.py PORT --id 41
    ```
13. Servo mit **„41 / antenne_r“** beschriften.

## Schritt 7 – Beide zusammen prüfen
14. Jetzt **beide** in die zwei Buchsen (ein Bus).
15. ```
    python3 servo_ping.py PORT
    ```
    Es müssen **40 und 41** antworten. Keine doppelte ID.

Fertig. Nur lesen ohne Schreiben geht mit `python3 servo_konfig.py PORT --id 40 --zeigen`.

---

## Wenn etwas nicht geht
- **`ls /dev/cu.*` zeigt den Adapter nicht:** USB-C ist ein Ladekabel (kein Datenkabel) oder Jumper nicht auf B. Anderes Kabel, Jumper prüfen.
- **Skript findet keinen Servo, PWR-LED leuchtet:** Jumper nicht auf B, Servo-Stecker verdreht, oder der Adapter läuft bei 5 V an der Klemme nicht. Dann der **Ausweg**: 5 V direkt an die Spannungspins (V und G) der Servo-Buchse einspeisen, Schraubklemme leer lassen; der Adapter macht nur noch die Daten über USB. (Offener Punkt O17: bei 5 V am Adapter prüfen.)
- **Zwei gleiche IDs beim Ping:** Du hattest beide gleichzeitig dran, als du die ID gesetzt hast. Einzeln wiederholen.
