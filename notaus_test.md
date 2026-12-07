# Not-Aus und Hauptschalter: Messablauf (kein Code)

Multimeter auf Gleichspannung, 20-V-Bereich. Schwarze Messspitze an WAGO Masse. Akku voll, Werkstatt-XT60 ohne Netzteil.

| Schritt | Handlung | Messen an | Soll | Wenn nicht |
|---|---|---|---|---|
| 1 | Brückenstecker gezogen, Hauptschalter AUS | INA226 IN+ (Karte S2) | Akkuspannung 10,5–12,6 V | 0 V: BMS P+ oder Hauptsicherung offen |
| 2 | wie 1 | Not-Aus-Buchse XT60H-F, Plus-Kontakt (S4) | Akkuspannung auf der Akkuseite, 0 V auf der Relaisseite | beidseitig Spannung: Buchse falsch verdrahtet, Brücke nicht in der Plus-Leitung |
| 3 | wie 1 | Relais Klemme 30 | 0 V | Spannung: Not-Aus überbrückt |
| 4 | Brücke stecken, Hauptschalter AUS | Relais 30 | Akkuspannung | 0 V: Brücke/Kontakt |
| 5 | wie 4 | Relais 87 | 0 V (Relais nicht angezogen) | Spannung: Relais klebt oder 30/87 vertauscht |
| 6 | Hauptschalter EIN | Relais 86 | Akkuspannung, Klickgeräusch | 0 V: Spulensicherung 1 A oder Schalter; kein Klick: 85 nicht an Masse |
| 7 | wie 6 | Relais 87, WAGO Plus | Akkuspannung | 0 V: Relaiskontakt 30/87 |
| 8 | wie 6 | D36V50F5 VOUT (S9) | 5,0 V ±0,1 | nichts: F5 VIN/GND vertauscht (Wandler hat Verpolschutz, bleibt aus) |
| 9 | wie 6 | D36V50F6 VOUT (S10) | 6,0 V ±0,1 | wie 8 |
| 10 | wie 6 | Bus-Adapter Beine Klemme + | 12 V | 0 V: Zweigsicherung |
| 11 | **Brücke im Betrieb ziehen** | Relais 87 | fällt sofort auf 0 V, alle Servos kraftlos, Jetson aus | bleibt an: Not-Aus wirkt nicht, NICHT weiterbauen |
| 12 | Brücke stecken, Schalter AUS | Relais 87 | 0 V | Spannung: Schalter schaltet nicht die Spule |
| 13 | Werkstatt-XT60H-M, nichts angeschlossen | Plus-Kontakt (S3) | Akkuspannung, auch bei gezogener Brücke | 0 V: Abzweig sitzt hinter dem Not-Aus, muss vor |
| 14 | Ladegerät am Werkstatt-XT60, Modus LiIon 3S CHARGE | Ladegerät-Anzeige | Strom fließt, Spannung steigt bis 12,6 V | kein Strom: Polung der Buchse (XT60 ist mechanisch kodiert, dann ist die Buchse falsch gelötet) |

Danach das Protokoll in `06_dev_handoff/09_Tests_Abnahme.md` eintragen: Datum, Akkuspannung, alle 14 Werte.
