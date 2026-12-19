// xiao_schlaf.ino – XIAO ESP32S3 auf dem ReSpeaker Lite dauerhaft abschalten (Momo braucht ihn nicht)
//
// Warum: Der XIAO ist auf dem ReSpeaker Lite (Voice Assistant Kit) aufgelötet. Momo nutzt nur den XMOS-Chip
//        per USB-Audio am Kopf-Hub (D17). Der XIAO soll kein WLAN/Bluetooth machen und keine Leitung treiben.
// Was:   5 s wach (damit man ihn ohne BOOT-Taste neu flashen kann), alle herausgeführten Pins hochohmig,
//        dann Tiefschlaf ohne Weckquelle. Funk wird nie eingeschaltet. Bei jedem Einschalten wieder dasselbe.
// Flashen: über die USB-C-Buchse AM XIAO (nicht die des ReSpeaker Lite), Board „XIAO_ESP32S3“:
//        arduino-cli compile --upload -p <port> -b esp32:esp32:XIAO_ESP32S3 xiao_schlaf
//        Später neu flashen: in den ersten 5 s nach dem Einstecken, sonst BOOT halten und einstecken.
#include "esp_sleep.h"
#include "driver/gpio.h"

// XIAO ESP32S3: D0–D10 = GPIO 1, 2, 3, 4, 5, 6, 43, 44, 7, 8, 9
static const gpio_num_t PINS[] = {GPIO_NUM_1, GPIO_NUM_2, GPIO_NUM_3, GPIO_NUM_4, GPIO_NUM_5, GPIO_NUM_6,
                                  GPIO_NUM_43, GPIO_NUM_44, GPIO_NUM_7, GPIO_NUM_8, GPIO_NUM_9};

void setup() {
  for (gpio_num_t p : PINS) {
    gpio_set_direction(p, GPIO_MODE_DISABLE);
    gpio_pullup_dis(p);
    gpio_pulldown_dis(p);
  }
  delay(5000);
  esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_ALL);
  esp_deep_sleep_start();
}

void loop() {}
