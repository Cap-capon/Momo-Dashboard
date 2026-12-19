// crowpanel_test.ino – Inbetriebnahme Gesicht: ELECROW CrowPanel Advance 5.0, HW V1.2/V1.3
//
// Frage: Läuft das Board so, wie Momo es braucht? Display, Helligkeit, Touch, UART1 (J12) zum Jetson.
// Kein Gesicht, keine Robotersoftware. Nur Test.
//
// Quellen (Elecrow-GitHub, Commit b2a9e1f vom 15.10.2026, Repo CrowPanel-Advance-5-HMI-ESP32-S3-AI-Powered-IPS-Touch-Screen-800x480):
//   example/V1.2_and_V1.3/Arduino/lesson-03/BigInch_LVGL/LovyanGFX_Driver.h  → RGB-Pins, Timing 16 MHz, Porches 8/4/8
//   example/V1.2_and_V1.3/Arduino/lesson-03/BigInch_LVGL/BigInch_LVGL.ino   → Hilfscontroller 0x30: 0 = hellste Stufe, 245 = aus, 250 = Touch einschalten
//   Eagle_SCH&PCB/Version 1.3/*.sch → USB-C über CH340K an UART0 (IO43/44), J12 = IO19/IO20 über Multiplexer CH486F (Kanal 1),
//                                      Funktionsschalter K1: SEL1/SEL0, Pull-down 10 k, Schalter an = 1, für J12 braucht es S1 = 0, S0 = 1.
//                                      IO1 = Touch-INT, Touch-Reset hängt am Hilfscontroller STC8H1K28 (P1.7), I2C IO15/IO16.
//
// Bedienung über den seriellen Monitor (USB-C, 115200 Bd, Zeilenende LF):
//   hell <0-100>   Helligkeit in Prozent
//   bild <n>       Testbild 0 Balken, 1 rot, 2 grün, 3 blau, 4 weiß, 5 schwarz, 6 Raster/Rand, 7 Verlauf
//   touch          Touch-Zeichenfläche (Punkte malen, Koordinaten im Monitor)
//   uart           Schleifentest J12: IO19 und IO20 brücken (Kontakt 1 und 2), dann eingeben
//   scan           I2C-Scan
//   info           Board-Daten
// Am Display: Tippen schaltet zum nächsten Testbild (außer in der Touch-Fläche, dort Ecke oben links 2 s halten = zurück).

#define LGFX_USE_V1
#include <Arduino.h>
#include <Wire.h>
#include <LovyanGFX.hpp>
#include <lgfx/v1/platforms/esp32s3/Panel_RGB.hpp>
#include <lgfx/v1/platforms/esp32s3/Bus_RGB.hpp>

static const char *FW = "0.1.0-test";

// ---------- Pins laut Schaltplan V1.3
static const int PIN_SDA = 15, PIN_SCL = 16;   // I2C intern + J13
static const int PIN_TP_INT = 1;               // GT911 INT
static const int PIN_U1_RX = 19, PIN_U1_TX = 20; // J12 Kontakt 1 = IO19 (RX), Kontakt 2 = IO20 (TX)
static const uint32_t U1_BAUD = 921600;        // 05_Schnittstellen_Protokoll.md, Abschnitt 2

static const uint8_t ADR_MCU = 0x30;           // STC8H1K28: Hintergrundlicht, Touch-Reset
static const uint8_t ADR_RTC = 0x51;           // BM8563
static uint8_t adrTouch = 0x5D;                // GT911, bei INT low im Reset 0x5D, sonst 0x14

static const int W = 800, H = 480;

