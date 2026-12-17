// NAJDA-RF in-car unit (ESP32, Arduino core 2.x or 3.x).
// Hears the BLE beacon of an emergency vehicle with no phone and no network, estimates how close it is
// and whether it is approaching, and warns the driver:  SAFE (silent) · CAUTION (slow beep, yellow) · DANGER (fast beep, red).
//
// Wiring: buzzer + to GPIO 25, - to GND · yellow LED (+220 Ω) GPIO 27 · red LED (+220 Ω) GPIO 26.
// Serial 115200 prints CSV for rf/tools/rf_logger.py:
//   RF,ms,type,id,seq,rssi,filt,dist_m          one line per packet heard
//   LV,ms,type,id,mean_pl,std,slope,rate,filt_pl,trend,level   4x per second per vehicle (pl = path loss, dB)
// Serial commands: m = mute/unmute buzzer.
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>
#include "najda_rf.h"

#define BUZZER_PIN 25
#define LED_DANGER 26
#define LED_CAUTION 27
#define BEEP_HZ 2400

struct Rx { float t; int8_t rssi; najda::Packet p; };
static QueueHandle_t rxq;
static BLEScan* scan;
static volatile bool scanning = false;
static najda::Tracker tracker;
static bool muted = false;

// Runs in the Bluetooth task: only parse and queue, the main loop does the rest.
class Cb : public BLEAdvertisedDeviceCallbacks {
  void onResult(BLEAdvertisedDevice d) override {
    if (!d.haveManufacturerData()) return;
    auto md = d.getManufacturerData();                 // String on core 3.x, std::string on 2.x
    if (md.length() < 2 + najda::PAYLOAD_LEN) return;
    if ((uint8_t)md[0] != 0xFF || (uint8_t)md[1] != 0xFF) return;
    Rx rx;
    if (!najda::parse((const uint8_t*)md.c_str() + 2, md.length() - 2, rx.p)) return;
    rx.t = millis() / 1000.0f;
    rx.rssi = (int8_t)d.getRSSI();
    xQueueSend(rxq, &rx, 0);                            // drop if full rather than block the radio
  }
};

static void scanDone(BLEScanResults) { scanning = false; }

static void startScan() {
  scan->clearResults();
  scanning = scan->start(1, scanDone, false);          // 1 s scans back to back, non-blocking
}

// Buzzer and LEDs without delay(): DANGER beeps 120 ms on / 120 ms off, CAUTION one beep every 1.2 s.
static void alarm(uint8_t level, uint32_t ms) {
  bool on = false;
  if (level == najda::DANGER) on = (ms % 240) < 120;
  else if (level == najda::CAUTION) on = (ms % 1200) < 150;
  digitalWrite(LED_DANGER, level == najda::DANGER && on);
  digitalWrite(LED_CAUTION, level == najda::CAUTION && on);
  static bool sounding = false;
  if (on && !muted && !sounding) { tone(BUZZER_PIN, BEEP_HZ); sounding = true; }
  if ((!on || muted) && sounding) { noTone(BUZZER_PIN); sounding = false; }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_DANGER, OUTPUT); pinMode(LED_CAUTION, OUTPUT); pinMode(BUZZER_PIN, OUTPUT);
  rxq = xQueueCreate(64, sizeof(Rx));
  BLEDevice::init("NAJDA-CAR");
  scan = BLEDevice::getScan();
  scan->setAdvertisedDeviceCallbacks(new Cb(), true);  // true: report every packet, we need each RSSI sample
  scan->setActiveScan(false);                          // passive: only listen
  scan->setInterval(100);
  scan->setWindow(99);                                 // ~100 % duty cycle
  Serial.printf("NAJDA-RF car unit ready. P1m %d dBm, n %.2f\n", P1M_DBM, PATH_LOSS_N);
  startScan();
}

void loop() {
  Rx rx;
  while (xQueueReceive(rxq, &rx, 0) == pdTRUE) {
    najda::Track* tr = tracker.get(rx.p.type, rx.p.id);
    tr->p1m = rx.p.p1m;
    tr->add(rx.t, rx.rssi);
    Serial.printf("RF,%lu,%u,%u,%u,%d,%.1f,%.1f\n", (unsigned long)(rx.t * 1000), rx.p.type, rx.p.id, rx.p.seq,
                  rx.rssi, tr->filt, najda::distance_m(tr->filt, tr->p1m));
  }
  if (!scanning) startScan();

  static uint32_t nextDecide = 0;
  static uint8_t level = najda::SAFE;
  uint32_t ms = millis();
  if (ms >= nextDecide) {
    nextDecide = ms + 1000 / DECIDE_HZ;
    float now = ms / 1000.0f;
    level = tracker.worst(now);
    for (auto& tr : tracker.tr) {
      najda::Features f;
      if (tr.used && now - tr.last_t < LOST_S && tr.features(now, f))
        Serial.printf("LV,%lu,%u,%u,%.1f,%.2f,%.2f,%.1f,%.1f,%.2f,%u\n", (unsigned long)ms, tr.type, tr.id,
                      f.mean, f.std, f.slope, f.rate, f.filt, f.trend, tr.level);
    }
  }
  alarm(level, ms);

  if (Serial.available()) {
    char c = Serial.read();
    if (c == 'm') { muted = !muted; Serial.printf("buzzer %s\n", muted ? "muted" : "on"); }
  }
  delay(5);
}
