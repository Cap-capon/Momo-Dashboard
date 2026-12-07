// Momo Front-Sensorik auf dem Waveshare ESP32-S3-Zero (Arduino-Core, Board "ESP32S3 Dev Module", USB CDC On Boot: Enabled).
// Prüft/liefert: VL53L5CX (Mitte), 4 × VL53L1X (Seite links/rechts, Kante links/rechts), RCWL-1601 Ultraschall.
// Verkabelung (Karten D9–D14, 12_Anschlussplan Abschnitt 7):
//   3V3 → VIN aller ToF, Vcc Ultraschall      GND → alle GND
//   GP8 SDA, GP9 SCL → VL53L5CX + VL53L1X-Kette (STEMMA QT)
//   GP4 XSHUT Seite links · GP5 XSHUT Seite rechts · GP6 XSHUT Kante links · GP7 XSHUT Kante rechts · GP10 LPn VL53L5CX
//   GP11 TRIG, GP12 ECHO (Ultraschall, 3,3-V-Pegel)      GP13 STOP, Open-Drain, aktiv low → Pi Pin 11 (GPIO 17)
// Ausgabe: eine JSON-Zeile je 100 ms über USB-Seriell (115200), z. B.
//   {"t":12345,"links":812,"rechts":790,"kl":120,"kr":118,"mitte":[..16 Werte..],"us":45.2,"stop":0}
// Alle ToF melden sich ab Werk auf 0x29: beim Start werden sie nacheinander geweckt und umadressiert (0x30–0x33, 0x34).
// Bibliotheken (Arduino Library Manager): "VL53L1X" (Pololu), "VL53L5CX" (SparkFun oder STM32duino VL53L5CX).
#include <Wire.h>
#include <VL53L1X.h>
#include <SparkFun_VL53L5CX_Library.h>

const int SDA_PIN = 8, SCL_PIN = 9;
const int XSHUT[4] = {4, 5, 6, 7};            // Seite links, Seite rechts, Kante links, Kante rechts
const uint8_t ADR1X[4] = {0x30, 0x31, 0x32, 0x33};
const int LPN_5CX = 10, ADR5CX = 0x34;
const int TRIG = 11, ECHO = 12, STOP_PIN = 13;
const int STOP_MM = 150;                       // Hindernis näher als 15 cm → STOP

VL53L1X tof[4];
SparkFun_VL53L5CX tof5;
VL53L5CX_ResultsData daten5;
bool ok1x[4] = {false, false, false, false}, ok5 = false;

void stopSetzen(bool aktiv) {
  // Open-Drain: aktiv = Pin als Ausgang low, sonst hochohmig (Pull-up sitzt am Pi)
  if (aktiv) { pinMode(STOP_PIN, OUTPUT); digitalWrite(STOP_PIN, LOW); }
  else pinMode(STOP_PIN, INPUT);
}

float ultraschallCm() {
  digitalWrite(TRIG, LOW); delayMicroseconds(2);
  digitalWrite(TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(TRIG, LOW);
  unsigned long t = pulseIn(ECHO, HIGH, 30000);
  return t == 0 ? -1 : t / 58.0;
}

void setup() {
  Serial.begin(115200);
  stopSetzen(false);
  pinMode(TRIG, OUTPUT); pinMode(ECHO, INPUT);
  for (int i = 0; i < 4; i++) { pinMode(XSHUT[i], OUTPUT); digitalWrite(XSHUT[i], LOW); }
  pinMode(LPN_5CX, OUTPUT); digitalWrite(LPN_5CX, LOW);
  Wire.begin(SDA_PIN, SCL_PIN); Wire.setClock(400000);
  delay(50);
  for (int i = 0; i < 4; i++) {                // einen nach dem anderen wecken und umadressieren
    digitalWrite(XSHUT[i], HIGH); delay(10);
    tof[i].setTimeout(200);
    if (tof[i].init()) {
      tof[i].setAddress(ADR1X[i]);
      tof[i].setDistanceMode(VL53L1X::Medium);
      tof[i].setMeasurementTimingBudget(50000);
      tof[i].startContinuous(50);
      ok1x[i] = true;
    }
    Serial.printf("{\"init\":\"vl53l1x_%d\",\"ok\":%d,\"adr\":\"0x%02X\"}\n", i, ok1x[i], ADR1X[i]);
  }
  digitalWrite(LPN_5CX, HIGH); delay(10);
  if (tof5.begin()) {                          // begin() auf 0x29, dann umadressieren
    tof5.setAddress(ADR5CX);
    tof5.setResolution(4 * 4);
    tof5.setRangingFrequency(10);
    tof5.startRanging();
    ok5 = true;
  }
  Serial.printf("{\"init\":\"vl53l5cx\",\"ok\":%d,\"adr\":\"0x%02X\"}\n", ok5, ADR5CX);
}

void loop() {
  int d[4];
  for (int i = 0; i < 4; i++) d[i] = ok1x[i] ? (int)tof[i].read() : -1;
  int minMitte = -1;
  if (ok5 && tof5.isDataReady() && tof5.getRangingData(&daten5)) {
    minMitte = 9999;
    for (int k = 0; k < 16; k++) if (daten5.distance_mm[k] > 0 && daten5.distance_mm[k] < minMitte) minMitte = daten5.distance_mm[k];
  }
  float us = ultraschallCm();
  bool stop = false;
  for (int i = 0; i < 4; i++) if (d[i] > 0 && d[i] < STOP_MM) stop = true;
  if (minMitte > 0 && minMitte < STOP_MM) stop = true;
  if (us > 0 && us * 10 < STOP_MM) stop = true;
  stopSetzen(stop);
  Serial.printf("{\"t\":%lu,\"links\":%d,\"rechts\":%d,\"kl\":%d,\"kr\":%d,\"mitte_min\":%d,\"us_cm\":%.1f,\"stop\":%d}\n",
                millis(), d[0], d[1], d[2], d[3], minMitte, us, stop);
  delay(100);
}