// ---------- Display (Werte aus Elecrow LovyanGFX_Driver.h V1.2/V1.3)
class LGFX : public lgfx::LGFX_Device {
public:
  lgfx::Bus_RGB bus;
  lgfx::Panel_RGB panel;
  LGFX() {
    { auto c = panel.config();
      c.memory_width = W; c.memory_height = H; c.panel_width = W; c.panel_height = H;
      c.offset_x = 0; c.offset_y = 0;
      panel.config(c); }
    { auto c = panel.config_detail(); c.use_psram = 1; panel.config_detail(c); }
    { auto c = bus.config();
      c.panel = &panel;
      c.pin_d0 = GPIO_NUM_21; c.pin_d1 = GPIO_NUM_47; c.pin_d2 = GPIO_NUM_48; c.pin_d3 = GPIO_NUM_45; c.pin_d4 = GPIO_NUM_38;   // B0–B4
      c.pin_d5 = GPIO_NUM_9;  c.pin_d6 = GPIO_NUM_10; c.pin_d7 = GPIO_NUM_11; c.pin_d8 = GPIO_NUM_12; c.pin_d9 = GPIO_NUM_13; c.pin_d10 = GPIO_NUM_14; // G0–G5
      c.pin_d11 = GPIO_NUM_7; c.pin_d12 = GPIO_NUM_17; c.pin_d13 = GPIO_NUM_18; c.pin_d14 = GPIO_NUM_3; c.pin_d15 = GPIO_NUM_46; // R0–R4
      c.pin_henable = GPIO_NUM_42; c.pin_vsync = GPIO_NUM_41; c.pin_hsync = GPIO_NUM_40; c.pin_pclk = GPIO_NUM_39;
      c.freq_write = 16000000;
      c.hsync_polarity = 0; c.hsync_front_porch = 8; c.hsync_pulse_width = 4; c.hsync_back_porch = 8;
      c.vsync_polarity = 0; c.vsync_front_porch = 8; c.vsync_pulse_width = 4; c.vsync_back_porch = 8;
      c.pclk_idle_high = 1;
      bus.config(c); }
    panel.setBus(&bus);
    setPanel(&panel);
  }
};
static LGFX gfx;

// ---------- I2C-Helfer (alles über Wire, LovyanGFX nur fürs Bild)
static bool i2cDa(uint8_t a) { Wire.beginTransmission(a); return Wire.endTransmission() == 0; }

static bool mcuBefehl(uint8_t b) {
  Wire.beginTransmission(ADR_MCU); Wire.write(b);
  uint8_t e = Wire.endTransmission();
  Serial.printf("  0x30 <- %u : %s\n", b, e == 0 ? "ok" : "FEHLER");
  return e == 0;
}

static int helligkeit = 100;
static void setHell(int pct) {
  pct = constrain(pct, 0, 100);
  helligkeit = pct;
  uint8_t cmd = (uint8_t)lroundf(245.0f * (100 - pct) / 100.0f);   // 0 = hell, 245 = aus
  mcuBefehl(cmd);
}

// ---------- GT911 direkt (Register laut GT911-Datenblatt)
static bool gtLesen(uint16_t reg, uint8_t *buf, size_t n) {
  Wire.beginTransmission(adrTouch); Wire.write(reg >> 8); Wire.write(reg & 0xFF);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)adrTouch, (int)n) != (int)n) return false;
  for (size_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}
static void gtSchreib8(uint16_t reg, uint8_t v) {
  Wire.beginTransmission(adrTouch); Wire.write(reg >> 8); Wire.write(reg & 0xFF); Wire.write(v); Wire.endTransmission();
}
// true = Finger liegt auf, x/y in Pixeln
static bool touchLesen(int &x, int &y) {
  uint8_t st;
  if (!gtLesen(0x814E, &st, 1)) return false;
  if (!(st & 0x80)) return false;                 // noch keine neuen Daten
  bool da = false;
  if ((st & 0x0F) > 0) {
    uint8_t p[4];
    if (gtLesen(0x8150, p, 4)) { x = p[0] | (p[1] << 8); y = p[2] | (p[3] << 8); da = true; }
  }
  gtSchreib8(0x814E, 0);                          // Puffer freigeben
  return da;
}

// ---------- Start wie Elecrow: Hilfscontroller und Touch müssen antworten
static void boardStart() {
  Wire.begin(PIN_SDA, PIN_SCL, 400000);
  delay(50);
  for (int versuch = 1; versuch <= 20; versuch++) {
    bool mcu = i2cDa(ADR_MCU), tp = i2cDa(0x5D) || i2cDa(0x14);
    Serial.printf("Start %d: Hilfscontroller 0x30 %s, Touch %s\n", versuch, mcu ? "da" : "FEHLT", tp ? "da" : "FEHLT");
    if (mcu && tp) break;
    mcuBefehl(250);                               // 250: Touch einschalten (Reset über STC8)
    pinMode(PIN_TP_INT, OUTPUT); digitalWrite(PIN_TP_INT, LOW);  // INT low im Reset → Adresse 0x5D
    delay(120);
    pinMode(PIN_TP_INT, INPUT);
    delay(100);
  }
  adrTouch = i2cDa(0x5D) ? 0x5D : (i2cDa(0x14) ? 0x14 : 0);
}

