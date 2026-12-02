// NAJDA in-car unit (ESP32): the offline path. Listens for the ambulance beacon and beeps.
// Works with no phone and no network at all. Wire a buzzer to BUZZER_PIN (and GND).
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

#define BUZZER_PIN 25
#define LED_PIN 2
#define RSSI_MIN -85          // ignore beacons that are too far
unsigned long lastAlert = 0;

class Cb : public BLEAdvertisedDeviceCallbacks {
  void onResult(BLEAdvertisedDevice d) override {
    if (!d.haveManufacturerData() || d.getRSSI() < RSSI_MIN) return;
    String md = d.getManufacturerData();      // core 2.x: std::string
    if (md.length() < 6) return;
    if ((uint8_t)md[0] != 0xFF || (uint8_t)md[1] != 0xFF || md[2] != 'N' || md[3] != 'J' || md[4] != 'D') return;
    if (millis() - lastAlert < 8000) return;
    lastAlert = millis();
    Serial.printf("NAJDA: %s nearby, RSSI %d\n", md[5] == 2 ? "fire truck" : "ambulance", d.getRSSI());
    for (int i = 0; i < 3; i++) { digitalWrite(LED_PIN, HIGH); tone(BUZZER_PIN, 2200, 180); delay(250); digitalWrite(LED_PIN, LOW); delay(120); }
  }
};

BLEScan* scan;
void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  BLEDevice::init("NAJDA-CAR");
  scan = BLEDevice::getScan();
  scan->setAdvertisedDeviceCallbacks(new Cb(), true);
  scan->setActiveScan(false);
  scan->setInterval(80);
  scan->setWindow(80);
}
void loop() { scan->start(2, false); scan->clearResults(); }
