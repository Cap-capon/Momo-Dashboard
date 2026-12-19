# Not-Aus und Hauptschalter: Messablauf (kein Code)

Multimeter auf Gleichspannung, 20-V-Bereich. Schwarze Messspitze am Masse-Stamm (Lötbaum). Akku voll, Werkstatt-XT60 ohne Netzteil.

| Schritt | Handlung | Messen an | Soll | Wenn nicht |
|---|---|---|---|---|
| 1 | Brückenstecker gezogen, Hauptschalter AUS | INA226 IN+ (Karte S2) | Akkuspannung 10,5–12,6 V | 0 V: BMS P+ oder Hauptsicherung offen |
| 2 | wie 1 | Not-Aus-Buchse XT60H-F, Plus-Kontakt (S4) | Akkuspannung auf der Akkuseite, 0 V auf der Schalterseite | beidseitig Spannung: Buchse falsch verdrahtet, Brücke nicht in der Plus-Leitung |
| 3 | wie 1 | Hauptschalter Litze 1 (S5) | 0 V | Spannung: Not-Aus überbrückt |
| 4 | Brücke stecken, Hauptschalter AUS | Hauptschalter Litze 1 (S5) | Akkuspannung | 0 V: Brücke/Kontakt |
| 5 | wie 4 | Hauptschalter Litze 2 (S6) | 0 V | Spannung: Schalter trennt nicht oder ist überbrückt |
| 6 | Hauptschalter EIN | Hauptschalter Litze 2 (S6) | Akkuspannung | 0 V: Schalter oder Lötstelle an der Litze |
| 7 | wie 6 | Plus-Stamm (Lötbaum) | Akkuspannung | 0 V: Goldstecker oder Lötstelle S6 |
| 8 | wie 6 | Mini560 für den Pi, Ausgang (S13) | 5,0 V ±0,1 | nicht anschließen: Eingang und Ausgang prüfen |
| 9 | wie 6 | Mini560 in jedem Unterarm, Ausgang | 5,0 V ±0,1 | wie 8 |
| 10 | wie 6 | Bus-Adapter Beine Klemme + | 12 V | 0 V: Zweigsicherung |
| 11 | **Brücke im Betrieb ziehen** | Plus-Stamm (Lötbaum) | fällt sofort auf 0 V, alle Servos kraftlos, Jetson aus | bleibt an: Not-Aus wirkt nicht, NICHT weiterbauen |
| 12 | Brücke stecken, Schalter AUS | Plus-Stamm (Lötbaum) | 0 V | Spannung: Schalter trennt nicht |
| 13 | Werkstatt-XT60H-M, nichts angeschlossen | Plus-Kontakt (S3) | Akkuspannung, auch bei gezogener Brücke | 0 V: Abzweig sitzt hinter dem Not-Aus, muss vor |
| 14 | Ladegerät am Werkstatt-XT60, Modus LiIon 3S CHARGE | Ladegerät-Anzeige | Strom fließt, Spannung steigt bis 12,6 V | kein Strom: Polung der Buchse (XT60 ist mechanisch kodiert, dann ist die Buchse falsch gelötet) |

Danach das Protokoll in `06_dev_handoff/09_Tests_Abnahme.md` eintragen: Datum, Akkuspannung, alle 14 Werte.