// ---------- Testbilder
static int bildNr = 0;
static void beschriftung(const char *t) {
  gfx.setTextColor(TFT_WHITE, TFT_BLACK); gfx.setTextSize(2);
  gfx.setCursor(12, H - 28); gfx.printf("Momo Gesicht Test %s  |  %s  |  Hell %d %%", FW, t, helligkeit);
}
static void bild(int n) {
  bildNr = ((n % 8) + 8) % 8;
  switch (bildNr) {
    case 0: { const uint32_t f[8] = {TFT_WHITE, TFT_YELLOW, TFT_CYAN, TFT_GREEN, TFT_MAGENTA, TFT_RED, TFT_BLUE, TFT_BLACK};
              for (int i = 0; i < 8; i++) gfx.fillRect(i * 100, 0, 100, H, f[i]);
              beschriftung("0 Farbbalken"); break; }
    case 1: gfx.fillScreen(TFT_RED);   beschriftung("1 Rot (Pixelfehler?)"); break;
    case 2: gfx.fillScreen(TFT_GREEN); beschriftung("2 Gruen"); break;
    case 3: gfx.fillScreen(TFT_BLUE);  beschriftung("3 Blau"); break;
    case 4: gfx.fillScreen(TFT_WHITE); beschriftung("4 Weiss"); break;
    case 5: gfx.fillScreen(TFT_BLACK); beschriftung("5 Schwarz (Lichthof am Rand?)"); break;
    case 6: { gfx.fillScreen(TFT_BLACK);
              for (int x = 0; x < W; x += 50) gfx.drawFastVLine(x, 0, H, 0x4208);
              for (int y = 0; y < H; y += 50) gfx.drawFastHLine(0, y, W, 0x4208);
              gfx.drawRect(0, 0, W, H, TFT_RED); gfx.drawRect(1, 1, W - 2, H - 2, TFT_RED);   // 2 px Rand: muss ringsum sichtbar sein
              gfx.drawLine(0, 0, W - 1, H - 1, TFT_YELLOW); gfx.drawLine(W - 1, 0, 0, H - 1, TFT_YELLOW);
              gfx.setTextColor(TFT_WHITE); gfx.setTextSize(2);
              gfx.setCursor(8, 8);  gfx.print("oben links (0,0)");
              gfx.setCursor(W - 220, H - 60); gfx.print("unten rechts (799,479)");
              beschriftung("6 Raster/Rand"); break; }
    case 7: { for (int x = 0; x < W; x++) {
                uint8_t v = x * 255 / (W - 1);
                gfx.drawFastVLine(x, 0, 120, gfx.color565(v, v, v));
                gfx.drawFastVLine(x, 120, 100, gfx.color565(v, 0, 0));
                gfx.drawFastVLine(x, 220, 100, gfx.color565(0, v, 0));
                gfx.drawFastVLine(x, 320, 100, gfx.color565(0, 0, v)); }
              gfx.fillRect(0, 420, W, 60, TFT_BLACK);
              beschriftung("7 Verlauf (Stufen sichtbar = RGB565, normal)"); break; }
  }
  Serial.printf("Bild %d\n", bildNr);
}

// ---------- Touch-Zeichenfläche
static bool malModus = false;
static void malStart() {
  malModus = true;
  gfx.fillScreen(TFT_BLACK);
  gfx.drawRect(0, 0, 80, 80, 0x7BEF);
  gfx.setTextColor(TFT_WHITE); gfx.setTextSize(2);
  gfx.setCursor(100, 20); gfx.print("Touch: malen. Ecke oben links 2 s halten = zurueck");
  gfx.setCursor(100, 50); gfx.printf("GT911 an 0x%02X", adrTouch);
  Serial.println("Touch-Flaeche aktiv");
}

// ---------- UART1 J12 Schleifentest
static void uartTest() {
  while (Serial1.available()) Serial1.read();
  const char *probe = "{\"t\":\"loop\",\"n\":12345}\n";
  Serial1.print(probe); Serial1.flush();
  String r; uint32_t t0 = millis();
  while (millis() - t0 < 200) { while (Serial1.available()) r += (char)Serial1.read(); if (r.endsWith("\n")) break; }
  bool ok = (r == probe);
  Serial.printf("UART1 Schleife IO20->IO19 bei %lu Bd: %s (%d Byte zurueck)\n", (unsigned long)U1_BAUD, ok ? "OK" : "KEINE ANTWORT", r.length());
  if (!ok) Serial.println("  Pruefen: Bruecke Kontakt 1-2 an J12, Funktionsschalter S1 = 0, S0 = 1");
  gfx.fillRect(0, 0, W, 40, ok ? TFT_DARKGREEN : TFT_RED);
  gfx.setTextColor(TFT_WHITE); gfx.setTextSize(2); gfx.setCursor(12, 12);
  gfx.printf("UART1 J12 Schleifentest: %s", ok ? "OK" : "keine Antwort");
}

