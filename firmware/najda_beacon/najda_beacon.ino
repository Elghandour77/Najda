// NAJDA BLE beacon for the ambulance roof (ESP32, Arduino core 3.x).
// Broadcasts manufacturer data: 0xFFFF (test company id) + 'N' 'J' 'D' + unit type (1 = ambulance, 2 = fire truck) + counter.
// The driver app warns any phone that hears it, with no network at all. Range ~50-100 m.
// Arduino core 2.x: replace String with std::string in setManufacturerData.
#include <BLEDevice.h>
#include <BLEAdvertising.h>

#define UNIT_TYPE 1   // 1 = ambulance, 2 = fire truck
#define LED_PIN 2

BLEAdvertising* adv;
uint8_t counter = 1;

void advertise() {
  BLEAdvertisementData data;
  data.setFlags(0x06);
  String md;
  md += (char)0xFF; md += (char)0xFF;         // company id 0xFFFF (little endian)
  md += 'N'; md += 'J'; md += 'D';
  md += (char)UNIT_TYPE;
  md += (char)counter;                         // never 0, so the String is never cut
  data.setManufacturerData(md);
  adv->stop();
  adv->setAdvertisementData(data);
  adv->start();
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  BLEDevice::init("NAJDA-AMB");
  adv = BLEDevice::getAdvertising();
  adv->setMinInterval(0x20);   // 20 ms: fast advertising so phones hear it quickly
  adv->setMaxInterval(0x40);
  advertise();
}

void loop() {
  digitalWrite(LED_PIN, HIGH); delay(150);   // siren-like blink
  digitalWrite(LED_PIN, LOW);  delay(850);
  counter = counter >= 250 ? 1 : counter + 1;
  advertise();
}