static void scan() {
  Serial.println("I2C-Scan IO15/IO16:");
  for (uint8_t a = 1; a < 127; a++) if (i2cDa(a)) {
    const char *n = a == ADR_MCU ? "Hilfscontroller STC8 (Licht, Touch-Reset)" : a == ADR_RTC ? "RTC BM8563" :
                    (a == 0x5D || a == 0x14) ? "Touch GT911" : "unbekannt/extern";
    Serial.printf("  0x%02X  %s\n", a, n);
  }
}

static void info() {
  Serial.printf("FW %s | Chip %s Rev %d | %d MHz\n", FW, ESP.getChipModel(), ESP.getChipRevision(), ESP.getCpuFreqMHz());
  Serial.printf("Flash %u MB | PSRAM %u KB (frei %u KB) | Heap frei %u KB\n",
                ESP.getFlashChipSize() / 1048576, ESP.getPsramSize() / 1024, ESP.getFreePsram() / 1024, ESP.getFreeHeap() / 1024);
  uint8_t id[4] = {0};
  if (adrTouch && gtLesen(0x8140, id, 4)) Serial.printf("Touch-ID \"%c%c%c%c\" an 0x%02X\n", id[0], id[1], id[2], id[3], adrTouch);
  else Serial.println("Touch-ID nicht lesbar");
  if (ESP.getPsramSize() == 0) Serial.println("!! PSRAM fehlt: Board-Einstellung PSRAM = OPI pruefen");
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.printf("\n=== Momo Gesicht Test %s ===\n", FW);
  boardStart();
  setHell(100);
  if (!gfx.init()) Serial.println("!! Display-Init fehlgeschlagen");
  gfx.fillScreen(TFT_BLACK);
  Serial1.begin(U1_BAUD, SERIAL_8N1, PIN_U1_RX, PIN_U1_TX);
  Serial1.printf("{\"t\":\"ready\",\"fw\":\"%s\"}\n", FW);   // wie im Protokoll, Abschnitt Versionierung
  info();
  scan();
  bild(0);
  Serial.println("Befehle: hell <0-100> | bild <0-7> | touch | uart | scan | info");
}

void loop() {
  // Befehle vom Mac
  static String zeile;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c != '\n') { zeile += c; continue; }
    zeile.trim();
    if (zeile.startsWith("hell")) { setHell(zeile.substring(4).toInt()); if (!malModus) bild(bildNr); }
    else if (zeile.startsWith("bild")) { malModus = false; bild(zeile.substring(4).toInt()); }
    else if (zeile == "touch") malStart();
    else if (zeile == "uart") uartTest();
    else if (zeile == "scan") scan();
    else if (zeile == "info") info();
    else if (zeile.length()) Serial.println("?  hell <0-100> | bild <0-7> | touch | uart | scan | info");
    zeile = "";
  }

  // Alles, was auf UART1 ankommt, im Monitor zeigen (später Jetson)
  static String u1;
  while (Serial1.available()) { char c = Serial1.read(); if (c == '\n') { Serial.printf("J12 <- %s\n", u1.c_str()); u1 = ""; } else u1 += c; }

  // Touch
  // GT911 liefert bei aufliegendem Finger laufend neue Daten; 150 ms ohne Daten = losgelassen
  static uint32_t lastPoll = 0, zuletzt = 0, eckeSeit = 0;
  static bool war = false, eckeFertig = false;
  if (adrTouch && millis() - lastPoll >= 10) {
    lastPoll = millis();
    int x, y;
    if (touchLesen(x, y)) {
      zuletzt = millis();
      if (!war) Serial.printf("Touch x=%d y=%d\n", x, y);
      war = true;
      if (malModus) {
        gfx.fillCircle(x, y, 4, TFT_CYAN);
        if (x < 80 && y < 80) {
          if (!eckeSeit) eckeSeit = millis();
          else if (millis() - eckeSeit > 2000) { malModus = false; eckeSeit = 0; eckeFertig = true; bild(0); }
        } else eckeSeit = 0;
      }
    } else if (war && millis() - zuletzt > 150) {
      war = false; eckeSeit = 0;
      if (!malModus && !eckeFertig) bild(bildNr + 1);
      eckeFertig = false;
    }
  }
}
